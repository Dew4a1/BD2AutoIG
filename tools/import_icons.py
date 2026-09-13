"""把 data 目录下的 {属性}+{加值}.zip 复制到 data/avatars/{属性}/+{加值}/。"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
import zipfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app.paths import DATA_DIR, ROOT

ELEMENTS = ("water", "fire", "wind", "light", "dark")
ZIP_NAME = re.compile(
    rf"^(?P<element>{'|'.join(ELEMENTS)})\+(?P<plus>[0-5])\.zip$",
    re.IGNORECASE,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="从属性加值压缩包导入图标")
    parser.add_argument(
        "--src",
        type=Path,
        default=DATA_DIR,
        help="压缩包所在目录，默认 data/",
    )
    parser.add_argument(
        "--dst",
        type=Path,
        default=DATA_DIR / "avatars",
        help="目标根目录，默认 data/avatars/",
    )
    parser.add_argument(
        "--no-overwrite",
        action="store_true",
        help="目标已存在同名文件时跳过",
    )
    return parser.parse_args()


def iter_zips(src: Path) -> list[tuple[Path, str, int]]:
    found = []
    for path in sorted(src.glob("*.zip")):
        match = ZIP_NAME.match(path.name)
        if not match:
            continue
        found.append((path, match.group("element").lower(), int(match.group("plus"))))
    return found


def copy_zip(zip_path: Path, dest_dir: Path, overwrite: bool) -> tuple[int, int]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    copied = 0
    skipped = 0
    with zipfile.ZipFile(zip_path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            name = Path(info.filename).name
            if name.startswith(".") or not name:
                continue
            target = dest_dir / name
            if target.exists() and not overwrite:
                skipped += 1
                continue
            with archive.open(info) as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            copied += 1
    return copied, skipped


def zip_problem(zip_path: Path) -> str | None:
    size = zip_path.stat().st_size
    if size < 1024:
        return f"文件过小（{size} 字节），像是空包或没下完。水属性正常压缩包大约 5 MB"
    if not zipfile.is_zipfile(zip_path):
        return "不是有效的 zip"
    with zipfile.ZipFile(zip_path) as archive:
        files = [info for info in archive.infolist() if not info.is_dir()]
        if not files:
            return "压缩包里没有文件"
    return None


def main() -> None:
    args = parse_args()
    src = args.src if args.src.is_absolute() else ROOT / args.src
    dst_root = args.dst if args.dst.is_absolute() else ROOT / args.dst
    zips = iter_zips(src)
    if not zips:
        print(f"未找到压缩包：{src}\\{{属性}}+{{加值}}.zip")
        print(f"支持的属性：{', '.join(ELEMENTS)}")
        raise SystemExit(1)

    overwrite = not args.no_overwrite
    total_copied = 0
    total_skipped = 0
    failed = 0
    for zip_path, element, plus in zips:
        dest_dir = dst_root / element if plus == 0 else dst_root / element / f"+{plus}"
        problem = zip_problem(zip_path)
        if problem:
            failed += 1
            print(f"{zip_path.name}  跳过：{problem}")
            continue
        copied, skipped = copy_zip(zip_path, dest_dir, overwrite)
        total_copied += copied
        total_skipped += skipped
        print(f"{zip_path.name} -> {dest_dir.relative_to(ROOT)}  复制 {copied}，跳过 {skipped}")

    print(f"完成。共复制 {total_copied} 个文件，跳过 {total_skipped} 个，失败 {failed} 个压缩包。")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
