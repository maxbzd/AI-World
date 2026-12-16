"""Print a single Cargo integration-test executable from --message-format json."""
import json
import sys
from pathlib import Path
records = [json.loads(row) for row in Path(sys.argv[1]).read_text().splitlines() if row.strip()]
binary, = [p["executable"] for p in records if p.get("reason") == "compiler-artifact"
             and p["target"]["name"] == "music124" and p["profile"]["test"]]
if not binary or not Path(binary).is_file():
    raise SystemExit("Missing music124 test binary")
print(binary)
