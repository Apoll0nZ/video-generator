from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import textwrap
from pathlib import Path


FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"


def run(command):
    subprocess.run(command, check=True)


def probe(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        check=True, capture_output=True, text=True,
    )
    return float(result.stdout.strip())


def text_file(directory, name, text):
    path = directory / name
    path.write_text(text or "", encoding="utf-8")
    return path


def render_scene(scene, assets, audio, output, text_dir):
    duration = probe(audio)
    kind = scene["type"]
    if kind in {"intro", "outro"}:
        source = assets / ("start.mp4" if kind == "intro" else "ending.mp4")
        if kind == "intro":
            title = text_file(text_dir, "intro-title.txt", f"{scene.get('title', '')}\n{scene.get('period', '')}")
            vf = (f"scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,"
                  f"drawtext=fontfile='{FONT}':textfile='{title}':expansion=none:"
                  "fontcolor=white:fontsize=64:borderw=4:bordercolor=black:x=80:y=760:"
                  "line_spacing=16:box=1:boxcolor=black@0.45:boxborderw=24")
        else:
            vf = "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080"
        run(["ffmpeg", "-y", "-stream_loop", "-1", "-i", str(source), "-i", str(audio),
             "-t", str(duration), "-vf", vf,
             "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-shortest", str(output)])
        return duration

    images = [assets / image for image in scene.get("images", []) if (assets / image).exists()]
    badge = assets / ("revival.mp4" if scene["kind"] in {"再販", "再入荷"} else "newarrive.mp4")
    bg = assets / "background.jpeg"
    name_path = text_file(text_dir, f"{scene['id']}-name.txt", scene["name"])
    info = f"価格: {scene['price']:,}円\n発売日: {scene.get('release_date', '')}"
    if scene.get("work_title"):
        info = f"作品: {scene['work_title']}\n" + info
    if scene.get("description"):
        description_lines = textwrap.fill(scene["description"], width=27).splitlines()[:4]
        info += "\n" + "\n".join(description_lines)
    info_path = text_file(text_dir, f"{scene['id']}-info.txt", info)
    price_path = text_file(text_dir, f"{scene['id']}-price.txt", f"価格: {scene['price']:,}円")
    date_path = text_file(text_dir, f"{scene['id']}-date.txt", f"発売日: {scene.get('release_date', '')}")
    command = ["ffmpeg", "-y", "-loop", "1", "-i", str(bg), "-stream_loop", "-1", "-i", str(badge)]
    for image in images:
        command += ["-loop", "1", "-i", str(image)]
    command += ["-i", str(audio)]
    audio_index = 2 + len(images)
    filters = ["[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080[bg]"]
    if images:
        part = duration / len(images)
        slide_labels = []
        for index in range(len(images)):
            label = f"i{index}"
            filters.append(f"[{2 + index}:v]scale=900:900:force_original_aspect_ratio=decrease,"
                           f"pad=900:900:(ow-iw)/2:(oh-ih)/2:color=0x00000000,"
                           f"trim=duration={part},setpts=PTS-STARTPTS[{label}]")
            slide_labels.append(f"[{label}]")
        filters.append("".join(slide_labels) + f"concat=n={len(images)}:v=1:a=0[slides]")
        filters.append("[bg][slides]overlay=40:(H-h)/2[base]")
    else:
        filters.append("[bg]copy[base]")
    filters.append("[1:v]scale=360:200:force_original_aspect_ratio=decrease[badge]")
    filters.append("[base][badge]overlay=1520:30[withbadge]")
    filters.append(f"[withbadge]drawtext=fontfile='{FONT}':textfile='{name_path}':expansion=none:"
                   "fontcolor=white:fontsize=44:borderw=3:bordercolor=black:x=1020:y=275:"
                   "box=1:boxcolor=black@0.45:boxborderw=18[name]")
    filters.append(f"[name]drawtext=fontfile='{FONT}':textfile='{price_path}':expansion=none:"
                   "fontcolor=white:fontsize=58:borderw=4:bordercolor=black:x=1020:y=430:"
                   "box=1:boxcolor=black@0.55:boxborderw=18[price]")
    filters.append(f"[price]drawtext=fontfile='{FONT}':textfile='{date_path}':expansion=none:"
                   "fontcolor=white:fontsize=48:borderw=4:bordercolor=black:x=1020:y=535:"
                   "box=1:boxcolor=black@0.55:boxborderw=18[date]")
    filters.append(f"[date]drawtext=fontfile='{FONT}':textfile='{info_path}':expansion=none:"
                   "fontcolor=white:fontsize=28:borderw=2:bordercolor=black:line_spacing=10:x=1020:y=640:"
                   "box=1:boxcolor=black@0.45:boxborderw=18[v]")
    command += ["-filter_complex", ";".join(filters), "-map", "[v]", "-map", f"{audio_index}:a:0",
                "-t", str(duration), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(output)]
    run(command)
    return duration


def render(plan_path: Path, output: Path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise SystemExit("ffmpeg and ffprobe are required")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    assets = Path(plan["assets_dir"])
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="gunpla-render-") as temp:
        temp_path = Path(temp)
        clips = []
        for index, scene in enumerate(plan["scenes"]):
            audio = Path(scene["audio"])
            if not audio.exists():
                raise SystemExit(f"missing narration audio: {audio}")
            clip = temp_path / f"clip-{index:03d}.mp4"
            render_scene(scene, assets, audio, clip, temp_path)
            clips.append(clip)
        concat = temp_path / "concat.txt"
        concat.write_text("\n".join(f"file '{clip}'" for clip in clips), encoding="utf-8")
        silent = temp_path / "silent.mp4"
        run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat), "-c", "copy", str(silent)])
        bgm = assets / "bgm.mp3"
        run(["ffmpeg", "-y", "-i", str(silent), "-stream_loop", "-1", "-i", str(bgm),
             "-filter_complex", "[1:a]volume=0.07[bgm];[0:a][bgm]amix=inputs=2:duration=first:dropout_transition=2[a]",
             "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-shortest", str(output)])
