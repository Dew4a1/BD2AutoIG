"""把十连裁切对照已标注样本，标出服装并统计有效 5 星。"""

from __future__ import annotations

from .collection import Costume, ELEMENT_LABELS, load_progress, scan_catalog


def catalog_map() -> dict[str, Costume]:
    return {costume.key: costume for costume in scan_catalog()}


def short_name(costume_id: str | None, catalog: dict[str, Costume] | None = None) -> str:
    if not costume_id:
        return "未识别"
    catalog = catalog or {}
    costume = catalog.get(costume_id)
    if costume is not None:
        if costume.costume_zh and costume.character_zh:
            return f"{costume.costume_zh} {costume.character_zh}"
        return f"{ELEMENT_LABELS.get(costume.element, costume.element)}{costume.character}_{costume.index}"
    if ":" in costume_id:
        element, rest = costume_id.split(":", 1)
        return f"{ELEMENT_LABELS.get(element, element)}{rest}"
    return costume_id


def format_hits(costume_ids: list[str | None], catalog: dict[str, Costume] | None = None) -> str:
    parts = [
        f"{index}:{short_name(costume_id, catalog)}"
        for index, costume_id in enumerate(costume_ids, start=1)
    ]
    return "  ".join(parts)


def unknown_slots(costume_ids: list[str | None]) -> list[int]:
    return [index + 1 for index, costume_id in enumerate(costume_ids) if not costume_id]


def effective_5star(
    costume_ids: list[str | None],
    catalog: dict[str, Costume] | None = None,
    progress: dict[str, int] | None = None,
) -> int:
    catalog = catalog or catalog_map()
    progress = progress if progress is not None else load_progress()
    count = 0
    for costume_id in costume_ids:
        if not costume_id:
            continue
        costume = catalog.get(costume_id)
        if costume is None or costume.stars != 5 or not costume.in_unlimited_pool:
            continue
        if progress.get(costume.key) == 5:
            continue
        count += 1
    return count
