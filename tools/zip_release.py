"""把 dist/BD2AutoIG/ 打成带版本号的 zip。

先 pack.py 打好目录，再运行：
  .venv\\Scripts\\python.exe tools\\zip_release.py

产物在 dist/BD2AutoIG-<版本>.zip。
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app import VERSION

APP_NAME = "BD2AutoIG"
SRC = _ROOT / "dist" / APP_NAME
OUT = _ROOT / "dist" / f"{APP_NAME}-{VERSION}.zip"


def main() -> None:
    if not SRC.is_dir():
        raise SystemExit(f"找不到 {SRC}。请先运行 pack.py。")
    files = [path for path in SRC.rglob("*") if path.is_file()]
    if not files:
        raise SystemExit(f"{SRC} 是空的。请先运行 pack.py。")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    if OUT.exists():
        OUT.unlink()
    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(files):
            arcname = Path(APP_NAME) / path.relative_to(SRC)
            archive.write(path, arcname.as_posix())
    print(f"已生成 {OUT}（{OUT.stat().st_size} 字节）")


if __name__ == "__main__":
    main()
