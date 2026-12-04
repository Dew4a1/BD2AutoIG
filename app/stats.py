"""跨次累计的抽抽乐统计。"""

from __future__ import annotations

from pathlib import Path

from .collection import Costume
from .jsonutil import read_json, write_json
from .paths import DATA_DIR, STATS_PATH


_STATS_CACHE: dict | None = None
_PENDING_PULLS: int = 0


def empty_stats() -> dict:
    return {
        "cycles": 0,
        "five_star_hits": {},
        "five_star_per_pull": [],
    }


def load_stats(path: Path | None = None) -> dict:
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
    if path is None:
        _STATS_CACHE = stats
        _PENDING_PULLS = 0
    return stats


def reset_stats(path: Path | None = None) -> dict:
    global _STATS_CACHE, _PENDING_PULLS
    stats = empty_stats()
    save_stats(stats, path)
    if path is None:
        _STATS_CACHE = stats
        _PENDING_PULLS = 0
    return stats


def flush_stats() -> bool:
    """将尚未落盘的统计累计写入 gacha_stats.json。"""
    global _PENDING_PULLS
    if _STATS_CACHE is None or _PENDING_PULLS <= 0:
        return False
    save_stats(_STATS_CACHE)
    _PENDING_PULLS = 0
    return True


def save_stats(stats: dict, path: Path | None = None) -> None:
    target = path or STATS_PATH
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    write_json(target, stats)


def record_pull(
    costume_ids: list[str | None],
    catalog: dict[str, Costume],
    *,
    flush_interval: int = 100,
) -> dict:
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
    _PENDING_PULLS += 1
    if flush_interval > 0 and _PENDING_PULLS >= flush_interval:
        flush_stats()
    return stats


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
