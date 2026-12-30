"""Capture selected text from other Windows applications.

Two capture paths are used:

* Microsoft Word is read directly through its OLE object model, so the
  clipboard and focus are never touched.
* Everything else falls back to a carefully restored clipboard + Ctrl+C.
  This works with browsers, PDF readers, Zotero, Notion, etc.
"""

from __future__ import annotations

import ctypes
import os
import threading
import time
from dataclasses import dataclass
from ctypes import wintypes
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QByteArray, QEventLoop, QMimeData, QThread, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWidgets import QApplication

from core.textutil import classify_text, clean_selection, detect_language

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

user32.SetWindowsHookExW.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD]
user32.SetWindowsHookExW.restype = ctypes.c_void_p
user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t]
user32.CallNextHookEx.restype = ctypes.c_ssize_t
user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
user32.PostThreadMessageW.restype = wintypes.BOOL
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = ctypes.c_void_p

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_C = 0x43
VK_V = 0x56
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU = 0xA4
VK_RMENU = 0xA5
VK_LWIN = 0x5B
VK_RWIN = 0x5C
GWL_STYLE = -16
ES_READONLY = 0x0800
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
_INJECTED_TAG = 0x53484349  # "SHCI"

_READONLY_VIEWER_EXES = {
    "sumatrapdf.exe",
    "acrord32.exe",
    "acrobat.exe",
    "foxitreader.exe",
    "foxitpdfreader.exe",
}
_BROWSER_EXES = {"msedge.exe", "chrome.exe", "firefox.exe", "brave.exe", "opera.exe"}
_EDITOR_EXES = {
    "notepad.exe",
    "notepad++.exe",
    "code.exe",
    "cursor.exe",
    "typora.exe",
    "obsidian.exe",
    "sublime_text.exe",
    "winword.exe",
    "wps.exe",
}
_NATIVE_EDIT_CLASSES = {
    "edit",
    "richedit20w",
    "richedit20a",
    "richedit50w",
    "richeditd2dpt",
    "scintilla",
}


class _GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", wintypes.RECT),
    ]
WH_MOUSE_LL = 14
HC_ACTION = 0
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_QUIT = 0x0012

_ULONG_PTR = ctypes.c_size_t


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", _ULONG_PTR),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", _ULONG_PTR),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]


user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
user32.MapVirtualKeyW.restype = wintypes.UINT
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT
user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(_GUITHREADINFO)]
user32.GetGUIThreadInfo.restype = wintypes.BOOL
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL

APP_FRIENDLY_NAMES = {
    "msedge.exe": "Microsoft Edge",
    "chrome.exe": "Chrome",
    "firefox.exe": "Firefox",
    "winword.exe": "Word",
    "acrobat.exe": "Adobe Acrobat",
    "acrord32.exe": "Adobe Reader",
    "foxitreader.exe": "Foxit Reader",
    "foxitpdfreader.exe": "Foxit PDF",
    "zotero.exe": "Zotero",
    "sumatrapdf.exe": "SumatraPDF",
    "wps.exe": "WPS",
    "notepad.exe": "记事本",
    "code.exe": "VS Code",
    "obsidian.exe": "Obsidian",
    "typora.exe": "Typora",
}


@dataclass(slots=True)
class WindowInfo:
    hwnd: int = 0
    pid: int = 0
    process_name: str = ""
    title: str = ""

    @property
    def app_name(self) -> str:
        key = Path(self.process_name).name.lower()
        return APP_FRIENDLY_NAMES.get(key, Path(self.process_name).stem if self.process_name else "未知应用")


@dataclass(slots=True)
class CapturedSelection:
    text: str = ""
    context: str = ""
    source_app: str = ""
    source_title: str = ""
    hwnd: int = 0
    method: str = ""
    editable: bool = False
    edit_reason: str = ""

    @property
    def app_name(self) -> str:
        return self.source_app or "未知应用"

    @property
    def window_title(self) -> str:
        return self.source_title

    @property
    def kind(self) -> str:
        return classify_text(self.text)

    @property
    def language(self) -> str:
        return detect_language(self.text)


