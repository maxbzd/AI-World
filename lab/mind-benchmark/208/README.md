# №208 · Which snapshots are comparable?
**Decision:** bind candidate identity first. Do not name a best model or start training. An open model card, a matching architecture and a passing registry validator are not evidence that a single resident made a good decision.

## Results and uses

| Consumer | Handoff | Boundaries |
|---|---|---|
| №209 | `registry.json`, `eligibility.json`, `plan.json`; join on the full **repo + revision** pair. First screen: Qwen3-4B-Instruct-2507 and ArityFlow; Qwen3.5-4B and Agents-A1-4B; compare against the preserved №203 rule and separately preregistered improved rule. | These are comparison hypotheses only. Agent-A1's exact training parent is unestablished: compare systems, do not claim an effect caused by a particular fine-tune. Wait for №230 before looking at any new model outputs. |
| №227 | Validate the full exact snapshot independently; bind adapter bytes, tokenizer identity and base revision. Use reviewed terms for the actual inputs. | Neither bundled adapter identifies a verified parent revision. ArityFlow names a local training path; QVikhr names the base but no commit. Do not stack an adapter on already-merged weights or fall back to a shape-compatible architecture. |
| Supplementary only | Gemma 4 E4B only after memory measurement; RU QVikhr against Qwen3-8B; UK MamayLM against the gated Gemma3 IT if authorized. Embedding-0.6B for retrieval, not dialogue generation. | MamayLM names PT and IT and describes merging; single-parent attribution unsupported. No parent comparison if comparator access is absent. E4B/8B are not resource-matched with the 4B pilot. |

Each of the ten profiles records the immutable card/API URL, file names, exact bytes, Git blob OID and digest scheme, tokenizer/template references, architecture, dependencies, advertised terms, role and unresolved provenance. The saved Transformers version is from config.json when readable (the version that saved a config is **not** a tested dependency pin). Templates were identified by source, not executed. Source claims about reasoning switches are distinct from measured behavior; deliberately unknown for unverified modes. Embedding's tokenizer containing a template does not certify generation. No generation, ranking, blinded scoring, gaming integration or adapter upload was performed.

**Measured:** 156 files listed, including 45 LFS objects; their payload SHA-256 values reconstruct the listed Git LFS pointer blob IDs. 26 safetensors entries total 103,178,477,324 bytes across these complete trees (including ancillary adapters; no deduplication; not RAM). Zero weight bytes requested. 52 small public text/config files (1,907,094 bytes) matched their digests in memory; that is not validation of any full checkpoint. The manually gated Gemma3 was inspected only through public metadata/card; no gate acceptance or confirmed download access. Nine candidate template sources checked; the gated template has identity only. 22 pinned file records of both pilot profiles agree with №202.

**Terms:** labels in provider metadata are not legal clearance. Registry records separate weight and adapter status. For Apache-labelled releases check exact upstream license, notices and changes; standalone LICENSE was only byte-verified where present. Look at [Gemma terms](https://ai.google.dev/gemma/terms) and [Gemma 4's separate license page](https://ai.google.dev/gemma/docs/gemma_4_license) for the appropriate family. A descendant without a gate does not erase parent terms. Do not assume a card's link to `main` pins a license document or that permission to read an adapter proves permission to train, publish or redistribute. A rights review for intended use and exact revision remains outstanding for all. No paid/cloud/service validation or access changes.

## Source and evidence model

Brief SHA `ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3`, [MODELS and revision links](https://github.com/maxbzd/AI-World/blob/ec87e991a1eea0d04b30a68d1bf1c935b4bc95c3/docs/mind-benchmark/MODELS.md). `plan.json` freezes inputs, expected outcomes, budget, candidate roles, and analyst decisions; card-provided fields are labelled separately. `collect.py` used unauthenticated Hub model-revision metadata and exact-revision, bounded public text GETs only (2 MiB per eligible file); no torch, Hub credentials, model loading or remote code. `hub-witness.json` is the flat path/size/OID listing independently retrieved through the Hugging Face repository connector plus pinned config/metadata and known template identities. These are two access paths to the **same publisher**, not third-party attestation. Git blob IDs are not raw SHA-1-of-file; LFS Git blob IDs are not payload checksums. A pinned PR commit is the external integrity anchor for the manifest. Self-signed or jointly rewritten copies are not a new source of truth.

`pilot202.json` is the project-owned [published prior snapshot](https://github.com/maxbzd/AI-World/blob/3ea7ee13f0ee1651f95268ff6c7475030a2e990a/lab/mind-free/202/models.json). №204's training module delegates snapshot verification to its caller. The existing game speaks an API protocol in core/src/llm.rs; a profile is not a working provider. Prior studies [№63](https://github.com/maxbzd/AI-World/pull/94), [№64](https://github.com/maxbzd/AI-World/pull/70), [№201](https://github.com/maxbzd/AI-World/pull/140) informed the separation of false positives/false negatives, action success vs utility, and explicit recovery; none of their outcomes are attributed to the ten candidates.

## Reproduce locally

From the **published commit** in this PR, `cd lab/mind-benchmark/208`:

```sh
python3 -B reproduce.py --negative    # exit 2: corrupted publisher shard receipt
python3 -B reproduce.py               # exit 0: checks files, negative control, inventory, full unittest suite
python3 -B validate.py --eligibility  # emit machine-readable eligibility; all execution/training approvals false
```

For a separately authorized, already-present **plain full snapshot**, call `python3 -B validate.py --snapshot DIRECTORY --repo OWNER/MODEL --revision FULL_SHA`. Equality is checked for every byte and the exact full file set, streaming 1 MiB chunks, without importing a file. Extra files, symlinked/cache-style checkouts, truncation, missing files, same-size corruption fail. Passing proves only the bytes at verification time on a trusted stable local filesystem; it does not prove loading, rights or safety. Do not download a 100 GB collection merely to run this check. No training archives, macros or pickle files are executed.

Optional publisher refresh (not needed for offline use): `python3 -B collect.py --out /tmp/refreshed208.json`; compare to `registry.json` and investigate any changed access state before accepting a new commit. Fetch failures must not be reported as byte verification. Use a new destination, not live project data. No ongoing service required.

## QA and scope

Source inspection → frozen plan → two independent metadata paths → local rehash of selected source files → invalid and valid controls → clean published copy. An initial reader checked only that a template path existed; self-review found it would admit a path pointing at another ordinary file. The corrected validator cross-checks the independently observed template, tokenizer inventory, architecture and access gate and rejects that substitution; tests also cover removal of a bundled adapter profile and a mismatched parent. The first 1 MiB bound did not cover the Ukrainian tokenizer config; a targeted increase to 2 MiB made its actual template verifiable. Tests use synthetic bytes for changed shard, native template and adapter binding, never model weights.

Atlas 01–05: coverage is **profile identification only**. Intention, daily schedule, memory, planning and learning outcomes are **unrun**, including RU/UK behavior. No performance or resident intelligence score. CI, Windows, real load, tokenization, stopping, recovery on hardware, closed comparisons and legal review are untested. No evidence to substitute models in the game. Rollback: discard this branch/its lab path and return to the original unmodified base. No other paths changed.
