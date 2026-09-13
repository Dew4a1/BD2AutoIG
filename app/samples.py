"""从十连结果格子保存卡面样本。图鉴图标和抽取卡面不同，不能混用。"""

from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter
from PySide6.QtGui import QImage, QPixmap

from .collection import scan_catalog
from .jsonutil import read_json, write_json
from .paths import DATA_DIR, SAMPLES_DIR

RAW_DIR = SAMPLES_DIR / "raw"
LAST_ROUND_DIR = SAMPLES_DIR / "last_round"
INDEX_PATH = SAMPLES_DIR / "index.json"
LABELS_PATH = SAMPLES_DIR / "labels.json"
CROP_PATH = DATA_DIR / "sample_crop.json"
ALGO = "phash_crop_v5"
_PHASH_SURE = 10
_PHASH_RELAX = 14
_PHASH_COLOR = 16
_PHASH_HUE = 18
_EDGE_RELAX = 12
_SPARKLE_EDGE = 14
_HIST_PHASH = 0.55
_HIST_EDGE = 0.50
_HIST_TIGHT = 0.25
_HIST_BINS = 5
_HUE_BINS = 12
_HUE_RESCUE = 0.55
_PHASH_EDGE_MAX = 18
_CLEAR_PHASH_GAP = 4
_CLEAR_EDGE_GAP = 8
_DEFAULT_CROP = {"left": 0.4, "right": 0.4, "up": 0.235, "down": 0.135}
_FULL_SLOT_ASPECT = 3.0
_FACE_HEIGHT = 64
_CROP: dict[str, float] | None = None


def ensure_dirs() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    LAST_ROUND_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    migrate_raw_to_crop_files()


def load_index(path: Path | None = None) -> dict:
    target = path or INDEX_PATH
    raw = read_json(target, default={})
    if not isinstance(raw, dict):
        return {"samples": []}
    samples = raw.get("samples")
    if not isinstance(samples, list):
        samples = []
    return {"samples": samples}


def save_index(index: dict, path: Path | None = None) -> None:
    ensure_dirs()
    target = path or INDEX_PATH
    write_json(target, index, compact=True)


def load_labels(path: Path | None = None) -> dict[str, str]:
    """文件名或 raw/文件名 -> 服装 key，例如 water:Justia_1。"""
    target = path or LABELS_PATH
    raw = read_json(target, default={})
    if not isinstance(raw, dict):
        return {}
    labels: dict[str, str] = {}
    for key, value in raw.items():
        if not key or value is None or str(key).startswith("_"):
            continue
        labels[str(key).replace("\\", "/")] = str(value).strip()
    return labels


def apply_labels(index: dict) -> int:
    labels = load_labels()
    if not labels:
        return 0
    changed = 0
    for record in index.get("samples") or []:
        if not isinstance(record, dict):
            continue
        relative = str(record.get("file") or "").replace("\\", "/")
        name = Path(relative).name
        costume_id = labels.get(name) or labels.get(relative) or labels.get(f"raw/{name}")
        if not costume_id:
            continue
        if record.get("costume_id") != costume_id:
            record["costume_id"] = costume_id
            changed += 1
    if changed:
        save_index(index)
    return changed


def sync_labeled_samples(index: dict | None = None) -> int:
    """补上 raw 里已标注但索引没有的图，并丢掉指向不存在文件的记录。"""
    data = index if index is not None else load_index()
    records = [item for item in data.get("samples") or [] if isinstance(item, dict)]
    kept: list[dict] = []
    dropped = 0
    for record in records:
        relative = str(record.get("file") or "").replace("\\", "/")
        if relative and (SAMPLES_DIR / relative).exists():
            kept.append(record)
        else:
            dropped += 1
    data["samples"] = kept
    existing = {Path(str(item.get("file") or "")).name for item in kept}
    added = 0
    for name, costume_id in load_labels().items():
        filename = Path(str(name)).name
        if not filename.lower().endswith(".png") or filename in existing:
            continue
        path = RAW_DIR / filename
        if not path.exists():
            continue
        try:
            image = Image.open(path).convert("RGB")
            feat = _features_stored(image)
        except (ValueError, OSError):
            continue
        kept.append(
            {
                "file": f"raw/{filename}",
                "hash": feat["hash"],
                "edge": feat["edge"],
                "hist": feat["hist"],
                "hue": feat["hue"],
                "algo": ALGO,
                "width": image.size[0],
                "height": image.size[1],
                "saved_at": datetime.now().isoformat(timespec="seconds"),
                "costume_id": costume_id,
            }
        )
        existing.add(filename)
        added += 1
    data["samples"] = kept
    labeled = apply_labels(data)
    renamed = rename_labeled_samples(data)
    changed = dropped + added + labeled + renamed
    if dropped or added:
        save_index(data)
    return changed


