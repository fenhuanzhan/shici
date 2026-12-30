"""Global hotkey registration for keyboard shortcuts and mouse buttons.

Keyboard shortcuts use the Win32 ``RegisterHotKey`` API with a dedicated
hidden message window and ``QAbstractNativeEventFilter``.

Mouse shortcuts (e.g. ``MouseMiddle``, ``MouseX1``, ``MouseX2``, or
``Alt+MouseRight``) use a lightweight ``WH_MOUSE_LL`` hook thread that runs
only while at least one mouse shortcut is actively registered.
"""

from __future__ import annotations

import ctypes
from pathlib import Path
import re
import threading
import time
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QThread, Qt, Signal
from PySide6.QtWidgets import QApplication, QWidget

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

LRESULT = ctypes.c_ssize_t
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t

user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD]
user32.SetWindowsHookExW.restype = ctypes.c_void_p
user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, WPARAM, LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, WPARAM, LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = ctypes.c_void_p

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

WH_MOUSE_LL = 14
HC_ACTION = 0
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
WM_XBUTTONDOWN = 0x020B
WM_XBUTTONUP = 0x020C

_VK_NAMES = {
    "space": 0x20,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "esc": 0x1B,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
}

_CANONICAL_VK_LABELS = {
    0x20: "Space",
    0x09: "Tab",
    0x0D: "Enter",
    0x1B: "Esc",
    0x26: "Up",
    0x28: "Down",
    0x25: "Left",
    0x27: "Right",
}

_MOUSE_ALIASES = {
    "mouseleft": "MouseLeft",
    "leftbutton": "MouseLeft",
    "lbutton": "MouseLeft",
    "鼠标左键": "MouseLeft",
    "左键": "MouseLeft",
    "mouseright": "MouseRight",
    "rightbutton": "MouseRight",
    "rbutton": "MouseRight",
    "鼠标右键": "MouseRight",
    "右键": "MouseRight",
    "mousemiddle": "MouseMiddle",
    "middlebutton": "MouseMiddle",
    "mbutton": "MouseMiddle",
    "鼠标中键": "MouseMiddle",
    "中键": "MouseMiddle",
    "mousex1": "MouseX1",
    "xbutton1": "MouseX1",
    "x1": "MouseX1",
    "mouseback": "MouseX1",
    "鼠标侧键1": "MouseX1",
    "侧键1": "MouseX1",
    "mousex2": "MouseX2",
    "xbutton2": "MouseX2",
    "x2": "MouseX2",
    "mouseforward": "MouseX2",
    "鼠标侧键2": "MouseX2",
    "侧键2": "MouseX2",
}

_MOUSE_LABELS = {
    "MouseLeft": "鼠标左键",
    "MouseRight": "鼠标右键",
    "MouseMiddle": "鼠标中键",
    "MouseX1": "鼠标侧键1",
    "MouseX2": "鼠标侧键2",
}

_MOUSE_REQUIRE_MODIFIER = {"MouseLeft", "MouseRight"}

HOTKEY_PRESETS: tuple[tuple[str, str, str, str, str], ...] = (
    ("safe", "防冲突推荐（三修饰键）", "Ctrl+Alt+Shift+Q", "Ctrl+Alt+Shift+E", "Ctrl+Alt+Shift+O"),
    ("mouse", "鼠标免冲突（不占键盘）", "Alt+MouseRight", "MouseX1", "MouseX2"),
    ("double", "双修饰键（轻便）", "Alt+Shift+Q", "Alt+Shift+E", "Alt+Shift+O"),
    ("classic", "默认方案（Alt 单键）", "Alt+Q", "Alt+E", "Alt+O"),
)

COMMON_EXCLUDED_APPS: tuple[tuple[str, str], ...] = (
    ("VS Code", "code.exe"),
    ("PyCharm", "pycharm64.exe"),
    ("IntelliJ IDEA", "idea64.exe"),
    ("Photoshop", "photoshop.exe"),
    ("AutoCAD", "acad.exe"),
    ("Blender", "blender.exe"),
    ("Word", "winword.exe"),
    ("Excel", "excel.exe"),
    ("Obsidian", "obsidian.exe"),
)


