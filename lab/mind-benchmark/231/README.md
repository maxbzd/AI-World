# 231 · Blind paired-ballot kit (open preparation only)

Two separate primary satchels, another fresh satchel for a third judge if needed. There is deliberately **no publication of real final cases, key, model output, votes or identity**. Eight invented RU/UK pairs exercise the workflow for atlas 06,19,25,27 (two per section). They are not labels for a training set and are not evaluations of any resident, actual model, or human. No rank, human preference, private environment, cloud approval, integration, or statistical power follows.

## From a clean checkout

Use Python 3.10+ standard library from this directory:

    python3 -B trial.py --negative  # exit 2; missing independently frozen ballots
    python3 -B -m unittest -v      # exit 0
    python3 -B trial.py > /tmp/231-replay.json
    cmp evidence.json /tmp/231-replay.json
    python3 -B verify.py           # verify package bytes + local gate on source provenance

The negative exercise calls the same operational reveal CLI as the successful fixture; it returns 2 if the early reveal was refused (failure of the control raises an exception). The success exercise uses fresh OS randomness and temporary files, drives prepare/render/blank/lock/panel/reveal, injects a substituted primary lock before the final green run, then runs a separate recount program. Only reproducible synthetic aggregate evidence is committed. Individual ticket/order, and thus raw left/right counts, properly vary in repeated sessions. Never rerun a real final hoping for a preferred allocation or result. For rollback, stop using this isolated folder or close the draft. No production files, workflows, DB or settings were changed.

## Before a real review (not performed)

1. Use separately controlled environments, not three directories on one account. The actual key custodian must be independent of both developers and judges. Fix exact input SHAs, sealed inventory, evaluation unit, eligibility, family clusters, budget, rubrics and exclusions *before looking at submissions*. Keep a salted commitment and the precommitted plan outside this workspace. Obtain informed agreement from two independent bilingual readers plus a third for disagreements; no reader was recruited here.
2. Use the pinned №211 validator on producer data with independent plan/manifest digests. Reconcile EVERY primary attempt with the full declared plan. Preserve missing, failed, blocked, other-world and fallback counts separately. Only eligible paired original texts of the same visible situation, run conditions and repeat enter this layer. Do not quietly turn an incomplete pair into a comparison. Print the planned/eligible/absent/excluded flow before reporting preference. This CLI accepts an independently prepared **pair inventory**, not raw №211 or all model outcomes. Never substitute its item count for the global plan denominator.
3. Keeper input has precisely the shape of fixture.json: private distinct method labels a and b; cases each have a private case ID, atlas section, shared observation, and two answer objects with approved plain text, private filename and integer price. These metadata are never copied into a reader packet. Keeper must review the observation **and** answers for indirect self-identification, formatting, dialect fingerprints, brand aliases, personal or protected material. Always preserve identity-relevant fictional character words, negation, modality and content length. Return an ineligible pair for neutral re-preparation *before* opening votes; do not silently paraphrase or truncate. Syntactic checks for known source strings, markup and Unicode controls are not sufficient to prove that an arbitrary narrative is anonymous.
4. Select an endpoint intentionally. For 06: whose line fits the provided situation/voice without introducing facts? For 19: which account preserves facts, corrections and significance, judged separately from reach? For 25: is the reported change supported by observable events (words do not certify new mechanics)? For 27: which story would you choose to follow, or neither? The evaluator must see a preapproved neutral rubric and the same framing for both arms. Provide only allowed observations, not expected facts/answers, author, arm, model, price, file, original order or ID. Do not pool endpoints or count translates/mirrors as independent cases. Coverage is **method-only**: oral style, news dissemination, long-term game/culture effects and real player enjoyment are unrun.
5. No authorization for a real final follows from this lab. Explicit separation, independent source comparison, actual judges, exact candidate inputs and organizational control must exist. The executable avoids presenting hidden fields; it is **not** an access-control or authentication service against a custodian who reads their own key. No signatures, immutable public ledger, encrypted storage, or proof of independent identity are claimed.

## File protocol (all arguments are positional)

Execute in separate owner-only working directories. The keeper runs:

    python3 blind_kit.py prepare inventory.json keeper.json deck1.json deck2.json

Stdout contains three *public commitments*: key, one and two. The first binds the inventory, fresh private salt and randomized schedules. Record it outside the operator's ability to rewrite it. Independently retain the relevant deck digest before distributing each deck (a generic filename) to its assigned reader; send no keeper file. Decks have fresh opaque tickets, independently shuffled row order and independent random A/B orientation on each primary. Each original has a reversed mirror at another ticket; use this only for within-reader consistency. Mirroring may itself be recognized. Only the prompt and the two exact plain-text narratives are shown in a constant symmetrical shell: same labels, font context and quoting; neither response is enlarged, padded, clipped or rewritten to hide intrinsic length. Literal control characters stay escaped in the displayed quoted strings. Screens, verbal tics and inherent length can still influence humans; this tool does not guarantee anonymity against inference.

    python3 blind_kit.py render deck.json EXPECTED_DECK_SHA
    python3 blind_kit.py blank  deck.json EXPECTED_DECK_SHA answers.json
    # Reader fills every null choice independently: left/right/tie/both_bad/decline.
    python3 blind_kit.py lock   deck.json EXPECTED_DECK_SHA answers.json sealed.json

