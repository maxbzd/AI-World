#!/usr/bin/env python3
"""Measure the already bundled study-v1 network; NOT a language model or a gameplay day."""
import argparse
import hashlib
import json
import math
import statistics
import time
from pathlib import Path

def forward(net, x):
    return net["bias"] + sum(o * max(0, b + sum(w*z for w,z in zip(row,x,strict=True)))
            for row,b,o in zip(net["w"],net["b"],net["out"],strict=True))

def main(lab):
    raw=(lab/"study-v1.json").read_bytes()
    weights=json.loads(raw)
    cases=json.loads((lab/"fixtures.json").read_text())
    assert weights["version"]=="study-v1" and len(cases)==len(weights["formats"])==6
    worst=0.; times=[]
    for i in range(60):
        start=time.perf_counter_ns()
        for x,expected_p,expected_gain in cases:
            p=1/(1+math.exp(-forward(weights,x)))
            gain=forward(weights["gain"],x)
            worst=max(worst,abs(p-expected_p),abs(gain-expected_gain))
        times.append((time.perf_counter_ns()-start)/1000)
    if worst>=.00001: raise RuntimeError("embedded fixture parity failed")
    return {"source":"existing study-v1 weights, Python numeric inference on 6 known game feature fixtures, not an LLM or predictive-quality evaluation",
            "weights_bytes":len(raw),"weights_sha256":hashlib.sha256(raw).hexdigest(),"passes":60,
            "formats":len(cases),"max_reference_error":worst,"median_us_per_six":round(statistics.median(times),2),
            "uses_gpu":False,"generates_character_dialogue":False}
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--lab",type=Path,default=Path(__file__).resolve().parents[2])
    print(json.dumps(main(ap.parse_args().lab),sort_keys=True))