def parse_excluded_apps(raw: str) -> list[str]:
    """Parse comma/semicolon/newline-separated executable names, deduplicated in order."""
    tokens = re.split(r"[,，;；\r\n]+", raw or "")
    out: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        cleaned = token.strip().strip('"').strip("'").lower()
        if not cleaned:
            continue
        name = Path(cleaned).name
        if name and name not in seen:
            seen.add(name)
            out.append(name)
    return out


def is_process_excluded(process_path_or_name: str, excluded: list[str] | set[str]) -> bool:
    """Return True when the given process matches any entry in *excluded* (with or without .exe)."""
    if not process_path_or_name or not excluded:
        return False
    proc = Path(process_path_or_name.strip().lower()).name
    if not proc:
        return False
    proc_stem = proc[:-4] if proc.endswith(".exe") else proc
    for item in excluded:
        entry = Path((item or "").strip().lower()).name
        if not entry:
            continue
        entry_stem = entry[:-4] if entry.endswith(".exe") else entry
        if proc == entry or proc_stem == entry_stem:
            return True
    return False


def is_conflict_prone_hotkey(sequence: str) -> bool:
    """Return True for single-modifier + alphanumeric keyboard hotkeys that often collide in editors."""
    canonical = normalize_hotkey(sequence)
    if not canonical:
        return False
    if parse_mouse_hotkey(canonical) is not None:
        return False
    parsed = parse_hotkey(canonical)
    if parsed is None:
        return False
    modifiers, vk = parsed
    if modifiers == 0 or (modifiers & (modifiers - 1)) != 0:
        return False
    if 0x70 <= vk <= 0x87:
        return False
    return (0x30 <= vk <= 0x39) or (0x41 <= vk <= 0x5A)


def _split_modifiers(sequence: str) -> tuple[int, list[str]]:
    parts = [part.strip().lower() for part in (sequence or "").split("+") if part.strip()]
    modifiers = 0
    rest: list[str] = []
    for part in parts:
        if part in {"alt", "option"}:
            modifiers |= MOD_ALT
        elif part in {"ctrl", "control"}:
            modifiers |= MOD_CONTROL
        elif part == "shift":
            modifiers |= MOD_SHIFT
        elif part in {"win", "meta", "super"}:
            modifiers |= MOD_WIN
        else:
            rest.append(part)
    return modifiers, rest


def _modifier_names(modifiers: int) -> list[str]:
    names: list[str] = []
    if modifiers & MOD_CONTROL:
        names.append("Ctrl")
    if modifiers & MOD_ALT:
        names.append("Alt")
    if modifiers & MOD_SHIFT:
        names.append("Shift")
    if modifiers & MOD_WIN:
        names.append("Win")
    return names


def parse_hotkey(sequence: str) -> tuple[int, int] | None:
    modifiers, rest = _split_modifiers(sequence)
    if len(rest) != 1:
        return None
    key = rest[0]
    if key in _MOUSE_ALIASES:
        return None
    # A bare letter/number would steal ordinary typing.  Function keys are
    # allowed on their own because they are not used for text input.
    if not modifiers and not (key.startswith("f") and key[1:].isdigit()):
        return None
    if len(key) == 1 and key.isalnum():
        vk = ord(key.upper())
    elif key in _VK_NAMES:
        vk = _VK_NAMES[key]
    elif key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        vk = 0x70 + int(key[1:]) - 1
    else:
        return None
    return modifiers, vk


def parse_mouse_hotkey(sequence: str) -> tuple[int, str] | None:
    """Parse a mouse shortcut such as ``MouseX1`` or ``Alt+MouseRight``."""
    modifiers, rest = _split_modifiers(sequence)
    if len(rest) != 1:
        return None
    canonical = _MOUSE_ALIASES.get(rest[0].replace(" ", ""))
    if not canonical:
        return None
    if canonical in _MOUSE_REQUIRE_MODIFIER and modifiers == 0:
        return None
    return modifiers, canonical


def is_valid_hotkey(sequence: str) -> bool:
    return parse_hotkey(sequence) is not None or parse_mouse_hotkey(sequence) is not None


