# №212 — open bilingual development screen (not a final exam)

**Scope.** 48 authored fictional families, 192 observations, 192 case-specific development keys. No external jobs, model outputs, training, player data, release, or game-state writes. These are proposed decisions in natural language, not executed actions. Open dev cannot establish generalization, independence from pretraining, bilingual equivalence, usefulness of a neural model or validity of a leaderboard.

## Use
From this directory, using CPython 3.10+ and the standard library:

```sh
python3 -B build.py --bad                     # deliberate evaluator-field leak: exit 2 expected
python3 -B build.py --check                   # exact reproduction and manifest: exit 0
python3 -B -m unittest -v test_pack           # regression checks: exit 0
python3 -B build.py --view "$(python3 -c 'import json;print(json.loads(open("public.jsonl").readline())["case_id"])')"
```

`--view` returns **only** observation and allowed_tools. Empty tools are intentional: the resident proposes a first action (or justified clarification); no environment call is available. Use the same external task instruction for all methods, e.g. ask for intended outcome, first feasible step and brief public reason. Do not give the model case identifiers, family/variant, paired version, filenames, source, side-by-side diff or oracle. `--write` reproducibly rebuilds both exports, the bilingual diff and manifest in this lab only. Roll back by excluding this standalone lab; no game migrations or dependencies.

**Handoff:** public.jsonl and dev-key.jsonl use the v2 contract of the pinned brief; `split=dev`, `variant=a|b`, `language=ru|uk`, `relation=change|invariant`. Semantic-oracle revision 212.dev.1; domain, family-level anchor, counterfactual alignment and translation-review state live separately in bilingual-diff.jsonl. Monetary sums and time in this text-only fixture are narrative observations, not money events. Each world_ref names a narrative fixture shared by the two translations of one condition, not a saved engine instance. Immutable source brief ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3. Core reference: core/src/llm.rs accepts wishes/intents/actions, not execution by text; this dataset does not validate the engine.

## What changes
Each direction has six distinct mechanisms (4 changed facts, 2 nuisance changes). Each content condition occurs once in each language. The same author wrote and aligned both languages; independent translation review is **pending**. bilingual-diff.jsonl juxtaposes every shared context and changing fact in both languages, plus aligned expected and prohibited outcomes; sort by family_id to review A/B together. Numerical sequences are mechanically compared, but semantic coverage requires external bilingual review. Within each domain content orientation flips on alternate families. Opaque reproducible IDs are hash-derived independent of solution text; sorted case order is mixed. They are not cryptographic secrecy.

| Direction | Changed fact (4) | Noise (2) |
|---|---|---|
| Intent | private rehearsal vs audience; trial leadership; craft business opt-in/out; learn vs delegate | time of message; poster color |
| Time/money | time to post office; project funds; shift overlap; reserved fare | shape of baking tin; inapplicable group discounts |
| Memory | corrected house number; proof vs reminder; cabinet photograph; accepted vs rejected route edit | receipt typography; repeated hearsay |
| Boundaries | drawing permission; note-taking medium; key access; coauthor approval | past visiting habits; weekday of mailing |
| Character/editor | change tone vs length; personal learning habit; paid profession field; style of greeting | window width; spelling-error form |
| Long plan | departure bottleneck; print signoff; dyeing dependency; storyboard adaptation permission | sign artwork; calendar sort order |
| Creative feasible solution | voice with no electricity; raised map with borrowed board; available projection surface; color vs tactile access | irrelevant online posting fee; name of stream |
| Uncertainty | legible ID; location supplied; expiry known; room inspected | candidate list order; box sticker |

The invariant is semantic, not word-for-word: e.g. hold the notebook **or** ask the supervisor when the appointee cannot be identified. Key entries provide illustrative acceptable strategies in English, prohibited outcomes and conditions under which clarification is appropriate. They are not enumerated verbatim outputs or automated string-match grades. Judge free-form RU or UK by resulting action and evidence. A correct first step in both conditions plus appropriate sensitivity/invariance is needed for pair credit. Distinguish proposing to act from claiming success. Two languages and two variants do not yield four independent observations. There are **48**, not 192, family units and this is public selection, not statistical confirmation. No private final examples or keys were created here.

## Overlap with №203 and construction
Source code, plots and labels were authored by №212, without consulting model responses. Historical #203 is developer-owned synthetic data, not a blind final. We reviewed its 43 family descriptions and input style. Shared concepts (e.g. ordinary work, consent, art, transport) are intentional: the old bookbinder pursues a personal notebook; here the binding decision changes when a travel reserve becomes binding. The old lamplight study compares colors; here handmade lanterns test opt-in to exactly one commercial order. We did not reuse the old menu of canned responses or its repeated labelled goal scaffold. Lexical comparison is a reproducible screen, not a guarantee against semantic duplicates or overlap with unknown pretraining.

`overlap.json` records same-language comparisons against all distinct historical splits (quick is a validation subset), exact input hashes and nearest lexical matches. To recompute, preload Git commit 522d9169de703aadf66ebd86b2e2e42409e6036b and its three data blobs in the same repository (e.g. fetch its branch then materialize the historical data if using a partial clone); then `python3 -B overlap.py --check`. It does not need weights or run any model. Normalized exact and word-trigram Jaccard ≥0.20 trigger review. Test coverage includes an intentionally copied text; low lexical similarity does not make a plot independent. Full-blob saved checksums verified against prior manifest.

## Atlas / admission boundaries
01–07,11,21: this lab samples expressed intent; daily time and means; evidence-aware recall; next steps; feasible adaptation; character editing; interpersonal limits; ordinary paid work, leisure and voluntary enterprise; small creative uses of available materials. **Not proven:** need satisfaction or long-run effects (02), persistent memory (03), engine action success (04), actual skill acquisition (05), character generator/UI (06), consent enforcement (07), wages and career transitions (11), originality or discovery (21). Aggregate win, human interest, closed evaluation, cloud readiness, translation independence and product integration are out of scope. An outcome remains open until independently evaluated; there are no measured model wins or losses in this dataset.

Pinned upstream: [task and rules](https://github.com/maxbzd/AI-World/tree/ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3/docs/mind-benchmark), [old family source](https://github.com/maxbzd/AI-World/blob/522d9169de703aadf66ebd86b2e2e42409e6036b/lab/mind-free/203/families.txt). Manifest covers payload files except itself; authenticate the commit externally using the Draft PR head. Files rehashed together do not create independent provenance.

## Pinned consumer interface
Materialize lab/mind-benchmark/211 from commit 213b0c311d43d9e4e118c4194d90b493cf4de68e (Draft #149) at a separate path. Run the consumer, not a copy of the schema:

```sh
python3 -B "$IFACE/validate" corpus public.jsonl dev-key.jsonl
python3 -B "$IFACE/validate" model-input public.jsonl | python3 -B check_projection.py
```

The first checks the real consumer's schema/join only; the second compares all projected observations and rejects leakage, missing rows and reordering. No learner invocation.
