"""测试游戏是否接受窗口点击消息（不移动系统光标）。

先把游戏停在抽取结果页，光标放到另一块屏上，再运行：
  .venv\\Scripts\\python.exe tools\\test_window_click.py

默认点「再抽一次」，不抢焦点、不搬光标。
看游戏有没有进入下一抽。

可选：
  --target confirm   点确认框
  --target skip      点跳过
  --focus            先把游戏拉到前台，仍不搬光标
  --send             用 SendMessage（同步）而不是 PostMessage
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
from app.game_window import find_game_window, in_forbidden_zone, user32

WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
MK_LBUTTON = 0x0001

TARGETS = {
    "reroll": ("click_reroll", "再抽一次"),
    "confirm": ("click_dialog_confirm", "确认"),
    "skip": ("click_skip", "跳过"),
}


def _lparam(x: int, y: int) -> int:
    return (y << 16) | (x & 0xFFFF)


def _cursor() -> tuple[int, int]:
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return int(point.x), int(point.y)


def _client_size(hwnd: int) -> tuple[int, int]:
    rect = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    return max(0, rect.right - rect.left), max(0, rect.bottom - rect.top)


def _children(hwnd: int) -> list[int]:
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(child, _lparam):
        found.append(int(child))
        return True

    user32.EnumChildWindows(hwnd, callback, 0)
    return found


def _click_hwnd(hwnd: int, x: int, y: int, send: bool) -> None:
    lp = _lparam(x, y)
    fn = user32.SendMessageW if send else user32.PostMessageW
    fn(hwnd, WM_MOUSEMOVE, 0, lp)
    fn(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lp)
    time.sleep(0.08)
    fn(hwnd, WM_LBUTTONUP, 0, lp)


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


def main() -> None:
    parser = argparse.ArgumentParser(description="向游戏窗口发一次点击，不移动光标")
    parser.add_argument("--target", choices=TARGETS, default="reroll")
    parser.add_argument("--focus", action="store_true", help="先把游戏拉到前台")
    parser.add_argument("--send", action="store_true", help="用 SendMessage 而不是 PostMessage")
    args = parser.parse_args()

    cfg = load_config()
    window = find_game_window(cfg.get("window_title_keywords") or [])
    if window is None:
        raise SystemExit("未找到游戏窗口。请窗口化打开游戏。")

    key, label = TARGETS[args.target]
    nx, ny = _point_in_box(key)
    width, height = _client_size(window.hwnd)
    if width < 2 or height < 2:
        raise SystemExit("游戏客户区太小。")
    cx = int(round(nx * width))
    cy = int(round(ny * height))

    if args.focus:
        from app.game_window import focus_window

        focus_window(window.hwnd)
        print("已聚焦游戏窗口（仍不移动光标）。")

    before = _cursor()
    method = "SendMessage" if args.send else "PostMessage"
    targets = [window.hwnd, *_children(window.hwnd)]
    print(f"窗口：{window.title!r} hwnd={window.hwnd} {width}x{height}")
    print(f"目标：「{label}」 相对=({nx:.4f}, {ny:.4f}) 客户区=({cx}, {cy})")
    print(f"方式：{method}，不移动光标，{'已聚焦' if args.focus else '不抢焦点'}")
    print(f"将发往 {len(targets)} 个窗口（含 {len(targets) - 1} 个子窗口）")
    print(f"光标点击前：{before}")

    for hwnd in targets:
        _click_hwnd(hwnd, cx, cy, args.send)

    time.sleep(0.05)
    after = _cursor()
    print(f"光标点击后：{after}")
    if after != before:
        print("光标位置变了（不是本脚本 SetCursorPos；可能是游戏自己动的）。")
    else:
        print("光标没动。请看游戏有没有反应。")
    if not args.focus:
        print("若没反应，可再试：加上 --focus")
        print("若聚焦后有反应、不聚焦没反应：光标能留，但焦点还得给游戏。")


if __name__ == "__main__":
    main()
