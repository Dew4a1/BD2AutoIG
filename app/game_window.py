"""定位棕色尘埃2 窗口并截取画面。"""

from __future__ import annotations

import ctypes
import os
import random
import time
from ctypes import wintypes
from dataclasses import dataclass

from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QApplication

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32

PW_CLIENTONLY = 1
PW_RENDERFULLCONTENT = 2
BI_RGB = 0
DIB_RGB_COLORS = 0
INPUT_MOUSE = 0
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
SW_RESTORE = 9
VK_F8 = 0x77
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

# 金色「确定结果 / 购买」所在区域，任何点击都不得落入。
_FORBIDDEN = ((0.82, 0.85, 1.0, 1.0),)

ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", ctypes.c_ulong),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ULONG_PTR),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_ulong),
        ("mi", MOUSEINPUT),
    ]


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT
user32.SetCursorPos.argtypes = (ctypes.c_int, ctypes.c_int)
user32.SetCursorPos.restype = wintypes.BOOL
user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
kernel32.GetCurrentProcessId.restype = wintypes.DWORD
kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = (
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
)
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
kernel32.CloseHandle.restype = wintypes.BOOL

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", wintypes.DWORD * 3),
    ]


@dataclass
class GameWindow:
    hwnd: int
    title: str
    width: int
    height: int
    exe_name: str = ""


_SKIP_IN_TITLE = (
    "chrome",
    "firefox",
    "msedge",
    "brave",
    "opera",
    "iexplore",
)
_SKIP_EXE_NAMES = frozenset(
    {
        "chrome.exe",
        "msedge.exe",
        "firefox.exe",
        "brave.exe",
        "opera.exe",
        "iexplore.exe",
        "vivaldi.exe",
        "arc.exe",
        "antigravity.exe",
        "code.exe",
        "code - insiders.exe",
        "cursor.exe",
        "windsurf.exe",
        "pycharm64.exe",
        "idea64.exe",
        "devenv.exe",
        "windowsterminal.exe",
        "cmd.exe",
        "powershell.exe",
        "pwsh.exe",
        "explorer.exe",
    }
)
_EXACT_GAME_TITLES = frozenset(
    {
        "browndust ii",
        "browndust 2",
        "browndust2",
        "棕色尘埃2",
        "棕色尘埃 2",
        "棕色塵埃2",
        "棕色塵埃 2",
    }
)
_HELPER_TITLE_MARKERS = (
    "无限泡影",
    "无限抽抽乐",
    "抽抽乐助手",
    "bd2 无限",
)
_MIN_GAME_CLIENT = 64
_MIN_OTHER_CLIENT = 160
_SELF_PID = int(kernel32.GetCurrentProcessId())


def _looks_like_browser(title: str) -> bool:
    lowered = title.lower()
    return any(token in lowered for token in _SKIP_IN_TITLE)


def _looks_like_helper(title: str) -> bool:
    lowered = title.lower()
    return any(marker in title or marker in lowered for marker in _HELPER_TITLE_MARKERS)


def _window_pid(hwnd: int) -> int:
    process_id = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
    return int(process_id.value)


def _window_exe_name(hwnd: int) -> str:
    pid = _window_pid(hwnd)
    if pid <= 0:
        return ""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(512)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return ""
        return os.path.basename(buffer.value).lower()
    finally:
        kernel32.CloseHandle(handle)


def _is_own_window(hwnd: int, title: str) -> bool:
    if _window_pid(hwnd) == _SELF_PID:
        return True
    return _looks_like_helper(title)


def _is_game_exe(exe_name: str) -> bool:
    if not exe_name or exe_name in _SKIP_EXE_NAMES:
        return False
    stem = os.path.splitext(exe_name)[0]
    return "browndust" in stem or "棕色尘埃" in stem or "棕色塵埃" in stem


def _is_game_title(title: str) -> bool:
    if _looks_like_helper(title):
        return False
    lowered = title.lower().strip()
    return lowered.startswith("browndust") or title.strip().startswith("棕色尘埃")


def _rank(window: GameWindow) -> tuple[int, int, int, int]:
    lowered = window.title.lower().strip()
    return (
        1 if _is_game_exe(window.exe_name) else 0,
        1 if lowered in _EXACT_GAME_TITLES else 0,
        1 if _is_game_title(window.title) else 0,
        window.width * window.height,
    )


