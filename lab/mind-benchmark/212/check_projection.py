"""Check the output of the independent #211 model-input projection; no generation."""
import sys
from build import ROOT,decode,projection
want=[projection(decode(l)) for l in (ROOT/"public.jsonl").read_text().splitlines()]
try:
    for row in want:
        if decode(next(sys.stdin))!=row:raise ValueError("projection changed contents/order/fields")
    if next(sys.stdin,None) is not None:raise ValueError("extra input")
except (ValueError,StopIteration) as e:
    print("REJECT: projection mismatch",e,file=sys.stderr);raise SystemExit(2)
print("OK: 192 projected observations, only observation + allowed_tools.")