def _costume_stem(costume_id: str) -> str:
    return costume_id.split(":", 1)[-1]


def _sample_name_stems() -> dict[str, str]:
    stems: dict[str, str] = {}
    for costume in scan_catalog():
        stem = costume.file_stem()
        stems[costume.key] = stem
        stems[costume.id] = stem
    return stems


def _sample_name_stem(costume_id: str, stems: dict[str, str] | None = None) -> str:
    mapping = stems if stems is not None else _sample_name_stems()
    return mapping.get(costume_id) or mapping.get(_costume_stem(costume_id)) or _costume_stem(costume_id)


def rename_labeled_samples(index: dict | None = None) -> int:
    """把已标注样本改成 角色英文_服装英文_序号.png，例如 Glacia_Alice_1.png。"""
    data = index if index is not None else load_index()
    records = [item for item in data.get("samples") or [] if isinstance(item, dict)]
    stems = _sample_name_stems()
    groups: dict[str, list[dict]] = {}
    for record in records:
        costume_id = str(record.get("costume_id") or "")
        if not costume_id:
            continue
        groups.setdefault(costume_id, []).append(record)
    planned: list[tuple[dict, Path, Path]] = []
    for costume_id, items in groups.items():
        stem = _sample_name_stem(costume_id, stems)
        items.sort(key=lambda item: (str(item.get("saved_at") or ""), str(item.get("file") or "")))
        for seq, record in enumerate(items, start=1):
            src_rel = str(record.get("file") or "").replace("\\", "/")
            src = SAMPLES_DIR / src_rel
            dest_name = f"{stem}_{seq}.png"
            dest_rel = f"raw/{dest_name}"
            if src_rel.replace("\\", "/") == dest_rel and src.exists():
                continue
            planned.append((record, src, SAMPLES_DIR / dest_rel))
    if not planned:
        return 0

    temps: list[tuple[dict, Path, Path]] = []
    for record, src, dest in planned:
        if not src.exists():
            continue
        temp = src.with_name(f".renaming_{src.stem}{src.suffix}")
        src.rename(temp)
        temps.append((record, temp, dest))
    renamed = 0
    old_to_new: dict[str, str] = {}
    for record, temp, dest in temps:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            dest = dest.with_name(f"{dest.stem}_dup{dest.suffix}")
        temp.rename(dest)
        old_rel = str(record.get("file") or "").replace("\\", "/")
        new_rel = f"raw/{dest.name}"
        old_to_new[old_rel] = new_rel
        old_to_new[Path(old_rel).name] = dest.name
        record["file"] = new_rel
        renamed += 1
    if renamed:
        save_index(data)
        _rewrite_labels_from_index(data)
    return renamed


def _rewrite_labels_from_index(index: dict) -> None:
    labels = {
        Path(str(record.get("file") or "")).name: str(record["costume_id"])
        for record in index.get("samples") or []
        if isinstance(record, dict) and record.get("costume_id") and record.get("file")
    }
    ensure_dirs()
    write_json(LABELS_PATH, dict(sorted(labels.items())))


def sample_count(index: dict | None = None) -> int:
    data = index if index is not None else load_index()
    return len(data.get("samples") or [])


