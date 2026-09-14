"""把助手打成 Windows 目录版 exe。

运行（在 gacha_reroll 目录）：
  .venv\\Scripts\\python.exe pack.py

产物在 dist/BD2AutoIG/，把整个文件夹拷走即可，不要只拿 exe。
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from app import VERSION

ROOT = Path(__file__).resolve().parent
APP_NAME = "BD2AutoIG"
DIST_DIR = ROOT / "dist" / APP_NAME

SKIP_DIR_NAMES = {
    "3star",
    "4star",
    "last_round",
    "duplicates",
    "crop_trial",
    "icons",
    "overlays",
    "__pycache__",
}
SKIP_FILE_SUFFIXES = {".zip", ".html"}
SKIP_FILE_NAMES = {
    "wanted.json",
    "collection.json",
    "gacha_stats.json",
    "cn.txt",
    "costume_sources.json",
    "costume_stars.json",
    "merges.json",
    "+0.png",
    "void.png",
}


def _python() -> Path:
    venv = ROOT / ".venv" / "Scripts" / "python.exe"
    return venv if venv.exists() else Path(sys.executable)


def _should_skip(path: Path, root: Path) -> bool:
    relative = path.relative_to(root)
    if any(part in SKIP_DIR_NAMES for part in relative.parts):
        return True
    if path.name in SKIP_FILE_NAMES:
        return True
    if path.suffix.lower() in SKIP_FILE_SUFFIXES:
        return True
    if path.parent.name == "raw" and path.name.startswith("20") and path.suffix.lower() == ".png":
        return True
    if (
        len(relative.parts) >= 3
        and relative.parts[0] == "avatars"
        and relative.parts[2] in {"+0", "+1", "+2", "+3", "+4", "+5"}
    ):
        return True
    return False


def copy_bundle_data(dest: Path) -> None:
    src = ROOT / "data"
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for path in src.rglob("*"):
        if not path.is_file() or _should_skip(path, src):
            continue
        target = dest / path.relative_to(src)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


_PYSIDE_KEEP_FILES = {
    "Qt6Core.dll",
    "Qt6Gui.dll",
    "Qt6Widgets.dll",
    "QtCore.pyd",
    "QtGui.pyd",
    "QtWidgets.pyd",
    "pyside6.abi3.dll",
    "opengl32sw.dll",
}
_PYSIDE_KEEP_PLUGINS = {
    Path("plugins") / "platforms" / "qwindows.dll",
    Path("plugins") / "imageformats" / "qgif.dll",
    Path("plugins") / "imageformats" / "qico.dll",
    Path("plugins") / "imageformats" / "qjpeg.dll",
    Path("plugins") / "styles" / "qmodernwindowsstyle.dll",
}
_PYSIDE_KEEP_SUFFIXES = {".py"}
_PYSIDE_KEEP_DLL_PREFIXES = (
    "msvcp140",
    "vcruntime140",
    "concrt140",
    "vcamp140",
    "vccorlib140",
    "vcomp140",
)


def slim_pyside(internal: Path) -> None:
    """只留 Widgets 界面用到的 Qt，去掉 QML / Designer / 翻译等。"""
    root = internal / "PySide6"
    if not root.exists():
        return
    keep = {root / name for name in _PYSIDE_KEEP_FILES}
    keep.update(root / relative for relative in _PYSIDE_KEEP_PLUGINS)
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if path in keep:
            continue
        if path.suffix.lower() in _PYSIDE_KEEP_SUFFIXES:
            continue
        if path.suffix.lower() == ".dll" and path.name.lower().startswith(_PYSIDE_KEEP_DLL_PREFIXES):
            continue
        path.unlink()
    for path in sorted(root.rglob("*"), reverse=True):
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()


def copy_runtime_dlls(internal: Path) -> None:
    """Anaconda 的 _ctypes 依赖 Library/bin/ffi.dll，PyInstaller 经常漏收。"""
    internal.mkdir(parents=True, exist_ok=True)
    names = ("ffi.dll", "ffi-8.dll", "ffi-7.dll", "libffi-8.dll", "libffi-7.dll")
    search = [
        Path(sys.base_prefix) / "Library" / "bin",
        Path(sys.base_prefix) / "DLLs",
        Path(sys.base_prefix),
    ]
    for name in names:
        target = internal / name
        if target.exists():
            continue
        for folder in search:
            src = folder / name
            if src.exists():
                shutil.copy2(src, target)
                break


def version_tuple(version: str) -> tuple[int, int, int, int]:
    parts = [int(item) for item in version.split(".") if item.isdigit()]
    while len(parts) < 4:
        parts.append(0)
    return (parts[0], parts[1], parts[2], parts[3])


def write_version_file(path: Path, version: str) -> None:
    major, minor, patch, build = version_tuple(version)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(
            [
                "VSVersionInfo(",
                "  ffi=FixedFileInfo(",
                f"    filevers=({major}, {minor}, {patch}, {build}),",
                f"    prodvers=({major}, {minor}, {patch}, {build}),",
                "    mask=0x3F,",
                "    flags=0x0,",
                "    OS=0x40004,",
                "    fileType=0x1,",
                "    subtype=0x0,",
                "    date=(0, 0),",
                "  ),",
                "  kids=[",
                "    StringFileInfo([",
                "      StringTable(",
                "        '080404B0',",
                "        [",
                "          StringStruct('FileDescription', 'BD2AutoIG'),",
                f"          StringStruct('FileVersion', '{version}'),",
                "          StringStruct('InternalName', 'BD2AutoIG'),",
                "          StringStruct('OriginalFilename', 'BD2AutoIG.exe'),",
                "          StringStruct('ProductName', 'BD2AutoIG'),",
                f"          StringStruct('ProductVersion', '{version}'),",
                "        ],",
                "      )",
                "    ]),",
                "    VarFileInfo([VarStruct('Translation', [0x0804, 1200])]),",
                "  ],",
                ")",
                "",
            ]
        ),
        encoding="utf-8",
    )


def ensure_pyinstaller(python: Path) -> None:
    check = subprocess.run(
        [str(python), "-c", "import PyInstaller"],
        check=False,
        capture_output=True,
        text=True,
    )
    if check.returncode == 0:
        return
    subprocess.check_call([str(python), "-m", "pip", "install", "pyinstaller>=6.0"])


def build() -> None:
    python = _python()
    ensure_pyinstaller(python)
    example = ROOT / "config.example.json"
    version_file = ROOT / "build" / "file_version.txt"
    write_version_file(version_file, VERSION)

    cmd = [
        str(python),
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onedir",
        "--name",
        APP_NAME,
        "--paths",
        str(ROOT),
        "--hidden-import",
        "PySide6.QtCore",
        "--hidden-import",
        "PySide6.QtGui",
        "--hidden-import",
        "PySide6.QtWidgets",
        "--collect-submodules",
        "app",
        "--version-file",
        str(version_file),
    ]
    logo = ROOT / "data" / "logo.png"
    if logo.exists():
        cmd.extend(["--icon", str(logo)])
    cmd.append(str(ROOT / "main.py"))
    subprocess.check_call(cmd, cwd=str(ROOT))

    copy_runtime_dlls(DIST_DIR / "_internal")
    slim_pyside(DIST_DIR / "_internal")
    copy_bundle_data(DIST_DIR / "data")
    if example.exists():
        shutil.copy2(example, DIST_DIR / "config.json")
    leftover_example = DIST_DIR / "config.example.json"
    if leftover_example.exists():
        leftover_example.unlink()
    print(f"打包完成：{DIST_DIR}（v{VERSION}）")
    print("请把整个「BD2AutoIG」文件夹一起分发，并在没装 Python 的电脑上试一轮找窗、截图、识别。")


if __name__ == "__main__":
    build()
