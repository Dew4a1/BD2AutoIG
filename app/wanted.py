"""常驻服装的 wanted 状态，以及十连是否符合预期。"""

from __future__ import annotations

from pathlib import Path

from .collection import Costume, load_collection, load_progress
from .jsonutil import read_json, write_json
from .paths import DATA_DIR, WANTED_PATH

WANT_STAR = "star"
WANT_ACCEPT = "accept"
WANT_REJECT = "reject"
WANT_LABELS = {
    WANT_STAR: "⭐",
    WANT_ACCEPT: "⭕",
    WANT_REJECT: "❌",
}


def default_wanted(costume: Costume) -> str:
    return WANT_REJECT


def load_wanted(path: Path | None = None) -> dict[str, str]:
    target = path or WANTED_PATH
    raw = read_json(target, default={})
    if not isinstance(raw, dict):
        return {}
    mapping = raw.get("wanted", raw)
    if not isinstance(mapping, dict):
        return {}
    allowed = {WANT_STAR, WANT_ACCEPT, WANT_REJECT}
    return {
        str(key): str(value)
        for key, value in mapping.items()
        if str(value) in allowed
    }


def save_wanted(mapping: dict[str, str], path: Path | None = None) -> None:
    target = path or WANTED_PATH
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    write_json(target, {"wanted": dict(sorted(mapping.items()))})


def resolve_wanted(costume: Costume, mapping: dict[str, str] | None = None) -> str:
    if costume.stars < 5:
        return WANT_REJECT
    mapping = mapping if mapping is not None else load_wanted()
    return mapping.get(costume.key) or default_wanted(costume)


def set_wanted(mapping: dict[str, str], costume: Costume, status: str) -> dict[str, str]:
    return set_wanted_many(mapping, [costume], status)


def set_wanted_many(
    mapping: dict[str, str],
    costumes: list[Costume],
    status: str,
) -> dict[str, str]:
    if status not in WANT_LABELS:
        raise ValueError(status)
    updated = dict(mapping)
    for costume in costumes:
        updated[costume.key] = status
    save_wanted(updated)
    return updated


def resident_costumes() -> list[Costume]:
    return [item for item in load_collection() if item.in_unlimited_pool]


def count_wanted(
    costume_ids: list[str | None],
    catalog: dict[str, Costume],
    mapping: dict[str, str] | None = None,
    progress: dict[str, int] | None = None,
) -> tuple[int, int, int]:
    mapping = mapping if mapping is not None else load_wanted()
    progress = progress if progress is not None else load_progress()
    star = accept = reject = 0
    for costume_id in costume_ids:
        if not costume_id:
            continue
        costume = catalog.get(costume_id)
        if costume is None or not costume.in_unlimited_pool or costume.stars < 5:
            continue
        costume.plus = progress.get(costume.key)
        status = resolve_wanted(costume, mapping)
        if status == WANT_STAR:
            star += 1
        elif status == WANT_ACCEPT:
            accept += 1
        else:
            reject += 1
    return star, accept, reject


def has_expected_rule(cfg: dict) -> bool:
    return any(
        cfg.get(key, False)
        for key in ("want_any_enabled", "want_ok_enabled", "want_star_enabled")
    )


def meets_expected(star: int, accept: int, reject: int, cfg: dict) -> bool:
    total = star + accept + reject
    okay = star + accept
    if cfg.get("want_any_enabled") and total >= int(cfg.get("want_any_min", 6)):
        return True
    if cfg.get("want_ok_enabled") and okay >= int(cfg.get("want_ok_min", 4)):
        return True
    if (
        cfg.get("want_star_enabled")
        and star >= int(cfg.get("want_star_min", 1))
        and okay >= int(cfg.get("want_star_ok_min", 2))
    ):
        return True
    return False


def format_wanted_counts(star: int, accept: int, reject: int) -> str:
    return f"⭐{star}  ⭕{accept}  ❌{reject}"