def get_window_info(hwnd: int | None = None) -> WindowInfo:
    hwnd = int(hwnd or user32.GetForegroundWindow())
    if not hwnd:
        return WindowInfo()
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    length = user32.GetWindowTextLengthW(hwnd)
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    process_name = ""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid.value))
    if handle:
        try:
            size = wintypes.DWORD(32768)
            path_buffer = ctypes.create_unicode_buffer(size.value)
            if kernel32.QueryFullProcessImageNameW(handle, 0, path_buffer, ctypes.byref(size)):
                process_name = path_buffer.value
        finally:
            kernel32.CloseHandle(handle)
    return WindowInfo(hwnd=hwnd, pid=int(pid.value), process_name=process_name, title=buffer.value)


def window_class(hwnd: int) -> str:
    if not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


_SYSTEM_SHELL_CLASSES = {
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "NotifyIconOverflowWindow",
    "TopLevelWindowForOverflowXamlWindow",
    "Progman",
    "WorkerW",
}


def is_system_shell_window(hwnd: int) -> bool:
    """Return True for Windows taskbar, tray overflow, or desktop shell surfaces."""
    if not hwnd:
        return False
    return window_class(int(hwnd)) in _SYSTEM_SHELL_CLASSES


def is_own_window(hwnd: int) -> bool:
    if not hwnd:
        return False
    info = get_window_info(hwnd)
    return info.pid == os.getpid()


_GA_ROOT = 2
_GA_ROOTOWNER = 3


def _window_root(hwnd: int, flag: int) -> int:
    if not hwnd:
        return 0
    try:
        return int(user32.GetAncestor(int(hwnd), flag) or 0)
    except Exception:
        return 0


def _is_foreground_for(target_hwnd: int) -> bool:
    """Return True when *target_hwnd* (or its top-level window) is foreground.

    ``GetForegroundWindow`` returns a top-level HWND, while the captured target
    may be a child control, or a popup/owned window of the main window.  Treat
    the whole parent/owner family as equivalent so normal capture is not
    misjudged as a focus failure.
    """
    if not target_hwnd:
        return False
    try:
        foreground = int(user32.GetForegroundWindow() or 0)
    except Exception:
        return False
    if not foreground:
        return False
    if foreground == target_hwnd:
        return True
    foreground_root = _window_root(foreground, _GA_ROOT)
    target_root = _window_root(target_hwnd, _GA_ROOT)
    if foreground_root and target_root and foreground_root == target_root:
        return True
    foreground_owner = _window_root(foreground, _GA_ROOTOWNER)
    target_owner = _window_root(target_hwnd, _GA_ROOTOWNER)
    if foreground_owner and target_owner and foreground_owner == target_owner:
        return True
    try:
        return bool(user32.IsChild(foreground, target_hwnd) or user32.IsChild(target_hwnd, foreground))
    except Exception:
        return False


def force_foreground(hwnd: int) -> bool:
    """Best-effort focus restoration without creating an input queue deadlock."""
    if not hwnd:
        return False
    current = user32.GetForegroundWindow()
    if current == hwnd:
        return True
    try:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        fg_thread = user32.GetWindowThreadProcessId(current, None) if current else 0
        this_thread = kernel32.GetCurrentThreadId()
        attached = False
        if fg_thread and fg_thread != this_thread:
            attached = bool(user32.AttachThreadInput(this_thread, fg_thread, True))
        user32.BringWindowToTop(hwnd)
        result = bool(user32.SetForegroundWindow(hwnd))
        if attached:
            user32.AttachThreadInput(this_thread, fg_thread, False)
        time.sleep(0.08)
        return result
    except Exception:
        return False


def _key_input(vk: int, *, key_up: bool = False) -> _INPUT:
    scan = int(user32.MapVirtualKeyW(vk, 0))
    flags = KEYEVENTF_KEYUP if key_up else 0
    return _INPUT(
        type=INPUT_KEYBOARD,
        union=_INPUT_UNION(
            ki=_KEYBDINPUT(
                wVk=vk,
                wScan=scan,
                dwFlags=flags,
                time=0,
                dwExtraInfo=_INJECTED_TAG,
            )
        ),
    )


