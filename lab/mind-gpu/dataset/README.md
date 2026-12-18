# Resident choices: a bounded, bilingual training packet

**15,708 fictional decision states, not 15,708 independently authored stories.** 36 original authored stories, 9 named problem types, 108 concrete routes, 5 cost/time profiles and 4 priority policies. RU and UK renderings are paired. No LLM produced or judged any observations or targets. The motive is a short public explanation based on the visible facts, not private reasoning.

| | Train | Public development validation |
|---|---:|---:|
| Authored stories / fictional neighborhoods | 28 | 8 |
| Assigned problem types | 7 | 2 |
| Language-neutral states | 11,632 | 4,076 |
| Rows including translations | 23,264 | 8,152 |
| Action / choice between alternatives (states) | 7,777 / 688 | 2,775 / 260 |
| Verify / defer / existing receipt (states) | 1,655 / 1,508 / 4 | 549 / 492 / 0 |

All episodes (100%) originate in this package's story and mechanics catalogs; 0% legacy records, traces, private saves, external responses, web text or real residents. Existing receipt cases are deliberately rare, not inflated by cost permutations. Source IDs are **story authorship units from one collection**, not 36 independent libraries, human annotators, or world simulations. Public validation is open and shipped here, not a secret final. Do not give validation rows to an optimizer.

## Offline use

Python 3.10+ standard library, no download, secrets, GPU or external service. From this directory:

    python3 -B make.py export /tmp/resident-v1
    python3 -B audit.py check /tmp/resident-v1
    python3 -B -m unittest -v test_dataset

This decompresses the actual checked-in corpus, not a stand-in or an on-demand model output. The split JSONL files and manifest go into a new or empty destination. Pin the Git revision; content hashes in a mutable manifest are not authentication. For independent byte reproduction:

    python3 -B make.py build /tmp/resident-rebuild
    cmp manifest.json /tmp/resident-rebuild/manifest.json
    diff -qr packet /tmp/resident-rebuild/packet
    python3 -B make.py export /tmp/resident-copy --packet /tmp/resident-rebuild

Training row: schema_version=gpu-resident-sft/v1, case_id, family_id, scene_or_world_id, language, split, observation, target, provenance={source_id,causal_template,translation_group,kind}. Only observation is model input. Supervise target with exactly intent, first_step, rationale (strings) and abstain (boolean); an active refusal or clarification is not abstention. Keep identifiers and provenance out of the chat template. The trainer should enforce split, hashes, role boundaries, ID and family separation **before** tokenization. Corpus roots are stored as manifest.files["train.jsonl"].sha256 and manifest.files["validation.jsonl"].sha256. Canonical JSON UTF-8, LF, no BOM. Use the CLI, not a recursive glob over packet/.

## Breadth and what actually changes

The objective stays personal: examples include a baker rehearsing a choir part, a dispatcher wanting a quiet walk, a cashier preparing for work, a conductor reading a novel, a mechanic preserving photos, a gardener keeping a seasonal diary, a shoe worker organizing family recipes. No one is silently pushed toward starting a business. Individual neighborhoods identify story groups; no simulated neighborhood history or actual economic outcome is claimed.

Beyond a new name, date or translation, state changes alter which concrete route is possible or best: time before the next commitment, affordance after rent is reserved, comparable costs/durations of three different routes, fresh vs refused consent, already-ordered goods, course prerequisites, conflicting inventory, a private audience's permission, or confirmed prior progress. In public validation, a return journey consumes a real additional time budget or refundable collateral ties up cash without becoming a permanent expense. Those two mechanisms and their stories/sources/worlds are not assigned to training. Explicitly changed priorities can reverse the earlier preference; near-ties retain multiple nondominated routes. A proposed first step is never a receipt for doing it. In the duet cases the coauthor may forbid both the open and the closed audience; a new private solo recording differs causally from repeatedly seeking permission.

A price/funds change that changes **no** affordability or time predicate on any route is collapsed. Preference variations with no feasible route and irrelevant variations while an order status must be checked are collapsed. Some other states legitimately share the same first step: an unknown fact may not matter when another option wins in all plausible worlds. The retained corpus has 528 distinct first-step strings (both languages), 6,490 distinct full targets and only 9–10 outcome/selected-route combinations per story. Counting every carried fact as independent evidence would inflate effective sample size. Four topic types share the same mathematical one-route availability gate; mechanisms, neutral state count, and independent stories are different quantities.

