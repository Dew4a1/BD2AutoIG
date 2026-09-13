"""应用内数据路径。打包成 exe 后，可写文件落在 exe 旁，只读资源从包装里拷出。"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def writable_root() -> Path:
    if _is_frozen():
        return Path(sys.executable).resolve().parent
    return _project_root()


def resource_root() -> Path:
    """开发时用仓库根；exe 只认自己旁边的 data/，不再从 _internal 再拷一份。"""
    if _is_frozen():
        return Path(sys.executable).resolve().parent
    return _project_root()


ROOT = writable_root()
RESOURCE_ROOT = resource_root()
DATA_DIR = ROOT / "data"
LOGO_PATH = DATA_DIR / "logo.png"
AVATARS_DIR = DATA_DIR / "avatars"
PLUS_DIR = DATA_DIR / "plus"
ELEMENTS_DIR = DATA_DIR / "elements"
SAMPLES_DIR = DATA_DIR / "samples"
COLLECTION_PATH = DATA_DIR / "collection.json"
WANTED_PATH = DATA_DIR / "wanted.json"
STATS_PATH = DATA_DIR / "gacha_stats.json"
COSTUMES_PATH = DATA_DIR / "costumes.json"
CALIBRATION_PATH = DATA_DIR / "calibration.json"
CONFIG_PATH = ROOT / "config.json"

_SEEDED_DIRS = ("avatars", "plus", "elements", "samples/raw")
_SEEDED_FILES = (
    "logo.png",
    "costumes.json",
    "calibration.json",
    "samples/labels.json",
    "samples/index.json",
    "sample_crop.json",
)


def _copy_missing(src: Path, dest: Path) -> None:
    if not src.exists():
        return
    if src.is_dir():
        dest.mkdir(parents=True, exist_ok=True)
        for child in src.iterdir():
            _copy_missing(child, dest / child.name)
        return
    if dest.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)


def _move_if_needed(src: Path, dest: Path) -> None:
    if not src.exists() or dest.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    src.rename(dest)


def migrate_legacy_data_layout() -> None:
    """旧版 data/icons、data/overlays/{plus,elements} 挪到现在的位置。"""
    _move_if_needed(DATA_DIR / "icons", AVATARS_DIR)
    overlays = DATA_DIR / "overlays"
    _move_if_needed(overlays / "plus", PLUS_DIR)
    _move_if_needed(overlays / "elements", ELEMENTS_DIR)
    if overlays.is_dir() and not any(overlays.iterdir()):
        overlays.rmdir()


def ensure_runtime_files() -> None:
    """exe 首次启动时，把包装里的图鉴和样本拷到 exe 旁边。已有文件不覆盖。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    from .config import migrate_legacy_calibration

    migrate_legacy_data_layout()
    migrate_legacy_calibration()
    bundled = RESOURCE_ROOT / "data"
    if bundled.exists() and bundled.resolve() != DATA_DIR.resolve():
        for relative in _SEEDED_DIRS:
            _copy_missing(bundled / relative, DATA_DIR / relative)
        for relative in _SEEDED_FILES:
            _copy_missing(bundled / Path(relative), DATA_DIR / Path(relative))
    example = ROOT / "config.example.json"
    if not CONFIG_PATH.exists() and example.exists():
        shutil.copy2(example, CONFIG_PATH)
