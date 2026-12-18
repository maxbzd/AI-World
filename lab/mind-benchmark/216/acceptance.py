"""Gate 08.4; returns 1 for the confirmed engine defect, not a green verification."""
from pathlib import Path
from lab import strict,core
r=strict(Path('core.json').read_text());core(r)
if r['life']['actions'][0]['ok']:raise SystemExit('FAIL 08.4: deceased actor action took effect on the direct core interface')