def _send_inputs(*events: _INPUT) -> None:
    if not events:
        return
    arr = (_INPUT * len(events))(*events)
    user32.SendInput(len(events), arr, ctypes.sizeof(_INPUT))


def _is_down(vk: int) -> bool:
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def _send_ctrl_shortcut(vk_key: int) -> None:
    # Release held Alt / Shift / Win via SendInput with hardware scan codes so
    # the target application sees a clean Ctrl+<key> and Ctrl never sticks.
    release_events: list[_INPUT] = []
    for vk in (VK_LMENU, VK_RMENU, VK_MENU, VK_LSHIFT, VK_RSHIFT, VK_SHIFT, VK_LWIN, VK_RWIN):
        if _is_down(vk):
            release_events.append(_key_input(vk, key_up=True))
    if release_events:
        _send_inputs(*release_events)
        time.sleep(0.012)

    ctrl_already_down = _is_down(VK_LCONTROL) or _is_down(VK_RCONTROL) or _is_down(VK_CONTROL)
    key_released = False
    try:
        if ctrl_already_down:
            _send_inputs(_key_input(vk_key, key_up=False))
        else:
            _send_inputs(
                _key_input(VK_LCONTROL, key_up=False),
                _key_input(vk_key, key_up=False),
            )
        time.sleep(0.025)
        _send_inputs(_key_input(vk_key, key_up=True))
        key_released = True
    finally:
        cleanup: list[_INPUT] = []
        if not key_released:
            cleanup.append(_key_input(vk_key, key_up=True))
        if not ctrl_already_down:
            cleanup.append(_key_input(VK_LCONTROL, key_up=True))
            if _is_down(VK_CONTROL):
                cleanup.append(_key_input(VK_CONTROL, key_up=True))
        _send_inputs(*cleanup)


def _send_ctrl_c() -> None:
    _send_ctrl_shortcut(VK_C)


def _send_ctrl_v() -> None:
    _send_ctrl_shortcut(VK_V)


@dataclass
class _ClipboardSnapshot:
    formats: list[tuple[str, bytes]]
    image: QImage | None = None

    @classmethod
    def take(cls, mime: QMimeData | None) -> "_ClipboardSnapshot":
        if mime is None:
            return cls([])
        formats: list[tuple[str, bytes]] = []
        try:
            for fmt in mime.formats():
                data = mime.data(fmt)
                if data is not None and not data.isEmpty():
                    formats.append((fmt, bytes(data)))
        except Exception:
            pass
        image = None
        try:
            if mime.hasImage():
                candidate = mime.imageData()
                if isinstance(candidate, QImage):
                    image = candidate.copy()
        except Exception:
            image = None
        return cls(formats, image)

    def restore(self, clipboard) -> None:
        try:
            if not self.formats and self.image is None:
                # The clipboard was empty before Ctrl+C grabbed the selection;
                # clear it instead of leaving the selected text behind.
                clipboard.clear()
                return
            mime = QMimeData()
            for fmt, raw in self.formats:
                try:
                    mime.setData(fmt, QByteArray(raw))
                except Exception:
                    pass
            if self.image is not None and not mime.hasImage():
                mime.setImageData(self.image)
            clipboard.setMimeData(mime)
        except Exception:
            pass


def _wait_for_clipboard_text(clipboard, timeout_ms: int = 380) -> str:
    deadline = time.monotonic() + timeout_ms / 1000.0
    app = QApplication.instance()
    while time.monotonic() < deadline:
        if app is not None:
            app.processEvents(QEventLoop.AllEvents, 20)
        try:
            text = clipboard.text()
        except Exception:
            text = ""
        if text and text.strip():
            return text
        QThread.msleep(15)
    return ""


_uia_tls = threading.local()


def _get_uia():
    """Return a cached ``(ui_mod, IUIAutomation)`` pair for the current thread."""
    pair = getattr(_uia_tls, "pair", None)
    if pair is not None:
        return pair
    import comtypes
    import comtypes.client

    try:
        comtypes.CoInitialize()
    except Exception:
        pass
    ui_mod = comtypes.client.GetModule("UIAutomationCore.dll")
    uia = comtypes.client.CreateObject(
        "{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=ui_mod.IUIAutomation
    )
    _uia_tls.pair = (ui_mod, uia)
    return _uia_tls.pair