def fingerprint(pixmap: QPixmap, nudge_x: float = 0.0, nudge_y: float = 0.0) -> dict | None:
    image = _to_pil(pixmap)
    if image is None:
        return None
    try:
        if nudge_x or nudge_y:
            return _features(image, nudge_x=nudge_x, nudge_y=nudge_y)
        return _features_stored(image)
    except (ValueError, OSError):
        return None


def hamming(left: str, right: str) -> int:
    if not left or not right or len(left) != len(right):
        return 64
    return (int(left, 16) ^ int(right, 16)).bit_count()


def features_similar(left: dict, right: dict, *, strict: bool = False) -> bool:
    """结构相近且立绘颜色也近，才当成同一件衣服。避免只放宽 pHash 把不同卡并掉。"""
    phash, edge, hist = feature_distance(left, right)
    if phash <= _PHASH_SURE and edge <= _PHASH_EDGE_MAX:
        return True
    if phash <= _PHASH_RELAX and edge <= _PHASH_EDGE_MAX and hist < _HIST_PHASH:
        return True
    if phash <= _PHASH_COLOR and hist < _HIST_TIGHT:
        return True
    if edge <= _EDGE_RELAX and hist < _HIST_EDGE:
        return True
    if edge <= _PHASH_EDGE_MAX and hist < _HIST_TIGHT:
        return True
    if not strict and phash <= _PHASH_COLOR and edge <= _SPARKLE_EDGE and hist < _HIST_PHASH:
        return True
    hue = _hist_l1(left.get("hue"), right.get("hue"))
    if phash <= _PHASH_HUE and edge <= _PHASH_EDGE_MAX and hue < _HUE_RESCUE:
        return True
    return False


def _unique_or_clear_winner(feat: dict, matches: list[dict]) -> str | None:
    """只命中一件，或最近的一件明显更近时，才认定。避免同一角色两套衣服互相卡住。"""
    best_by_id: dict[str, dict] = {}
    for record in matches:
        costume_id = str(record.get("costume_id") or "")
        if not costume_id:
            continue
        current = best_by_id.get(costume_id)
        if current is None or feature_distance(feat, record) < feature_distance(feat, current):
            best_by_id[costume_id] = record
    if not best_by_id:
        return None
    if len(best_by_id) == 1:
        return next(iter(best_by_id))
    ranked = sorted(best_by_id.values(), key=lambda record: feature_distance(feat, record))
    best_dist = feature_distance(feat, ranked[0])
    second_dist = feature_distance(feat, ranked[1])
    if second_dist[0] - best_dist[0] >= _CLEAR_PHASH_GAP:
        return str(ranked[0]["costume_id"])
    if best_dist[0] <= _PHASH_SURE and second_dist[1] - best_dist[1] >= _CLEAR_EDGE_GAP:
        return str(ranked[0]["costume_id"])
    return None


def records_mergeable(left: dict, right: dict) -> bool:
    """已标注和未标注之间只用严规则，避免把没见过的卡并进别的服装。"""
    left_id = left.get("costume_id") or None
    right_id = right.get("costume_id") or None
    if left_id and right_id:
        return False
    if (left_id and not right_id) or (right_id and not left_id):
        return features_similar(left, right, strict=True)
    return features_similar(left, right, strict=False)


def feature_distance(left: dict, right: dict) -> tuple[int, int, float]:
    return (
        hamming(str(left.get("hash") or ""), str(right.get("hash") or "")),
        hamming(str(left.get("edge") or ""), str(right.get("edge") or "")),
        _hist_l1(left.get("hist"), right.get("hist")),
    )