def _window_title(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def _window_rect(hwnd: int) -> wintypes.RECT:
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect


def _window_size(hwnd: int) -> tuple[int, int]:
    rect = _window_rect(hwnd)
    return rect.right - rect.left, rect.bottom - rect.top


def _client_box(hwnd: int) -> tuple[int, int, int, int]:
    """客户区在整个窗口里的位置和尺寸（屏幕像素，不含标题栏和边框）。"""
    window = _window_rect(hwnd)
    client = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(client))
    origin = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(origin))
    corner = wintypes.POINT(client.right, client.bottom)
    user32.ClientToScreen(hwnd, ctypes.byref(corner))
    x = origin.x - window.left
    y = origin.y - window.top
    width = max(0, corner.x - origin.x)
    height = max(0, corner.y - origin.y)
    if width <= 0 or height <= 0:
        width = max(0, client.right - client.left)
        height = max(0, client.bottom - client.top)
    return x, y, width, height


def _client_size(hwnd: int) -> tuple[int, int]:
    _x, _y, width, height = _client_box(hwnd)
    rect = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    logical_w = max(0, rect.right - rect.left)
    logical_h = max(0, rect.bottom - rect.top)
    return max(width, logical_w), max(height, logical_h)


def list_game_windows(keywords: list[str]) -> list[GameWindow]:
    lowered = [key.lower() for key in keywords if key]
    found: list[GameWindow] = []

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        if user32.IsIconic(hwnd):
            return True
        title = _window_title(hwnd)
        if not title:
            return True
        if _is_own_window(hwnd, title):
            return True
        if _looks_like_browser(title):
            return True
        exe_name = _window_exe_name(hwnd)
        if exe_name in _SKIP_EXE_NAMES:
            return True
        haystack = title.lower()
        if not any(key in haystack for key in lowered):
            return True
        width, height = _client_size(hwnd)
        min_w = _MIN_GAME_CLIENT if (_is_game_title(title) or _is_game_exe(exe_name)) else _MIN_OTHER_CLIENT
        min_h = min_w
        if width < min_w or height < min_h:
            return True
        found.append(GameWindow(int(hwnd), title, width, height, exe_name=exe_name))
        return True

    c_callback = WNDENUMPROC(callback)
    user32.EnumWindows(c_callback, 0)
    found.sort(key=_rank, reverse=True)
    return found


def find_game_window(keywords: list[str]) -> GameWindow | None:
    windows = list_game_windows(keywords)
    return windows[0] if windows else None


def capture_window(hwnd: int) -> QPixmap | None:
    pixmap = _capture_print_window(hwnd)
    if pixmap is not None and not pixmap.isNull():
        return pixmap
    return _capture_qt(hwnd)


def _capture_qt(hwnd: int) -> QPixmap | None:
    app = QApplication.instance()
    if app is None:
        return None
    screen = app.primaryScreen()
    if screen is None:
        return None
    x, y, width, height = _client_box(hwnd)
    pixmap = screen.grabWindow(int(hwnd), x, y, width, height)
    if pixmap.isNull() or pixmap.width() < 2:
        pixmap = screen.grabWindow(int(hwnd))
        if pixmap.isNull() or pixmap.width() < 2:
            return None
        pixmap = _crop_client(pixmap, hwnd)
    return pixmap


def _crop_client(pixmap: QPixmap, hwnd: int) -> QPixmap:
    x, y, width, height = _client_box(hwnd)
    if width <= 0 or height <= 0:
        return pixmap
    x = max(0, min(x, pixmap.width() - 1))
    y = max(0, min(y, pixmap.height() - 1))
    width = min(width, pixmap.width() - x)
    height = min(height, pixmap.height() - y)
    if width < 2 or height < 2:
        return pixmap
    cropped = pixmap.copy(x, y, width, height)
    return cropped if not cropped.isNull() else pixmap


def _bitmap_to_pixmap(memory_dc, bitmap, width: int, height: int) -> QPixmap | None:
    info = BITMAPINFO()
    info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    info.bmiHeader.biWidth = width
    info.bmiHeader.biHeight = -height
    info.bmiHeader.biPlanes = 1
    info.bmiHeader.biBitCount = 32
    info.bmiHeader.biCompression = BI_RGB
    buffer = ctypes.create_string_buffer(width * height * 4)
    copied = gdi32.GetDIBits(
        memory_dc,
        bitmap,
        0,
        height,
        buffer,
        ctypes.byref(info),
        DIB_RGB_COLORS,
    )
    if copied == 0:
        return None
    image = QImage(buffer, width, height, width * 4, QImage.Format.Format_ARGB32).copy()
    return QPixmap.fromImage(image)


