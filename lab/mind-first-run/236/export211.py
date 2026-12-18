"""Offline export of strict №211 JSONL from independently validated provider attribution.

Nothing in this tool authenticates a provider response or infers a charge.
It binds the bytes of already authenticated evidence.
"""
import argparse
import json
import re
import sys
from pathlib import Path

import jsonschema
import run236 as r

ROOT = Path(__file__).resolve().parent
GATE = "kaggle-verified-final-attribution/v1"


def needs(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path, limit):
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    needs(0 < len(raw) <= limit, "file_size")
    return raw


def object_only(raw):
    def pairs(items):
        obj = dict(items)
        needs(len(items) == len(obj), "duplicate_key")
        return obj
    def constant(value):
        raise ValueError("non_finite")
    value = json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)
    needs(type(value) is dict, "expected_object")
    return value


def is_sha(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{64}",value) is not None


def export(result_dir, attribution_file, trusted_state_sha256, trusted_billing_sha256):
    needs(is_sha(trusted_billing_sha256), "trusted_provider_billing_required")
    needs(is_sha(trusted_state_sha256), "trusted_result_digest_required")
    attribution_bytes = read(attribution_file,64 << 10)
    needs(r.sha(attribution_bytes) == trusted_billing_sha256, "provider_billing_digest")
    statement = object_only(attribution_bytes)
    needs(set(statement) == {"schema","provider_execution_id","state_sha256","source_evidence_sha256","charge_by_attempt"}
          and statement["schema"] == GATE and type(statement["provider_execution_id"]) is str
          and 0 < len(statement["provider_execution_id"].strip()) <= 256
          and is_sha(statement["source_evidence_sha256"]), "provider_billing_shape")
    sb = read(result_dir/"state.json",1 << 20)
    needs(statement["state_sha256"] == trusted_state_sha256 == r.sha(sb), "billing_result_binding")
    state = object_only(sb)
    m = object_only(read(ROOT/"manifest.json",64 << 10))
    runner = m["transfer"]["run236.py"]["sha256"]
    receipt = object_only(read(result_dir/"receipt.json",4 << 10))
    needs(receipt == dict(schema=1,state_sha256=trusted_state_sha256,state_bytes=len(sb),
                         runner_sha256=runner,status=state.get("status")) and state.get("schema") == 1
          and state.get("runner_sha256") == runner and state.get("revision") == r.REV
          and state.get("public_sha256") == r.sha(r.PUBLIC.encode()), "result_receipt")
    needs(state.get("status") in ("complete","partial") and state.get("billing") == r.billing(False)
          and state.get("weights_verified") is True and state.get("attempts") == [], "unpriced_remote_result")
    observed = state["unpriced_attempts"]
    raw = state["primary"]
    ids = [record["case_id"] for record in raw]
    planned = [x["case_id"] for x in r.rows()]
    needs(1 <= len(observed) <= len(raw) <= len(planned) and ids == planned[:len(raw)]
          and state["started"] == planned[:len(state["started"])] and len(raw) <= len(state["started"]),
          "result_cases")
    # An interruption can leave a durable original with no classification.
    needs(observed == [r.unpriced_attempt(x) for x in raw[:len(observed)]], "raw_attempt_binding")
    if state["status"] == "complete":
        r.complete_state(state,r.rows())
    by_id = statement["charge_by_attempt"]
    needs(type(by_id) is dict and set(by_id) == {x["attempt_id"] for x in observed}, "provider_attribution_coverage")
    schema_bytes = read(ROOT/"audit-schema"/"attempts.json",64 << 10)
    needs(r.sha(schema_bytes) == m["provenance"]["contract211"]["sha256"]["attempts.json"],"contract_schema")
    validate = jsonschema.Draft202012Validator(object_only(schema_bytes)).validate
    result = []
    for row in observed:
        cost = by_id[row["attempt_id"]]
        needs(type(cost) is dict and set(cost) == {"minor","currency"} and type(cost["minor"]) is int
              and cost["minor"] >= 0, "provider_attribution_cost")
        exported = dict(row,cost=cost)
        validate(exported)
        result.append(exported)
    return "".join(r.canon(x)+"\n" for x in result)


def main():
    p = argparse.ArgumentParser(__doc__)
    p.add_argument("result_dir",type=Path)
    p.add_argument("attribution",type=Path)
    p.add_argument("--trusted-state-sha256",required=True)
    p.add_argument("--trusted-billing-sha256",required=True)
    a = p.parse_args()
    try:
        sys.stdout.write(export(a.result_dir,a.attribution,a.trusted_state_sha256,a.trusted_billing_sha256))
    except (TypeError,ValueError,KeyError,OSError,RecursionError,jsonschema.ValidationError,r.Stop):
        print("Refused: exact independently verified attempt attribution and official result are required.",file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
