"""已停用：属性标改从图集手动裁，请用 tools/tune_element_badges.py。"""

from __future__ import annotations

import shutil
from pathlib import Path

SRC = (
    Path(__file__).resolve().parents[2]
    / "Brown-Dust-2-Asset"
    / "ui"
    / "icon"
    / "element"
)
DEST = Path(__file__).resolve().parents[1] / "data" / "elements"

FILES = {
    "water": "elementicon1_1.png",
    "fire": "elementicon2_2.png",
    "wind": "elementicon3_3.png",
    "light": "elementicon4_4.png",
    "dark": "elementicon5_5.png",
    "none": "elementicon6_6.png",
}


def main() -> None:
    DEST.mkdir(parents=True, exist_ok=True)
    for name, filename in FILES.items():
        src = SRC / filename
        if not src.exists():
            raise FileNotFoundError(src)
        dest = DEST / f"{name}.png"
        shutil.copy2(src, dest)
        print(f"{dest.name} <- {filename} ({src.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