def _word_app_for_hwnd(hwnd: int):
    import comtypes.client.dynamic as comdy
    import win32gui
    from ctypes import POINTER, byref, oledll
    from ctypes.wintypes import HWND
    from comtypes.automation import IDispatch

    OBJID_NATIVEOM = -16
    edit_windows: list[int] = []
    win32gui.EnumChildWindows(
        hwnd,
        lambda child, _: (
            win32gui.GetClassName(child) == "_WwG" and edit_windows.append(child),
            True,
        )[1],
        None,
    )
    for edit in edit_windows:
        pointer = POINTER(IDispatch)()
        oledll.oleacc.AccessibleObjectFromWindow(
            HWND(edit), OBJID_NATIVEOM, byref(IDispatch._iid_), byref(pointer)
        )
        app = comdy.Dispatch(pointer).application
        if int(app.Documents.Count) > 0:
            return app
    return None


def _trim_word_context_edge(text: str, *, leading: bool) -> str:
    """Drop a half word cut by fixed-size context ranges, not whole lines."""
    if not text or not any(ch.isspace() for ch in text):
        return text
    if leading:
        if text[0].isspace():
            return text
        pos = 0
        while pos < len(text) and not text[pos].isspace():
            pos += 1
        return text[pos:]
    if text[-1].isspace():
        return text
    pos = len(text) - 1
    while pos >= 0 and not text[pos].isspace():
        pos -= 1
    return text[: pos + 1]


def _word_selection(hwnd: int) -> tuple[str, str, str] | None:
    """Read a live Word selection through the NATIVEOM object model."""
    if window_class(hwnd) != "OpusApp":
        return None
    try:
        app = _word_app_for_hwnd(hwnd)
        if app is None:
            return None
        selection = app.Selection
        text = str(selection.Text or "").replace("\r", "\n")
        context = ""
        try:
            doc = app.ActiveDocument
            start = int(selection.Start)
            end = int(selection.End)
            content_start = int(doc.Content.Start)
            content_end = int(doc.Content.End)
            before_start = max(content_start, start - 500)
            after_end = min(content_end, end + 500)
            before = str(doc.Range(before_start, start).Text or "").replace("\r", "\n")
            after = str(doc.Range(end, after_end).Text or "").replace("\r", "\n")
            if "\n" in before:
                before = before[before.rfind("\n") + 1 :]
            elif before_start > content_start:
                before = _trim_word_context_edge(before, leading=True)
            if "\n" in after:
                after = after[: after.find("\n")]
            elif after_end < content_end:
                after = _trim_word_context_edge(after, leading=False)
            context = (before + text + after).strip()
        except Exception:
            context = ""
        title = str(getattr(app.ActiveDocument, "Name", "") or "")
        return text, context, title
    except Exception:
        return None


def _word_replace_selection(hwnd: int, expected_text: str, new_text: str) -> tuple[bool, str]:
    if window_class(hwnd) != "OpusApp":
        return False, "不是 Word 窗口"
    try:
        app = _word_app_for_hwnd(hwnd)
        if app is None:
            return False, "当前 Word 文档已关闭"
        doc = app.ActiveDocument
        if bool(getattr(doc, "ReadOnly", False)) or int(getattr(doc, "ProtectionType", -1)) != -1:
            return False, "当前 Word 文档处于只读或受保护状态"
        selection = app.Selection
        current = clean_selection(str(selection.Text or "").replace("\r", "\n"))
        if not current or (expected_text and current != expected_text):
            return False, "Word 中的原始选区已改变，请重新划词润色后再替换"
        selection.Text = new_text
        return True, ""
    except Exception as exc:
        return False, f"无法直接写入 Word：{str(exc)[:100]}"


