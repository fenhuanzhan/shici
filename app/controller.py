"""Application controller: wires capture, translation, vocabulary, review and tray."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import sys
import threading
import time
from typing import Any

import pythoncom
from PySide6.QtCore import QByteArray, QLocale, QObject, QPoint, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QIcon, QImage
from PySide6.QtTextToSpeech import QTextToSpeech
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from core.autostart import is_autostart_enabled, set_autostart, sync_autostart
from core.database import Database, parse_iso, polish_provider_is_explicit, utc_now
from core.hotkey import format_hotkey, is_process_excluded, parse_excluded_apps
from core.ocr import OCRWorker
from core.paths import APP_NAME
from core.selection import (
    CapturedSelection,
    MouseHookThread,
    capture_selection,
    force_foreground,
    get_window_info,
    is_own_window,
    is_system_shell_window,
    replace_selection,
)
from core.translator import PolishResult, TranslationError, TranslationResult, Translator
from ui import theme
from ui.dialog import InfoDialog
from ui.floating import FloatingOrb, ReviewPopup, ReviewRain, TranslationPopup
from ui.icons import icon, logo_pixmap
from ui.mainwindow import MainWindow
from ui.screen_capture import ScreenCaptureOverlay


class SelectionWorker(QThread):
    captured = Signal(object)
    failed = Signal(str)

    def __init__(self, hwnd: int, parent=None):
        super().__init__(parent)
        self.hwnd = hwnd

    def run(self) -> None:
        pythoncom.CoInitialize()
        try:
            captured = capture_selection(preferred_hwnd=self.hwnd)
            self.captured.emit(captured)
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            pythoncom.CoUninitialize()


class TranslationWorker(QThread):
    finished_result = Signal(object)
    failed = Signal(str, str)

    def __init__(self, translator: Translator, text: str, parent=None):
        super().__init__(parent)
        self.translator = translator
        self.text = text

    def run(self) -> None:
        try:
            self.finished_result.emit(self.translator.translate(self.text))
        except TranslationError as exc:
            self.failed.emit(exc.message, exc.detail)
        except Exception as exc:
            self.failed.emit("翻译没有完成", str(exc))


class PolishWorker(QThread):
    chunk_ready = Signal(str)
    finished_result = Signal(object)
    failed = Signal(str, str)

    def __init__(
        self,
        translator: Translator,
        text: str,
        style: str,
        cancel_event: threading.Event | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.translator = translator
        self.text = text
        self.style = style
        self.cancel_event = cancel_event or threading.Event()
        self._last_emit = 0.0

    def _on_chunk(self, partial: str) -> None:
        if self.cancel_event.is_set():
            return
        now = time.monotonic()
        if now - self._last_emit >= 0.045:
            self._last_emit = now
            self.chunk_ready.emit(partial)

    def run(self) -> None:
        try:
            result = self.translator.polish(
                self.text,
                self.style,
                on_chunk=self._on_chunk,
                cancel_event=self.cancel_event,
            )
            if not self.cancel_event.is_set():
                self.finished_result.emit(result)
        except TranslationError as exc:
            if self.cancel_event.is_set() and exc.detail == "cancelled":
                return
            self.failed.emit(exc.message, exc.detail)
        except Exception as exc:
            if not self.cancel_event.is_set():
                self.failed.emit("润色没有完成", str(exc))


class AppController(QObject):
    def __init__(self, app: QApplication, single_server=None, parent=None):
        super().__init__(parent)
        self.app = app
        self.single_server = single_server
        if single_server is not None:
            single_server.newConnection.connect(self._accept_single_instance)
        self.db = Database()
        self.translator = Translator(self.db)
        self.window = MainWindow(self.db)
        self.popup = TranslationPopup()
        self.review_popup = ReviewPopup()
        self.orb = FloatingOrb()
        self.hotkey = None
        self.polish_hotkey = None
        self.ocr_hotkey = None
        self.mouse_hook: MouseHookThread | None = None
        self._ocr_worker: OCRWorker | None = None
        self._polish_worker: PolishWorker | None = None
        self._polish_cancel: threading.Event | None = None
        self._overlay: ScreenCaptureOverlay | None = None
        self._ocr_main_was_visible = False
        self._ocr_prev_foreign_hwnd = 0
        self._ocr_token = 0
        self.tray: QSystemTrayIcon | None = None
        self._tray_menu: QMenu | None = None
        self._orb_action: QAction | None = None
        self._autostart_action: QAction | None = None
        self._stop_rain_action: QAction | None = None
        self._dict_provider_action: QAction | None = None
        self._local_provider_action: QAction | None = None
        self._cloud_provider_action: QAction | None = None
        self._undo_replace_action: QAction | None = None
        self._last_replace_backup: tuple[CapturedSelection, str, str] | None = None
        self._selection_worker: SelectionWorker | None = None
        self._translation_worker: TranslationWorker | None = None
        self._capturing = False
        self._translate_token = 0
        self._current_captured: CapturedSelection | None = None
        self._current_result: TranslationResult | None = None
        self._current_polish_result: PolishResult | None = None
        self._current_polish_info: dict[str, object] = {"source": "auto", "effective": "local"}
        self._last_foreign_hwnd = 0
        self._last_foreign_exe = ""
        self._hotkeys_capturing = False
        self._hotkeys_paused = self.db.get_bool("hotkeys_paused", False)
        self._hotkeys_app_excluded = False
        self._excluded_apps: list[str] = parse_excluded_apps(
            self.db.get_setting("hotkey_excluded_apps", "")
        )
        self._pause_hotkeys_action = None
        self._exclude_current_app_action = None
        self.review_rain = ReviewRain(self)
        self._review_queue: list[dict[str, Any]] = []
        self._review_index = 0
        self._review_total_count = 0
        self._review_done_count = 0
        self._last_rain_finished_at = 0.0
        self._tray_hint_shown = False
        self._tts: QTextToSpeech | None = None

        self._foreground_timer = QTimer(self)
        self._foreground_timer.setInterval(250)
        self._foreground_timer.timeout.connect(self._remember_foreground)
        self._foreground_timer.start()

        self._review_timer = QTimer(self)
        self._review_timer.setSingleShot(True)
        self._review_timer.timeout.connect(self._maybe_review)

        self._setup_speech()
        self._setup_tray()
        self._connect_signals()
        self._create_hotkey()
        self._restore_window_geometry()

    # ------------------------------------------------------------------ setup
    def _connect_signals(self) -> None:
        self.window.translate_requested.connect(lambda: self.translate_selection(prefer_last=True))
        self.window.polish_requested.connect(lambda: self.polish_selection(prefer_last=True))
        self.window.ocr_requested.connect(self.start_ocr_capture)
        self.window.review_requested.connect(self.open_ui_review)
        self.window.rain_review_requested.connect(self.start_review_session)
        self.window.stop_rain_requested.connect(self.stop_floating_review)
        self.window.ui_review_started.connect(self.stop_floating_review)
        self.window.speak_requested.connect(self.speak)
        self.window.settings_saved.connect(self.apply_settings)
        self.window.hotkey_capture_started.connect(self._suspend_hotkey)
        self.window.hotkey_capture_finished.connect(self._resume_hotkey)
        self.window.hidden_to_tray.connect(self._on_hidden)
        self.window.data_changed.connect(self.refresh_due)

        self.popup.save_requested.connect(self.save_current)
        self.popup.retry_requested.connect(self.retry_translation)
        self.popup.polish_requested.connect(self._on_popup_polish_requested)
        self.popup.replace_requested.connect(self.replace_current_polish)
        self.popup.translate_current_requested.connect(self._on_popup_translate_current)
        self.popup.engine_toggle_requested.connect(self._on_popup_engine_toggle)
        self.popup.engine_selected.connect(self._on_popup_engine_selected)
        self.popup.polish_source_selected.connect(self._on_popup_polish_source_selected)
        self.popup.speak_requested.connect(self.speak)
        self.popup.dismissed.connect(self._on_popup_dismissed)

        self.review_popup.rated.connect(self._on_review_rated)
        self.review_popup.speak_requested.connect(self.speak)
        self.review_popup.dismissed.connect(self._on_review_dismissed)
        self.review_popup.dismiss_all_requested.connect(self.stop_floating_review)
        self.review_rain.bubble_clicked.connect(self._on_review_bubble_clicked)
        self.review_rain.bubble_dismissed.connect(self._on_review_bubble_dismissed)
        self.review_rain.all_dismissed.connect(self.stop_floating_review)

        self.orb.clicked.connect(lambda: self.translate_selection(prefer_last=True))
        self.orb.open_requested.connect(lambda: self.show_main())
        self.orb.review_requested.connect(self.start_review_session)
        self.orb.ui_review_requested.connect(self.open_ui_review)
        self.orb.stop_rain_requested.connect(self.stop_floating_review)
        self.orb.translate_requested.connect(lambda: self.translate_selection(prefer_last=True))
        self.orb.polish_requested.connect(lambda: self.polish_selection(prefer_last=True))
        self.orb.ocr_requested.connect(self.start_ocr_capture)
        self.orb.hide_requested.connect(lambda: self.set_orb_visible(False, persist=True))
        self.orb.pause_hotkeys_toggled.connect(self.set_hotkeys_paused)
        self.orb.moved.connect(self._save_orb_position)

    def _create_hotkey(self) -> None:
        from core.hotkey import GlobalHotkey

        def build(setting: str, default: str, fallbacks: tuple[str, ...]):
            raw = self.db.get_setting(setting, default)
            sequence = (raw if raw is not None else default).strip()
            hotkey = GlobalHotkey(sequence, self)
            if sequence and not hotkey.registered:
                for fallback in fallbacks:
                    if fallback.lower() == sequence.lower():
                        continue
                    if hotkey.set_sequence(fallback):
                        self.db.set_setting(setting, fallback)
                        sequence = fallback
                        break
            return hotkey

        self.hotkey = build("hotkey", "Alt+Q", ("Alt+Shift+Q", "Alt+F9", "Ctrl+Alt+Q"))
        self.hotkey.activated.connect(self._on_hotkey)
        self.hotkey.registration_failed.connect(self._on_hotkey_failed)
        self.polish_hotkey = build("polish_hotkey", "Alt+E", ("Alt+Shift+E", "Alt+F11", "Ctrl+Alt+E"))
        self.polish_hotkey.activated.connect(self._on_polish_hotkey)
        self.polish_hotkey.registration_failed.connect(self._on_hotkey_failed)
        self.ocr_hotkey = build("ocr_hotkey", "Alt+O", ("Alt+Shift+O", "Alt+F10", "Ctrl+Alt+O"))
        self.ocr_hotkey.activated.connect(self._on_ocr_hotkey)
        self.ocr_hotkey.registration_failed.connect(self._on_hotkey_failed)
        self._sync_hotkey_active_state()
        # If startup had to fall back to another combination, the saved
        # settings changed after MainWindow was created; refresh the sidebar.
        self.window.sidebar.set_shortcuts(
            self.hotkey.sequence, self.ocr_hotkey.sequence, self.polish_hotkey.sequence
        )

    def _setup_speech(self) -> None:
        try:
            self._tts = QTextToSpeech(self)
            self._tts.setRate(-0.04)
            self._tts.setVolume(0.9)
        except Exception:
            self._tts = None

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(QIcon(logo_pixmap(64)), self)
        self.tray.setToolTip(f"{APP_NAME} · 阅读收集本")
        menu = QMenu()
        open_action = menu.addAction(icon_for("home"), "打开拾词")
        open_action.triggered.connect(lambda _checked=False: self.show_main())
        translate_action = menu.addAction(icon_for("sparkle"), "翻译选中文字")
        translate_action.triggered.connect(lambda: self.translate_selection(prefer_last=True))
        polish_action = menu.addAction(icon_for("wand"), "润色选中文字")
        polish_action.triggered.connect(lambda: self.polish_selection(prefer_last=True))
        self._undo_replace_action = menu.addAction(icon_for("refresh"), "撤销上次替换（还原原文）")
        self._undo_replace_action.setEnabled(False)
        self._undo_replace_action.triggered.connect(self.undo_last_replace)
        ocr_action = menu.addAction(icon_for("scan"), "截图 OCR")
        ocr_action.triggered.connect(self.start_ocr_capture)
        ui_review_action = menu.addAction(icon_for("cards"), "界面卡片温故")
        ui_review_action.triggered.connect(self.open_ui_review)
        rain_review_action = menu.addAction(icon_for("layers"), "落词悬浮复习")
        rain_review_action.triggered.connect(self.start_review_session)
        self._stop_rain_action = menu.addAction(icon_for("close"), "收起桌面落词")
        self._stop_rain_action.setVisible(False)
        self._stop_rain_action.triggered.connect(self.stop_floating_review)
        menu.addSeparator()
        self._pause_hotkeys_action = menu.addAction("暂停全局快捷键")
        self._pause_hotkeys_action.setCheckable(True)
        _set_checked_menu_action(self._pause_hotkeys_action, self._hotkeys_paused)
        self._pause_hotkeys_action.toggled.connect(
            lambda checked: self.set_hotkeys_paused(checked, persist=True)
        )
        self._exclude_current_app_action = menu.addAction("在当前软件中暂停快捷键")
        self._exclude_current_app_action.triggered.connect(self.toggle_exclude_last_app)
        menu.aboutToShow.connect(self._update_tray_conflict_actions)
        self._orb_action = menu.addAction("显示悬浮球")
        self._orb_action.setCheckable(True)
        _set_checked_menu_action(self._orb_action, self.db.get_bool("show_orb", True))
        self._orb_action.toggled.connect(lambda checked: self.set_orb_visible(checked, persist=True))
        menu.addSeparator()
        self._provider_group = QActionGroup(menu)
        self._provider_group.setExclusive(True)
        self._dict_provider_action = menu.addAction("翻译：本地词典优先")
        self._dict_provider_action.setCheckable(True)
        self._dict_provider_action.triggered.connect(lambda _c=False: self.set_translation_provider("mymemory"))
        self._local_provider_action = menu.addAction("翻译：本地大模型")
        self._local_provider_action.setCheckable(True)
        self._local_provider_action.triggered.connect(lambda _c=False: self.set_translation_provider("local"))
        self._cloud_provider_action = menu.addAction("翻译：云端大模型")
        self._cloud_provider_action.setCheckable(True)
        self._cloud_provider_action.triggered.connect(lambda _c=False: self.set_translation_provider("openai"))
        for provider_act in (self._dict_provider_action, self._local_provider_action, self._cloud_provider_action):
            self._provider_group.addAction(provider_act)
        self._sync_provider_actions()
        menu.addSeparator()
        self._autostart_action = menu.addAction("开机自启动")
        self._autostart_action.setCheckable(True)
        _set_checked_menu_action(
            self._autostart_action,
            is_autostart_enabled() or self.db.get_bool("auto_start", False),
        )
        self._autostart_action.toggled.connect(lambda checked: self.set_autostart_enabled(checked))
        settings_action = menu.addAction(icon_for("settings"), "设置")
        settings_action.triggered.connect(lambda: self.show_main("settings"))
        menu.addSeparator()
        quit_action = menu.addAction(icon_for("close"), "退出拾词")
        quit_action.triggered.connect(self.quit)
        self._tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()

    # ------------------------------------------------------------------ lifecycle
    def start(self, *, start_hidden: bool = False) -> None:
        sync_autostart(self.db.get_bool("auto_start", False))
        self._sync_autostart_controls(self.db.get_bool("auto_start", False))
        self._restore_orb()
        self._schedule_next_auto_rain(initial=True)
        if self.db.get_bool("auto_select", False):
            self._start_mouse_hook()
        self.refresh_due()
        if not start_hidden and not self.window.isVisible():
            self.window.show()
            self.window.raise_()
            self.window.activateWindow()
        self._remember_foreground()
        if not self._hotkeys_paused and not self._hotkeys_app_excluded:
            if self.hotkey and self.hotkey.sequence and not self.hotkey.registered:
                self._toast("翻译快捷键未生效", "可在设置中换一个快捷键，或检查是否被其他程序占用。")
            if self.polish_hotkey and self.polish_hotkey.sequence and not self.polish_hotkey.registered:
                self._toast("润色快捷键未生效", "可在设置中为划词润色指定另一个快捷键。")
            if self.ocr_hotkey and self.ocr_hotkey.sequence and not self.ocr_hotkey.registered:
                self._toast("OCR 快捷键未生效", "可在设置里为截图 OCR 指定另一个组合键。")
        if not self.db.get_bool("first_run_done", False):
            self.db.set_setting("first_run_done", True)
            QTimer.singleShot(
                900,
                lambda: self._toast(
                    "拾词已经就位",
                    f"选中文字按 {format_hotkey(self.hotkey.sequence) if self.hotkey else 'Alt+Q'} 翻译；"
                    f"按 {format_hotkey(self.polish_hotkey.sequence) if self.polish_hotkey else 'Alt+E'} 润色；"
                    f"按 {format_hotkey(self.ocr_hotkey.sequence) if self.ocr_hotkey else 'Alt+O'} 截图取词。",
                ),
            )

    def show_main(self, page: str | None = None) -> None:
        if self.window.isMinimized():
            self.window.showNormal()
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()
        if page:
            self.window.show_page(page)

    def _accept_single_instance(self) -> None:
        if not self.single_server:
            return
        while self.single_server.hasPendingConnections():
            socket = self.single_server.nextPendingConnection()
            if socket is not None:
                try:
                    socket.waitForReadyRead(180)
                    socket.readAll()
                finally:
                    socket.disconnectFromServer()
        self.show_main()

    def quit(self) -> None:
        self._save_window_geometry()
        if self.tray:
            self.tray.hide()
        self.window.quit()
        self.app.quit()

    def shutdown(self) -> None:
        self._cancel_active_polish()
        for timer in (self._foreground_timer, self._review_timer):
            try:
                timer.stop()
            except Exception:
                pass
        self._save_window_geometry()
        try:
            for hk in (self.hotkey, self.polish_hotkey, self.ocr_hotkey):
                if hk:
                    hk.close()
        except Exception:
            pass
        try:
            if self.mouse_hook:
                self.mouse_hook.stop()
        except Exception:
            pass
        try:
            if self._overlay:
                self._overlay.close()
        except Exception:
            pass
        try:
            self.review_rain.clear()
        except Exception:
            pass
        try:
            from ui.particles import DissolveOverlay

            DissolveOverlay.cleanup_all()
        except Exception:
            pass
        for worker in (self._selection_worker, self._translation_worker, self._polish_worker, self._ocr_worker):
            if worker and worker.isRunning():
                worker.wait(1200)
        try:
            if self._tts:
                self._tts.stop()
        except Exception:
            pass
        try:
            self.db.close()
        except Exception:
            pass

    # ------------------------------------------------------------------ capture & translation
    def _trigger_foreign_capture(self, mode: str) -> None:
        info = get_window_info()
        if is_own_window(info.hwnd) or is_system_shell_window(info.hwnd):
            popup_hwnds = {int(w.winId()) for w in (self.popup, self.review_popup) if w.isVisible()}
            if (info.hwnd in popup_hwnds or is_system_shell_window(info.hwnd)) and self._last_foreign_hwnd:
                self._capture_and_process(mode=mode, preferred_hwnd=self._last_foreign_hwnd)
                return
            self._toast("请先回到阅读窗口", "在其他应用中选中文字，再按快捷键。")
            return
        self._capture_and_process(mode=mode, preferred_hwnd=info.hwnd)

    def _on_hotkey(self) -> None:
        self._trigger_foreign_capture("translate")

    def _on_polish_hotkey(self) -> None:
        self._trigger_foreign_capture("polish")

    def _on_ocr_hotkey(self) -> None:
        self.start_ocr_capture()

    def translate_selection(
        self,
        preferred_hwnd: int | None = None,
        *,
        prefer_last: bool = False,
        quiet: bool = False,
    ) -> None:
        self._capture_and_process(
            mode="translate",
            preferred_hwnd=preferred_hwnd,
            prefer_last=prefer_last,
            quiet=quiet,
        )

    def polish_selection(
        self,
        preferred_hwnd: int | None = None,
        *,
        prefer_last: bool = False,
        quiet: bool = False,
        style: str | None = None,
    ) -> None:
        self._capture_and_process(
            mode="polish",
            preferred_hwnd=preferred_hwnd,
            prefer_last=prefer_last,
            quiet=quiet,
            polish_style=style,
        )

    def _capture_and_process(
        self,
        *,
        mode: str,
        preferred_hwnd: int | None = None,
        prefer_last: bool = False,
        quiet: bool = False,
        polish_style: str | None = None,
    ) -> None:
        if self._capturing:
            if not quiet:
                self._toast("正在读取选区", "稍等片刻，正在从当前窗口取词。")
            return
        if not preferred_hwnd:
            info = get_window_info()
            if is_own_window(info.hwnd) or is_system_shell_window(info.hwnd):
                if prefer_last and self._last_foreign_hwnd:
                    preferred_hwnd = self._last_foreign_hwnd
                else:
                    action_label = "润色" if mode == "polish" else "翻译"
                    self._toast(f"没有可{action_label}的选区", "先在其他应用里选中一段文字。")
                    return
            else:
                preferred_hwnd = info.hwnd
        if not preferred_hwnd:
            self._toast("没有找到阅读窗口", "先选中文字，再按快捷键或点击悬浮球。")
            return
        self._capturing = True
        try:
            captured = capture_selection(preferred_hwnd=int(preferred_hwnd))
        except Exception as exc:  # noqa: BLE001 - surface capture failures in the UI
            captured = None
            if not quiet:
                self.popup.dismiss()
                self._toast("读取选区失败", str(exc)[:160] or "当前窗口可能不支持自动取词。")
        finally:
            self._capturing = False
        if captured is not None:
            self._on_captured(captured, quiet=quiet, mode=mode, polish_style=polish_style)

    def _clear_selection_worker(self) -> None:
        worker = self.sender()
        if worker is self._selection_worker:
            self._selection_worker = None

    def _on_captured(
        self,
        captured: CapturedSelection,
        *,
        quiet: bool = False,
        mode: str = "translate",
        polish_style: str | None = None,
    ) -> None:
        if not captured.text.strip():
            if not quiet:
                self.popup.dismiss()
                self._toast("没有读到选中的文字", "请确认已在阅读窗口中选中文字，再试一次。")
            return
        if mode == "polish":
            self._start_polish(captured, polish_style)
        else:
            self._start_translation(captured)

    def _on_capture_failed(self, message: str) -> None:
        self.popup.dismiss()
        self._toast("读取选区失败", message[:160] or "当前窗口可能不支持自动取词。")

    def _cancel_active_polish(self) -> None:
        if self._polish_cancel is not None:
            self.translator.abort_request(self._polish_cancel)
            self._polish_cancel = None

    def _start_translation(self, captured: CapturedSelection, *, allow_auto_save: bool = True) -> None:
        self._cancel_active_polish()
        self._translate_token += 1
        token = self._translate_token
        self._current_captured = captured
        self._current_result = None
        self._current_polish_result = None
        self.popup.present_loading(captured)
        worker = TranslationWorker(self.translator, captured.text, self)
        worker.finished_result.connect(
            lambda result, t=token, auto=allow_auto_save: self._on_translation_result(t, result, allow_auto_save=auto)
        )
        worker.failed.connect(lambda message, detail, t=token: self._on_translation_failed(t, message, detail))
        worker.finished.connect(lambda w=worker: self._clear_translation_worker(w))
        self._translation_worker = worker
        worker.start()

    def _start_polish(
        self,
        captured: CapturedSelection | None,
        style: str | None = None,
        *,
        keep_position: bool = False,
    ) -> None:
        resolved = captured or self.popup._captured
        if not resolved:
            return
        self._cancel_active_polish()
        self._translate_token += 1
        token = self._translate_token
        self._current_captured = resolved
        self._current_result = None
        self._current_polish_result = None
        chosen_style = style or self.db.get_setting("polish_style", "fluent") or "fluent"
        polish_info = self.translator.get_polish_target_info()
        self._current_polish_info = polish_info
        polish_source = str(polish_info.get("source") or "auto")
        polish_effective = str(polish_info.get("effective") or "local")

        cached = (
            self.translator.get_cached_polish(resolved.text, chosen_style)
            or self.popup.get_cached_polish(chosen_style, polish_effective)
        )
        if cached is not None:
            self._current_polish_result = cached
            self.popup.present_polished(
                resolved,
                cached,
                instant_switch=True,
                polish_source=polish_source,
                polish_effective=polish_effective,
            )
            return

        cancel_event = threading.Event()
        self._polish_cancel = cancel_event
        self.popup.present_polish_loading(
            resolved,
            chosen_style,
            keep_position=keep_position,
            polish_source=polish_source,
            polish_effective=polish_effective,
        )
        worker = PolishWorker(self.translator, resolved.text, chosen_style, cancel_event, self)
        worker.chunk_ready.connect(lambda partial, t=token: self._on_polish_chunk(t, partial))
        worker.finished_result.connect(lambda result, t=token: self._on_polish_result(t, result))
        worker.failed.connect(lambda message, detail, t=token: self._on_polish_failed(t, message, detail))
        worker.finished.connect(lambda w=worker: self._clear_polish_worker(w))
        self._polish_worker = worker
        worker.start()

    def _clear_translation_worker(self, worker: TranslationWorker) -> None:
        if worker is self._translation_worker:
            self._translation_worker = None

    def _clear_polish_worker(self, worker: PolishWorker) -> None:
        if worker is self._polish_worker:
            self._polish_worker = None

    def _on_translation_result(
        self, token: int, result: TranslationResult, *, allow_auto_save: bool = True
    ) -> None:
        if token != self._translate_token or not self._current_captured:
            return
        self._current_result = result
        engine_mode = self.db.get_setting("provider", "mymemory") or "mymemory"
        self.popup.present_result(self._current_captured, result, engine_mode=engine_mode)
        resolved_kind = result.kind or self._current_captured.kind
        skip_sentence = self.db.get_bool("auto_save_words_only", True) and resolved_kind == "sentence"
        if allow_auto_save and not skip_sentence and self.db.get_bool("auto_save", True):
            self.save_current()

    def _on_translation_failed(self, token: int, message: str, detail: str) -> None:
        if token != self._translate_token or not self._current_captured:
            return
        engine_mode = self.db.get_setting("provider", "mymemory") or "mymemory"
        self.popup.present_error(
            self._current_captured, message, detail, mode="translate", engine_mode=engine_mode
        )

    def _on_polish_chunk(self, token: int, partial: str) -> None:
        if token != self._translate_token or not self._current_captured:
            return
        self.popup.present_polish_delta(partial)

    def _on_polish_result(self, token: int, result: PolishResult) -> None:
        if token != self._translate_token or not self._current_captured:
            return
        self._current_polish_result = result
        info = self._current_polish_info
        self.popup.present_polished(
            self._current_captured,
            result,
            polish_source=str(info.get("source") or "auto"),
            polish_effective=str(info.get("effective") or "local"),
        )

    def _on_polish_failed(self, token: int, message: str, detail: str) -> None:
        if token != self._translate_token or not self._current_captured:
            return
        info = self._current_polish_info
        self.popup.present_error(
            self._current_captured,
            message,
            detail,
            mode="polish",
            polish_source=str(info.get("source") or "auto"),
            polish_effective=str(info.get("effective") or "local"),
        )

    def _on_popup_polish_requested(self, style: str) -> None:
        captured = self._current_captured or self.popup._captured
        if not captured:
            return
        self._current_captured = captured
        if style:
            self.db.set_setting("polish_style", style)
        self._start_polish(captured, style, keep_position=True)

    def _on_popup_polish_source_selected(self, source: str) -> None:
        target = source if source in {"auto", "local", "cloud"} else "auto"
        self.db.set_setting("polish_provider", target)
        self.translator.clear_polish_cache()
        self.popup.clear_polish_session_cache()
        try:
            self.window.settings.load()
        except Exception:
            pass
        captured = self._current_captured or self.popup._captured
        if captured and self.popup._mode == "polish":
            self._start_polish(captured, self.popup._polish_style, keep_position=True)

    def _on_popup_translate_current(self) -> None:
        captured = self._current_captured or self.popup._captured
        if captured:
            self._start_translation(captured, allow_auto_save=False)

    def _on_popup_engine_toggle(self) -> None:
        current = self.db.get_setting("provider", "mymemory") or "mymemory"
        next_provider = "mymemory" if current == "local" else "local"
        self._on_popup_engine_selected(next_provider)

    def _on_popup_engine_selected(self, provider: str) -> None:
        self.set_translation_provider(provider, show_feedback=False)
        captured = self._current_captured or self.popup._captured
        if captured:
            self._start_translation(captured)

    def set_translation_provider(self, provider: str, *, show_feedback: bool = True) -> None:
        target = provider if provider in {"mymemory", "local", "openai", "deepl"} else "mymemory"
        self.db.set_setting("provider", target)
        # Normalize only legacy implicit polish values to auto-follow; a source
        # the user explicitly pinned (local or cloud) is preserved across
        # translation source switches, in both cloud and local directions.
        current_polish = (self.db.get_setting("polish_provider", "auto") or "auto").strip().lower()
        if current_polish in {"local", "cloud"} and not polish_provider_is_explicit(
            self.db, current_polish
        ):
            self.db.set_setting("polish_provider", "auto")
        self.translator.clear_polish_cache()
        self.popup.clear_polish_session_cache()
        self._sync_provider_actions()
        try:
            self.window.settings.load()
        except Exception:
            pass
        if show_feedback:
            labels = {
                "mymemory": "本地词典优先（离线词典 + 免费在线补充）",
                "local": "本地大模型（8081 / 本地 API）",
                "openai": "云端大模型",
                "deepl": "DeepL",
            }
            self._toast("已切换翻译源", labels.get(target, target))

    def _sync_provider_actions(self) -> None:
        current = self.db.get_setting("provider", "mymemory") or "mymemory"
        mapping = (
            (self._dict_provider_action, "mymemory"),
            (self._local_provider_action, "local"),
            (self._cloud_provider_action, "openai"),
        )
        for action, key in mapping:
            _set_checked_menu_action(action, current == key)

    def replace_current_polish(self) -> None:
        captured = self._current_captured
        polish_result = self._current_polish_result
        if not captured or not polish_result or not polish_result.polished.strip():
            return
        if not captured.editable:
            reason = captured.edit_reason or (
                f"「{captured.app_name or '当前窗口'}」不支持直接编辑，无法替换原文。"
            )
            self._show_replace_alert(
                "当前位置不可输入",
                f"{reason}\n\n你可以点击「复制结果」后再手动粘贴到可编辑的输入框中。",
            )
            return
        self.popup.dismiss(animated=False)
        original_text = captured.text
        ok, error_msg = replace_selection(captured, polish_result.polished)
        if not ok:
            self._show_replace_alert(
                "无法替换原文",
                f"{error_msg or '目标输入框可能已失去焦点或转为只读。'}\n\n已为你保留或复制润色内容，可按 Ctrl+V 手动粘贴。",
                copy_fallback=polish_result.polished,
            )
            return
        self._last_replace_backup = (captured, original_text, polish_result.polished)
        if self._undo_replace_action is not None:
            self._undo_replace_action.setEnabled(True)
        self._toast("已替换原文", f"已按「{polish_result.style_label}」更新；可在托盘点「撤销上次替换」还原。")

    def undo_last_replace(self) -> None:
        """Restore the original selection text replaced by the latest polish action."""
        if not self._last_replace_backup:
            return
        captured, original_text, _ = self._last_replace_backup
        ok, error_msg = replace_selection(captured, original_text)
        if not ok:
            QApplication.clipboard().setText(original_text)
            self._toast("原文已复制到剪贴板", error_msg or "请回到原编辑器按 Ctrl+Z 或 Ctrl+V 粘贴还原。")
            return
        self._last_replace_backup = None
        if self._undo_replace_action is not None:
            self._undo_replace_action.setEnabled(False)
        self._toast("已还原原文", "已撤销刚才的替换并恢复选中内容。")

    def _show_replace_alert(
        self, title: str, message: str, *, copy_fallback: str = ""
    ) -> None:
        if copy_fallback:
            QApplication.clipboard().setText(copy_fallback)
        parent = self.popup if self.popup.isVisible() else (self.window if self.window.isVisible() else None)
        if self.popup.isVisible():
            self.popup.set_modal_guard(True)
        try:
            InfoDialog.show_message(parent, title, message)
        finally:
            if self.popup.isVisible():
                self.popup.set_modal_guard(False)

    def retry_translation(self) -> None:
        if not self._current_captured:
            return
        if self.popup._mode == "polish":
            self._start_polish(self._current_captured, self.popup._polish_style, keep_position=True)
        else:
            self._start_translation(self._current_captured)

    # ------------------------------------------------------------------ OCR
    def _record_ocr_foreign_hwnd(self) -> int:
        prev = 0
        try:
            info = get_window_info()
            if info.hwnd and not is_own_window(info.hwnd) and not is_system_shell_window(info.hwnd):
                prev = int(info.hwnd)
                self._last_foreign_hwnd = prev
            elif self._last_foreign_hwnd and not is_own_window(self._last_foreign_hwnd):
                prev = int(self._last_foreign_hwnd)
        except Exception:
            if self._last_foreign_hwnd and not is_own_window(self._last_foreign_hwnd):
                prev = int(self._last_foreign_hwnd)
        self._ocr_prev_foreign_hwnd = prev
        return prev

    def _restore_foreign_if_needed(self, target_hwnd: int, *, only_if_main: bool = False) -> None:
        if not target_hwnd or sys.platform != "win32":
            return
        try:
            user32 = ctypes.windll.user32
            hwnd_w = wintypes.HWND(int(target_hwnd))
            if not user32.IsWindow(hwnd_w) or not user32.IsWindowVisible(hwnd_w) or user32.IsIconic(hwnd_w):
                return
            current = int(user32.GetForegroundWindow() or 0)
            if only_if_main:
                main_hwnd = int(self.window.winId()) if self.window.isVisible() else 0
                if not main_hwnd or current != main_hwnd:
                    return
            elif current and not is_own_window(current):
                return
            force_foreground(int(target_hwnd))
        except Exception:
            pass

    def start_ocr_capture(self) -> None:
        if self._overlay is not None:
            return
        if self._ocr_worker is not None and self._ocr_worker.isRunning():
            self._toast("正在识别图片", "OCR 引擎还在读上一张图，请稍等一下。")
            return
        self._record_ocr_foreign_hwnd()
        self.popup.dismiss()
        self.review_popup.dismiss()
        # Only temporarily hide MainWindow when it is actively in the foreground;
        # never touch or later re-show a minimized or background MainWindow.
        self._ocr_main_was_visible = bool(
            self.window.isVisible() and not self.window.isMinimized() and self.window.isActiveWindow()
        )
        if self._ocr_main_was_visible:
            self.window.hide()
        overlay = ScreenCaptureOverlay()
        self._overlay = overlay
        overlay.selected.connect(self._on_ocr_region)
        overlay.cancelled.connect(self._on_ocr_cancelled)
        QTimer.singleShot(160, overlay.start)

    def _on_ocr_cancelled(self) -> None:
        self._overlay = None
        if self._ocr_main_was_visible:
            self._ocr_main_was_visible = False
            self._ocr_prev_foreign_hwnd = 0
            self.show_main()
            return
        prev_hwnd = int(self._ocr_prev_foreign_hwnd or 0)
        self._ocr_prev_foreign_hwnd = 0
        if prev_hwnd:
            self._restore_foreign_if_needed(prev_hwnd)
            QTimer.singleShot(0, lambda h=prev_hwnd: self._restore_foreign_if_needed(h, only_if_main=True))

    def _on_ocr_region(self, image: QImage) -> None:
        self._overlay = None
        if image.isNull():
            if self._ocr_main_was_visible:
                self._ocr_main_was_visible = False
                self._ocr_prev_foreign_hwnd = 0
                self.show_main()
            else:
                prev_hwnd = int(self._ocr_prev_foreign_hwnd or 0)
                self._ocr_prev_foreign_hwnd = 0
                if prev_hwnd:
                    self._restore_foreign_if_needed(prev_hwnd)
                    QTimer.singleShot(0, lambda h=prev_hwnd: self._restore_foreign_if_needed(h, only_if_main=True))
            self._toast("没有截到图片", "请重新框选一次。")
            return
        # Once a valid region is captured, never pop MainWindow back up when OCR
        # completes or when the floating OCR popup is dismissed.
        self._ocr_main_was_visible = False
        prev_hwnd = int(self._ocr_prev_foreign_hwnd or 0)
        if prev_hwnd:
            self._restore_foreign_if_needed(prev_hwnd)
            QTimer.singleShot(0, lambda h=prev_hwnd: self._restore_foreign_if_needed(h, only_if_main=True))
        self._ocr_token += 1
        token = self._ocr_token
        placeholder = CapturedSelection(
            text="正在识别图片中的文字…",
            context="",
            source_app="截图 OCR",
            source_title="图片区域",
            method="ocr",
        )
        self._current_captured = placeholder
        self._current_result = None
        self.popup.present_loading(placeholder)
        worker = OCRWorker(image, self)
        worker.finished_text.connect(
            lambda text, confidence, t=token: self._on_ocr_finished(t, text, confidence)
        )
        worker.failed.connect(lambda message, detail, t=token: self._on_ocr_failed(t, message, detail))
        worker.finished.connect(lambda w=worker: self._clear_ocr_worker(w))
        self._ocr_worker = worker
        worker.start()

    def _clear_ocr_worker(self, worker: OCRWorker) -> None:
        if worker is self._ocr_worker:
            self._ocr_worker = None

    def _on_ocr_finished(self, token: int, text: str, confidence: float) -> None:
        if token != self._ocr_token:
            return
        captured = CapturedSelection(
            text=text,
            context="",
            source_app="截图 OCR",
            source_title=f"图片识别 · 置信度 {confidence:.0%}",
            method="ocr",
        )
        self._current_captured = captured
        self._start_translation(captured)

    def _on_ocr_failed(self, token: int, message: str, detail: str) -> None:
        if token != self._ocr_token:
            return
        captured = CapturedSelection(
            text="图片文字识别",
            context="",
            source_app="截图 OCR",
            source_title="图片区域",
            method="ocr",
        )
        self.popup.present_error(captured, message, detail, allow_engine_switch=False)

    def _on_popup_dismissed(self) -> None:
        self._cancel_active_polish()
        self._translate_token += 1
        was_ocr = bool(self._current_captured and self._current_captured.method == "ocr")
        if was_ocr:
            self._ocr_token += 1
        self._current_result = None
        self._current_polish_result = None
        self._current_captured = None
        self.translator.clear_polish_cache()
        self._ocr_main_was_visible = False
        prev_hwnd = int(self._ocr_prev_foreign_hwnd or 0)
        self._ocr_prev_foreign_hwnd = 0
        if was_ocr and prev_hwnd:
            QTimer.singleShot(0, lambda h=prev_hwnd: self._restore_foreign_if_needed(h, only_if_main=True))

    def save_current(self) -> None:
        if self.popup._mode == "polish" or not self._current_result or not self._current_captured:
            return
        result = self._current_result
        captured = self._current_captured
        try:
            entry, is_new, lookup_count = self.db.add_or_update_entry(
                result.source or captured.text,
                result.translation,
                kind=result.kind or captured.kind,
                phonetic=result.phonetic,
                context=captured.context,
                source_app=captured.source_app,
                source_title=captured.source_title,
            )
        except Exception as exc:
            self._toast("没有存入生词本", str(exc)[:160])
            return
        self.popup.mark_saved(entry, is_new, lookup_count)
        self.refresh_due()
        self._schedule_next_auto_rain()
        QTimer.singleShot(220, self.window.refresh_all)

    # ------------------------------------------------------------------ review
    def _sync_rain_state(self) -> None:
        count = self.review_rain.count()
        active = count > 0 or self.review_popup.isVisible()
        self.orb.set_rain_active(active)
        if self._stop_rain_action is not None:
            self._stop_rain_action.setVisible(active)
        if hasattr(self.window, "review"):
            self.window.review.set_rain_active(active, count)

    def _select_rain_entries(self, *, auto: bool) -> list[dict[str, Any]]:
        """Pick an uncluttered 1-3 word batch based on forgetting-curve urgency."""
        due_all = self.db.due_entries(limit=10)
        if not due_all:
            return []
        configured = max(1, min(3, self.db.get_int("review_batch_size", 5)))
        if auto:
            due_count = len(due_all)
            if due_count == 1:
                take = 1
            elif due_count <= 3:
                take = min(2, configured)
            else:
                take = min(3, configured)
        else:
            take = min(3, configured)
        return due_all[:take]

    def _schedule_next_auto_rain(self, initial: bool = False) -> None:
        if not self.db.get_bool("review_auto_rain", True):
            self._review_timer.stop()
            return
        if self.review_rain.count() or self.review_popup.isVisible():
            return
        if self.db.get_int("review_batch_size", 5) <= 0:
            self._review_timer.stop()
            return

        cooldown_min = max(2, self.db.get_int("review_interval_min", 30))
        cooldown_ms = 0
        if self._last_rain_finished_at > 0:
            elapsed = time.monotonic() - self._last_rain_finished_at
            cooldown_ms = max(0, int((cooldown_min * 60 - elapsed) * 1000))

        due_now = self.db.due_entries(limit=1)
        if due_now:
            delay_ms = 8000 if initial else max(5000, cooldown_ms)
            self._review_timer.start(delay_ms)
            return

        next_entry = self.db.next_due()
        if next_entry is None:
            self._review_timer.stop()
            return
        due_dt = parse_iso(str(next_entry.get("due_at") or ""))
        if due_dt is None:
            wait_ms = cooldown_min * 60 * 1000
        else:
            delta_ms = int((due_dt - utc_now()).total_seconds() * 1000)
            wait_ms = max(5000, min(60 * 60 * 1000, delta_ms))
        self._review_timer.start(max(wait_ms, cooldown_ms))

    def _start_review_timer(self) -> None:
        self._schedule_next_auto_rain(initial=False)

    def _maybe_review(self) -> None:
        if getattr(self.db, "_closed", False):
            return
        if not self.db.get_bool("review_auto_rain", True):
            return
        in_ui_review = hasattr(self.window, "review") and self.window.review.stack.currentIndex() == 1
        if self.popup.isVisible() or self.review_popup.isVisible() or self.review_rain.count() or in_ui_review:
            self._review_timer.start(45_000)
            return
        if self.db.get_int("review_batch_size", 5) <= 0:
            return
        if self.db.due_entries(limit=1):
            self._launch_floating_rain(auto=True)
        else:
            self._schedule_next_auto_rain(initial=False)

    def open_ui_review(self) -> None:
        """Open the main window's in-UI card review mode."""
        if self.review_rain.count() or self.review_popup.isVisible():
            self.stop_floating_review()
        self.show_main("review")
        self.window.review.start()

    def stop_floating_review(self) -> None:
        """Dismiss any active desktop floating bubbles and popup."""
        if not self.review_rain.count() and not self.review_popup.isVisible():
            self._sync_rain_state()
            return
        self.review_rain.clear()
        self.review_popup.hide()
        self._review_queue = []
        self._review_index = -1
        self._review_total_count = 0
        self._review_done_count = 0
        self._sync_rain_state()
        self._schedule_next_auto_rain(initial=False)

    def _launch_floating_rain(self, *, auto: bool) -> None:
        if self.review_rain.count():
            if not auto:
                self.review_rain.raise_all()
            self._sync_rain_state()
            return
        if self.review_popup.isVisible():
            if not auto:
                self.review_popup.raise_()
            return
        queue = self._select_rain_entries(auto=auto)
        if not queue:
            if not auto:
                self._toast("今天暂时没有待温故的词", "继续读一点新的内容，遇见会重新排上时间。")
            else:
                self._schedule_next_auto_rain(initial=False)
            return
        self._review_queue = queue
        self._review_index = -1
        self._review_total_count = len(queue)
        self._review_done_count = 0
        avoid = self.orb.frameGeometry() if self.orb.isVisible() else None
        self.review_rain.show_entries(queue, avoid_rect=avoid)
        self._sync_rain_state()

    def start_review_session(self) -> None:
        """Launch the floating desktop word-drop review mode."""
        self._launch_floating_rain(auto=False)

    def _on_review_bubble_clicked(self, entry_id: int, anchor: QPoint) -> None:
        entry = next((item for item in self._review_queue if int(item.get("id", 0)) == int(entry_id)), None)
        if entry is None:
            return
        self.review_rain.stop_bubble_anim(entry_id)
        bubble_rect = self.review_rain.bubble_rect(entry_id)
        self._review_index = self._review_queue.index(entry)
        total = max(self._review_total_count, len(self._review_queue), 1)
        self.review_popup.set_entry(entry, self._review_done_count, total)
        self.review_popup.reveal()
        self.review_popup.show_at_bubble(anchor, bubble_rect=bubble_rect)
        self._sync_rain_state()

    def _on_review_bubble_dismissed(self, entry_id: int) -> None:
        self._review_queue = [item for item in self._review_queue if int(item.get("id", 0)) != int(entry_id)]
        if self.review_popup.isVisible() and self.review_popup._entry:
            if int(self.review_popup._entry.get("id", 0)) == int(entry_id):
                self.review_popup.hide()
        if not self.review_rain.count():
            self._review_queue = []
            self._review_index = -1
            self._review_total_count = 0
            self._review_done_count = 0
            self._last_rain_finished_at = time.monotonic()
            self._schedule_next_auto_rain(initial=False)
        self._sync_rain_state()

    def _on_review_rated(self, entry_id: int, rating: str) -> None:
        try:
            self.db.record_review(entry_id, rating)
        except Exception:
            pass
        self._review_done_count += 1
        self._review_queue = [item for item in self._review_queue if int(item.get("id", 0)) != int(entry_id)]
        self.review_rain.remove_bubble(entry_id, rating=rating)
        self.review_popup.animate_rating_dismiss(rating)
        self.window.refresh_all()
        self.refresh_due()
        if not self.review_rain.count():
            self._review_queue = []
            self._review_index = -1
            self._review_total_count = 0
            self._review_done_count = 0
            self._last_rain_finished_at = time.monotonic()
            self._schedule_next_auto_rain(initial=False)
            self._toast("这一组温故完成", "记忆又稳了一点，过些时候再见。")
        self._sync_rain_state()

    def _on_review_dismissed(self) -> None:
        self._sync_rain_state()
        if self.review_rain.count():
            return
        self._review_queue = []
        self._review_index = -1
        self._review_total_count = 0
        self._review_done_count = 0
        self._schedule_next_auto_rain(initial=False)
        self.window.refresh_all()
        self.refresh_due()

    # ------------------------------------------------------------------ settings, tray, speech
    def apply_settings(self, values: dict) -> None:
        raw_hotkey = values.get("hotkey", "Alt+Q")
        hotkey_value = "" if raw_hotkey is None else str(raw_hotkey).strip()
        if self.hotkey and hotkey_value != self.hotkey.sequence:
            if not self.hotkey.set_sequence(hotkey_value):
                self.db.set_setting("hotkey", self.hotkey.sequence)
                if hotkey_value:
                    self._toast("翻译快捷键没有切换成功", "这个组合可能已被其他程序占用，已保留原快捷键。")
        raw_polish = values.get("polish_hotkey", "Alt+E")
        polish_value = "" if raw_polish is None else str(raw_polish).strip()
        if self.polish_hotkey and polish_value != self.polish_hotkey.sequence:
            if not self.polish_hotkey.set_sequence(polish_value):
                self.db.set_setting("polish_hotkey", self.polish_hotkey.sequence)
                if polish_value:
                    self._toast("润色快捷键没有切换成功", "这个组合可能已被其他程序占用，已保留原快捷键。")
        raw_ocr = values.get("ocr_hotkey", "Alt+O")
        ocr_value = "" if raw_ocr is None else str(raw_ocr).strip()
        if self.ocr_hotkey and ocr_value != self.ocr_hotkey.sequence:
            if not self.ocr_hotkey.set_sequence(ocr_value):
                self.db.set_setting("ocr_hotkey", self.ocr_hotkey.sequence)
                if ocr_value:
                    self._toast("OCR 快捷键没有切换成功", "这个组合可能已被其他程序占用，已保留原快捷键。")
        self._excluded_apps = parse_excluded_apps(str(values.get("hotkey_excluded_apps", "")))
        self._hotkeys_app_excluded = bool(
            self._last_foreign_exe and is_process_excluded(self._last_foreign_exe, self._excluded_apps)
        )
        self._sync_hotkey_active_state()
        self.window.sidebar.set_shortcuts(
            self.hotkey.sequence if self.hotkey else "",
            self.ocr_hotkey.sequence if self.ocr_hotkey else "",
            self.polish_hotkey.sequence if self.polish_hotkey else "",
        )
        self.set_orb_visible(_as_bool(values.get("show_orb"), True), persist=False)
        if "auto_start" in values:
            self.set_autostart_enabled(_as_bool(values.get("auto_start"), False), show_feedback=False)
        auto_select = _as_bool(values.get("auto_select"), False)
        if auto_select and not self.mouse_hook:
            self._start_mouse_hook()
        elif not auto_select and self.mouse_hook:
            self.mouse_hook.stop()
            self.mouse_hook = None
        self._start_review_timer()
        self.translator.clear_polish_cache()
        self.popup.clear_polish_session_cache()
        self._sync_provider_actions()
        self.refresh_due()

    def _sync_hotkey_active_state(self) -> None:
        should_suspend = self._hotkeys_capturing or self._hotkeys_paused or self._hotkeys_app_excluded
        for hotkey in (self.hotkey, self.polish_hotkey, self.ocr_hotkey):
            if not hotkey:
                continue
            if should_suspend:
                hotkey.suspend()
            elif hotkey.sequence:
                hotkey.resume()

    def set_hotkeys_paused(
        self, paused: bool, *, persist: bool = True, show_feedback: bool = True
    ) -> None:
        self._hotkeys_paused = bool(paused)
        if persist:
            self.db.set_setting("hotkeys_paused", self._hotkeys_paused)
        self._sync_hotkey_active_state()
        if self._pause_hotkeys_action is not None:
            _set_checked_menu_action(self._pause_hotkeys_action, self._hotkeys_paused)
        try:
            self.orb.set_hotkeys_paused(self._hotkeys_paused)
        except Exception:
            pass
        if show_feedback:
            if self._hotkeys_paused:
                self._toast("已暂停全局快捷键", "不会再拦截其他软件的快捷键；仍可用悬浮球或托盘触发。")
            else:
                self._toast("已恢复全局快捷键", "全局快捷键已重新生效。")

    def toggle_exclude_last_app(self) -> None:
        exe = (self._last_foreign_exe or "").strip().lower()
        if not exe:
            self._toast("未识别到目标软件", "请先切换到需要避让的软件窗口，再点托盘菜单。")
            return
        if is_process_excluded(exe, self._excluded_apps):
            self._excluded_apps = [
                item for item in self._excluded_apps if not is_process_excluded(exe, [item])
            ]
            msg_title = f"已恢复在 {exe} 中使用快捷键"
            msg_body = "切换到该软件时拾词快捷键将正常生效。"
        else:
            self._excluded_apps.append(exe)
            msg_title = f"已在 {exe} 中自动暂停快捷键"
            msg_body = "切换到该软件时自动释放快捷键，切回阅读器自动恢复。"
        joined = ", ".join(self._excluded_apps)
        self.db.set_setting("hotkey_excluded_apps", joined)
        try:
            self.window.settings.excluded_apps_edit.setText(joined)
        except Exception:
            pass
        self._hotkeys_app_excluded = is_process_excluded(exe, self._excluded_apps)
        self._sync_hotkey_active_state()
        self._toast(msg_title, msg_body)

    def _update_tray_conflict_actions(self) -> None:
        if self._pause_hotkeys_action is not None:
            _set_checked_menu_action(self._pause_hotkeys_action, self._hotkeys_paused)
        if self._exclude_current_app_action is not None:
            exe = (self._last_foreign_exe or "").strip().lower()
            if exe:
                self._exclude_current_app_action.setEnabled(True)
                if is_process_excluded(exe, self._excluded_apps):
                    self._exclude_current_app_action.setText(f"恢复在 {exe} 中使用快捷键")
                else:
                    self._exclude_current_app_action.setText(f"在 {exe} 中暂停快捷键")
            else:
                self._exclude_current_app_action.setEnabled(False)
                self._exclude_current_app_action.setText("在当前软件中暂停快捷键")

    def _suspend_hotkey(self) -> None:
        self._hotkeys_capturing = True
        self._sync_hotkey_active_state()

    def _resume_hotkey(self) -> None:
        self._hotkeys_capturing = False
        self._sync_hotkey_active_state()

    def refresh_due(self) -> None:
        due = int(self.db.stats().get("due", 0))
        self.orb.set_due_count(due)
        _set_checked_menu_action(self._orb_action, self.db.get_bool("show_orb", True))
        if hasattr(self.window, "sidebar"):
            self.window.sidebar.review_button.setText("温故")
            self.window.sidebar.review_button.set_badge(due)

    def set_orb_visible(self, visible: bool, *, persist: bool = True) -> None:
        visible = bool(visible)
        if persist:
            self.db.set_setting("show_orb", visible)
        if visible:
            self._restore_orb(force_show=True)
        else:
            self.orb.hide()
        try:
            self.window.settings.show_orb_switch.blockSignals(True)
            self.window.settings.show_orb_switch.setChecked(visible)
            self.window.settings.show_orb_switch.blockSignals(False)
            self.window.settings.show_orb_switch.update()
        except Exception:
            pass
        _set_checked_menu_action(self._orb_action, visible)

    def set_autostart_enabled(self, enabled: bool, *, show_feedback: bool = True) -> bool:
        enabled = bool(enabled)
        ok, err = set_autostart(enabled)
        if not ok:
            actual = is_autostart_enabled()
            self.db.set_setting("auto_start", actual)
            self._sync_autostart_controls(actual)
            self._toast("开机自启动设置失败", err[:140] or "无法写入当前用户启动项。")
            return False
        self.db.set_setting("auto_start", enabled)
        self._sync_autostart_controls(enabled)
        if show_feedback:
            self._toast(
                "已开启开机自启动" if enabled else "已关闭开机自启动",
                "下次开机将自动静默驻留系统托盘。" if enabled else "已从 Windows 开机启动项移除。",
            )
        return True

    def _sync_autostart_controls(self, enabled: bool) -> None:
        try:
            self.window.settings.auto_start_switch.blockSignals(True)
            self.window.settings.auto_start_switch.setChecked(enabled)
            self.window.settings.auto_start_switch.blockSignals(False)
        except Exception:
            pass
        _set_checked_menu_action(self._autostart_action, enabled)

    def _restore_orb(self, *, force_show: bool = False) -> None:
        screen = QApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        x = geo.right() - self.orb.width() - 24
        y = geo.top() + int(geo.height() * 0.56)
        try:
            x = int(float(self.db.get_setting("orb_x", str(x))))
            y = int(float(self.db.get_setting("orb_y", str(y))))
        except (TypeError, ValueError):
            pass
        self.orb.move_to(x, y)
        if force_show or self.db.get_bool("show_orb", True):
            self.orb.setWindowOpacity(1.0)
            self.orb.show()
            self.orb.raise_()

    def _save_orb_position(self, x: int, y: int) -> None:
        self.db.set_setting("orb_x", x)
        self.db.set_setting("orb_y", y)

    def _start_mouse_hook(self) -> None:
        if self.mouse_hook:
            return
        self.mouse_hook = MouseHookThread(self)
        self.mouse_hook.selection_gesture.connect(self._on_selection_gesture)
        self.mouse_hook.start()

    def _on_selection_gesture(self, x: int, y: int, source_hwnd: int) -> None:
        if not self.db.get_bool("auto_select", False):
            return
        if self._hotkeys_paused:
            return
        if not source_hwnd or is_own_window(source_hwnd):
            return
        try:
            info = get_window_info(source_hwnd)
            if info.process_name and is_process_excluded(info.process_name, self._excluded_apps):
                return
        except Exception:
            pass
        QTimer.singleShot(
            120, lambda: self.translate_selection(preferred_hwnd=source_hwnd, quiet=True)
        )

    def _remember_foreground(self) -> None:
        try:
            info = get_window_info()
            is_foreign = bool(info.hwnd and not is_own_window(info.hwnd))
            if is_foreign and info.title and not is_system_shell_window(info.hwnd):
                self._last_foreign_hwnd = int(info.hwnd)
                if info.process_name:
                    self._last_foreign_exe = Path(info.process_name).name.lower()
            excluded = bool(
                is_foreign
                and info.process_name
                and is_process_excluded(info.process_name, self._excluded_apps)
            )
            if excluded != self._hotkeys_app_excluded:
                self._hotkeys_app_excluded = excluded
                self._sync_hotkey_active_state()
        except Exception:
            pass

    def _restore_window_geometry(self) -> None:
        encoded = self.db.get_setting("window_geometry", "")
        if not encoded:
            return
        try:
            self.window.restoreGeometry(QByteArray(bytes.fromhex(encoded)))
        except (ValueError, TypeError):
            pass

    def _save_window_geometry(self) -> None:
        try:
            self.db.set_setting("window_geometry", bytes(self.window.saveGeometry()).hex())
        except Exception:
            pass

    def _on_hidden(self) -> None:
        self._save_window_geometry()
        if not self._tray_hint_shown:
            self._tray_hint_shown = True
            translate_key = format_hotkey(self.hotkey.sequence) if self.hotkey else "Alt+Q"
            ocr_key = format_hotkey(self.ocr_hotkey.sequence) if self.ocr_hotkey else "Alt+O"
            self._toast(
                "拾词仍在运行",
                f"按 {translate_key} 划词翻译，按 {ocr_key} 截图 OCR；从托盘图标可以重新打开。",
            )

    def _tray_activated(self, reason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.show_main()

    def _toast(self, title: str, message: str) -> None:
        if self.tray and self.tray.isVisible():
            self.tray.showMessage(title, message, QSystemTrayIcon.MessageIcon.Information, 3200)
        else:
            print(f"[{title}] {message}")

    def _on_hotkey_failed(self, message: str) -> None:
        self._toast("快捷键不可用", message)

    def speak(self, text: str, language: str) -> None:
        if not self._tts or not text.strip():
            return
        try:
            if self._tts.state() == QTextToSpeech.State.Speaking:
                self._tts.stop()
            wanted = QLocale.Language.Chinese if language.lower().startswith("zh") else QLocale.Language.English
            for voice in self._tts.availableVoices():
                if voice.locale().language() == wanted:
                    self._tts.setVoice(voice)
                    break
            self._tts.say(text[:800])
        except Exception:
            pass


def _as_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _set_checked_menu_action(action: QAction | None, checked: bool) -> None:
    if action is None:
        return
    action.blockSignals(True)
    action.setChecked(bool(checked))
    action.setIcon(icon("check", theme.ACCENT, 15) if checked else QIcon())
    action.blockSignals(False)


def icon_for(name: str, tooltip: str = "") -> QIcon:
    return icon(name, "#425147", 16)
