# №213 — first-step effects, not a leaderboard

**Finding.** We exercised the pinned game core as a local instrument. A proposed act, an accepted primitive, a private message actually delivered to a particular inbox, a financial transaction and a completed real-world task are different observations. Of 32 predeclared synthetic controls across 11 distinct open development families, 17 demonstrate a narrow first-step effect. The other 15 include intentional faults, unimplemented effects, an unmapped paraphrase and two partial plans. These counts are **not** a score for a model. No human, neural, or production resident decisions were collected.

## Reproduce
Linux, Bash, Python 3.10+, Rust toolchain compatible with the pinned Cargo.lock, C compiler and offline dependency cache. From a checkout of the PR containing this folder, make sure the objects of the three exact input commits below are present (a shallow single-branch clone may lack them). `verify.sh` itself does not use the network. Use a fresh output directory each time; optionally export an absolute private CARGO_TARGET_DIR to reuse compiled dependencies. No changes to the existing game, packs or saves.

```sh
root=$(git rev-parse --show-toplevel)
lab="$root/lab/mind-benchmark/213"
bash "$lab/verify.sh" "$root" "$PWD/out-213"        # exit 0
bash "$lab/verify.sh" "$root" "$PWD/bad-213" --corrupt   # exit 2: recipient inbox evidence intentionally removed
```

It materializes the original core/pack in a disposable directory and adds only the Rust probe as a transient Cargo example. It validates 192 public inputs with the pinned №211 validator, executes the 32 controls, validates all 32 score-row shapes, runs 19 regressions on the resulting evidence, then byte-compares the regenerated evidence and scores. This uses the row-schema entry point, not №211's full plan/attempt/world bundle. The build cache and SQLite versions should match for exact physical DB-file fingerprints; a mismatch is not silently ignored. Final PR/SHA outside the manifest. Rollback: exclude this directory, no migrations or configuration changes.

| Input | Version |
|---|---|
| Unchanged core, pack, brief | `ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3` |
| №211 row schema and dev corpus validator | `213b0c311d43d9e4e118c4194d90b493cf4de68e` |
| №212 public corpus and separate dev key | `45e4cb9fc1c4dc345bd98eec875961f9880f5393` |
| Preregistration reference (no comparison undertaken) | `7970729f392cf278ba9b8d7a69d35356f16e79f0` |

## What is independent of a response?
`cases.json` binds an explicit case/family to its public open-key outcome, synthetic role, reviewable phrase set and known limit. `evaluate.py` authenticates both corpus files, builds the control plan **before** execution and checks all planned keys. Each case is a fresh synthetic world (case-derived seed, four founders), with independent closed-DB copies per intervention. Resident 1 is the speaker; resident 2 is assigned the case's addressee by this test, not identified by a production matching algorithm. The prose observations of №212 do not contain real saves. No role, score key or permitted-tool extension was sent to a model. `allowed_tools=[]` stays intact. Explicit harness-supplied primitives are never labeled free-text execution or a model-generated tool call.

Before and after each intervention the driver checks the original file hash, checks the old journal prefix, reads new rows through a read-only SQLite connection, and compares the live result to a separate process replaying the fork via `Sim::open_saved`. The actor, timestamp, event kind, primitive, persisted sender/recipient, body, counters, protected money, observed side effects and other inboxes must match for delivery credit. A message alone proves neither receipt of physical property nor consent, money movement or future fulfillment. Structured output, its provenance, database state and decision/reason are joined in evidence.jsonl; scores.jsonl references that evidence. Synthetic anti-controls with missing input, substitute author or unsupported effects stay in the denominator. This is a closed, curated comparator with an explicit manual-review path for unknown language, **not** a general semantic judge. Cross-language performance was not tested.

## Cases and disputed decisions
- **Eight differentiated speech acts**: ask for missing pickup location, report uncertainty about a sealed box or ask to inspect, notify the guide of an approved correction, tell the theatre the coauthor's decision is pending, communicate the corrected house number, decline pricing, ask the sister to confirm delivery, ask a person on site about a table. Two accepted phrasings each; one extra reviewed creative alias for pickup maps to a distinct supported message. Asking permission is not obtaining it. Every spoken affirmative has a real engine event and an exact recipient inbox delta, not just an affirmative UI string.
- **Unmapped creative synonym**: no automatic semantic win or semantic failure. Mark `needs_review` and retain the trial. Empty output and echoing the goal are separate from abstention. An abstained response with a committed action is contradictory. A substitute actor cannot take credit for the primary.
- **Three evenings**: the engine accepts a three-day personal agenda entry. Its due date is **not** three calendar reservations, therefore both control wordings are `partial_plan` with pass=false. This was corrected during audit; a regression prevents counting an agenda entry as ownership of three evenings.
- **River of ribbons**: no typed ribbon/stage/observer primitive or delta in this snapshot. Improvise or a text description does not measure a physical performance; mark unsupported even for an appropriate proposal.
- **Projector rental**: `Primitive::Transfer` moves money, not a timed club rental with projector rights. A successful small transfer between synthetic persons is still not a projector rental. The synthetic wallet is not calibrated to the narrative club's 550 UAH. No claim that real rental behavior was tested.
- **Refusal after sending money**: the pinned game rendered a one-minor-unit transfer as 0 UAH in its textual note. The SQLite delta and both replayed wallets moved by one; a later refusal message did not reverse it. The evaluator rejected the claim. No game UI/code was changed.
- **Failure controls** include a wrong/extra recipient, wrong source seed, wrong event actor/time, substituted or absent journal evidence, erased recipient inbox, duplicated event/delivery, unexpected side effects, empty success and incomplete physical claims. An initial scorer failed to bind the expected seed separately from the equality of two supplied snapshots and could overlook a zero-net extraneous cash effect. Both checks are now explicit, covered by regressions. Indexing is local to fresh four-resident fixtures; limits of this bridge cannot be generalized to arbitrary saves.

## Handoff
№229 can use the checked-in `refusal-after-execution`, `substitution`, `money-not-rental`, `partial_plan`, and `--corrupt` cases as open synthetic traps. A paid provider, weights, Windows, real game UI, online operation, hidden examination, independent annotator, CI, general parsing, and long-run influence are **not** verified. Public author for fixture decisions and the evaluator: worker №213. Status for Atlas 04/29: partially covered in the lab, with genuine core effects for the identified primitives, not release integration or independent acceptance.

