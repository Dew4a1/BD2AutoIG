"""临时：用 10 张样本对 +0 图标试匹配，生成对照页。不接入助手窗口。"""

from __future__ import annotations

import html
import math
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from PIL import Image, ImageChops, ImageFilter

from app.collection import COSTUME_FILE, ELEMENTS
from app.paths import AVATARS_DIR, SAMPLES_DIR

RAW_DIR = SAMPLES_DIR / "raw"
OUT_HTML = SAMPLES_DIR / "icon_match_preview.html"

SAMPLES = [
    "20260911_204206_r000_s01_9ee1b496.png",
    "20260911_204206_r000_s02_8e6ae197.png",
    "20260911_204206_r000_s04_8e36e997.png",
    "20260911_204230_r002_s09_bf82e18e.png",
    "20260911_204230_r002_s08_8ea1348c.png",
    "20260911_204230_r002_s06_bce7f08d.png",
    "20260911_204230_r002_s02_93a2bb1e.png",
    "20260911_204413_r011_s05_bbd1275c.png",
    "20260911_204352_r009_s08_fe49b18c.png",
    "20260911_204242_r003_s03_9ee0689e.png",
]


def costume_id_from_name(name: str) -> str:
    match = COSTUME_FILE.match(name)
    if not match:
        return Path(name).stem
    return f"{match.group('character')}_{match.group('index')}"


def sample_face(image: Image.Image) -> Image.Image:
    width, height = image.size
    crop = image.crop(
        (
            int(width * 0.10),
            int(height * 0.18),
            int(width * 0.90),
            int(height * 0.54),
        )
    )
    return crop.resize((64, 64), Image.Resampling.LANCZOS)


def icon_face(image: Image.Image) -> Image.Image:
    if image.mode == "RGBA":
        background = Image.new("RGB", image.size, (36, 38, 46))
        background.paste(image, mask=image.split()[-1])
        image = background
    else:
        image = image.convert("RGB")
    width, height = image.size
    crop = image.crop(
        (
            int(width * 0.08),
            int(height * 0.02),
            int(width * 0.98),
            int(height * 0.80),
        )
    )
    return crop.resize((64, 64), Image.Resampling.LANCZOS)


def features(face: Image.Image) -> dict:
    gray = face.convert("L")
    blur = gray.filter(ImageFilter.GaussianBlur(2.0))
    highpass = ImageChops.subtract(gray, blur, scale=1, offset=128)
    pixels = list(face.convert("RGB").getdata())
    mean = (
        sum(p[0] for p in pixels) / len(pixels),
        sum(p[1] for p in pixels) / len(pixels),
        sum(p[2] for p in pixels) / len(pixels),
    )
    return {
        "hash": phash(face),
        "edge": dhash(highpass),
        "hist": color_hist(face),
        "mean": mean,
    }


