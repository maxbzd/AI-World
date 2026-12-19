# Shortcut re-audit: public stories

**Accepted as a small public development corpus, not as a blind benchmark or measured model improvement.** Exact final [Draft #216](https://github.com/maxbzd/AI-World/pull/216) SHA `f77216f34278631742df8736517b4f3f2f1fe2c0`. See the independently [preregistered criteria](SHORTCUT_PREREG.md), SHA `030e98bed39651fd16466ce668d16ad0327348f6`. Results for the old and rendering-only revisions are in [shortcut-before.json](shortcut-before.json), and for the final revision in [shortcut-final.json](shortcut-final.json).

## Verified shortcut and fix

The old version `91d4a31da49038d4d7adbbfb8524fcaa2205039c` put evidence almost invariably at the end. A Unicode length stump fitted **only on train** chose **≤245** characters: 110/111 train and **21/21** dev (balanced accuracy **1.00**) for detecting whether decisive evidence is missing. A whitespace-token count independently got 21/21; no intent, provenance, action wording or evaluator was needed. The old dev contained 14 proceed, 5 ask, 2 check, **0 defer**. There was no balanced defer accuracy to report.

On the **same 21 dev IDs** the frozen ≤245 shortcut now gives **14/21, BA 0.50**: it misses all seven cases with incomplete evidence. On the final 24 rows it gives **16/24, BA 0.50** (same as the majority rule). The strongest of the ten preregistered surface-feature rules fit on updated train for **missing evidence vs proceed** has dev BA **0.53125**; Unicode length alone gets **10/24, BA 0.53125**. Exploratory train-selected single-word cues across the whole observation, its first sentence, or its last sentence get BA **0.46875 / 0.50 / 0.50**. Even with explicit author-only insertion position, selecting start/middle/end on train gives BA **0.46875**; this last state is not assumed available to a model. These controls test ten simple surface splits and the additional methods described, not arbitrary lexical shortcuts, model behavior or generalization.

| Decision | Train | Open dev |
|---|---:|---:|
|Proceed|72|16|
|Ask|25|5|
|Check|10|2|
|Defer|1|1|
|All rows|108|24|

There are **36 train origins/families**, **8 dev origins/7 functional families**, zero shared origins/families, and zero mismatch between the meaningful defer annotations and the boolean field. The independently discovered `bookcart/marketday` pair remains grouped entirely in dev. There are 44 histories and 43 grouped functional units, not 132 independent stories.

For **defer alone**, a train-fitted length rule still gets **15/24, BA 0.80435**, with 1 true positive and **9 false positives**; always predicting non-defer gets 23/24 but BA 0.50. With only one true defer in each split, neither result estimates reliable abstention. The 0.85 preregistered guard passes but is not a claim of quality. Before scoring abstention, add varied real defer/ask/check controls and match feature ranges in several families, with separate uncertainty and acceptable-action adjudication.

## Meaning rather than padding

Read the changed observations and targeted decisions in the published revisions. In **44/44** pairs the proposed next action changes with material evidence; not all pairs are single-variable interventions. `keys` has three observations of **223 characters** with three different appropriate next steps: return key without entering, honor the resident's precisely limited permission, or ask. `relay` has 267/268-character material alternatives: the substitute has signed vs the trip would be canceled **if** the exchange is made. The published final fix independently restores both facts; its only changed exported observations relative to the preceding commit are those two, with unchanged labels/splits. Neither normalized annotation’s exact intent nor its full first step occurs in any of the 132 inputs.

All **11 alternate renderings** change the contextual observation but leave its gold action and other views unchanged: nine substitute side details without changing the decision (e.g. doormat rather than rain, font/credit format rather than attribution), and the two defer controls paraphrase the *same relevant constraints* rather than introducing fresh facts. These are data checks, not measured invariance of a trained model. Some contextual details are unnecessary, and the same editorial vocabulary still appears throughout; no independent Ukrainian review (RU only).

The rendering-only revision `2f96c9c07f427b054579f0ce2df7e3b089af443c` reduced the length cue but did not justify true defer: abstaining from a claim is not equivalent to deferring the task. Final corrections: (1) **oral** can only publish one factual rendering and must send a separate approved cover; holding the factual frame until tomorrow's dated plan is a real, bounded defer; (2) **legend** uses an approved replacement for the issue and waits for a specific dated record before publishing the canal claim; (3) **glossary** has a legitimate evidence check now and is no longer an abstention. Asking about a missing scope (e.g. original work vs a replacement for an old receiver) and checking an available record (e.g. matching payroll identifiers) are operationally different from waiting. Limited/case-specific alternatives may still be reasonable. Neither a game action nor the asserted narrative was executed.

## Exact reproduction

All **11/11** Git blobs at the final SHA matched the local clean copy. Its **31/31** author tests and **5/5** auditor tests passed, and a clean export reproduced the committed manifest. The independently retrieved exact [#206](https://github.com/maxbzd/AI-World/pull/206) `21730ee4d3318ddb57cdc2b218486d1d69246d4f` **actual preparation CLI** accepted 108 + 24; editing one parseable public JSONL observation without updating the manifest was rejected with `corpus hash/count` and exit 2. Train SHA-256: `7883b3a6cc9076fd1543e4536fb8d180e5eb7e954ef5968b972617b6000f02f3`; dev SHA-256: `48668152132fb7c5a6b4a1b3d5c435edc0b70f22ccf70bd7e66c1482aa761347`.

```sh
(cd "$final_source" && python3 -B -m unittest -v test_stories && python3 -B corpus.py audit)
python3 -B "$final_source/corpus.py" export "$work/final"
python3 -B "$old_source/corpus.py" export "$work/old"
python3 -B -m unittest -v test_shortcut
python3 -B shortcut.py "$work/old" "$old_source/stories.jsonl" --gate # expected exit 2
python3 -B shortcut.py "$work/final" "$final_source/stories.jsonl" --gate
python3 -B surface.py "$work/final" --renderings "$final_source/renderings.json" --common-legacy-dev "$work/old/validation.jsonl"
python3 -B "$lora_source/prepare.py" plan --size 0.5B --mode qlora --steps 4 --validation-n 8 \
   --code-sha 21730ee4d3318ddb57cdc2b218486d1d69246d4f --data "$work/final"
```

No closed examination touched, no cloud, no GPU, no training, no payments, no merge. Passing this check establishes the public package and specific fixes only.