def save_last_round(
    crops: list[QPixmap],
    costume_ids: list[str | None],
    debug: list[dict] | None = None,
    capture: QPixmap | None = None,
) -> Path:
    """覆盖保存最近一次十连裁切，方便核对误识别。"""
    ensure_dirs()
    for old in LAST_ROUND_DIR.glob("*"):
        if old.is_file():
            old.unlink()
    rows: list[dict] = []
    for index, crop in enumerate(crops):
        costume_id = costume_ids[index] if index < len(costume_ids) else None
        tag = (costume_id or "unknown").replace(":", "-")
        name = f"s{index + 1:02d}_{tag}.png"
        if not crop.isNull():
            crop.save(str(LAST_ROUND_DIR / name), "PNG")
        info = {"slot": index + 1, "file": name, "costume_id": costume_id}
        if debug and index < len(debug):
            info.update(debug[index])
            info["costume_id"] = costume_id
        rows.append(info)
    if capture is not None and not capture.isNull():
        capture.save(str(LAST_ROUND_DIR / "capture.png"), "PNG")
    payload = {
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "slots": rows,
    }
    write_json(LAST_ROUND_DIR / "meta.json", payload)
    return LAST_ROUND_DIR


class SampleLibrary:
    def __init__(self) -> None:
        ensure_dirs()
        self.index = load_index()
        self.removed_on_load = compact_index(self.index)
        sync_labeled_samples(self.index)
        self._features = [
            item
            for item in self.index.get("samples") or []
            if item.get("hash")
        ]

    @property
    def count(self) -> int:
        return len(self._features)

    @property
    def labeled_count(self) -> int:
        return sum(1 for item in self._features if item.get("costume_id"))

    def reload_labels(self) -> int:
        changed = sync_labeled_samples(self.index)
        self._features = [
            item
            for item in self.index.get("samples") or []
            if item.get("hash")
        ]
        return changed

    def identify_crop(self, crop: QPixmap) -> str | None:
        costume_id, _debug = self.identify_crop_debug(crop)
        return costume_id

    def identify_crop_debug(self, crop: QPixmap) -> tuple[str | None, dict]:
        empty: dict = {"costume_id": None, "best": None, "phash": None, "edge": None, "hist": None}
        if crop.isNull() or crop.width() < 12 or crop.height() < 24:
            return None, empty
        feat = fingerprint(crop)
        if feat is None:
            return None, empty
        return self._match_labeled(feat)

    def _match_labeled(self, feat: dict) -> tuple[str | None, dict]:
        debug: dict = {"costume_id": None, "best": None, "phash": None, "edge": None, "hist": None}
        labeled = [record for record in self._features if record.get("costume_id")]
        if not labeled:
            return None, debug
        ranked = sorted(
            labeled,
            key=lambda record: feature_distance(feat, record),
        )
        best = ranked[0]
        phash, edge, hist = feature_distance(feat, best)
        debug.update(
            {
                "best": str(best["costume_id"]),
                "file": best.get("file"),
                "phash": phash,
                "edge": edge,
                "hist": round(hist, 4),
                "hue": round(_hist_l1(feat.get("hue"), best.get("hue")), 4),
                "strict": features_similar(feat, best, strict=True),
                "loose": features_similar(feat, best, strict=False),
            }
        )
        strict_matches = [
            record
            for record in labeled
            if features_similar(feat, record, strict=True)
        ]
        winner = _unique_or_clear_winner(feat, strict_matches)
        if winner is None:
            loose_matches = [
                record
                for record in labeled
                if features_similar(feat, record, strict=False)
            ]
            winner = _unique_or_clear_winner(feat, loose_matches)
            matches = loose_matches
        else:
            matches = strict_matches
        names = {str(record["costume_id"]) for record in matches}
        debug["match_count"] = len(names)
        debug["candidates"] = sorted(names)
        if winner is None:
            debug["costume_id"] = None
            return None, debug
        debug["costume_id"] = winner
        return winner, debug

    def identify_crops(self, crops: list[QPixmap]) -> list[str | None]:
        return [self.identify_crop(crop) for crop in crops]

    def identify_crops_debug(self, crops: list[QPixmap]) -> tuple[list[str | None], list[dict]]:
        ids: list[str | None] = []
        debug: list[dict] = []
        for crop in crops:
            costume_id, info = self.identify_crop_debug(crop)
            ids.append(costume_id)
            debug.append(info)
        return ids, debug

    def ingest(
        self,
        crops: list[QPixmap],
        round_index: int,
        capture_size: tuple[int, int],
        slots: list[int] | None = None,
    ) -> tuple[int, int]:
        added = 0
        archived = 0
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        for index, crop in enumerate(crops):
            slot = slots[index] if slots and index < len(slots) else index + 1
            if crop.isNull() or crop.width() < 12 or crop.height() < 24:
                continue
            image = _to_pil(crop)
            if image is None:
                continue
            stored = _crop_sample(image) if _is_full_slot(image) else image
            feat = _features_stored(stored)
            match = self._find_duplicate(feat)
            if match is not None:
                archived += 1
                continue
            name = f"{stamp}_r{round_index:03d}_s{slot:02d}_{feat['hash'][:8]}.png"
            path = RAW_DIR / name
            try:
                stored.save(path, "PNG")
            except OSError:
                continue
            record = {
                "file": f"raw/{name}",
                "hash": feat["hash"],
                "edge": feat["edge"],
                "hist": feat["hist"],
                "hue": feat["hue"],
                "algo": ALGO,
                "slot": slot,
                "round": round_index,
                "width": stored.size[0],
                "height": stored.size[1],
                "capture": list(capture_size),
                "saved_at": datetime.now().isoformat(timespec="seconds"),
                "costume_id": None,
            }
            self.index.setdefault("samples", []).append(record)
            self._features.append(record)
            added += 1
        if added:
            save_index(self.index)
        return added, archived

    def _find_duplicate(self, feat: dict) -> dict | None:
        matches = [existing for existing in self._features if records_mergeable(feat, existing)]
        if not matches:
            return None
        labeled = [item for item in matches if item.get("costume_id")]
        winner_id = _unique_or_clear_winner(feat, labeled) if labeled else None
        if winner_id:
            labeled = [item for item in labeled if str(item.get("costume_id")) == winner_id]
        pool = labeled or matches
        return min(pool, key=lambda item: feature_distance(feat, item))


