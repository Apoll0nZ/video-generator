import json
import base64
import gzip
import os
from pathlib import Path

payload = json.loads(os.environ["GITHUB_EVENT_PAYLOAD"])
client_payload = payload.get("client_payload", {})
script = client_payload.get("script")
if script is None and client_payload.get("script_gzip"):
    compressed = base64.b64decode(client_payload["script_gzip"])
    script = json.loads(gzip.decompress(compressed).decode("utf-8"))
if not isinstance(script, dict):
    raise SystemExit("repository_dispatch payload does not contain client_payload.script_gzip")
Path("data").mkdir(exist_ok=True)
Path("data/script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"wrote data/script.json with {len(script.get('sections', []))} sections")
