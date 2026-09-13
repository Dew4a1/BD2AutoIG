"""达标和报错用不同提示音。"""

from __future__ import annotations


def play_sound(kind: str, enabled: bool = True) -> None:
    if not enabled:
        return
    try:
        import winsound
    except ImportError:
        return
    try:
        if kind == "success":
            winsound.Beep(880, 160)
            winsound.Beep(1175, 220)
        else:
            winsound.MessageBeep(winsound.MB_ICONHAND)
    except Exception:
        return
