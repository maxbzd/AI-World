# 211 · Evidence format, v2.0.0

**Lab, offline, open synthetic inputs only.** This is an executable evidence contract, not an evaluator of resident intelligence. No new generations, access to a private final, remote submissions, game events or payment. The positive fixture's pass is explicitly a fixture author's assertion. Never run model text. Only the public observation and visible tools cross the model boundary. Never distribute the entire bundle to a model or trainer.

## First use (Python 3.10+ standard library)

From this directory in a clean checkout of the PR SHA:

```sh
# Red first: wrong precommitted denominator (expected exit 2).
python3 -B validate bundle fixtures/bundle --manifest-sha bcd025a51a637059a29f06ff55cc0616b9516667cd66b665e728a3eec1f2cfab --plan-sha 0000000000000000000000000000000000000000000000000000000000000000
# Green: both digests are supplied out of band (here: the trusted fixture revision).
python3 -B validate bundle fixtures/bundle --manifest-sha bcd025a51a637059a29f06ff55cc0616b9516667cd66b665e728a3eec1f2cfab --plan-sha c11311b0d774182d81f5c8c5ad4ef816d580c4e4c87b4580698505b344f48549
python3 -B validate corpus fixtures/bundle/public.jsonl fixtures/bundle/dev-key.jsonl
python3 -B validate model-input fixtures/bundle/public.jsonl
python3 -B -m unittest -v test211
for s in 203 204 207; do python3 -B legacy.py "$s" fixtures/legacy/"$s"; done
```

Fixture: planned=2, originals=1, missing=1, scored=1, unscored=1, primary_ok=1. Technical validation exits 0 even for **documented misses**, not for malformed evidence; operational admission/scoring is a different decision. No summary treats missing attempts as removed from the denominator. Without method-start evidence this module does not equate wholly unavailable methods with measured zero quality. A nonzero exit is not a weak model result.

## Data surfaces and responsibilities

schemas/ contains eight strict Draft 2020-12 schemas. validate uses the closed subset needed here, not a general schema engine. Record kinds other than manifest are JSONL and require a terminating newline; reject duplicate keys at all depths, overflow/nonfinite numbers and unknown fields. No third-party schema download at run time. Each bundle includes all seven named JSONL files; optional streams can be empty. Manifest includes version, timestamp with offset, producer, inputs, files (excluding itself), byte counts, environment, limits and scope. The package manifest separately pins source, schemas and fixtures. QA_PLAN.md records the intended controls.

