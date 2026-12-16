from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from pathlib import Path


ASSET_NAMES = {
    "bgm": "bgm.mp3",
    "intro": "start.mp4",
    "revival": "revival.mp4",
    "newarrive": "newarrive.mp4",
    "ending": "ending.mp4",
    "background": "background.jpeg",
}


def fail(message: str) -> None:
    raise SystemExit(f"error: {message}")


def load_script(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"cannot read script: {exc}")
    if not isinstance(data, dict):
        fail("script root must be an object")
    sections = data.get("sections")
    if not isinstance(sections, list) or not sections:
        fail("sections must contain at least one section")
    seen: set[str] = set()
    item_count = 0
    for section in sections:
        if section.get("kind") not in {"再販", "再入荷", "新商品", "新入荷"}:
            fail("section.kind must be 再販/再入荷 or 新商品/新入荷")
        items = section.get("items")
        if not isinstance(items, list):
            fail("section.items must be an array")
        valid_items = []
        for item in items:
            name = item.get("name")
            if not name or name in seen:
                fail(f"missing or duplicated product name: {name!r}")
            price = item.get("price")
            valid_price = isinstance(price, (int, float)) and not isinstance(price, bool) and price > 0
            if not valid_price:
                continue
            seen.add(name)
            item_count += 1
            images = item.get("images", [])
            if not isinstance(images, list):
                fail(f"images must be an array for {name}")
            description = item.get("description")
            if description is not None and not isinstance(description, dict):
                fail(f"description must be null or an object for {name}")
            valid_items.append(item)
        section["items"] = valid_items
    if item_count == 0:
        fail("no products found")
    return data


def duration_seconds(audio: Path) -> float | None:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe or not audio.exists():
        return None
    result = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(audio)],
        check=False, capture_output=True, text=True,
    )
    try:
        return round(float(result.stdout.strip()), 3)
    except ValueError:
        return None


def audio_for(item: dict, audio_dir: Path, fallback: str) -> Path:
    filename = item.get("audio_file") or fallback
    return audio_dir / filename


def build_plan(script: dict, assets: Path, audio_dir: Path) -> dict:
    scenes: list[dict] = []

    intro = script.get("intro", {})
    intro_audio = audio_for(intro, audio_dir, "intro.wav")
    scenes.append({
        "id": "intro", "type": "intro", "audio": str(intro_audio),
        "duration": duration_seconds(intro_audio), "background": ASSET_NAMES["intro"],
        "title": intro.get("title") or (
            "今週のガンプラ販売情報" if script.get("video_type", "weekly") == "weekly"
            else f"{str(script.get('period_start', '')).split('-')[0]}年{int(str(script.get('period_start', '')).split('-')[1])}月販売情報"
        ),
        "period": f"{script.get('period_start', '')}〜{script.get('period_end', '')}",
    })

    for section_index, section in enumerate(script["sections"]):
        kind = section["kind"]
        badge = "revival.mp4" if kind in {"再販", "再入荷"} else "newarrive.mp4"
        for item_index, item in enumerate(section["items"]):
            item_audio = audio_for(item, audio_dir, f"section_{section_index:02d}_item_{item_index:03d}.wav")
            images = item.get("images", [])
            scenes.append({
                "id": f"section_{section_index:02d}_item_{item_index:03d}",
                "type": "product", "kind": kind, "audio": str(item_audio),
                "duration": duration_seconds(item_audio),
                "background": ASSET_NAMES["background"], "badge": badge,
                "images": images,
                "image_duration": (
                    round(duration_seconds(item_audio) / len(images), 3)
                    if images and duration_seconds(item_audio) else None
                ),
                "name": item["name"], "price": item.get("price"),
                "work_title": item.get("work_title"),
                "release_date": section.get("date"),
                "description": (item.get("description") or {}).get("text"),
            })

    outro = script.get("outro", {})
    outro_audio = audio_for(outro, audio_dir, "outro.wav")
    scenes.append({
        "id": "outro", "type": "outro", "audio": str(outro_audio),
        "duration": duration_seconds(outro_audio), "background": ASSET_NAMES["ending"],
    })
    return {"schema_version": 1, "bgm": ASSET_NAMES["bgm"], "bgm_volume": 0.07,
            "assets_dir": str(assets), "scenes": scenes}


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a narration-timed video edit plan")
    parser.add_argument("script", type=Path)
    parser.add_argument("--out", type=Path, default=Path("out"))
    parser.add_argument("--assets", type=Path, default=Path("assets"))
    parser.add_argument("--audio", type=Path, default=Path("data/audio"))
    parser.add_argument("--render", action="store_true")
    parser.add_argument("--video", type=Path, default=None)
    args = parser.parse_args()
    script = load_script(args.script)
    args.out.mkdir(parents=True, exist_ok=True)
    plan = build_plan(script, args.assets, args.audio)
    (args.out / "render_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    youtube = script.get("youtube", {})
    (args.out / "title.txt").write_text(str(youtube.get("title", "")), encoding="utf-8")
    (args.out / "description.txt").write_text(str(youtube.get("description", "")), encoding="utf-8")
    missing = [name for name in ASSET_NAMES.values() if not (args.assets / name).exists()]
    print(json.dumps({"plan": str(args.out / "render_plan.json"), "missing_assets": missing,
                     "scenes": len(plan["scenes"])}, ensure_ascii=False))
    if args.render:
        from .render_video import render
        render(args.out / "render_plan.json", args.video or args.out / "video.mp4")


if __name__ == "__main__":
    main()