Each reader records their own printed lock digest **outside the keeper's mutable files**, and returns sealed.json. No previous choices should be shown to the other reader. Custodian then runs:

    python3 blind_kit.py panel keeper.json KEY_SHA sealed1.json HASH1 sealed2.json HASH2 deck3.json

Only discordant primaries go to the third; the fresh packet shows neither previous vote, mirror flag, other judgments nor model identity. Store the emitted third-deck digest independently; collect the third reader's sealed3.json and digest by the same render/blank/lock sequence. A zero-card third packet requires an explicit empty lock, not a fabricated reader. Do not let any participant request preliminary revealed outcomes. The custodian must authenticate each record owner out of band. If the custodian can replace both a receipt and its claimed digest, a hash alone cannot protect the study.

    python3 blind_kit.py reveal keeper.json KEY_SHA sealed1.json HASH1 sealed2.json HASH2 sealed3.json HASH3 result.json

No partial results on rejection. Inputs are bounded to 5000 cases and 12000 code points per answer/observation. Fresh destinations only, never replace a recorded vote. A partial prepare interrupted mid-write must not be distributed: abandon all its files and restart **before** issuing a commitment. If anything changes after a freeze, preserve the failed run and register a new experiment, not a silent restart. All commands are local, without telemetry. Keep production ledgers off GitHub; do not contact judges from this code.

## Interpretation and independent recount

Each reader's raw side is decoded using **their** schedule. Primary agreement is counted before a third vote. The 5×5 table, raw agreement and nominal Cohen's kappa include decline as a distinct category. A second agreement rate excludes pairs where either declined; null if none. Kappa is null for a degenerate margin. The two mirrors per pair of readers are not extra votes in the majority or the denominator. Majority adjudication: equal primaries are reported unchanged, including two declines; for discord a third non-decline must agree with one primary or the result stays unresolved. No forced choice/tie. Store original disagreements alongside third votes. The raw report also includes left/right choice counts, within-reader directional consistency, and longer/shorter/equal selected counts using Unicode code points. These descriptive diagnostics do not correct bias.

The 8 open examples yielded 5/8 primary agreements, 3 third ballots, 2 unresolved, 8/8 and 7/8 stable mirrors. There were 32 primary rows including 16 mirrors, not 32 independent opinions. Fixtures use deliberately set outcomes to verify arithmetic, including a disagreement between tie and a directional preference. All judgments were scripted by the method author. Nobody has rated the game.

For the later independent pass on №233: **first pin candidate SHA**, verify raw file manifests, provenance, protocol and independent freeze/lock receipts; stage raw artifacts without the author's verdicts. Have a separate reviewer recompute from two original decks, third conflict deck and frozen decisions before opening the producer report. Copy generic UI artifacts as deck1/2/3.json, sealed1/2/3.json and keeper.json into an authorized local recount workspace after freeze. Pass the independently held anchors file with fields key, one, two, three:

    python3 recount.py WORKSPACE INDEPENDENT_ANCHORS.json > /tmp/fresh-recount.json

This second implementation does not import the kit or read its result. It checks actual visible text against the committed source and schedule, independently normalizes votes, identifies disputes, recomputes mirror counts and adjudicates by counting votes. Compare its per-case rows and aggregates with the frozen reference after recomputing. If the locked inputs, independent custody or judgments are missing, report blocked/inconclusive; never reconstruct them from a summary. Re-running two implementations written by the same author on a common computer is internal reproducibility, not organizational independence. №233 does not yet have a pinned candidate in this check.

## Input snapshot checks

Pinned #211 contract and open plan/attempt fixture, #229 audit plan and #230 frozen open-screen protocol are separately named in manifest.json. The #211 fixture is **not** a candidate pair: two planned cases for one method and only one original output. Never drop the missing row or duplicate that answer as a second method. #229 supplies negative control expectations (identity leak, missing attempts, false success). #230's open statistical protocol is not permission for a closed final: this kit does not compute eight-domain superiority from subjective preference. Materialize the listed four source files at their exact commits under their original repo-relative paths in a separate directory and use:

    python3 -B verify.py /path/to/pinned-input-projections

Regression fixes during self-audit: the rating view originally accepted a changed deck before it was eventually rejected at reveal. Render, blank and lock now require the externally held deck commitment before exposing anything. Plain narration with a newline imitating a side header previously changed the visible boundaries; reversible JSON quoting now prevents it without modifying the input string. Human translation, private custody, adversarial identification of prose styles, Windows, real model runs, core and independent review remain unverified.

## Повтор по кандидату №233

[Вторая фаза: пересчёт, исправление и ограничения](PHASE2-REPORT.md). Фаза 1 выше остаётся процедурой на открытых вымышленных бюллетенях, не человеческой оценкой.
