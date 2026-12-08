"""棕色尘埃2 无限泡影。"""

from datetime import datetime
from pathlib import Path
import faulthandler
import os
import sys
import threading
import traceback

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
_CRASH_LOG = None


def _write_crash(title: str, exc_type, exc, tb) -> None:
    if _CRASH_LOG is None:
        return
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _CRASH_LOG.write(f"\n[{stamp}] {title}\n")
    traceback.print_exception(exc_type, exc, tb, file=_CRASH_LOG)
    _CRASH_LOG.flush()


def install_crash_log() -> None:
    """把未捕获异常和原生崩溃追加到程序目录的 crash.log。"""
    global _CRASH_LOG
    if getattr(sys, "frozen", False):
        path = Path(sys.executable).resolve().parent / "crash.log"
    else:
        path = ROOT / "crash.log"
    _CRASH_LOG = path.open("a", encoding="utf-8")
    faulthandler.enable(_CRASH_LOG, all_threads=True)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _CRASH_LOG.write(f"\n[{stamp}] 启动\n")
    _CRASH_LOG.flush()

    def excepthook(exc_type, exc, tb) -> None:
        _write_crash("未捕获异常", exc_type, exc, tb)
        sys.__excepthook__(exc_type, exc, tb)

    def thread_hook(args) -> None:
        _write_crash("线程异常", args.exc_type, args.exc_value, args.exc_traceback)

    sys.excepthook = excepthook
    threading.excepthook = thread_hook


install_crash_log()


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
from app.stats import flush_stats, install_exit_flush
from app.ui import MainWindow, apply_dark_theme


def _apply_app_icon(app: QApplication, window: MainWindow) -> None:
    if not LOGO_PATH.exists():
        return
    icon = QIcon(str(LOGO_PATH))
    app.setWindowIcon(icon)
    window.setWindowIcon(icon)


def main() -> None:
    try:
        _run()
    except Exception:
        _write_crash("启动失败", *sys.exc_info())
        raise


def _run() -> None:
    ensure_runtime_files()
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("InfiniteBubble.GachaReroll")
    install_exit_flush()
    app = QApplication(sys.argv)
    app.aboutToQuit.connect(flush_stats)
    app.commitDataRequest.connect(lambda *_args: flush_stats())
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