def compact_index(index: dict) -> int:
    """按当前去重规则合并已有样本。"""
    records = [item for item in index.get("samples") or [] if isinstance(item, dict)]
    if not records:
        return 0
    if all(
        item.get("algo") == ALGO
        and item.get("hash")
        and item.get("edge")
        and item.get("hist")
        and item.get("hue")
        for item in records
    ):
        return 0

    entries: list[dict] = []
    for record in records:
        relative = str(record.get("file") or "")
        path = SAMPLES_DIR / relative
        if not path.exists():
            continue
        image = Image.open(path).convert("RGB")
        feat = _features_stored(image)
        _write_feat(record, feat)
        entries.append({"record": record, "path": path, "feat": feat})

    parent = list(range(len(entries)))

    def find(index_i: int) -> int:
        while parent[index_i] != index_i:
            parent[index_i] = parent[parent[index_i]]
            index_i = parent[index_i]
        return index_i

    for i in range(len(entries)):
        for j in range(i + 1, len(entries)):
            if records_mergeable(entries[i]["record"], entries[j]["record"]):
                a, b = find(i), find(j)
                if a != b:
                    parent[b] = a

    groups: dict[int, list[int]] = {}
    for i in range(len(entries)):
        groups.setdefault(find(i), []).append(i)

    kept: list[dict] = []
    removed = 0
    for members in groups.values():
        members.sort(key=lambda i: str(entries[i]["record"].get("saved_at") or ""))
        winner = entries[members[0]]
        if winner["record"].get("costume_id") is None:
            for index_i in members[1:]:
                labeled = entries[index_i]["record"].get("costume_id")
                if labeled:
                    winner["record"]["costume_id"] = labeled
                    break
        kept.append(winner["record"])
        for index_i in members[1:]:
            extra = entries[index_i]["path"]
            if extra.exists() and extra.resolve() != winner["path"].resolve():
                extra.unlink()
                removed += 1

    kept.sort(key=lambda item: str(item.get("saved_at") or ""))
    index["samples"] = kept
    save_index(index)
    return removed


