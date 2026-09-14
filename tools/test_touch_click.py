"""测试游戏是否接受系统触控注入（不移动鼠标指针）。

先把游戏停在抽取结果页，光标放到另一块屏上，再运行：
  .venv\\Scripts\\python.exe tools\\test_touch_click.py

默认点「再抽一次」，不抢焦点、不搬光标。
看会不会弹出「是否特别抽抽乐」。

可选：
  --target confirm   点确认框
  --target skip      点跳过
  --focus            先把游戏拉到前台
  --feedback         显示系统触控水波纹，确认点在哪
"""

from __future__ import annotations

import argparse
import ctypes
import sys
import time
from ctypes import wintypes
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app.config import load_calibration, load_config
from app.game_window import client_to_screen, find_game_window, in_forbidden_zone, user32

PT_TOUCH = 2
POINTER_FLAG_INRANGE = 0x00000002
POINTER_FLAG_INCONTACT = 0x00000004
POINTER_FLAG_DOWN = 0x00010000
POINTER_FLAG_UP = 0x00040000
POINTER_FEEDBACK_DEFAULT = 1
POINTER_FEEDBACK_NONE = 3
TOUCH_MASK_CONTACTAREA = 0x1

TARGETS = {
    "reroll": ("click_reroll", "再抽一次"),
    "confirm": ("click_dialog_confirm", "确认"),
    "skip": ("click_skip", "跳过"),
}

_user32 = ctypes.WinDLL("user32", use_last_error=True)


class POINTER_INFO(ctypes.Structure):
    _fields_ = [
        ("pointerType", ctypes.c_uint32),
        ("pointerId", ctypes.c_uint32),
        ("frameId", ctypes.c_uint32),
        ("pointerFlags", ctypes.c_uint32),
        ("sourceDevice", wintypes.HANDLE),
        ("hwndTarget", wintypes.HWND),
        ("ptPixelLocation", wintypes.POINT),
        ("ptHimetricLocation", wintypes.POINT),
        ("ptPixelLocationRaw", wintypes.POINT),
        ("ptHimetricLocationRaw", wintypes.POINT),
        ("dwTime", wintypes.DWORD),
        ("historyCount", ctypes.c_uint32),
        ("InputData", ctypes.c_int32),
        ("dwKeyStates", wintypes.DWORD),
        ("PerformanceCount", ctypes.c_uint64),
        ("ButtonChangeType", ctypes.c_int32),
    ]


class POINTER_TOUCH_INFO(ctypes.Structure):
    _fields_ = [
        ("pointerInfo", POINTER_INFO),
        ("touchFlags", ctypes.c_uint32),
        ("touchMask", ctypes.c_uint32),
        ("rcContact", wintypes.RECT),
        ("rcContactRaw", wintypes.RECT),
        ("orientation", ctypes.c_uint32),
        ("pressure", ctypes.c_uint32),
    ]


class POINTER_TYPE_INFO(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("touchInfo", POINTER_TOUCH_INFO)]

    _anonymous_ = ("_u",)
    _fields_ = [("type", ctypes.c_int32), ("_u", _U)]


_user32.CreateSyntheticPointerDevice.argtypes = [ctypes.c_int, wintypes.ULONG, ctypes.c_int]
_user32.CreateSyntheticPointerDevice.restype = ctypes.c_void_p
_user32.InjectSyntheticPointerInput.argtypes = [
    ctypes.c_void_p,
    ctypes.POINTER(POINTER_TYPE_INFO),
    ctypes.c_uint32,
]
_user32.InjectSyntheticPointerInput.restype = wintypes.BOOL
_user32.DestroySyntheticPointerDevice.argtypes = [ctypes.c_void_p]


def _cursor() -> tuple[int, int]:
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return int(point.x), int(point.y)