def inspect_editable(hwnd: int) -> tuple[bool, str]:
    """Return ``(is_editable, reason_if_not)`` for the active control of *hwnd*."""
    if not hwnd or not user32.IsWindow(hwnd):
        return False, "原应用窗口已关闭或不存在"

    info = get_window_info(hwnd)
    exe_name = Path(info.process_name).name.lower() if info.process_name else ""
    app_label = info.app_name or "当前应用"

    if window_class(hwnd) == "OpusApp":
        try:
            app = _word_app_for_hwnd(hwnd)
            if app is not None:
                doc = app.ActiveDocument
                if bool(getattr(doc, "ReadOnly", False)) or int(getattr(doc, "ProtectionType", -1)) != -1:
                    return False, f"「{app_label}」中的当前文档处于只读或受保护状态"
                return True, ""
        except Exception:
            pass

    if exe_name in _READONLY_VIEWER_EXES:
        return False, f"「{app_label}」属于只读阅读器，不支持直接修改原文"

    gti = _GUITHREADINFO()
    gti.cbSize = ctypes.sizeof(gti)
    tid = user32.GetWindowThreadProcessId(hwnd, None)
    has_gti = bool(tid and user32.GetGUIThreadInfo(tid, ctypes.byref(gti)))
    has_caret = bool(has_gti and gti.hwndCaret)

    if has_gti and gti.hwndFocus:
        focus_cls = window_class(int(gti.hwndFocus)).lower()
        if focus_cls in _NATIVE_EDIT_CLASSES:
            style = user32.GetWindowLongW(int(gti.hwndFocus), GWL_STYLE)
            if style & ES_READONLY:
                return False, f"「{app_label}」中的当前文本框为只读状态"
            return True, ""

    # Inspect UI Automation focused element when target window belongs to current desktop session.
    try:
        ui_mod, uia = _get_uia()
        el = uia.GetFocusedElement()
        if el is not None and int(el.CurrentProcessId or 0) == info.pid:
            if not bool(el.CurrentIsEnabled):
                return False, f"「{app_label}」中的当前控件已禁用"
            vp = el.GetCurrentPattern(ui_mod.UIA_ValuePatternId)
            is_ro: bool | None = None
            if vp:
                is_ro = bool(vp.QueryInterface(ui_mod.IUIAutomationValuePattern).CurrentIsReadOnly)
                if is_ro:
                    return False, f"「{app_label}」中的当前选区为只读内容，无法直接替换"
            tep = el.GetCurrentPattern(ui_mod.UIA_TextEditPatternId)
            ctrl_type = int(el.CurrentControlType or 0)
            if tep is not None:
                return True, ""
            if ctrl_type == 50004:  # UIA_EditControlTypeId
                return True, ""
            if ctrl_type == 50003 and is_ro is False:  # Editable ComboBox
                return True, ""
            if exe_name in _BROWSER_EXES:
                if has_caret and is_ro is False:
                    return True, ""
                return False, f"「{app_label}」当前处于网页或只读阅读视图，无法直接输入"
            if exe_name in _EDITOR_EXES and ctrl_type in {50004, 50030, 50033}:
                return True, ""
    except Exception:
        pass

    if exe_name in _BROWSER_EXES:
        if has_caret:
            return True, ""
        return False, f"「{app_label}」当前处于网页或只读阅读视图，无法直接输入"

    if exe_name in _EDITOR_EXES or has_caret:
        return True, ""

    return False, f"「{app_label}」当前选区未检测到可编辑输入框，无法直接替换原文"


def capture_selection(preferred_hwnd: int | None = None) -> CapturedSelection:
    """Capture the current selection without permanently altering the clipboard."""
    app = QApplication.instance()
    if app is None:
        return CapturedSelection()

    target_hwnd = int(preferred_hwnd or user32.GetForegroundWindow())
    if preferred_hwnd and not _is_foreground_for(target_hwnd):
        force_foreground(target_hwnd)

    info = get_window_info(target_hwnd)
    if info.pid == os.getpid():
        return CapturedSelection()

    editable, edit_reason = inspect_editable(target_hwnd)

    # Word gives us both a clean selection and its paragraph context.
    word_result = _word_selection(target_hwnd)
    if word_result:
        text, context, title = word_result
        cleaned = clean_selection(text)
        if cleaned:
            return CapturedSelection(
                text=cleaned,
                context=clean_selection(context, max_chars=1200),
                source_app="Word",
                source_title=title or info.title,
                hwnd=target_hwnd,
                method="word-com",
                editable=editable,
                edit_reason=edit_reason,
            )

    # Never send Ctrl+C unless the target window really owns the foreground;
    # otherwise the copy could grab unrelated text from whatever is in front.
    if not _is_foreground_for(target_hwnd):
        return CapturedSelection(hwnd=target_hwnd)

    clipboard = app.clipboard()
    snapshot = _ClipboardSnapshot.take(clipboard.mimeData())
    try:
        clipboard.clear()
        _send_ctrl_c()
        raw = _wait_for_clipboard_text(clipboard, timeout_ms=380)
    finally:
        snapshot.restore(clipboard)
    text = clean_selection(raw)
    if not text:
        return CapturedSelection(hwnd=target_hwnd)
    return CapturedSelection(
        text=text,
        context="",
        source_app=info.app_name,
        source_title=info.title,
        hwnd=target_hwnd,
        method="clipboard",
        editable=editable,
        edit_reason=edit_reason,
    )


