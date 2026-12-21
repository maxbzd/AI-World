"""Verify the captured independent case. Ordinary success is NOT month acceptance."""
import argparse, hashlib, json
from pathlib import Path
from oracle import evaluate, mutations
HERE=Path(__file__).resolve().parent
def verify_shared_probe(gate, artifacts, tools):
    probe=gate.get("calendar_view")
    if not isinstance(probe,dict) or set(probe)!={"returncode","stderr"}:
        raise ValueError("missing or incomplete shared-save calendar probe")
    if type(probe["returncode"]) is not int or probe["returncode"]<=0:
        raise ValueError("shared-save calendar probe did not record an application refusal")
    if not isinstance(probe["stderr"],str) or not probe["stderr"].strip():
        raise ValueError("shared-save calendar probe has no diagnostic")
    # Byte-for-byte check applies only to the recorded combination of shipped
    # binaries. A locally rebuilt binary can format its diagnosis differently.
    if all(artifacts[k]==tools[k]["hash"] for k in ("stock","group","chat","calendar")):
        canonical=json.dumps(probe,ensure_ascii=False,sort_keys=True,separators=(",",":"))
        if hashlib.sha256(canonical.encode("utf-8")).hexdigest()!=tools["shared_save_probe"]["sha256"]:
            raise ValueError("shared-save calendar probe differs from the pinned capture")

def verify(row, *, compare_binary_hashes=True):
    failures=evaluate(row["plan"],row["observations"])
    if any(problem.startswith("source:") for problem in failures):
        raise ValueError("invalid source lineage: "+", ".join(failures))
    if row["failures"]!=failures:raise ValueError("recorded verdict disagrees with independent oracle")
    if row["changed_native_inputs"]:
        if not {"recipient","time","visibility"} <= {s.split(":")[0] for s in failures}:raise ValueError("native mutation undetected")
    else:
        if failures:raise ValueError(failures)
        variants=mutations(row["plan"],row["observations"])
        if row["mutations"]!=variants or not all(variants.values()):raise ValueError("export mutation undetected")
    controls=row["off_controls"]
    if set(controls)!={"stock","group","chat","calendar"} or any(v!=controls["stock"] for v in controls.values()) or controls["stock"][0]<=0:
        raise ValueError("missing or non-identical stock/OFF control")
    if row["plan"]["busy_control"]["stock_journal_sha256"]!=controls["stock"][1]:
        raise ValueError("availability evidence belongs to a different control")
    tools=json.loads((HERE/"tools.json").read_text())
    if compare_binary_hashes and row["executables_sha256"]!={k:tools[k]["hash"] for k in controls}:raise ValueError("executable mismatch")
    if row["month_accepted"] is not False:raise ValueError("separate worlds cannot certify the month")
    gate=row["shared_save"];dm=gate["private_handoff"]
    verify_shared_probe(gate,row["executables_sha256"],tools)
    if gate["visible"] is not True or not dm or dm["reader"]!=gate["viewer"] or dm["writer"]!=gate["host"] or dm["visible_to_recipient"] is not True:
        raise ValueError("unverified public/private handoff")
    if dm["source_rows"]!=[[gate["club_ref"],"local121"],[gate["bulletin_ref"],"local121"],[dm["invitation_ref"],"messenger117"],[dm["consent_ref"],"messenger117"],[dm["private_ref"],"messenger117"]]:
        raise ValueError("handoff lineage")
    seqs=[s for s,_ in dm["source_rows"]]
    if min(seqs)<=0 or seqs!=sorted(set(seqs)):raise ValueError("handoff ordering")
    return failures
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("report",type=Path,nargs="+")
    p.add_argument("--require-month",action="store_true",help="CI admission: returns 2 until a single product supports the whole path")
    p.add_argument("--allow-rebuilt",action="store_true",help="locally built executables can have a different binary digest; still print hashes in the case report")
    o=p.parse_args()
    for f in o.report:
        r=json.loads(f.read_text());findings=verify(r,compare_binary_hashes=not o.allow_rebuilt)
        print(f"{f.name}: component evidence verified; {len(findings)} expected native negative-control deviations; April NOT ACCEPTED")
    return 2 if o.require_month else 0
if __name__=="__main__":raise SystemExit(main())