def _point_in_box(key: str) -> tuple[float, float]:
    calib = load_calibration()
    box = calib.get(f"{key}_box")
    if isinstance(box, (list, tuple)) and len(box) >= 4:
        nx = (float(box[0]) + float(box[2])) / 2
        ny = (float(box[1]) + float(box[3])) / 2
    else:
        point = calib.get(key) or (0.5, 0.5)
        nx, ny = float(point[0]), float(point[1])
    if in_forbidden_zone(nx, ny):
        raise SystemExit("目标落在「确定结果」区域，已取消。")
    return nx, ny


def _fail(action: str) -> None:
    raise SystemExit(f"{action} 失败，GetLastError={ctypes.get_last_error()}")


def _frame(x: int, y: int, flags: int) -> POINTER_TYPE_INFO:
    item = POINTER_TYPE_INFO()
    item.type = PT_TOUCH
    touch = item.touchInfo
    touch.pointerInfo.pointerType = PT_TOUCH
    touch.pointerInfo.pointerId = 0
    touch.pointerInfo.pointerFlags = flags
    touch.pointerInfo.ptPixelLocation = wintypes.POINT(x, y)
    touch.pointerInfo.ptPixelLocationRaw = wintypes.POINT(x, y)
    touch.touchMask = TOUCH_MASK_CONTACTAREA
    touch.rcContact = wintypes.RECT(x - 2, y - 2, x + 2, y + 2)
    touch.rcContactRaw = touch.rcContact
    return item


def _inject(device: int, x: int, y: int, flags: int) -> None:
    arr = (POINTER_TYPE_INFO * 1)(_frame(x, y, flags))
    if not _user32.InjectSyntheticPointerInput(device, arr, 1):
        _fail("InjectSyntheticPointerInput")


def main() -> None:
    parser = argparse.ArgumentParser(description="向屏幕坐标注入一次触控，不移动光标")
    parser.add_argument("--target", choices=TARGETS, default="reroll")
    parser.add_argument("--focus", action="store_true")
    parser.add_argument("--feedback", action="store_true")
    args = parser.parse_args()

    cfg = load_config()
    window = find_game_window(cfg.get("window_title_keywords") or [])
    if window is None:
        raise SystemExit("未找到游戏窗口。请窗口化打开游戏。")

    key, label = TARGETS[args.target]
    nx, ny = _point_in_box(key)
    sx, sy = client_to_screen(window.hwnd, nx, ny)

    if args.focus:
        from app.game_window import focus_window

        focus_window(window.hwnd)
        print("已聚焦游戏窗口（仍不移动光标）。")

    mode = POINTER_FEEDBACK_DEFAULT if args.feedback else POINTER_FEEDBACK_NONE
    device = _user32.CreateSyntheticPointerDevice(PT_TOUCH, 1, mode)
    if not device:
        _fail("CreateSyntheticPointerDevice")

    before = _cursor()
    print(f"窗口：{window.title!r} hwnd={window.hwnd}")
    print(f"目标：「{label}」 相对=({nx:.4f}, {ny:.4f}) 屏幕=({sx}, {sy})")
    print(f"方式：InjectSyntheticPointerInput，不移动光标，{'已聚焦' if args.focus else '不抢焦点'}")
    print(f"光标点击前：{before}")
    try:
        down = POINTER_FLAG_INRANGE | POINTER_FLAG_INCONTACT | POINTER_FLAG_DOWN
        _inject(device, sx, sy, down)
        time.sleep(0.08)
        _inject(device, sx, sy, POINTER_FLAG_UP)
    finally:
        _user32.DestroySyntheticPointerDevice(device)

    time.sleep(0.05)
    after = _cursor()
    print(f"光标点击后：{after}")
    if after != before:
        print("光标位置变了（触控注入不应移动指针；可能是游戏自己动的）。")
    else:
        print("光标没动。请看游戏有没有弹出确认。")
    if not args.focus:
        print("若没反应，可再试：加上 --focus")
        print("若想看系统点在哪，加上 --feedback")


if __name__ == "__main__":
    main()