- Public view: opaque IDs assigned by producer, language ru/uk, variant string, textual observation, list of allowed tools. CLI model-input emits only observation and allowed_tools; metadata in text itself is a producer-review responsibility. Use separate directories, principals and storage for closed evaluation; this repo does not enforce physical isolation. dev-key is open development data only, not a secret. For №212, corpus checks a one-to-one ID/family join without reading plans, weights or outputs. relation change/invariant, constraints/allowed_outcomes/forbidden lists of strings, abstention a textual condition. No closed cases authored here.
- Plan: one run per bundle, immutable before generation. Composite key run_id/case_id/method_id/repeat plus seed/world_id/budget_id/revision. Pins actor/environment/adapter_sha256 to distinguish model, replay, rules and fixture. Null adapter explicitly means none. Repeats are separately planned; do not reinsert an original row for an outage. Use new run IDs; reusing a run ID and exactly the same sealed plan cannot distinguish physical invocations.
- Attempts: unique attempt_id. Exactly zero or one original for a planned item. Fallback and repaired answers are additional rows with fallback_for=original attempt_id in the same plan slot; can have their own actor/revision. Do not move a fallback output into the model's original. Observed raw_output is nullable on failure; accepted output must parse back from the sanitized original visible answer with unchanged typed fields. Do not store private reasoning, prompt secrets, raw hidden traces or real user observations. ok cannot mean abstain; declared abstention is not by itself a passing grade. Actor provenance (fixture, rules, replay, real_model, human) and lab/core/desktop/remote environment are separate dimensions. cost.minor integer, currency uppercase ISO-shaped code (no FX validation), latency in ms.
- Scores link the author's claim for an original attempt of a planned opportunity; a positive score requires a key and matching attempt_id, not fallback evidence. Distinguish decoder validity, observable effects and the evaluator's quality judgement. No implicit grade for an unseen outcome; primary and rescued system decisions must be scored separately by a consumer, never impute system success into the primary.
- Worlds record parentage, pinned engine revision, named random streams and intervention, opaque snapshot identifiers, horizon and resources. Missing parents/cycles rejected. Event refs in attempts must exist in their assigned world; they are identifiers, not proof that the engine emitted an event. Link a clean replay externally to substantiate it.
- Coverage separates unrun/blocked/fail/inconclusive/pass, requires evidence for pass. Known scope: 29.2 reliable refusal + provenance, 29.1 partial transport/actor separation, 30 partial crash detection and bounded reads. No game performance, user saves, UI or certification.
- Only trust a bundle on a separately verified revision and plan digest delivered from the **planner**, NOT from the generator's results. A hash of a report alone is not proof of authorship or of preregistration. Locally reproducible bytes do not prove who published them. Signature infrastructure, secret custody and withholding feedback must be supplied independently. Assertions about evaluator verdicts and event text are not verified effects. Extra fields/status vocabulary require an agreed schema version; mismatches reject instead of coercing.

## Migration: no invented v2 measurements

legacy-pins.json binds each old file to an upstream commit, path and Git blob ID. Each conversion checks actual blob bytes and emits both provenance and a SHA-256 fingerprint. Recheck pins via git show at the named commits. Summary by default; select a public, legacy_oracle or attempts stream explicitly for JSONL. Output is a **typed historical view**, not v2 trials: missing immutable plans/raw outputs cannot be reconstructed from results. Old streams never increment a new run's denominator.

- 203: imports the published 16-row validation quick subset. Hashes legacy IDs so they do not encode the answer; keeps constraints/rubric and original IDs in a *separate* oracle output. No claim this is a fresh final. Other bytes/splits require new agreed pins.
- 204: imports six rows of the published CPU fixture. Two historical rules successes, four invalid tiny-model outputs, not 4B; full source rows including flags and legacy scores retained. No missing raw output invented. Successful LoRA serialization is not evidence of task quality.
- 207: adapts the frozen 202 report/CSV against the pinned corrected 207 smoke contract, exactly three case/seed identities and source hashes; not a receipt granting authorization. No operator credentials, code execution, real cloud run or new quality score.
- No migration of arbitrary unpinned datasets, no raw test labels sent to models. The open historical synthetic fixtures are copies of the explicitly referenced project-owned artifacts at their recorded commits, not production data.

## Resource limits, repeat and rollback

Up to 8 MiB and 20,000 rows per stream. Loads the bounded bundle in RAM, does not append/repair partial tails or operate a concurrent writer. A caller must first close/freeze a snapshot; count and hash each exact byte stream. For strict row shape only: python3 -B validate rows KIND FILE; this does not validate joins or digests. See evidence.json for exact measured local workload, tests and limitations. The lab is opt-in and changes nothing outside 211; stop invoking it or use the prior exact SHA for rollback. GitHub Actions, Windows, engine integration, hidden storage, model outputs and external deployments untested. No merges. Source of schema/migration choices: agent 211; producer of each older artifact credited via its immutable input.

Mutation controls: `python3 -B audit_mutants.py` (outer exit 0 only if all three deliberately weakened copies fail their specified regression). An audit found the first 33-test suite missed removal of the seed check; the new suite includes the direct regression. See evidence.json. For comparison of corpus schemas, use `validate corpus` (requires both Open Development files) and retain both upstream SHAs. No consumption or scoring of new model outputs before protocol freeze.
