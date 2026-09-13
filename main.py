"""棕色尘埃2 无限泡影。"""

from pathlib import Path
import os
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def _ensure_qt() -> None:
    if getattr(sys, "frozen", False):
        return
    try:
        from PySide6 import QtCore  # noqa: F401
        return
    except ImportError:
        venv_python = ROOT / ".venv" / "Scripts" / "python.exe"
        if venv_python.exists() and Path(sys.executable).resolve() != venv_python.resolve():
            os.execv(str(venv_python), [str(venv_python), *sys.argv])
        raise SystemExit(
            "无法加载 PySide6。请在 gacha_reroll 目录执行：\n"
            "  python -m venv .venv\n"
            "  .venv\\Scripts\\python.exe -m pip install -r requirements.txt\n"
            "  .venv\\Scripts\\python.exe main.py"
        )


_ensure_qt()

from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication

from app import VERSION
from app.paths import LOGO_PATH, ensure_runtime_files
from app.ui import MainWindow, apply_dark_theme


def _apply_app_icon(app: QApplication, window: MainWindow) -> None:
    if not LOGO_PATH.exists():
        return
    icon = QIcon(str(LOGO_PATH))
    app.setWindowIcon(icon)
    window.setWindowIcon(icon)


def main() -> None:
    ensure_runtime_files()
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("InfiniteBubble.GachaReroll")
    app = QApplication(sys.argv)
    app.setApplicationName("无限泡影")
    app.setApplicationVersion(VERSION)
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    apply_dark_theme(app)
    window = MainWindow()
    _apply_app_icon(app, window)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
