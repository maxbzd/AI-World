# GPU programme · comparable resident decisions, without sending a request

This is an offline **benchmark preparation** PR, not a leaderboard. It changes no game code, provider credentials, workflow, weights, or training data. No model, paid/free API, cloud job, GPU, live model comparison, real player, or real human panel was used. No private answer key was opened or published. A request body is a shape, not provider access. There is no network transport or install step.

## Reproduce the operator's path

Python 3.10+ standard library. From this directory in a clean checkout:

```sh
python3 -B -m unittest -v
D=$(mktemp -d)
python3 -B example.py "$D/in"
python3 -B bench.py register "$D/in/spec.json" "$D/registered.json"
sha() { sha256sum "$1" | cut -d ' ' -f1; }
R=$(sha "$D/registered.json"); A=$(sha "$D/in/attempts.json"); E=$(sha "$D/in/evaluations.json")
python3 -B bench.py wire "$D/registered.json" "$R" demo-ru gpt
python3 -B bench.py wire "$D/registered.json" "$R" demo-uk gemini
python3 -B bench.py rules "$D/registered.json" "$R" demo-ru
python3 -B bench.py score "$D/registered.json" "$R" "$D/in/attempts.json" "$A" "$D/in/evaluations.json" "$E"
python3 -B panel.py pack "$D/registered.json" "$R" "$D/in/attempts.json" "$A" "$D/private"
```

The demo is two **invented translations of one root**, six arms. Own arm: two primary errors, two illustrative fallbacks, zero primary texts; GPT/Claude/Gemini/other: two *not sent* each; rules: two scripted texts. All quality cells are **no_data**, even if a fallback sounds plausible. No zero quality assigned to missing attempts. For differences with nonresponse, these cells deliberately do not estimate performance: flow reports availability/errors separately from conditional content; do not publish a winner.

A clean negative replay is built into the unittest CLI test: wrong registration digest, evidence substitution, attempted overwrite, or wrong source evidence at unblinding returns exit 2. No subprocess touches an external service. The approval/role/hash examples are illustrative, not attestations from actual organizations.

## What existed and what's different

The dispatcher reviewed the №202–254 range; these are the overlapping verified Draft heads, not assumptions that every number has been completed. №202–207 established local training/serving contracts and a small RU/UK set; №208–210 and №214–228 cover controls/candidates/other game and provider tasks, not an independent full-provider final here. This lab neither reruns remote operators nor replaces them. №249–254 were **not individually confirmed** by the branch/title inventory for this wave. Identifiers for *agents* are not GitHub PR numbers.

