"""Create the small, non-secret metadata contract consumed by upload_youtube.py."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--script", default="data/script.json")
    parser.add_argument("--description-report", default="out/description_report.json")
    parser.add_argument("--description", default="out/description.txt")
    parser.add_argument("--title", default="out/title.txt")
    parser.add_argument("--output", default="out/metadata.json")
    args = parser.parse_args()
    script = json.loads(Path(args.script).read_text(encoding="utf-8"))
    report = json.loads(Path(args.description_report).read_text(encoding="utf-8"))
    if report.get("title"):
        title = report["title"]
    elif script.get("video_type") == "monthly":
        start = script["period_start"]
        title = f"【ガンプラ】{start[:4]}年{int(start[5:7])}月販売情報"
    else:
        title = f"【ガンプラ】{script['period_start']}〜{script['period_end']}の新商品・再販まとめ"
    Path(args.title).write_text(title, encoding="utf-8")
    kinds = {section.get("kind") for section in script.get("sections", [])}
    tags = ["ガンプラ", "ガンプラ再販", "ガンプラ新作", "gunpla"]
    for section in script.get("sections", []):
        for item in section.get("items", []):
            grade = item.get("grade")
            if grade and grade not in tags:
                tags.append(str(grade))
    metadata = {
        "video_key": f"{script['video_type']}:{script['period_start']}:{script['period_end']}",
        "video_type": script["video_type"],
        "period_start": script["period_start"],
        "period_end": script["period_end"],
        "title": title,
        "description_file": args.description,
        "privacy_status": os.environ.get("YOUTUBE_PRIVACY", "private").lower(),
        "self_declared_made_for_kids": False,
        "category_id": "22",
        "tags": tags[:50],
    }
    Path(args.output).write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"video_key": metadata["video_key"], "title_length": len(title), "tag_count": len(metadata["tags"])}, ensure_ascii=False))


if __name__ == "__main__":
    main()