def _print_window_to_pixmap(hwnd: int, width: int, height: int, flags: int) -> QPixmap | None:
    if width <= 0 or height <= 0:
        return None
    window_dc = user32.GetWindowDC(hwnd)
    if not window_dc:
        return None
    memory_dc = gdi32.CreateCompatibleDC(window_dc)
    bitmap = gdi32.CreateCompatibleBitmap(window_dc, width, height)
    previous = gdi32.SelectObject(memory_dc, bitmap)
    try:
        if not user32.PrintWindow(hwnd, memory_dc, flags):
            return None
        return _bitmap_to_pixmap(memory_dc, bitmap, width, height)
    finally:
        gdi32.SelectObject(memory_dc, previous)
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory_dc)
        user32.ReleaseDC(hwnd, window_dc)


def _capture_print_window(hwnd: int) -> QPixmap | None:
    window_w, window_h = _window_size(hwnd)
    for flags in (PW_RENDERFULLCONTENT, 0):
        pixmap = _print_window_to_pixmap(hwnd, window_w, window_h, flags)
        if pixmap is None or pixmap.isNull():
            continue
        cropped = _crop_client(pixmap, hwnd)
        if cropped is not None and not cropped.isNull():
            return cropped

    _x, _y, client_w, client_h = _client_box(hwnd)
    for flags in (PW_CLIENTONLY | PW_RENDERFULLCONTENT, PW_CLIENTONLY):
        pixmap = _print_window_to_pixmap(hwnd, client_w, client_h, flags)
        if pixmap is not None and not pixmap.isNull():
            return pixmap
    return None


def is_stop_hotkey_down() -> bool:
    return bool(user32.GetAsyncKeyState(VK_F8) & 0x8000)


def in_forbidden_zone(nx: float, ny: float) -> bool:
    for x0, y0, x1, y1 in _FORBIDDEN:
        if x0 <= nx <= x1 and y0 <= ny <= y1:
            return True
    return False


def client_to_screen(hwnd: int, nx: float, ny: float) -> tuple[int, int]:
    client = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(client))
    width = client.right - client.left
    height = client.bottom - client.top
    point = wintypes.POINT(
        int(round(nx * width)),
        int(round(ny * height)),
    )
    user32.ClientToScreen(hwnd, ctypes.byref(point))
    return int(point.x), int(point.y)


def focus_window(hwnd: int) -> bool:
    if not user32.IsWindow(hwnd):
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    foreground = user32.GetForegroundWindow()
    current_thread = kernel32.GetCurrentThreadId()
    foreground_thread = user32.GetWindowThreadProcessId(foreground, None)
    user32.AttachThreadInput(current_thread, foreground_thread, True)
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)
    user32.AttachThreadInput(current_thread, foreground_thread, False)
    return True


def _sleep_ms(low: int, high: int) -> None:
    time.sleep(random.randint(low, high) / 1000.0)


def _send_mouse_click() -> None:
    extra = ULONG_PTR(0)
    down = INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(0, 0, 0, MOUSEEVENTF_LEFTDOWN, 0, extra))
    up = INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(0, 0, 0, MOUSEEVENTF_LEFTUP, 0, extra))
    sent = user32.SendInput(1, ctypes.byref(down), ctypes.sizeof(INPUT))
    _sleep_ms(55, 170)
    sent += user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(INPUT))
    if sent < 2:
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        _sleep_ms(55, 170)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def click_client(hwnd: int, nx: float, ny: float) -> None:
    """按客户区相对坐标点击。拒绝金色确定结果区域。"""
    if not user32.IsWindow(hwnd):
        raise RuntimeError("游戏窗口已关闭")
    if in_forbidden_zone(nx, ny):
        raise RuntimeError("拒绝点击：目标落在「确定结果」区域")
    focus_window(hwnd)
    sx, sy = client_to_screen(hwnd, nx, ny)
    user32.SetCursorPos(sx, sy)
    _sleep_ms(80, 260)
    _send_mouse_click()
    _sleep_ms(40, 140)
