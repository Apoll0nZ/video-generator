import json
import os
from pathlib import Path

payload = json.loads(os.environ["GITHUB_EVENT_PAYLOAD"])
script = payload.get("client_payload", {}).get("script")
if not isinstance(script, dict):
    raise SystemExit("repository_dispatch payload does not contain client_payload.script")
Path("data").mkdir(exist_ok=True)
Path("data/script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"wrote data/script.json with {len(script.get('sections', []))} sections")