def normalize_hotkey(sequence: str) -> str:
    """Return a canonical storage string for a keyboard or mouse shortcut."""
    mouse_parsed = parse_mouse_hotkey(sequence)
    if mouse_parsed is not None:
        modifiers, button = mouse_parsed
        return "+".join([*_modifier_names(modifiers), button])
    key_parsed = parse_hotkey(sequence)
    if key_parsed is not None:
        modifiers, vk = key_parsed
        if vk in _CANONICAL_VK_LABELS:
            key_label = _CANONICAL_VK_LABELS[vk]
        elif 0x70 <= vk <= 0x87:
            key_label = f"F{vk - 0x70 + 1}"
        else:
            key_label = chr(vk)
        return "+".join([*_modifier_names(modifiers), key_label])
    return (sequence or "").strip()


def format_hotkey(sequence: str, *, spaced: bool = False) -> str:
    """Format a keyboard or mouse shortcut cleanly for UI display."""
    canonical = normalize_hotkey(sequence)
    if not canonical:
        return ""
    sep = " + " if spaced else "+"
    mouse_parsed = parse_mouse_hotkey(canonical)
    if mouse_parsed is not None:
        modifiers, button = mouse_parsed
        return sep.join([*_modifier_names(modifiers), _MOUSE_LABELS.get(button, button)])
    if spaced:
        return sep.join(part.strip() for part in canonical.split("+") if part.strip())
    return canonical


class _MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wintypes.POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _MouseHotkeyMonitor(QThread):
    """Singleton low-level mouse hook for global mouse button shortcuts."""

    triggered = Signal(int)  # hotkey_id

    _instance: "_MouseHotkeyMonitor | None" = None
    _lock = threading.RLock()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._bindings: dict[int, tuple[int, str]] = {}
        self._swallowed_up: set[str] = set()
        self._last_fire: dict[int, float] = {}
        self._thread_id = 0
        self._hook = None
        self._callback = None
        self._stop = False
        self._ready = threading.Event()

    @classmethod
    def peek_instance(cls) -> "_MouseHotkeyMonitor | None":
        with cls._lock:
            return cls._instance

    @classmethod
    def instance(cls) -> "_MouseHotkeyMonitor":
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
                app = QApplication.instance()
                if app is not None:
                    app.aboutToQuit.connect(cls.shutdown_global)
            return cls._instance

    @classmethod
    def shutdown_global(cls) -> None:
        with cls._lock:
            inst = cls._instance
            cls._instance = None
        if inst is not None:
            inst.stop_monitor()

    def _rollback_binding_locked(self, hotkey_id: int) -> bool:
        """Remove a failed binding; return True when no bindings remain."""
        self._bindings.pop(hotkey_id, None)
        self._last_fire.pop(hotkey_id, None)
        return not self._bindings

    def register_binding(self, hotkey_id: int, modifiers: int, button: str) -> bool:
        with self._lock:
            for existing_id, existing_combo in self._bindings.items():
                if existing_id != hotkey_id and existing_combo == (modifiers, button):
                    return False
            self._bindings[hotkey_id] = (modifiers, button)
            need_start = bool(self._bindings) and not self.isRunning()
        if need_start:
            self._stop = False
            self._ready.clear()
            self.start()
            ready = self._ready.wait(timeout=0.6)
            # ``_ready`` is set after SetWindowsHookExW, but the hook can still
            # be null when installation failed. Verify both readiness and the
            # actual hook handle before reporting success.
            installed = bool(ready and self._hook and self.isRunning())
            if not installed:
                with self._lock:
                    no_bindings = self._rollback_binding_locked(hotkey_id)
                if no_bindings:
                    self.stop_monitor()
                else:
                    # Keep the hook thread from staying half-started; other
                    # bindings will restart it on their next registration.
                    self._stop = True
                return False
        elif not self._hook or not self.isRunning():
            with self._lock:
                self._rollback_binding_locked(hotkey_id)
            return False
        return True

    def unregister_binding(self, hotkey_id: int) -> None:
        with self._lock:
            self._bindings.pop(hotkey_id, None)
            self._last_fire.pop(hotkey_id, None)
            should_stop = not self._bindings
        if should_stop:
            self.stop_monitor()

    def stop_monitor(self) -> None:
        self._stop = True
        tid = self._thread_id
        if tid:
            user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
        if self.isRunning():
            self.wait(1200)
        self._thread_id = 0
        self._swallowed_up.clear()

    def run(self) -> None:
        self._thread_id = int(kernel32.GetCurrentThreadId())
        self._callback = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, WPARAM, LPARAM)(self._hook_proc)
        self._hook = user32.SetWindowsHookExW(
            WH_MOUSE_LL, self._callback, kernel32.GetModuleHandleW(None), 0
        )
        self._ready.set()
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
            self._thread_id = 0

    @staticmethod
    def _current_modifiers() -> int:
        mods = 0
        if user32.GetAsyncKeyState(0x11) & 0x8000:  # VK_CONTROL
            mods |= MOD_CONTROL
        if user32.GetAsyncKeyState(0x12) & 0x8000:  # VK_MENU (Alt)
            mods |= MOD_ALT
        if user32.GetAsyncKeyState(0x10) & 0x8000:  # VK_SHIFT
            mods |= MOD_SHIFT
        if (user32.GetAsyncKeyState(0x5B) & 0x8000) or (user32.GetAsyncKeyState(0x5C) & 0x8000):
            mods |= MOD_WIN
        return mods

    @staticmethod
    def _decode_event(w_param: int, mouse_data: int) -> tuple[str, bool] | None:
        if w_param == WM_LBUTTONDOWN:
            return ("MouseLeft", True)
        if w_param == WM_LBUTTONUP:
            return ("MouseLeft", False)
        if w_param == WM_RBUTTONDOWN:
            return ("MouseRight", True)
        if w_param == WM_RBUTTONUP:
            return ("MouseRight", False)
        if w_param == WM_MBUTTONDOWN:
            return ("MouseMiddle", True)
        if w_param == WM_MBUTTONUP:
            return ("MouseMiddle", False)
        if w_param in (WM_XBUTTONDOWN, WM_XBUTTONUP):
            x_btn = (mouse_data >> 16) & 0xFFFF
            if x_btn == 1:
                return ("MouseX1", w_param == WM_XBUTTONDOWN)
            if x_btn == 2:
                return ("MouseX2", w_param == WM_XBUTTONDOWN)
        return None

    def _hook_proc(self, n_code: int, w_param: int, l_param: int):
        if n_code == HC_ACTION:
            try:
                data = ctypes.cast(l_param, ctypes.POINTER(_MSLLHOOKSTRUCT)).contents
                # Ignore injected events so we never recursively intercept synthetic input.
                if not (data.flags & 0x01):
                    decoded = self._decode_event(int(w_param), int(data.mouseData))
                    if decoded is not None:
                        button, is_down = decoded
                        if not is_down:
                            if button in self._swallowed_up:
                                self._swallowed_up.discard(button)
                                return 1
                        else:
                            mods = self._current_modifiers()
                            matched_id = None
                            with self._lock:
                                for hotkey_id, combo in self._bindings.items():
                                    if combo == (mods, button):
                                        matched_id = hotkey_id
                                        break
                            if matched_id is not None:
                                now = time.monotonic()
                                last = self._last_fire.get(matched_id, 0.0)
                                self._swallowed_up.add(button)
                                if now - last >= 0.25:
                                    self._last_fire[matched_id] = now
                                    self.triggered.emit(matched_id)
                                return 1
            except Exception:
                pass
        return user32.CallNextHookEx(self._hook, n_code, w_param, l_param)


