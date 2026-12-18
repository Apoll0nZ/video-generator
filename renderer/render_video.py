from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import textwrap
from pathlib import Path


DEFAULT_FONT = Path(__file__).resolve().parents[1] / "fonts" / "keifont.ttf"
FONT = os.environ.get("FONT_FILE", str(DEFAULT_FONT))
NARRATION_VOLUME = 2.0
BGM_VOLUME = 0.14


def clean_display_text(value):
    """Remove control/replacement glyphs that become visible squares in drawtext."""
    value = str(value or "")
    value = value.replace("\ufffd", "").replace("\u25a1", "")
    return "".join(char for char in value if char in "\n\t" or ord(char) >= 0x20).strip()


def wrap_japanese_caption(value, width=26):
    """Wrap Japanese captions at clause punctuation without exceeding width."""
    text = clean_display_text(value).replace("\n", " ")
    text = " ".join(text.split())
    lines = []
    while len(text) > width:
        window = text[:width + 1]
        break_at = -1
        for index, char in enumerate(window):
            if char in "、。！？；：／　 ":
                break_at = index + 1
        if break_at < max(12, width // 2):
            break_at = width
        line = text[:break_at].rstrip()
        rest = text[break_at:].lstrip()
        # Do not split a short Japanese inflection or word at the boundary.
        # The caption limit is 26 characters normally, with at most two extra
        # characters allowed to keep the phrase readable.
        while len(line) < width + 2 and rest and "ぁ" <= rest[0] <= "ゖ":
            line += rest[0]
            rest = rest[1:]
        if rest and rest[0] in "、。！？；：）》』】〉」』":
            line += rest[0]
            rest = rest[1:]
        lines.append(line)
        text = rest
    if text:
        lines.append(text)
    return lines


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


def add_text_lines(filters, source_label, text_dir, prefix, lines, x, y, fontsize,
                   borderw=2, box=True, line_gap=8, fontcolor="white", bordercolor="black"):
    """Add one drawtext filter per line to avoid newline glyph/encoding artifacts."""
    prefix = prefix.replace("-", "_")
    label = source_label
    for index, line in enumerate(lines):
        if not line:
            continue
        path = text_file(text_dir, f"{prefix}-{index}.txt", line)
        next_label = f"{prefix}{index}"
        box_part = ":box=1:boxcolor=black@0.5:boxborderw=18" if box else ""
        filters.append(
            f"[{label}]drawtext=fontfile='{FONT}':textfile='{path}':expansion=none:"
            f"fontcolor={fontcolor}:fontsize={fontsize}:borderw={borderw}:bordercolor={bordercolor}:"
            f"x={x}:y={y + index * (fontsize + line_gap)}{box_part}[{next_label}]"
        )
        label = next_label
    return label


def render_scene(scene, assets, audio, output, text_dir):
    duration = probe(audio)
    kind = scene["type"]
    if kind in {"intro", "outro"}:
        source = assets / ("start.mp4" if kind == "intro" else "ending.mp4")
        if kind == "intro":
            title = text_file(text_dir, "intro-title.txt", clean_display_text(scene.get("title", "")))
            period = text_file(text_dir, "intro-period.txt", clean_display_text(scene.get("period", "")))
            vf = (
                "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,"
                f"drawtext=fontfile='{FONT}':textfile='{title}':expansion=none:"
                "fontcolor=white:fontsize=92:borderw=10:bordercolor=black:"
                "x=95:y=700:box=1:boxcolor=0x8A1FA8DD:boxborderw=22,"
                f"drawtext=fontfile='{FONT}':textfile='{period}':expansion=none:"
                "fontcolor=0xFFD52A:fontsize=76:borderw=9:bordercolor=black:"
                "x=95:y=850:box=1:boxcolor=0xD53B24DD:boxborderw=18"
            )
        else:
            vf = "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080"
        run(["ffmpeg", "-y", "-stream_loop", "-1", "-i", str(source), "-i", str(audio),
             "-t", str(duration), "-vf", vf,
             "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-r", "30", "-fps_mode", "cfr", "-c:a", "aac", "-af",
             f"volume={NARRATION_VOLUME},aresample=async=1:first_pts=0",
             "-shortest", "-avoid_negative_ts", "make_zero", str(output)])
        return duration

    images = [assets / image for image in scene.get("images", []) if (assets / image).exists()]
    badge = assets / ("revival.mp4" if scene["kind"] in {"再販", "再入荷"} else "newarrive.mp4")
    bg = assets / "background.jpeg"
    # Keep the product title on one line. Very long names are shortened rather
    # than wrapped, so the header does not grow into a large black block.
    name_text = clean_display_text(scene["name"])
    if len(name_text) > 42:
        name_text = name_text[:41].rstrip() + "…"
    name_lines = [name_text]
    work_lines = []
    if scene.get("work_title"):
        work_lines = textwrap.wrap(scene["work_title"], width=22, break_long_words=False,
                                   replace_whitespace=False)[:2]
        work_lines[0] = "作品: " + work_lines[0]
    info_lines = []
    description_fontsize = 32
    if scene.get("description"):
        description_lines = wrap_japanese_caption(scene["description"], width=26)
        if len(description_lines) > 4:
            description_fontsize = 28
        if len(description_lines) > 7:
            description_fontsize = 24
        description_lines = description_lines[:10]
        if len(wrap_japanese_caption(scene["description"], width=26)) > 10:
            description_lines[-1] = description_lines[-1].rstrip("。") + "…"
        info_lines.extend(description_lines)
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
                           # Source product images can carry different JPEG SAR
                           # metadata. concat requires every input to have the
                           # same pixel aspect ratio, even after pad has made
                           # their dimensions identical.
                           f"setsar=1,trim=duration={part},setpts=PTS-STARTPTS[{label}]")
            slide_labels.append(f"[{label}]")
        filters.append("".join(slide_labels) + f"concat=n={len(images)}:v=1:a=0[slides]")
        filters.append("[bg][slides]overlay=40:(H-h)/2[base]")
    else:
        filters.append("[bg]copy[base]")
    # The section video is intentionally enlarged and sits underneath all text layers.
    # Both section videos use the same magenta chroma-key treatment. The video
    # remains below the text layers, so the product information stays readable.
    filters.append("[1:v]scale=650:365:force_original_aspect_ratio=decrease,"
                   "colorkey=0xFF00A8:0.28:0.08[badge]")
    filters.append("[base][badge]overlay=1240:100[withbadge]")
    # A slim header keeps the product name on one line without a large backdrop.
    filters.append("[withbadge]drawbox=x=0:y=0:w=1920:h=92:color=0x071225CC:t=fill[header]")
    label = add_text_lines(filters, "header", text_dir, f"{scene['id']}-name",
                           name_lines, 55, 14, 46, borderw=5, box=False, line_gap=2,
                           fontcolor="0xFFD52A", bordercolor="black")
    # Keep only a compact price strip; remove the former empty blue and black
    # information backgrounds now that the product title is in the header.
    filters.append(f"[{label}]drawbox=x=980:y=355:w=885:h=135:color=0x351016EE:t=fill[pricepanel]")
    label = add_text_lines(filters, "pricepanel", text_dir, f"{scene['id']}-work",
                           work_lines, 1015, 195, 34, borderw=4, box=False, line_gap=4,
                           fontcolor="white", bordercolor="black")
    price = scene.get("price")
    price_text = f"価格: {price:,}円" if price is not None else "価格不明"
    label = add_text_lines(filters, label, text_dir, f"{scene['id']}-price",
                           [price_text], 1015, 375, 64, borderw=5, box=False,
                           fontcolor="0xFF3028", bordercolor="white")
    label = add_text_lines(filters, label, text_dir, f"{scene['id']}-date",
                           [f"発売日: {scene.get('release_date', '')}"], 1015, 525, 46, borderw=4, box=False,
                           fontcolor="0xFFD52A", bordercolor="black")
    label = add_text_lines(filters, label, text_dir, f"{scene['id']}-info",
                           info_lines, 1015, 650, description_fontsize, borderw=3, box=False, line_gap=8,
                           fontcolor="white", bordercolor="black")
    display_kind = "再販" if scene.get("kind") in {"再販", "再入荷"} else "新商品"
    # Keep the category label transparent so it sits directly on the scene.
    # Slightly enlarge it now that the background panel no longer competes
    # with the product title.
    label = add_text_lines(filters, label, text_dir, f"{scene['id']}-kind",
                           [display_kind], 1010, 112, 44, borderw=4, box=False,
                           fontcolor="0xFFD52A", bordercolor="black")
    filters.append(f"[{label}]null[v]")
    command += ["-filter_complex", ";".join(filters), "-map", "[v]", "-map", f"{audio_index}:a:0",
                "-t", str(duration), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
                "-fps_mode", "cfr", "-c:a", "aac", "-af", "aresample=async=1:first_pts=0",
                "-avoid_negative_ts", "make_zero", str(output)]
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
        # Do not stream-copy the segments: it preserves incompatible timestamps and
        # causes drift/freezes at scene boundaries. Re-encode one clean master timeline.
        run(["ffmpeg", "-y", "-fflags", "+genpts", "-f", "concat", "-safe", "0", "-i", str(concat),
             "-vf", "fps=30,format=yuv420p", "-af", "aresample=async=1:first_pts=0",
             "-r", "30", "-fps_mode", "cfr", "-c:v", "libx264", "-c:a", "aac",
             "-avoid_negative_ts", "make_zero", str(silent)])
        bgm = assets / "bgm.mp3"
        run(["ffmpeg", "-y", "-i", str(silent), "-stream_loop", "-1", "-i", str(bgm),
             "-filter_complex", "[0:a]aresample=async=1:first_pts=0[narr];"
             f"[1:a]volume={BGM_VOLUME},aresample=async=1:first_pts=0[music];"
             "[narr][music]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]",
             "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac",
             "-avoid_negative_ts", "make_zero", "-shortest", str(output)])
