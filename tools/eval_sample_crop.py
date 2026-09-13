"""按 crop_tune.json 裁已标注样本，离线检查新框会不会拆开或并错。"""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from PIL import Image, ImageChops, ImageFilter

from app.jsonutil import read_json
from app.paths import SAMPLES_DIR
from app.samples import (
    LABELS_PATH,
    RAW_DIR,
    _features_stored,
    _is_full_slot,
    _unique_or_clear_winner,
    feature_distance,
    features_similar,
    load_sample_crop,
)

TUNE_PATH = Path(__file__).resolve().parent / "crop_tune.json"
TRIAL_DIR = SAMPLES_DIR / "crop_trial"


def _crop_box(image: Image.Image, left: float, right: float, up: float, down: float) -> Image.Image:
    width, height = image.size
    cx, cy = width / 2.0, height / 2.0
    x0 = int(round(cx - left * width))
    x1 = int(round(cx + right * width))
    y0 = int(round(cy - up * height))
    y1 = int(round(cy + down * height))
    x0 = min(max(x0, 0), width - 1)
    y0 = min(max(y0, 0), height - 1)
    x1 = min(max(x1, x0 + 1), width)
    y1 = min(max(y1, y0 + 1), height)
    return image.crop((x0, y0, x1, y1))


def _features_of_crop(crop: Image.Image) -> dict:
    return _features_stored(crop)


def _identify(feat: dict, labeled: list[dict]) -> tuple[str | None, dict]:
    ranked = sorted(labeled, key=lambda record: feature_distance(feat, record))
    best = ranked[0]
    phash, edge, hist = feature_distance(feat, best)
    strict_matches = [record for record in labeled if features_similar(feat, record, strict=True)]
    winner = _unique_or_clear_winner(feat, strict_matches)
    if winner is None:
        loose_matches = [record for record in labeled if features_similar(feat, record, strict=False)]
        winner = _unique_or_clear_winner(feat, loose_matches)
        matches = loose_matches
    else:
        matches = strict_matches
    return winner, {
        "best": str(best.get("costume_id") or ""),
        "file": best.get("file"),
        "phash": phash,
        "edge": edge,
        "hist": round(hist, 4),
        "match_count": len({str(item.get("costume_id") or "") for item in matches}),
    }


def main() -> None:
    tune = read_json(TUNE_PATH, default={})
    if not isinstance(tune, dict) or not all(key in tune for key in ("left", "right", "up", "down")):
        raise SystemExit(f"找不到裁切框：{TUNE_PATH}")
    left, right, up, down = (float(tune[key]) for key in ("left", "right", "up", "down"))
    labels = read_json(LABELS_PATH, default={})
    if not isinstance(labels, dict):
        raise SystemExit("labels.json 读失败")

    TRIAL_DIR.mkdir(parents=True, exist_ok=True)
    items: list[dict] = []
    skipped = 0
    for name, costume_id in labels.items():
        if str(name).startswith("_") or not costume_id:
            continue
        filename = Path(str(name)).name
        src = RAW_DIR / filename
        if not src.exists():
            skipped += 1
            continue
        image = Image.open(src).convert("RGB")
        crop = _crop_box(image, left, right, up, down) if _is_full_slot(image) else image
        dest = TRIAL_DIR / filename
        try:
            crop.save(dest)
        except OSError:
            pass
        feat = _features_stored(image)
        items.append(
            {
                "file": filename,
                "costume_id": str(costume_id),
                **feat,
            }
        )

    print(f"框 左{left} 右{right} 上{up} 下{down}")
    print(f"已裁 {len(items)}，缺文件 {skipped}，输出 {TRIAL_DIR}")
    if len(items) < 2:
        raise SystemExit("样本太少，无法比对")

    same_pairs: list[tuple] = []
    split_pairs: list[tuple] = []
    collide_pairs: list[tuple] = []
    near_diff: list[tuple] = []
    for i, left_item in enumerate(items):
        for right_item in items[i + 1 :]:
            dist = feature_distance(left_item, right_item)
            similar = features_similar(left_item, right_item, strict=False)
            same = left_item["costume_id"] == right_item["costume_id"]
            row = (dist, left_item, right_item, similar)
            if same:
                same_pairs.append(row)
                if not similar:
                    split_pairs.append(row)
            else:
                near_diff.append(row)
                if similar:
                    collide_pairs.append(row)

    print(f"\n同服装样本对：{len(same_pairs)}")
    print(f"  被当成不同服装：{len(split_pairs)}")
    for dist, a, b, _ok in sorted(split_pairs, key=lambda row: row[0]):
        print(f"    {a['file']}  vs  {b['file']}  phash={dist[0]} edge={dist[1]} hist={dist[2]:.3f}")
    if same_pairs and not split_pairs:
        print("  现有重复样本都能对上")

    print(f"\n不同服装样本对：{len(near_diff)}")
    print(f"  被当成同一服装：{len(collide_pairs)}")
    for dist, a, b, _ok in sorted(collide_pairs, key=lambda row: row[0])[:30]:
        print(
            f"    {a['costume_id']} {a['file']}  vs  {b['costume_id']} {b['file']}"
            f"  phash={dist[0]} edge={dist[1]} hist={dist[2]:.3f}"
        )
    if len(collide_pairs) > 30:
        print(f"    … 还有 {len(collide_pairs) - 30} 对")

    print("\n不同服装最近 10 对（未过阈值也列出，看余量）")
    for dist, a, b, similar in sorted(near_diff, key=lambda row: row[0])[:10]:
        mark = "撞" if similar else "  "
        print(
            f"  {mark} {a['file']}  vs  {b['file']}"
            f"  phash={dist[0]} edge={dist[1]} hist={dist[2]:.3f}"
        )

    by_id: dict[str, list[dict]] = defaultdict(list)
    for item in items:
        by_id[item["costume_id"]].append(item)
    multi = {key: value for key, value in by_id.items() if len(value) > 1}
    print(f"\n留一识别（有 {len(multi)} 件衣服有第 2 张）")
    leave_ok = leave_fail = 0
    for costume_id, group in sorted(multi.items()):
        for probe in group:
            gallery = [item for item in items if item["file"] != probe["file"]]
            winner, info = _identify(probe, gallery)
            ok = winner == costume_id
            leave_ok += int(ok)
            leave_fail += int(not ok)
            if not ok:
                print(
                    f"  错  {probe['file']} 真={costume_id} 得={winner}"
                    f"  最近={info['best']} phash={info['phash']} edge={info['edge']} hist={info['hist']}"
                )
    print(f"  对 {leave_ok}，错 {leave_fail}")

    print("\n全库互认（每张对除自己以外的库）")
    wrong = unknown = correct = 0
    for probe in items:
        gallery = [item for item in items if item["file"] != probe["file"]]
        winner, info = _identify(probe, gallery)
        if winner is None:
            unknown += 1
        elif winner == probe["costume_id"]:
            correct += 1
        else:
            wrong += 1
            print(
                f"  错  {probe['file']} 真={probe['costume_id']} 得={winner}"
                f"  phash={info['phash']} edge={info['edge']} hist={info['hist']}"
            )
    print(f"  对 {correct}，错 {wrong}，认不出 {unknown}，共 {len(items)}")


if __name__ == "__main__":
    main()