# Non-Word editors may read the clipboard lazily while handling Ctrl+V.  Keep
# the pasted text available long enough for slow applications, then restore the
# user's previous clipboard only if nothing else has written to it meanwhile.
_CLIPBOARD_RESTORE_DELAY_MS = 800
_pending_clipboard_restores: dict[
    QTimer, tuple[object, "_ClipboardSnapshot", str, int | None]
] = {}


def _clipboard_sequence_number() -> int | None:
    """Return the Win32 clipboard sequence number when the platform exposes it."""
    getter = getattr(user32, "GetClipboardSequenceNumber", None)
    if getter is None:
        return None
    try:
        return int(getter())
    except Exception:
        return None


def _schedule_clipboard_restore(
    clipboard,
    snapshot: "_ClipboardSnapshot",
    expected_text: str,
    expected_sequence: int | None,
    delay_ms: int = _CLIPBOARD_RESTORE_DELAY_MS,
) -> QTimer | None:
    """Restore *snapshot* asynchronously unless the clipboard changed since paste."""

    def restore_if_unchanged() -> None:
        try:
            if expected_sequence is not None:
                current_sequence = _clipboard_sequence_number()
                if current_sequence is not None and current_sequence != expected_sequence:
                    return
            if clipboard.text() != expected_text:
                return
            snapshot.restore(clipboard)
        except RuntimeError:
            return

    app = QApplication.instance()
    if app is None or QThread.currentThread() != app.thread():
        # No usable GUI event loop in this thread: fall back to a blocking wait
        # long enough for the paste to complete.
        time.sleep(max(0, delay_ms) / 1000.0)
        restore_if_unchanged()
        return None

    timer = QTimer()
    timer.setSingleShot(True)

    def on_timeout() -> None:
        _pending_clipboard_restores.pop(timer, None)
        restore_if_unchanged()

    timer.timeout.connect(on_timeout)
    _pending_clipboard_restores[timer] = (
        clipboard,
        snapshot,
        expected_text,
        expected_sequence,
    )
    timer.start(max(0, delay_ms))
    return timer


def _clipboard_snapshot_for_replace(clipboard) -> "_ClipboardSnapshot":
    """Take the user's clipboard snapshot, reusing one from a pending restore.

    If the user triggers another replacement while the previous temporary text
    is still waiting to be restored, the original pre-replacement clipboard is
    the right snapshot to restore later instead of the first temporary text.
    """
    current_text = clipboard.text()
    current_sequence = _clipboard_sequence_number()
    for timer, (pending_clipboard, pending_snapshot, expected_text, expected_sequence) in list(
        _pending_clipboard_restores.items()
    ):
        if pending_clipboard is not clipboard:
            continue
        if expected_text != current_text:
            continue
        if (
            expected_sequence is not None
            and current_sequence is not None
            and expected_sequence != current_sequence
        ):
            continue
        timer.stop()
        _pending_clipboard_restores.pop(timer, None)
        return pending_snapshot
    return _ClipboardSnapshot.take(clipboard.mimeData())


