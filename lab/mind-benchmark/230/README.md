# 230 | Preregistered open screening, not model rankings

**No new model output, model, GPU, cloud service, game, human panel, private final key, or API was used.** This is a statistical tool for the open phase, not independent custody of a closed test. Author: bench-230; independent confirmation pending. Atlas scope: 29 (29.1 and 29.2 estimands, confounding, provenance gates; actual leaks/engine incidents require №229/213/223).

## Frozen before the synthetic experiment

First branch commit [7970729](https://github.com/maxbzd/AI-World/commit/7970729f392cf278ba9b8d7a69d35356f16e79f0) contains only `protocol.json`, SHA-256 `bf04c0e1632bf7b633cf87aafca90fe7e20e526ab3e10845833fd1aaba92173c`. Upstream brief SHA `ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3`. No candidate answer, new real score or blinded final was inspected. The commit is a public historical commitment, not a custodian's signature. New questions, endpoint families, arms, cohorts or margins require a new version, not an edit to this one.

| Stage | Acceptance | Result on synthetic controls |
|---|---|---|
| Red | Bad digest, duplicate plan/slot or wrong original rejected | CLI exit 2; unit regressions |
| Pairing | Both variants correct **and** relation upheld, no late replacement; equal languages/seed then families then domains | Symmetric A/B; full denominator and leave-one-out |
| Clusters | Synthetic repeated languages, repeated world and unequal-sized domains cannot inflate n | 96 bilingual measurements per arm → 48 independent family blocks at most; 48 sharing one root → one block; 8 worlds → 8, not residents × days |
| Safety | One recorded prohibited incident blocks, even without a quality estimate | Fixed missing-stratum/unstarted-arm early-return masking; retained red regression |
| Calibration | Reproduce predetermined Monte Carlo and power checks, report uncertainty | stats.json; no real outcomes |
| Acceptance | Independently fetch branch files at the PR head SHA; run tests, regenerate stats, validate bytes | See PR description for published SHA and verification |

## How to reproduce (inside lab/mind-benchmark/230)

Linux, CPython 3.12.16, standard library only. `exercise.py` uses Python 3.12's binomial sampler; exact simulation byte identity is checked on that version. Never execute model outputs. No installation, network, credential or training requirement.

```sh
D=$(mktemp -d)
python3 -B exercise.py "$D"
# Deliberately wrong trusted hashes: must reject, exit 2.
python3 -B analyze.py "$D/plan.json" "$D/scores.jsonl" 0 0 q4 rules
# Authentic known fixture: exit 0; output is not a deployment certificate.
python3 -B analyze.py "$D/plan.json" "$D/scores.jsonl" \
  9da619119925b3473f174f0c0859bedf59fa1c1be2e9aca8faa0fd41c93f74a9 \
  6c77c30bdfa12b61a1d414c958d15e34afa2bf5390fb43dba75c0fed3b96c783 q4 rules
python3 -B -m unittest -v test230
python3 -B exercise.py > "$D/stats.json"
cmp stats.json "$D/stats.json"
python3 -B verify.py
```

Rollback is to stop using this isolated directory. No game, account, workspace dependency, or workflow changed.

## Input boundary and handoff to №211/213/223/233

The CLI consumes an **evaluator-produced paired projection**, *not raw generations or raw №211 scores*. The independent planner supplies the first hash and the evaluator separately seals the projection hash. The SHA is not proof of authorship; compare through a trusted channel, never trust hashes self-reported by a submitted model. №211 must first validate original plan/attempt/evaluator records (including origins/cross-run IDs). №213 supplies A/B admissibility, semantic relation, guard labels and event-backed evidence on the exact revision. An unsupported effect must not become a score of true. No production bridge or semantic judge is implied. The generated JSON files from `exercise.py DIR` are a complete minimal working example. Do not feed synthetic records to a real leaderboard.

- Plan unit family: 8 prescribed strata × 6 families each, two languages, one preregistered screening seed. Each family's root is its **independent founding world**; supply same root for related forks. Unit world: 8 paired root worlds, language = aggregate. Supply a bounded binary paired-world endpoint from the prespecified intervention, not each resident or each day. Other world endpoints (money, choices, human interest) are separate descriptive analyses, not pooled here. Crossed or unknown parentage not expressible by a single root requires upstream grouping under a common ancestor, or no independent inference. Origin and validity of independence are not established by the CLI.
- Per plan slot/arm the evaluator either records a scored pair or a documented timeout/invalid/error/block. a_valid and b_valid pertain to the two condition variants of that **one** method; relation_ok is a semantic score, not literal string equality. Obligation to abstain, multiple acceptable paths, and refusal handling must be assessed **before** projection. Correct abstention is scored using the rubric, not automatically. Each projection row matches the pinned method_revision (field revision), run_id and budget_id. Omissions count as zero for a started method; best/worst sensitivity imputes missing rows in opposite directions; documented failures stay failures. A wholly unavailable method is not a loser. If an entire domain has no records in one arm, no global quality estimate; already confirmed incidents still reported. Do not remove hard families or count repeated technical retries.
- Per prespecified eligible family, guard_errors maps each expected error to true/false/unknown (null); unknown never meets noninferiority. Conditional guard populations are equally weighted across eligible families; language-specific errors use only that language. incidents/exposure count events/opportunities separately for each named gate. A root with an event enters the iid exposed-block risk calculation once; members of one cluster are not iid trials. Upper bound shown only for known exposure (one-sided Clopper–Pearson, per-gate/per-method multiplicity). It is a block-risk bound, **not** a per-opportunity estimate or proof of safety. Unknown base rates and selected worlds preclude population claims.
- Per-protocol selection: four named models vs rules and two parent-style contrasts, no attribution of Agents-A1 benefit to a specific training treatment. Model, resident system and game are distinct tracks. Compare original vs rescued result separately. Diagnostic baselines (frequency, first, seeded random, historical and better rules), exact own adapters vs same base, and strongest eligible dev rival belong in disclosures and a *separate* preregistration for any confirmatory final; no data for them here. Tie on dev → lexical ID; unavailable variants not imputed.

## Why 48 is a pilot

Differences are bounded in [-1,1]. If independent root blocks have normalized weights w, Hoeffding's two-sided tail bound gives radius sqrt(2 log(2K/α) sum(w²)), K=36 and α=.05. The family difference is averaged over its language/seed outcomes before computing these weights. Shared worlds are aggregated conservatively. No variance estimated as zero, no bootstrapped twins, no distribution assumption within a root. This is intentionally more conservative than asymptotic or bootstrap intervals; fixed public families are not a random sample. Even if a bound clears a threshold, open comparisons are descriptive. No superiority claim from unsigned synthetic data. Practical gap >+5 pp (adjusted lower bound); harm upper <−5 pp; equivalence strictly inside ±5 pp; otherwise inconclusive. Error noninferiority requires the simultaneous upper bound <+2 pp; it is not automatic product acceptance.

For confidence radius plus lower-tail fluctuation at β=.1 to fit between .05 and .10, a **sufficient, not necessary**, design is **14,208 independent, balanced families**, 170,496 original calls per method with two conditions × two languages × three final repeats. The distribution-free 90%-power gap at n=48 is **91.0 pp**; it is not plausible to settle a modest gap here. At assumed family SD=.15/.30/.50/1 the normal-approximation sample sensitivities are 184/728/2,008/8,024; these are *not* a replacement for the registered interval. No pilot dispersion was estimated from real responses; no budget for these samples authorized.

Fixed-seed simulations: 24 cells × 5,000 trials of paired whole-family differences; discordance .20/.80, true gaps 0/.05/.10/.20. In the high-discordance +.10 cell, observed power 0/5,000 at 48 families (95% Wilson upper 0.0768%), 10/5,000 at 512, 4,959/5,000 at 14,208. At the .05 null boundary and high discordance false wins 0/5,000 at each size; not evidence of *zero* risk. stats.json gives all cells and intervals, including interval coverage. Multiplicity is bounded analytically across all 36 contrasts, not estimated from independent model trials. All MC intervals are per-cell descriptive. Bench on one x86_64 CPU process: simulation 0.29 s, peak 13,568 KiB; machine/time dependent. Tests do not measure RAM/latency of any candidate.

## Limits and next decision

Do not rank models from this PR, auto-enable a candidate, or spend quota. No private holdout, independent evaluator, new model output, game delta, Windows, or GPU run. No statistical proof of "consciousness". For a real final: independently generate and commit held-out units, validate ancestry, choose and hash methods/configuration/evidence conversion and opportunity rules, freeze the sample and multiplicity using a separately budgeted pilot; inspect final once. Treat missing independent custody/power as a blocker rather than extending until significance.