def _write_feat(record: dict, feat: dict) -> None:
    record["hash"] = feat["hash"]
    record["edge"] = feat["edge"]
    record["hist"] = feat["hist"]
    record["hue"] = feat["hue"]
    record["algo"] = ALGO


def _hist_l1(left, right) -> float:
    if not isinstance(left, list) or not isinstance(right, list):
        return 1.0
    if len(left) != len(right) or not left:
        return 1.0
    return sum(abs(float(a) - float(b)) for a, b in zip(left, right))


def _to_pil(pixmap: QPixmap) -> Image.Image | None:
    if pixmap.isNull():
        return None
    image = pixmap.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
    if image.isNull():
        return None
    width, height = image.width(), image.height()
    stride = image.bytesPerLine()
    data = bytes(image.constBits())
    needed = stride * height
    if width < 1 or height < 1 or len(data) < needed:
        return None
    return Image.frombytes(
        "RGBA",
        (width, height),
        data[:needed],
        "raw",
        "RGBA",
        stride,
    ).convert("RGB")


def load_sample_crop() -> dict[str, float]:
    global _CROP
    if _CROP is not None:
        return _CROP
    raw = read_json(CROP_PATH, default={})
    crop = dict(_DEFAULT_CROP)
    if isinstance(raw, dict):
        for key in ("left", "right", "up", "down"):
            try:
                crop[key] = float(raw[key])
            except (KeyError, TypeError, ValueError):
                pass
    _CROP = crop
    return crop


def _is_full_slot(image: Image.Image) -> bool:
    width, height = image.size
    return width > 0 and height >= width * _FULL_SLOT_ASPECT


def _crop_sample(
    image: Image.Image,
    nudge_x: float = 0.0,
    nudge_y: float = 0.0,
) -> Image.Image:
    width, height = image.size
    crop = load_sample_crop()
    cx = width * (0.5 + nudge_x)
    cy = height * (0.5 + nudge_y)
    x0 = int(round(cx - crop["left"] * width))
    x1 = int(round(cx + crop["right"] * width))
    y0 = int(round(cy - crop["up"] * height))
    y1 = int(round(cy + crop["down"] * height))
    x0 = min(max(x0, 0), max(0, width - 1))
    y0 = min(max(y0, 0), max(0, height - 1))
    x1 = min(max(x1, x0 + 1), width)
    y1 = min(max(y1, y0 + 1), height)
    return image.crop((x0, y0, x1, y1))


def _normalize_face(image: Image.Image) -> Image.Image:
    face_w, face_h = image.size
    if face_w < 4 or face_h < 8:
        return image.resize((48, _FACE_HEIGHT), Image.Resampling.LANCZOS)
    target_w = max(8, round(face_w * _FACE_HEIGHT / face_h))
    return image.resize((target_w, _FACE_HEIGHT), Image.Resampling.LANCZOS)


def _sample_region(
    image: Image.Image,
    nudge_x: float = 0.0,
    nudge_y: float = 0.0,
) -> Image.Image:
    return _normalize_face(_crop_sample(image, nudge_x=nudge_x, nudge_y=nudge_y))


def migrate_raw_to_crop_files() -> int:
    """把 raw 里还是整张卡的样本裁成识别框，只改文件不改指纹算法。"""
    if not RAW_DIR.exists():
        return 0
    changed = 0
    for path in RAW_DIR.glob("*.png"):
        try:
            image = Image.open(path).convert("RGB")
        except OSError:
            continue
        if not _is_full_slot(image):
            continue
        try:
            _crop_sample(image).save(path, "PNG")
        except OSError:
            continue
        changed += 1
    return changed


def _features_stored(image: Image.Image) -> dict:
    if _is_full_slot(image):
        return _features(image)
    return _features_from_face(_normalize_face(image))


def _features(
    image: Image.Image,
    nudge_x: float = 0.0,
    nudge_y: float = 0.0,
) -> dict:
    face = _sample_region(image, nudge_x=nudge_x, nudge_y=nudge_y)
    return _features_from_face(face)


