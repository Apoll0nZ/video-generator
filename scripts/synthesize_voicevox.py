"""Generate one WAV per narration using a running VOICEVOX Engine."""
import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

BASE = os.environ.get("VOICEVOX_URL", "http://127.0.0.1:50021").rstrip("/")
SPEAKER = os.environ.get("VOICEVOX_SPEAKER", "12")
SPEED = float(os.environ.get("VOICEVOX_SPEED", "1.3"))
PITCH = float(os.environ.get("VOICEVOX_PITCH", "0.03"))
INTONATION = float(os.environ.get("VOICEVOX_INTONATION", "1.05"))


def synthesize(text, output):
    query_url = f"{BASE}/audio_query?{urllib.parse.urlencode({'text': text, 'speaker': SPEAKER})}"
    with urllib.request.urlopen(urllib.request.Request(query_url, method="POST"), timeout=60) as response:
        query = json.loads(response.read().decode("utf-8"))
    query["speedScale"] = SPEED
    query["pitchScale"] = PITCH
    query["intonationScale"] = INTONATION
    query = json.dumps(query, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        f"{BASE}/synthesis?{urllib.parse.urlencode({'speaker': SPEAKER})}",
        data=query, method="POST", headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        output.write_bytes(response.read())


def main():
    script_path = Path(os.sys.argv[1])
    audio_dir = Path(os.environ.get("AUDIO_DIR", "data/audio"))
    audio_dir.mkdir(parents=True, exist_ok=True)
    script = json.loads(script_path.read_text(encoding="utf-8"))
    jobs = [("intro.wav", script.get("intro", {}).get("narration", ""))]
    for section_index, section in enumerate(script.get("sections", [])):
        for item_index, item in enumerate(section.get("items", [])):
            jobs.append((f"section_{section_index:02d}_item_{item_index:03d}.wav", item.get("narration", "")))
    jobs.append(("outro.wav", script.get("outro", {}).get("narration", "")))
    for filename, text in jobs:
        if text:
            synthesize(text, audio_dir / filename)
    print(f"generated {len(jobs)} narration files")


if __name__ == "__main__":
    main()