This pack is **controlled choice and clarification**, not a representative 10,000-story corpus, free-form biography or dialogue dataset, empirical work on game incentives, or a sufficient sole training mix. Templated observations and answer reuse will reward shortcuts. Use family-balanced sampling and a genuinely different free-response evaluation before making model-quality claims. No human blind quality rating, closed exam decontamination, GPU execution, trained adapter or game integration is asserted here.

## Grounding and separation from previous work

Pinned game [0c489d9a](https://github.com/maxbzd/AI-World/tree/0c489d9a5208e2b533baa528bb492a052d0966ab): core/src/model.rs defines Plan, Review, SpendTime, Meet, Buy, Message, Transfer and ProjectReply; core/src/judge.rs checks resources, permits unsuccessful outcomes, and prices travel/extra work; core/src/agenda.rs validates pending/duplicate goals; core/src/education.rs distinguishes requirements; core/src/market.rs represents price and distance. Those files motivated the constraints. Prices, quotes, durations, preferences, audience permissions and route availability here are author-specified *visible lab state*, not constants from an actual save or direct Rust action mappings. Zero engine replays. No game code changes.

Previous results consulted for their public documentation only: [203 #146](https://github.com/maxbzd/AI-World/pull/146) starter families; [211 #149](https://github.com/maxbzd/AI-World/pull/149) evidence boundary; [212 #151](https://github.com/maxbzd/AI-World/pull/151) public development exam; [226 #163](https://github.com/maxbzd/AI-World/pull/163) four-field training projection and distinction between clarification and abstention; [229 #152](https://github.com/maxbzd/AI-World/pull/152) leakage controls; [231 #164](https://github.com/maxbzd/AI-World/pull/164) blind judgments; [246 #191](https://github.com/maxbzd/AI-World/pull/191) four-field consumer / local run limits. None of their answer keys or test examples are used as story sources. No Intent-01 challenge file, hidden cases or benchmark labels were opened; their absence from a source list is **not proof of semantic non-overlap**. Later unconfirmed work is not assumed absent.

## Leakage and independent review

1. Split **before generation** using the mechanism partition in rules.py; every family/source/world, both languages and all variations inherit it. audit.py checks normalized exact text overlap, provenance, completeness and exact labels. This is a deterministic producer-side check, not an independent reviewer or an oracle for natural-language quality. receipt.json identifies two language pairs per family and per outcome with a fixed public seed. A reviewer should also take a new sample from their own SHA-derived ordering per AUDIT_PLAN.md; publish the reviewed SHA, criteria, observations, independent code and residual ambiguity.
2. A custodian outside the training workspace freezes a training SHA and an exam, then projects the **private exam in place** to newline-delimited records containing only observation and optionally a trusted translation_group. No identities or answer keys. In the custodian's environment only:

       python3 -B audit.py custodian /tmp/resident-v1/train.jsonl /private/observations.jsonl

   Output is aggregate counts only; exit 2 means overlapping rows, too-short text or invalid input. Exact Unicode-normalized tokens, all-candidate five-token-shingle Jaccard >=0.82 and optional shared translation IDs are screened. Shared boilerplate or short observations need local adjudication. Unmarked translations, paraphrases, independently generated twins, pretraining contamination and unavailable tests are **not cleared** by a lexical screen. Tests deliberately plant an exact case, near case, linked translation and unrelated control. No real private verification receipt is included.
3. All scripts here are local and read no credentials or remote state. No CI/runtime quality or human consent is implied by this Draft PR. No release or merge.


**Scope of use:** [transfer limits and matched open controls](TRANSFER_LIMITS.md) reports verbatim intent visibility, abstract state overlap, and conditional decision changes. Independent audit [#209](https://github.com/maxbzd/AI-World/pull/209) identified three target defects now covered by test_refinement.py; retesting should use the exact hashes above in manifest.json. Run python3 -B -m unittest -v test_dataset test_refinement. No clearance of private examinations is implied.
