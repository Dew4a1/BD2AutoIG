"""跨次累计的抽抽乐统计。"""

from __future__ import annotations

import atexit
import sys
import threading
from pathlib import Path

from .collection import Costume
from .jsonutil import read_json, write_json
from .paths import DATA_DIR, STATS_PATH


_STATS_CACHE: dict | None = None
_PENDING_PULLS: int = 0
_LOCK = threading.RLock()
_EXIT_INSTALLED = False


def empty_stats() -> dict:
    return {
        "cycles": 0,
        "five_star_hits": {},
        "five_star_per_pull": [],
        "total_duration_sec": 0.0,
        "timed_cycles": 0,
    }


def load_stats(path: Path | None = None) -> dict:
    with _LOCK:
        global _STATS_CACHE, _PENDING_PULLS
        if path is None and _STATS_CACHE is not None:
            return _STATS_CACHE
        target = path or STATS_PATH
        raw = read_json(target, default=None)
        if not isinstance(raw, dict):
            stats = empty_stats()
        else:
            stats = empty_stats()
            stats["cycles"] = int(raw.get("cycles") or 0)
            hits = raw.get("five_star_hits") or {}
            if isinstance(hits, dict):
                stats["five_star_hits"] = {str(key): int(value) for key, value in hits.items()}
            pulls = raw.get("five_star_per_pull") or []
            if isinstance(pulls, list):
                stats["five_star_per_pull"] = [int(item) for item in pulls]
            stats["total_duration_sec"] = max(0.0, float(raw.get("total_duration_sec") or 0.0))
            stats["timed_cycles"] = max(0, int(raw.get("timed_cycles") or 0))
        if path is None:
            _STATS_CACHE = stats
            _PENDING_PULLS = 0
        return stats


def reset_stats(path: Path | None = None) -> dict:
    with _LOCK:
        global _STATS_CACHE, _PENDING_PULLS
        stats = empty_stats()
        save_stats(stats, path)
        if path is None:
            _STATS_CACHE = stats
            _PENDING_PULLS = 0
        return stats


def flush_stats() -> bool:
    """将尚未落盘的统计累计写入 gacha_stats.json。"""
    with _LOCK:
        return _flush_unlocked()


def flush_if_due(interval: int) -> bool:
    """待写入轮数已经达到间隔时立即落盘。间隔为 0 时不写。"""
    with _LOCK:
        if interval > 0 and _PENDING_PULLS >= interval:
            return _flush_unlocked()
        return False


def _flush_unlocked() -> bool:
    global _PENDING_PULLS
    if _STATS_CACHE is None or _PENDING_PULLS <= 0:
        return False
    save_stats(_STATS_CACHE)
    _PENDING_PULLS = 0
    return True


def install_exit_flush() -> None:
    """正常退出、关闭控制台、注销或关机时写出未落盘的统计。

    任务管理器「结束进程」这类强制终止不会通知程序，拦截不到。
    """
    global _EXIT_INSTALLED
    if _EXIT_INSTALLED:
        return
    _EXIT_INSTALLED = True
    atexit.register(flush_stats)
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    handler_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)

    def _on_console_ctrl(ctrl_type: int) -> bool:
        if ctrl_type in (0, 1, 2, 5, 6):
            try:
                flush_stats()
            except Exception:
                pass
        return False

    handler = handler_type(_on_console_ctrl)
    install_exit_flush._handler = handler
    ctypes.windll.kernel32.SetConsoleCtrlHandler(handler, True)


def save_stats(stats: dict, path: Path | None = None) -> None:
    target = path or STATS_PATH
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    write_json(target, stats)


def record_pull(
    costume_ids: list[str | None],
    catalog: dict[str, Costume],
    *,
    duration_sec: float | None = None,
    flush_interval: int = 100,
) -> dict:
    with _LOCK:
        global _PENDING_PULLS
        stats = load_stats()
        five = 0
        hits = stats["five_star_hits"]
        for costume_id in costume_ids:
            if not costume_id:
                continue
            costume = catalog.get(costume_id)
            if costume is None or costume.stars != 5:
                continue
            five += 1
            hits[costume_id] = int(hits.get(costume_id) or 0) + 1
        stats["cycles"] = int(stats.get("cycles") or 0) + 1
        stats["five_star_per_pull"].append(five)
        if duration_sec is not None and duration_sec >= 0:
            stats["total_duration_sec"] = float(stats.get("total_duration_sec") or 0.0) + float(duration_sec)
            stats["timed_cycles"] = int(stats.get("timed_cycles") or 0) + 1
        _PENDING_PULLS += 1
        if flush_interval > 0 and _PENDING_PULLS >= flush_interval:
            _flush_unlocked()
        return stats


def average_cycle_seconds(stats: dict | None = None) -> float | None:
    stats = stats or load_stats()
    timed = int(stats.get("timed_cycles") or 0)
    total = float(stats.get("total_duration_sec") or 0.0)
    if timed <= 0 or total <= 0:
        return None
    return total / timed


def five_star_histogram(stats: dict | None = None) -> dict[int, int]:
    stats = stats or load_stats()
    counts: dict[int, int] = {}
    for value in stats.get("five_star_per_pull") or []:
        counts[int(value)] = counts.get(int(value), 0) + 1
    return counts


PROBABILITY_START_CYCLE = 10


def running_probabilities(stats: dict | None = None) -> dict[int, list[float]]:
    stats = stats or load_stats()
    pulls = [int(item) for item in stats.get("five_star_per_pull") or []]
    if len(pulls) < PROBABILITY_START_CYCLE:
        return {}
    ceiling = max(pulls)
    series: dict[int, list[float]] = {key: [] for key in range(1, max(ceiling, 1) + 1)}
    seen = {key: 0 for key in series}
    for index, value in enumerate(pulls, start=1):
        if value in seen:
            seen[value] += 1
        if index < PROBABILITY_START_CYCLE:
            continue
        for key in series:
            series[key].append(seen[key] / index)
    return {key: values for key, values in series.items() if values}
