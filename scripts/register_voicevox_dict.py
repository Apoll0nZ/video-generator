"""Register per-run readings in a running VOICEVOX Engine."""
import csv
import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

BASE = os.environ.get("VOICEVOX_URL", "http://127.0.0.1:50021").rstrip("/")
SPEAKER = int(os.environ.get("VOICEVOX_SPEAKER", "12"))


def add(surface, pronunciation, accent_type=1, word_type="PROPER_NOUN", priority=9):
    query = urllib.parse.urlencode({
        "surface": surface, "pronunciation": pronunciation,
        "accent_type": accent_type, "word_type": word_type, "priority": priority,
    })
    request = urllib.request.Request(f"{BASE}/user_dict_word?{query}", method="POST")
    with urllib.request.urlopen(request, timeout=20):
        pass


def main():
    script = json.loads(Path(os.sys.argv[1]).read_text(encoding="utf-8"))
    words = {}
    script_surfaces = set()
    script_text = json.dumps(script, ensure_ascii=False)
    for section in script.get("sections", []):
        for item in section.get("items", []):
            if item.get("name"):
                script_surfaces.add(item["name"])
            if item.get("reading") and item.get("reading_source") != "fallback":
                words[item["name"]] = item["reading"]
    csv_path = Path(os.environ.get("BASE_DICTIONARY", "data/product_pronunciation_dictionary_complete.csv"))
    if csv_path.exists():
        with csv_path.open(encoding="utf-8-sig", newline="") as file:
            for row in csv.DictReader(file):
                if (row.get("surface") in script_surfaces or
                        row.get("surface") in script_text) and row.get("pronunciation"):
                    words[row["surface"]] = row["pronunciation"]
    for surface, pronunciation in words.items():
        try:
            add(surface, pronunciation)
        except Exception as exc:
            print(f"warning: could not register {surface}: {exc}")
    print(f"registered {len(words)} per-run words")


if __name__ == "__main__":
    main()