def _features_from_face(face: Image.Image) -> dict:
    gray = face.convert("L")
    blur = gray.filter(ImageFilter.GaussianBlur(2.2))
    highpass = ImageChops.subtract(gray, blur, scale=1, offset=128)
    return {
        "hash": _phash(face),
        "edge": _dhash(highpass),
        "hist": _color_hist(face),
        "hue": _hue_hist(face),
    }


def _phash(image: Image.Image, hash_size: int = 8, freq_size: int = 32) -> str:
    gray = image.convert("L").resize((freq_size, freq_size), Image.Resampling.LANCZOS)
    pixels = list(gray.getdata())
    rows = [
        [float(pixels[y * freq_size + x]) for x in range(freq_size)]
        for y in range(freq_size)
    ]
    dct_rows = [_dct(row) for row in rows]
    dct_cols = [_dct([dct_rows[y][x] for y in range(freq_size)]) for x in range(freq_size)]
    low = [dct_cols[x][y] for y in range(hash_size) for x in range(hash_size)]
    median = sorted(low[1:])[len(low[1:]) // 2]
    bits = 0
    for value in low:
        bits = (bits << 1) | int(value > median)
    return f"{bits:016x}"


def _dhash(image: Image.Image, width: int = 9, height: int = 8) -> str:
    gray = image.convert("L").resize((width, height), Image.Resampling.LANCZOS)
    pixels = list(gray.getdata())
    bits = 0
    for y in range(height):
        row = y * width
        for x in range(width - 1):
            bits = (bits << 1) | int(pixels[row + x] > pixels[row + x + 1])
    return f"{bits:016x}"


def _color_hist(image: Image.Image) -> list[float]:
    pixels = list(image.convert("RGB").getdata())
    size = _HIST_BINS ** 3
    counts = [0] * size
    kept = 0
    for red, green, blue in pixels:
        maximum = max(red, green, blue)
        minimum = min(red, green, blue)
        saturation = 0.0 if maximum == 0 else (maximum - minimum) / maximum
        if maximum >= 205 and saturation < 0.22:
            continue
        if maximum >= 210 and saturation >= 0.20:
            continue
        if maximum < 30:
            continue
        br = min(_HIST_BINS - 1, red * _HIST_BINS // 256)
        bg = min(_HIST_BINS - 1, green * _HIST_BINS // 256)
        bb = min(_HIST_BINS - 1, blue * _HIST_BINS // 256)
        counts[(br * _HIST_BINS + bg) * _HIST_BINS + bb] += 1
        kept += 1
    if kept == 0:
        return [0.0] * size
    return [round(count / kept, 4) for count in counts]


def _hue_hist(image: Image.Image) -> list[float]:
    pixels = list(image.convert("RGB").getdata())
    counts = [0] * _HUE_BINS
    kept = 0
    for red, green, blue in pixels:
        maximum = max(red, green, blue)
        minimum = min(red, green, blue)
        if maximum < 30 or maximum >= 210:
            continue
        saturation = 0.0 if maximum == 0 else (maximum - minimum) / maximum
        if saturation < 0.12 or maximum == minimum:
            continue
        if maximum == red:
            hue = ((green - blue) / (maximum - minimum)) % 6
        elif maximum == green:
            hue = (blue - red) / (maximum - minimum) + 2
        else:
            hue = (red - green) / (maximum - minimum) + 4
        index = min(_HUE_BINS - 1, int((hue / 6.0) % 1.0 * _HUE_BINS))
        counts[index] += 1
        kept += 1
    if kept == 0:
        return [0.0] * _HUE_BINS
    return [round(count / kept, 4) for count in counts]


def _dct(vector: list[float]) -> list[float]:
    size = len(vector)
    result = [0.0] * size
    scale0 = math.sqrt(1.0 / size)
    scale = math.sqrt(2.0 / size)
    for freq in range(size):
        total = 0.0
        for index, value in enumerate(vector):
            total += value * math.cos(math.pi * (index + 0.5) * freq / size)
        result[freq] = (scale0 if freq == 0 else scale) * total
    return result

