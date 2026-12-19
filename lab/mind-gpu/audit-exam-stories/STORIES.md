# Phase 2: first authored story batch

**Historical review, not the current source acceptance.** See [the subsequent shortcut audit and revised exact SHA](SHORTCUT_FINAL.md) for the corrected 108/24 export and holdout controls.

Initial open corpus: [Draft #216](https://github.com/maxbzd/AI-World/pull/216) at `50b44eb33060a985bc4321f1f4c86e11ae069db0`. Final scope check: exact commit `91d4a31da49038d4d7adbbfb8524fcaa2205039c`. See [selection preregistration](PREREG.md), published before examples: `13988084a4732d7000d68f2f1cb404972badd331`.

## What the corpus contains

One source story, with two counterfactual evidence branches and one evidence-withheld branch, is one story; its three presentations are not three independently authored histories. There are **44 Russian-language authored vignettes**, **132 public records**, 44 editor-assigned fine labels and 40 distinct broad causal triples. In 27 groups of triples two dimensions' values recur. For example, how to respond to an inaccessible tool or waiting queue is a family of related skills, not a fundamentally new learning requirement every time. RU only; Ukrainian accuracy, bilingual independence and translations were not exercised.

The preregistered rule selected **all 44** stories: the exactly declared mechanism provides 44 strata, one case in each, with no severity field. Read both evidence states and the masked state for every story. In **44/44** A/B pairs the important clue or interacting facts and the proposed next action change in substance: signed substitute vs unserved night bus; duplicate vs missing payroll shift; intentional stage silence vs missing microphone channel; contextual consent and alternate modes of participation; capacity issue vs misobserved demand. These are **reasonable proposed actions** under the provided facts, not uniquely correct outcomes or observed state changes. No purely numeric, name or translation variants were counted as new stories. Masked variants are contextual checks, clarifications or refusals that generally avoid guessing; there are only 3 explicit deferrals, which is a coverage limitation for held-out abstention. No behavior has been run through the game engine.

## Finding and correction

At the first revision, **bookcart (dev) and marketday (train)** instantiated the same functional attribution problem despite different wording and different taxonomic triples: distinguish a stable visitor stream with a weakened offer from a reduction in access/visitors, then change offer vs route/schedule. They are two different stories in context and commerce/public service purpose, but should not be counted as two independently held-out exercises of that mechanism. After review the author placed both in one explicit functional group, solely in public development, preserving two origin IDs. This leaves **43 conservative functional cohorts** (not 44 isolated mechanics) and 44 stories, a real improvement over v1's handful of generic price/time menus, not a 1,000-story milestone. Reread the changed text: `bookcart` now uses correct wording for cancelling a route; `buffer` no longer tells the reader to “return the bag for the album”.

Other examples show **conceptual overlap**, not exact copying or proof of same entire task. `labels/heritage` use similar broad representations, but mapping a familiar name or rotating an entrance diagram is not the same action as adapting a physical motion principle under tactile/display constraints. `laundry/handover` both involve queues and scheduling but differ in the alternative constraints—access to unused morning capacity vs a fixed dispatch deadline and a supervised receiving window. `canteen/marketday` share the same broad demand triple, but unreliable evidence from plated portions vs customer flow and complementary purchases are different mechanisms at this diagnostic granularity. No universal independence is claimed; word overlap is neither necessary nor sufficient, and separation by split is not custodian proof.

## Exact replay

After the fix, **111 train + 21 development** (37 + 7 stories); language only RU, no closed test included. No exact normalized or number-masked observation overlaps between the revised public splits or against the 31,416 prior #210 public rows. There is also no literal annotated intent in any of the 132 input observations. Verified 8/8 published blobs and 21/21 author tests in a clean copy, plus independent manifest, split, rewritten language and overlap checks. The 7 dev stories correspond to 6 groups; no group crosses the split. The maximum word-trigram Jaccard scores were 0.01785714 (dev vs train) and 0.00925926 (new vs #210). Both excerpts' fixed exports matched their manifest hashes: train `aeade96f8a817d5ab68608bed8c9edda031d2f90125782aa5d50360605865436`, dev `e70a47f03c7ea89ae2937bcd5b6d8d571d2ee17caa4021fde5cc5d18888f7595`. See [the census](stories-census.json) and [split/overlap record](stories-export.json).

Run the published `corpus.py export` into an empty path and verify it with these scripts. Historic reference #210 is precisely `9340350649847699e55991dfde364b8c8b67452f` built locally, not a vault or a closed benchmark.

```sh
(cd "$source" && python3 -B -m unittest -v test_stories && python3 -B corpus.py audit)
python3 -B "$source/corpus.py" export "$tmp/export"
python3 -B sample_stories.py "$source/stories.jsonl"
python3 -B export_checks.py "$tmp/export" --legacy "$old_export"
```

Boundary: no model generated answers, GPU, paid request, publishing of private data, game action, merge, release, cross-account review, or real closed exam. The [open custody audit](EXAM_FINAL.md) is independent of this public development set and cannot turn it into a blind benchmark.