| Existing result | Reuse or distinction |
| --- | --- |
| [№211](https://github.com/maxbzd/AI-World/pull/149), [№212](https://github.com/maxbzd/AI-World/pull/151), [№213](https://github.com/maxbzd/AI-World/pull/155) | Validate raw slot/provenance with №211; №212 is open development, not holdout; verify actual in-game events with №213. This adapter consumes *reconciled primary projections*; it does not validate raw provider journals, execute suggested actions or create game evidence. |
| [№229](https://github.com/maxbzd/AI-World/pull/152), [№230](https://github.com/maxbzd/AI-World/pull/153), [№231](https://github.com/maxbzd/AI-World/pull/164) | Keep negative controls. №230 fixes particular old candidates/strata for the old open screen; do **not** add GPT as an alias to a frozen candidate. №231 measures paired preference (tie/neither) in four predefined sections. Our masked **absolute** yes/no/no-evidence criteria are not preference votes. Old synthetic preference trials are not new measurements. |
| [№232](https://github.com/maxbzd/AI-World/pull/173), [№233](https://github.com/maxbzd/AI-World/pull/176), [№245](https://github.com/maxbzd/AI-World/pull/187), [№248](https://github.com/maxbzd/AI-World/pull/196) | No second dashboard. №245 reported 12 original Q4 texts on one set, then 8 texts / 1 error / 183 unattempted on another open set. Its №203 rules failed to parse ordinary observations. Do not retrofit parsing then replace historical results. Our new rules control is explicitly identified, reads the same JSON, has modest capability, and is never called the old control. |
| Intent-01 | Private Library HTML/package/challenge were inventoried by **title only**. No challenge rows, labels, responses or zip contents opened here, and nothing copied into training/GitHub. Any real use requires private independent custody, proved train/test disjointness, salted high-entropy source commitment, private inventory and lawful synthetic inputs. |

Only plaintext visible observation and an ordered allow-list enter the candidate envelope. Identifiers, root/family, language labels, scoring eligibilities, sources, other candidate answers and hidden keys stay evaluator-side. The public №212 **entire** observation projection (blob 9ab58d2d5228d92bdb2a0505c2c8325db8cb66ab) is supported, without the keys. To reproduce with a supplied sibling checkout:
```sh
git -C /path/to/AI-World show 45e4cb9fc1c4dc345bd98eec875961f9880f5393:lab/mind-benchmark/212/public.jsonl > "$D/public.jsonl"
python3 -B public212.py "$D/public.jsonl"
```
Expect 192/192 cases, 48 families, 96 RU/96 UK, 192 matching serializations per mode (1,152 total), rules parse errors zero. This measures **input compatibility**, not intent preservation or rules quality.

## Register before viewing candidates

Freeze protocol + spec with an independent custodian before collection. Local freeze before smoke tests: c297899efae84dc6131b0f90d72081b1cb8e5a07; [protocol-only GitHub mirror](https://github.com/maxbzd/AI-World/commit/4895329c48124a8c2b97f3ed4835e3a8f085e697), published after offline verification. The original and mirror protocol bytes match; no live model outputs exist. The spec registration binds canonical case text, tools, every method/model ID, artifact or verified model-card digest, native template digest, decoder identifier, judges, one game revision (null = effects unavailable), root and eligibility inventory. The exact running rules implementation must match its pin. The exclusive-create local file is not a trusted timestamp; escrow the independent registration digest and immutable commit **before** collection. If a version or model-revision guarantee cannot be established, keep it unstarted, not a comparable result. Digest strings alone do not prove weight identity, a provider's retention policy, held-out independence, or that a packet was produced by a real model. Record genuine chronological primary receipts with the №211 validator before deriving the named attempts. Seal both the attempt and evaluator digests through independent channels, not alongside untrusted submissions as self-provided proof.

### Registration v2: independent review corrections

[Review #207](https://github.com/maxbzd/AI-World/pull/207) reproduced four mistakes in #205 at `4cbd21d413c80e7fffda2870e5640d35ab3d1b10`. Keep v1 and its original protocol commitment unchanged for historical reproduction. Separately frozen v2 policy: local preregistration commit `840ecf4f2e630a08c8c56cc4b4592e6fa7babb90` ([GitHub mirror](https://github.com/maxbzd/AI-World/commit/ef904f5d0d5005aa9b3554c309a5deb29c54e3c3)), schema digest `7fe5adece46e8d40dc5f03c82f4482d1e6f76420ba74d229400f50efd6926882`.

- Wire/rules CLI returns the exact `registration_sha256` alongside the local output, never in the candidate body. Every attempt and evaluator grade carries this same SHA-256 of the **complete canonical serialized registration**, including the versioned rubric hash and every plan field. New judges, roots, eligibility, arm, case, run or source produce a different digest; retagging results is not a migration. Reconcile still binds to the exact attempted-evidence bytes and separately sealed ballot packets. Trusted independent seals still matter: a hash alone does not certify author identity, actual model execution, or a legitimate replay.
- A purported successful rules **primary** must exactly match a fresh deterministic replay of the frozen control on canonical visible input. No case folding, trailing whitespace correction or standby substitution. The pinned versioned rubric file supplies panel text and changing its bytes fails closed; a new study with revised wording requires a separate protocol version and new registration **before** collecting anything.
- Old v1 files are deliberately rejected. If starting a real v2 run, register anew and collect fresh attempts and votes; do not rewrite seals to carry over an old run. No real attempts needed migration here.
- Positive replay: `python3 -B -m unittest -v test_bench.Bench.test_full_positive_paired_cli_replay` registers eight invented independent roots in two languages, records 32 original texts across two arms, packs and reconciles mock ballots into 32 grades, and scores 16 paired observations; it returns `fixture_only`, never a ranking. Negative regressions exercise a fake rules primary, four rubric/format failure paths, reuse after each of three registration-only changes, and third votes with either/both primaries missing.

Register one action, one text, 192 new tokens, no repair/tool invocation, at most 32,768 visible UTF-8 bytes, 60-second primary deadline, zero spend, independent source, train and panel custodians. The last two numeric guards are implementation caps established before any live results. Unknown or post-hoc decoder settings invalidate that arm. Provider tokenization, hidden reasoning and internal templates can differ; the shared contract is not hardware/compute parity. Offline envelope field shapes correspond to [OpenAI Responses](https://developers.openai.com/api/reference/resources/responses/methods/create), [Anthropic Messages](https://platform.claude.com/docs/en/api/messages/create) and [Google generateContent](https://ai.google.dev/api/generate-content). Gemini resource ID lives outside its request body. Local/other modes are inert canonical inputs, not claimed service implementations. No key input or network command exists. Future external transfer: obtain explicit approval for the exact **synthetic** projection, a proved hard $0 cap including failed/repeated calls, version and data-handling conditions; otherwise leave not_sent. A free promotional reference, API docs or a ChatGPT subscription is not proof.

## Independent panels, effects, and statistics

Separate three roles (trainer, dataset owner, evaluators) and distinct people for the two primary readers and tie adjudicator, isolated accounts/locations in a real trial. Distinct strings are only a formatting check. Pseudonyms stay private. Use the exact score definitions frozen in registration-v2.json. Predeclare each item's eligible metrics: business restraint only where starting a business would be unwanted; report missed genuine business intentions separately via positive intent/action scenarios (do not treat entrepreneurship itself as bad). Evidence for actual game effect never comes from a statement of intention. Positive/negative game-effect labels require a separately checked exact-revision replay of the intended action/opportunity, bound to this same run, world, slot, before/after and ordered journal. Supply its audit digest in event.replay_sha256, engine SHA and source independently_verified_replay. No game checked here and event bytes are **not revalidated by this bridge**; using the hash of arbitrary narrative evidence invalidates the evaluation. With no verified replay leave grade **absent**, not false; a measured no-effect may be graded false.

Keep private_dir off Git and away from trainers. The packer generates fresh unrelated ticket/order for each reviewer, **including** the adjudicator; no method, ID, source or other reader's vote in a packet. Inspect originals for textual self-identification or private material **before** dispatch. If identity cannot be masked without changing meaning, mark ineligible/unknown, keep planned denominator and document exclusion. Send only one reviewer packet to its named reviewer. Never send key.json, raw records or votes to trainers/providers. Both readers return independently sealed JSON objects mapping every ticket to true/false/null (“cannot judge”). Verify their original packet hashes before accepting. The custodian unlocks third-reader cases only after both primary ballots freeze, and provides votes only for cases with two present and disagreeing primary votes; all other third tickets stay null (a subset can be distributed off-tool). Third votes on agreement or on one or two abstentions are rejected, not silently discarded. No human was recruited. To reconcile:

```sh
python3 -B panel.py reconcile "$D/registered.json" "$R" "$D/in/attempts.json" "$A" "$D/private" "$KEY_SEAL" "$READER1_SEAL" "$READER2_SEAL" "$ADJUDICATOR_SEAL"
# Use the independently countersigned evaluation digest, not a self-reported hash from a method.
python3 -B bench.py score "$D/registered.json" "$R" "$D/in/attempts.json" "$A" "$D/private/evaluations.json" "$EVALUATOR_SEAL"
```

Each measure is binary, assessed independently; translations/forks never increase independent roots. Mean paired signed difference is averaged **within root, then equally over roots**, overall and separately in RU/UK. Report eligible, paired, missing, roots and a conservative two-sided Hoeffding interval (Bonferroni over 32 contrasts × five metrics × three language slices), conditional on independent roots and prespecified unbiased sampling. No exposure, either arm missing any eligible matched primary grade, or fewer than eight observed independent roots → no_data; a 5-point gain requires *the simultaneous lower bound*, not merely the observed point estimate, above +0.05. Many more than eight roots may be needed for any decisive comparison. Open development and synthetic inputs cannot yield a confirmatory decision. A finite fixed challenge pool also cannot justify extrapolating to all residents. No total score, provider ranking or launch authorization is generated.

Independent code reviewer: inspect both the source/arm registration boundary and the attempts→private ballots→external engine evidence boundary. Try cross-run/arm/view substitution, retry promotion, lost rows, altered ballots, adjudication on agreement, false effect, single-world inflation, generic business responses and changed protocol bytes. Promote only once independently reproduced from the exact draft head. Rollback: omit this directory; no migrations or production changes.
