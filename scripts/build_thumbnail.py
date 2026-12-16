"""Create a deterministic 1280x720 YouTube thumbnail from script products."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageFilter


WIDTH, HEIGHT = 1280, 720
GRADE_PRIORITY = {"MG": 4, "RG": 3, "HG": 2}


def load_yaml(path: Path) -> dict:
    try:
        import yaml
    except ImportError as exc:
        raise SystemExit("PyYAML is required: pip install -r requirements.txt") from exc
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def product_id(item: dict) -> str:
    return str(item.get("product_id") or item.get("id") or item.get("jan") or item.get("name"))


def grade_score(item: dict) -> int:
    grade = str(item.get("grade") or "").upper().strip()
    return GRADE_PRIORITY.get(grade, 1)


GUNPLA_NAME_RE = re.compile(r"^(?:HG(?:UC|CE|AC|BF|BD|EX)?|RG|MG|PG|EG|SD(?:W)?|SDEX|RE/100|FM|FULL MECHANICS|メガサイズ|ENTRY GRADE)\b", re.I)


def is_gunpla(item: dict) -> bool:
    grade = str(item.get("grade") or "").upper().strip()
    return grade in {"HG", "HGUC", "HGCE", "HGAC", "HGBF", "HGBD", "RG", "MG", "PG", "EG", "SD", "SDW", "SDEX", "RE/100", "FM", "FULL MECHANICS"} or bool(GUNPLA_NAME_RE.match(str(item.get("name") or "").strip()))


def candidates(script: dict, pinned: Any) -> list[dict]:
    sections = script.get("sections", [])
    preferred = [s for s in sections if s.get("kind") in {"新商品", "新入荷"}]
    if not preferred:
        preferred = [s for s in sections if s.get("kind") in {"再販", "再入荷"}]
    items = [item for section in preferred for item in section.get("items", []) if is_gunpla(item)]
    pinned_text = str(pinned) if pinned not in (None, "") else None
    return sorted(items, key=lambda item: (
        0 if pinned_text and product_id(item) == pinned_text else 1,
        -grade_score(item),
        -float(item.get("price") or 0),
        product_id(item),
        str(item.get("name") or ""),
    ))


def font_path(config: dict) -> Path:
    configured = Path(str(config.get("font") or ""))
    bundled = Path(__file__).resolve().parents[1] / "fonts" / "keifont.ttf"
    options = [configured, Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc"), Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc"), Path("/System/Library/Fonts/ヒラギノ角ゴシック W8.ttc"), bundled]
    for path in options:
        if path.exists():
            return path
    fc_match = shutil.which("fc-match")
    if fc_match:
        result = subprocess.run([fc_match, "-f", "%{file}", "Noto Sans CJK:style=Black"], capture_output=True, text=True, check=False)
        matched = Path(result.stdout.strip())
        if matched.exists():
            return matched
    return Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")


def fit_font(draw: ImageDraw.ImageDraw, text: str, path: Path, max_width: int, start: int = 58) -> ImageFont.FreeTypeFont:
    for size in range(start, 15, -1):
        font = ImageFont.truetype(str(path), size=size)
        if draw.textbbox((0, 0), text, font=font, stroke_width=0)[2] <= max_width:
            return font
    return ImageFont.truetype(str(path), size=16)


def image_paths(item: dict, root: Path) -> list[Path]:
    paths = []
    for value in item.get("images", []):
        path = Path(value)
        if not path.is_absolute():
            path = root / path
        if not path.exists() and not path.parts[:1] == ("assets",):
            path = root / "assets" / "products" / Path(value).name
        paths.append(path)
    return paths


def cutout(item: dict, root: Path, cache_dir: Path, config: dict, failures: list[dict]):
    pid = product_id(item)
    cache = cache_dir / f"{pid}.v2.png"
    if cache.exists():
        try:
            return Image.open(cache).convert("RGBA"), "cache"
        except OSError:
            cache.unlink(missing_ok=True)
    min_side = int(config.get("subject_min_short_side", 400))
    source = None
    for path in image_paths(item, root):
        try:
            candidate = Image.open(path).convert("RGB")
            if min(candidate.size) < min_side:
                failures.append({"product_id": pid, "name": item.get("name"), "reason": "image_too_small", "path": str(path), "size": candidate.size})
                continue
            source = candidate
            break
        except (OSError, ValueError):
            failures.append({"product_id": pid, "name": item.get("name"), "reason": "image_unreadable", "path": str(path)})
    if source is None:
        failures.append({"product_id": pid, "name": item.get("name"), "reason": "main_image_unavailable"})
        return None, None
    try:
        from rembg import remove
        result = remove(source, session=None, alpha_matting=False)
        # rembg supplies the alpha mask, while the original RGB image supplies
        # the color. Some model/runtime combinations return a black RGB layer.
        rgba = source.convert("RGBA")
        rgba.putalpha(result.convert("RGBA").getchannel("A"))
    except Exception as exc:
        failures.append({"product_id": pid, "name": item.get("name"), "reason": "rembg_failed", "detail": str(exc)[:200]})
        return None, None
    alpha = rgba.getchannel("A")
    bbox = alpha.getbbox()
    if not bbox:
        failures.append({"product_id": pid, "name": item.get("name"), "reason": "empty_cutout"})
        return None, None
    area_ratio = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1]) / (rgba.width * rgba.height)
    if area_ratio < float(config.get("subject_min_area_ratio", 0.10)) or area_ratio > float(config.get("subject_max_area_ratio", 0.95)):
        failures.append({"product_id": pid, "name": item.get("name"), "reason": "cutout_area_out_of_range", "area_ratio": round(area_ratio, 4)})
        return None, None
    cache_dir.mkdir(parents=True, exist_ok=True)
    rgba.save(cache, "PNG")
    return rgba, "rembg"


def draw_text(draw, xy, text, font, anchor="mm", fill="white"):
    draw.text(xy, text, font=font, anchor=anchor, fill=fill, stroke_width=7, stroke_fill="black")


def make_thumbnail(script: dict, config: dict, root: Path, output: Path, report_path: Path, cache_dir: Path):
    bg_path = root / "assets" / "thumbnail_bg.png"
    if not bg_path.exists():
        raise FileNotFoundError(f"missing thumbnail background: {bg_path}")
    background = Image.open(bg_path).convert("RGB").resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(background)
    font = font_path(config)
    start = dt.date.fromisoformat(script["period_start"])
    end = dt.date.fromisoformat(script["period_end"])
    if script.get("video_type", "weekly") == "monthly":
        upper = "月刊ガンプラ情報"
        date_text = f"{start.year}年{start.month}月"
        lower = f"新商品・再販品（{start.month}月{start.day}日更新）"
    else:
        upper = "週刊ガンプラ情報"
        date_text = f"{start.month}月{start.day}日〜{end.month}月{end.day}日"
        lower = "新商品・再販品まとめ"
    failures = []
    selected = None
    selected_source = None
    for item in candidates(script, config.get("pinned_product_id")):
        selected_image, source = cutout(item, root, cache_dir, config, failures)
        if selected_image is not None:
            selected = item
            selected_source = source
            break
    if selected is not None:
        alpha = selected_image.getchannel("A")
        bbox = alpha.getbbox()
        cropped = selected_image.crop(bbox)
        # The subject may overlap the upper/lower captions; prioritize a
        # large, recognizable product image over the previous safe margins.
        max_w, max_h = 1120, 600
        scale = min(max_w / cropped.width, max_h / cropped.height, 1.0)
        size = (max(1, int(cropped.width * scale)), max(1, int(cropped.height * scale)))
        subject = cropped.resize(size, Image.Resampling.LANCZOS)
        # Keep the head/body below the upper caption. The feet may reach the
        # lower caption area by design.
        x, y = (WIDTH - size[0]) // 2, 150 + (max_h - size[1]) // 2
        shadow = Image.new("RGBA", subject.size, (0, 0, 0, 0))
        shadow.putalpha(subject.getchannel("A").filter(ImageFilter.GaussianBlur(12)))
        shadow_color = Image.new("RGBA", subject.size, (0, 0, 0, 110))
        shadow_color.putalpha(shadow.getchannel("A"))
        background.paste(shadow_color, (x + 12, y + 14), shadow_color)
        background.paste(subject, (x, y), subject)
    else:
        failures.append({"reason": "all_candidates_failed"})
    # Captions are rendered last so they remain in front of the subject.
    draw = ImageDraw.Draw(background)
    draw_text(draw, (WIDTH // 2, 42), upper, fit_font(draw, upper, font, 1120, 78), fill="white")
    draw_text(draw, (WIDTH // 2, 112), date_text, fit_font(draw, date_text, font, 1120, 82), fill="#FFE000")
    draw_text(draw, (WIDTH // 2, HEIGHT - 42), lower, fit_font(draw, lower, font, 1120, 78), fill="#FFDF00")
    output.parent.mkdir(parents=True, exist_ok=True)
    quality = 92
    while quality >= 45:
        background.save(output, "JPEG", quality=quality, optimize=True, progressive=True)
        if output.stat().st_size <= int(config.get("max_bytes", 2097152)):
            break
        quality -= 5
    if output.stat().st_size > int(config.get("max_bytes", 2097152)):
        raise RuntimeError("thumbnail could not be compressed below 2MB")
    report = {"selected_product": selected, "selected_source": selected_source, "failures": failures, "output": str(output), "bytes": output.stat().st_size, "size": [WIDTH, HEIGHT], "quality": quality}
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/script.json")
    parser.add_argument("--output", default="out/thumbnail.jpg")
    parser.add_argument("--report", default="out/thumbnail_report.json")
    parser.add_argument("--config", default="config/thumbnail.yml")
    parser.add_argument("--cache-dir", default="out/thumbnail_cache")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    report = make_thumbnail(json.loads(Path(args.input).read_text(encoding="utf-8")), load_yaml(Path(args.config)), Path("."), Path(args.output), Path(args.report), Path(args.cache_dir))
    print(json.dumps({"thumbnail": args.output, "bytes": report["bytes"], "selected_product": (report["selected_product"] or {}).get("name"), "dry_run": args.dry_run}, ensure_ascii=False))


if __name__ == "__main__":
    main()