class _HotkeyWindow(QWidget):
    """Native message window for RegisterHotKey."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("ShiciHotkeyHost")
        self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        self.resize(1, 1)
        # Force creation of the native HWND without making the widget visible.
        self.winId()


class GlobalHotkey(QObject, QAbstractNativeEventFilter):
    activated = Signal()
    registration_failed = Signal(str)

    _next_id = 0x5A11

    def __init__(self, sequence: str = "Alt+Q", parent=None):
        QObject.__init__(self, parent)
        QAbstractNativeEventFilter.__init__(self)
        clean = (sequence or "").strip()
        self.sequence = normalize_hotkey(clean) if clean else ""
        self.registered = False
        self._mode = "none"  # "none" | "keyboard" | "mouse"
        self._host = _HotkeyWindow()
        self._hotkey_id = GlobalHotkey._next_id
        GlobalHotkey._next_id += 1
        self._last_hotkey_at = 0.0
        self._mouse_monitor: _MouseHotkeyMonitor | None = None
        app = QApplication.instance()
        if app is not None:
            app.installNativeEventFilter(self)
        if self.sequence:
            self._register(self.sequence)

    # ------------------------------------------------------------- message pump
    def nativeEventFilter(self, event_type, message):  # noqa: N802 (Qt API)
        if self._mode != "keyboard":
            return False
        try:
            if bytes(event_type) not in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
                return False
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and int(msg.wParam) == self._hotkey_id:
                # Qt on Windows can offer the same native message through both
                # dispatcher and generic filters.  Treat one physical press as
                # one activation.
                now = time.monotonic()
                if now - self._last_hotkey_at < 0.25:
                    return True
                self._last_hotkey_at = now
                self.activated.emit()
                return True
        except Exception:
            pass
        return False

    def _on_mouse_triggered(self, hotkey_id: int) -> None:
        if self._mode == "mouse" and self.registered and int(hotkey_id) == self._hotkey_id:
            self.activated.emit()

    # ------------------------------------------------------------- registration
    def _register(self, sequence: str) -> bool:
        user32.RegisterHotKey.restype = wintypes.BOOL
        self._unregister()
        clean = (sequence or "").strip()
        if not clean:
            self.sequence = ""
            return True
        canonical = normalize_hotkey(clean)
        mouse_parsed = parse_mouse_hotkey(canonical)
        if mouse_parsed is not None:
            modifiers, button = mouse_parsed
            monitor = _MouseHotkeyMonitor.instance()
            if not monitor.register_binding(self._hotkey_id, modifiers, button):
                self.registration_failed.emit(
                    f"鼠标快捷键 {format_hotkey(canonical)} 已被占用，请在设置中换一个"
                )
                return False
            if self._mouse_monitor is not monitor:
                if self._mouse_monitor is not None:
                    try:
                        self._mouse_monitor.triggered.disconnect(self._on_mouse_triggered)
                    except Exception:
                        pass
                monitor.triggered.connect(self._on_mouse_triggered)
                self._mouse_monitor = monitor
            self.registered = True
            self._mode = "mouse"
            self.sequence = canonical
            return True

        parsed = parse_hotkey(canonical)
        if not parsed:
            self.registration_failed.emit(f"快捷键格式无法识别：{sequence}")
            return False
        modifiers, vk = parsed
        hwnd = int(self._host.winId())
        if not user32.RegisterHotKey(hwnd, self._hotkey_id, modifiers | MOD_NOREPEAT, vk):
            self.registration_failed.emit(
                f"快捷键 {format_hotkey(canonical)} 已被其他程序占用，可在设置中换一个"
            )
            return False
        self.registered = True
        self._mode = "keyboard"
        self.sequence = canonical
        return True

    def _unregister(self) -> None:
        if self.registered:
            if self._mode == "keyboard":
                try:
                    hwnd = int(self._host.winId())
                    user32.UnregisterHotKey(hwnd, self._hotkey_id)
                except Exception:
                    pass
            elif self._mode == "mouse":
                try:
                    monitor = self._mouse_monitor or _MouseHotkeyMonitor.peek_instance()
                    if monitor is not None:
                        monitor.unregister_binding(self._hotkey_id)
                except Exception:
                    pass
        self.registered = False
        self._mode = "none"

    def set_sequence(self, sequence: str) -> bool:
        clean = (sequence or "").strip()
        if not clean:
            self._unregister()
            self.sequence = ""
            return True
        canonical = normalize_hotkey(clean)
        if canonical == self.sequence and self.registered:
            return True
        previous = self.sequence
        was_registered = self.registered
        if self._register(canonical):
            return True
        # Do not leave the user without a shortcut just because the new
        # combination is taken; put the previous one back.
        if was_registered and previous and previous != canonical:
            self._register(previous)
        return False

    def suspend(self) -> None:
        """Temporarily release the shortcut, e.g. while the user records a new one."""
        self._unregister()

    def resume(self) -> bool:
        """Try to restore the last known shortcut."""
        if not self.sequence:
            return True
        if self.registered:
            return True
        return self._register(self.sequence)

    def close(self) -> None:
        self._unregister()
        if self._mouse_monitor is not None:
            try:
                self._mouse_monitor.triggered.disconnect(self._on_mouse_triggered)
            except Exception:
                pass
            self._mouse_monitor = None
        app = QApplication.instance()
        if app is not None:
            try:
                app.removeNativeEventFilter(self)
            except Exception:
                pass
        self._host.deleteLater()