def replace_selection(captured: CapturedSelection, new_text: str) -> tuple[bool, str]:
    """Replace the captured selection in its source editor when editable."""
    if not new_text:
        return False, "没有可替换的润色内容"
    if captured.method == "ocr":
        return False, "截图 OCR 识别的文本没有可编辑原文，请使用复制功能"
    if not captured.hwnd or not user32.IsWindow(int(captured.hwnd)):
        return False, "原来的输入窗口已关闭或无法定位，请复制润色结果后手动粘贴"
    if not captured.editable:
        return False, captured.edit_reason or "当前所在界面不支持直接输入，无法替换原文"

    if captured.method == "word-com":
        force_foreground(int(captured.hwnd))
        return _word_replace_selection(int(captured.hwnd), captured.text, new_text)

    if not force_foreground(int(captured.hwnd)):
        return False, f"无法重新聚焦到「{captured.app_name}」，请复制结果后手动粘贴"
    time.sleep(0.06)

    still_editable, reason = inspect_editable(int(captured.hwnd))
    if not still_editable:
        return False, reason or f"「{captured.app_name}」当前焦点不在可编辑区域，为避免误操作已取消替换"

    app = QApplication.instance()
    if app is None:
        return False, "应用上下文不可用"
    clipboard = app.clipboard()
    snapshot = _clipboard_snapshot_for_replace(clipboard)
    restore_scheduled = False
    try:
        clipboard.setText(new_text)
        written_text = clipboard.text()
        written_sequence = _clipboard_sequence_number()
        QApplication.processEvents(QEventLoop.AllEvents, 20)
        _send_ctrl_v()
        _schedule_clipboard_restore(clipboard, snapshot, written_text, written_sequence)
        restore_scheduled = True
    finally:
        if not restore_scheduled:
            snapshot.restore(clipboard)
    return True, ""


# --------------------------------------------------------------------------- mouse hook


class _MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wintypes.POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class MouseHookThread(QThread):
    """Low-level mouse hook used to notice drag-to-select gestures."""

    selection_gesture = Signal(int, int, int)  # x, y, source hwnd

    def __init__(self, parent=None):
        super().__init__(parent)
        self._stop = False
        self._thread_id = 0
        self._hook = None
        self._callback = None
        self._start_point = (0, 0)
        self._start_time = 0.0
        self._last_click_time = 0.0
        self._last_click_point = (0, 0)
        self._double_pending = False

    def run(self) -> None:
        self._thread_id = int(kernel32.GetCurrentThreadId())
        self._callback = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM
        )(self._hook_proc)
        self._hook = user32.SetWindowsHookExW(
            WH_MOUSE_LL, self._callback, kernel32.GetModuleHandleW(None), 0
        )
        if not self._hook:
            return
        msg = wintypes.MSG()
        try:
            while not self._stop and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            if self._hook:
                user32.UnhookWindowsHookEx(self._hook)
                self._hook = None

    def _hook_proc(self, n_code, w_param, l_param):
        if n_code == HC_ACTION:
            try:
                data = ctypes.cast(l_param, ctypes.POINTER(_MSLLHOOKSTRUCT)).contents
                point = (int(data.pt.x), int(data.pt.y))
                now = time.monotonic()
                if w_param == WM_LBUTTONDOWN:
                    self._start_point = point
                    self._start_time = now
                    if now - self._last_click_time < 0.45 and (
                        abs(point[0] - self._last_click_point[0]) <= 5
                        and abs(point[1] - self._last_click_point[1]) <= 5
                    ):
                        self._double_pending = True
                    else:
                        self._double_pending = False
                elif w_param == WM_LBUTTONUP:
                    dx = point[0] - self._start_point[0]
                    dy = point[1] - self._start_point[1]
                    duration = now - self._start_time
                    dragged = (dx * dx + dy * dy) ** 0.5 >= 8 and duration >= 0.08
                    if dragged or self._double_pending:
                        source_hwnd = int(user32.GetForegroundWindow())
                        self.selection_gesture.emit(point[0], point[1], source_hwnd)
                    self._last_click_time = now
                    self._last_click_point = point
                    self._double_pending = False
            except Exception:
                pass
        return user32.CallNextHookEx(self._hook, n_code, w_param, l_param)

    def stop(self) -> None:
        self._stop = True
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self.wait(1500)