def phash(image: Image.Image, hash_size: int = 8, freq_size: int = 32) -> str:
    gray = image.convert("L").resize((freq_size, freq_size), Image.Resampling.LANCZOS)
    pixels = list(gray.getdata())
    rows = [
        [float(pixels[y * freq_size + x]) for x in range(freq_size)]
        for y in range(freq_size)
    ]
    dct_rows = [dct(row) for row in rows]
    dct_cols = [dct([dct_rows[y][x] for y in range(freq_size)]) for x in range(freq_size)]
    low = [dct_cols[x][y] for y in range(hash_size) for x in range(hash_size)]
    median = sorted(low[1:])[len(low[1:]) // 2]
    bits = 0
    for value in low:
        bits = (bits << 1) | int(value > median)
    return f"{bits:016x}"


def dhash(image: Image.Image, width: int = 9, height: int = 8) -> str:
    gray = image.convert("L").resize((width, height), Image.Resampling.LANCZOS)
    pixels = list(gray.getdata())
    bits = 0
    for y in range(height):
        row = y * width
        for x in range(width - 1):
            bits = (bits << 1) | int(pixels[row + x] > pixels[row + x + 1])
    return f"{bits:016x}"


def color_hist(image: Image.Image, bins: int = 5) -> list[float]:
    pixels = list(image.convert("RGB").getdata())
    size = bins ** 3
    counts = [0] * size
    kept = 0
    for red, green, blue in pixels:
        maximum = max(red, green, blue)
        minimum = min(red, green, blue)
        saturation = 0.0 if maximum == 0 else (maximum - minimum) / maximum
        if maximum >= 205 and saturation < 0.22:
            continue
        if maximum < 30:
            continue
        br = min(bins - 1, red * bins // 256)
        bg = min(bins - 1, green * bins // 256)
        bb = min(bins - 1, blue * bins // 256)
        counts[(br * bins + bg) * bins + bb] += 1
        kept += 1
    if kept == 0:
        return [0.0] * size
    return [round(count / kept, 4) for count in counts]


def dct(vector: list[float]) -> list[float]:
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


def hamming(left: str, right: str) -> int:
    if not left or not right or len(left) != len(right):
        return 64
    return (int(left, 16) ^ int(right, 16)).bit_count()


def hist_l1(left, right) -> float:
    return sum(abs(float(a) - float(b)) for a, b in zip(left, right))


def score(sample: dict, icon: dict) -> float:
    hist = hist_l1(sample["hist"], icon["hist"])
    phash_d = hamming(sample["hash"], icon["hash"])
    edge = hamming(sample["edge"], icon["edge"])
    mean = math.dist(sample["mean"], icon["mean"])
    return hist * 48.0 + phash_d * 1.15 + edge * 0.35 + mean * 0.06


def load_icons() -> list[dict]:
    items = []
    for element in ELEMENTS:
        folder = AVATARS_DIR / element
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.png")):
            image = Image.open(path)
            face = icon_face(image)
            costume_id = costume_id_from_name(path.name)
            items.append(
                {
                    "key": f"{element}:{costume_id}",
                    "element": element,
                    "id": costume_id,
                    "file": path,
                    "rel": f"../avatars/{element}/{path.name}",
                    "feat": features(face),
                }
            )
    return items


def main() -> None:
    icons = load_icons()
    rows = []
    for name in SAMPLES:
        path = RAW_DIR / name
        if not path.exists():
            print("missing", name)
            continue
        feat = features(sample_face(Image.open(path).convert("RGB")))
        ranked = sorted(
            ((score(feat, icon["feat"]), icon) for icon in icons),
            key=lambda item: item[0],
        )
        best = ranked[:3]
        gap = best[1][0] - best[0][0] if len(best) > 1 else 99
        confident = best[0][0] < 42 and gap >= 4.5
        print(
            f"{name[-22:]} -> {best[0][1]['key']} "
            f"score={best[0][0]:.1f} gap={gap:.1f} "
            f"2nd={best[1][1]['key']} {best[1][0]:.1f}"
        )
        rows.append((name, path, best, confident, gap))
    write_html(rows)
    print("html", OUT_HTML)


def write_html(rows: list) -> None:
    cards = []
    for name, _path, best, confident, gap in rows:
        status = "较有把握" if confident else "没把握，请看前三名"
        figures = [
            (
                f'<figure><figcaption>样本</figcaption>'
                f'<img src="raw/{html.escape(name)}" alt="">'
                f"<p>{html.escape(name)}</p></figure>"
            )
        ]
        for rank, (value, icon) in enumerate(best, start=1):
            label = "算法首选" if rank == 1 else f"第 {rank} 名"
            figures.append(
                f"<figure><figcaption>{label} {html.escape(icon['key'])}</figcaption>"
                f'<img src="{html.escape(icon["rel"])}" alt="">'
                f"<p>score {value:.1f}</p></figure>"
            )
        cards.append(
            f'<article class="pair"><h2>{html.escape(status)} · gap {gap:.1f}</h2>'
            f'<div class="row">{"".join(figures)}</div></article>'
        )
    OUT_HTML.write_text(
        f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <title>样本 vs +0 图标（先看 10 张）</title>
  <style>
    body {{ margin: 0; font-family: "Microsoft YaHei UI", sans-serif; background: #16181d; color: #eceef2; }}
    header {{ padding: 20px 24px; border-bottom: 1px solid #2e323c; }}
    h1 {{ margin: 0 0 8px; font-size: 20px; }}
    p.lead {{ margin: 0; color: #8b909c; line-height: 1.5; }}
    main {{ padding: 16px 24px 40px; display: flex; flex-direction: column; gap: 20px; }}
    .pair {{ background: #1e2128; border: 1px solid #2e323c; border-radius: 12px; padding: 16px; }}
    .pair h2 {{ margin: 0 0 12px; font-size: 14px; color: #8b909c; font-weight: 500; }}
    .row {{ display: flex; gap: 16px; flex-wrap: wrap; align-items: flex-start; }}
    figure {{ margin: 0; width: 180px; text-align: center; }}
    figcaption {{ color: #2ee6d6; font-weight: 700; margin-bottom: 8px; font-size: 13px; }}
    img {{ max-height: 280px; max-width: 170px; width: auto; background: #12141a; border-radius: 8px; }}
    figure p {{ margin: 8px 0 0; font-size: 12px; color: #8b909c; word-break: break-all; }}
  </style>
</head>
<body>
  <header>
    <h1>样本 vs +0 图标（先看 10 张）</h1>
    <p class="lead">左边是抽取卡面，右边三列是算法觉得最像的 +0 图标。请看首选是不是同一个人。
      这是一次性预览，没有写进助手。</p>
  </header>
  <main>
    {"".join(cards)}
  </main>
</body>
</html>
""",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
