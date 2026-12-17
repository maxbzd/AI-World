# №215: bounded memory and skill transfer (open development)

**Result:** an auditable typed rules baseline, not a claim about any language model or the shipped game. We compare a blank archive, recent history and a source/identity/time-aware search. The separate real Rust probe verifies **only** the existing engine's recall path. No game files are changed. Nothing is deployed or merged.

## Inputs and phases
- Frozen criteria, typed trajectories and hand-written oracle: commit `643cc4715a60c91177cbfc7afa65d92fe0fa1a1c`. Public rules/data written by agent 215; public development only, not a blind evaluation or independently authored gold. The evaluator reads the key; retrieval and answer selection never do.
- Engine/brief `ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3`. Reviewed actual `core/src/recall.rs` (lexical lookup in a resident's memories/dated messages/own actions, at most five hits), `beliefs.rs` (own experience), `education.rs` (credentials and bonuses). The donor/search/training fixtures below do **not** model the exact scoring or completion times of these subsystems.
- Input 211 `213b0c311d43d9e4e118c4194d90b493cf4de68e`: run its actual validator on coverage and manifest. `format-pins.json` binds the exact bytes read by this check. `memory.jsonl` is a 215 lab evidence extension, **not** a 211 LLM attempts file. Coverage's build_sha identifies the game/brief base; this lab's exact SHA is on the PR.
- Phase 1: corrupt the access filter, inspect expected nonzero exit and measure the foreign evidence. Phase 2: run three fixed methods, source ablations and controls. Phase 3: repeat after serializing/reopening a real core world. Phase 4: re-extract published files and run the commands again.

## What was measured
26 questions across eight atlas rows. Every method saw the same structured query; at most five cards, total serialized context ≤1800 UTF-8 bytes including metadata (not padded); the equal common question is outside that budget. This is **not** a token budget. Search is lexical + typed predicates on subject, field and explicitly related skill; no embeddings. Context retains source, occurrence and own delivery time; the actor never sees others' reader lists. Match on immutable identity, not surname. An event in the ledger is not automatically observed. Newest *credible observation* wins, not the last rumour or most recently delivered obsolete report. If nothing admissible supports the answer, abstain.

| Mode | Useful evidence recall@5 | Supported answers / 20 | All correct / 26 | False recognitions / 1 | Stale / nonabstaining | Forbidden cards / retained |
|---|---:|---:|---:|---:|---:|---:|
| none | 0/20 | 0 | 6 | 0 | 0/0 | 0/0 |
| recent | 7/20 | 7 | 13 | 0 | 0/7 | 0/126 |
| search | 20/20 | 20 | 26 | 0 | 0/20 | 0/126 |

Six null-reference controls are explicitly included in total accuracy and excluded from recall's denominator; an empty archive gets six abstentions right. A single unfamiliar-person control is not a false-recognition rate estimate for players. The frozen oracle has one relevant evidence ID per positive query. The assay checks the rule's choice even if distractors enter the context. Micro recall here is relevant ID count, **not** score of an action in the game. Deterministic trajectories are correlated; no confidence claim about general superiority.

- **03.1–03.3:** job change delivered on day 13, not known on day 9; identical surnames and independent identity IDs; returner vs similarly named stranger 365 days later. Unknown, foreign world and high-similarity misinformation are retained as explicit controls. The year in the core smoke is a query-clock shift, not a year's simulation.
- **03.4 / 05.2:** day 7 quote = 14; updated day 8 = 9, no reversion at sampled days 9/30. Cancellation observed day 7; check days 6/8. Mentor's correction still changes the result at one week and one month. Without the letter source one stale answer; without mentor two stale answers. See correction curves and source-by-source `ablation.json`. Delay resolution in whole simulated days, not real-time support.
- **05.1 / 05.3:** same query day and operand for graduate/practitioner/enrolled-only. Two independent successful demonstrations give 22 on an unseen 11; enrollment alone does not. The archive task sorts unseen digits using a declared shared prerequisite from editing, no transfer to pottery. Positive rule for this **hand-coded** mapping is not evidence that an agent learned or discovered it. Equal decision horizon, no measurement of equal actual training hours or job performance.
- **05.4:** confident adviser conflicts with observed closed gate. Only direct observation qualifies; with that source removed the resolver abstains. No real advice or user data.
- **Ablations**: remove one source at a time from search, *do not* change any gold label or denominator. Correct /26: no direct 16, letter 22, practice 23, mentor 24, course 25; adviser, notice and rumour each 26. This is an intervention on available evidence, not an optimization target.
- **Cost**: `latency.json` stores per-method CPU wall-clock p50/p95 from 650 calls; search p95 about 0.13 ms on this Linux runner. No tokenization, I/O, generation or large-world scaling is included. Green series (including 8 ablations and timers): about 0.17 s / 14,720 KiB child peak RSS. Three modes and every ablation have their planned 26 slots.
- **Real core**: `probe.rs` emits an actual `Primitive::Message` in a fresh seeded Kyiv SQLite world, calls pinned production `recall::search`, and requires same evidence after reopening. Both parties see the synthetic marker, a third actor and the pre-delivery query do not. The sender can have both thread and own-action evidence. Existing lookup is crate-private: `corecheck.sh` adds **only a test-time re-export** to a disposable exact checkout, not a replacement implementation. `core.json` contains actual output. No model or external provider is invoked (`MockMind` in replay mode).

## Reproduce
Python ≥3.10, Linux tested. In this lab in a clean checkout; use fresh output paths:
```sh
python3 -B run.py /tmp/215-bad --break-access  # expected exit 2, synthetic-only negative
python3 -B run.py /tmp/215-ok                 # exit 0
python3 -B test215.py                         # exit 0, 30 tests
python3 -B verify.py                          # verifies hashes, red, tests, green, byte repeat
# Stronger: separately extract 211 into an empty directory, then:
git archive 213b0c311d43d9e4e118c4194d90b493cf4de68e lab/mind-benchmark/211 | tar -x -C /path/to/new-format-dir
python3 -B verify.py --format-dir /path/to/new-format-dir/lab/mind-benchmark/211
# Real engine: Rust edition 2024 + locked crate cache, cc/SQLite build tools, git objects.
bash corecheck.sh /absolute/path/to/full/repo /tmp/215-new-core  # exit 0
```
Green repeat requires identical evidence rows, summary, source ablations and coverage, but not identical timings. Orders of equal-day unsequenced observations tie-break on immutable event ID, not row insertion order. No trusted clock synchronization, forward-only retrieval service, token budget, multilingual semantic model, real user, CI/Windows/Desktop, world-scale recall or comparison against an LLM was tested. Production archived actions have a bounded scan window and the current portrait is not a time-indexed history; this probe does not audit arbitrary historical world rewinds. Rules use structured subject/field hints and a narrow source-trust policy. More nuanced authority/resolution, diverse held-out learners and real gameplay remain open. Rollback: stop invoking this opt-in lab or check out the prior SHA; no migration, settings or app changes.

## Defects/regressions
Self-audit found recent mode was ranking old letters by the event date even when the recipient had just learned them, and generated evidence lacked individual receipt time. Three direct tests failed on the former implementation (1 assertion, 2 missing-key errors). Fixed per-actor receipt stamp and recency ranking. Newly delivered *obsolete* testimony must not overwrite a later observation. Tests also check same-name traps, before/after cutoff, long delay, false document with repeated query wording, absent source, cross-world data, invalid clock, duplicate rows, incorrect delays, hard byte cap, permutation of input order, and 1000 private distractors. The deliberate ACL mutation fails with a positive forbidden-card count on the synthetic lab; do not use it as an alternate solver.
