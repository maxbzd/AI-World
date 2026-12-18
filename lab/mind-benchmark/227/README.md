# №227 · What was actually trained?
**Four random miniature CPU instances, not any pretrained 4B model.** Native model classes, pinned real tokenizer/config/template metadata, actual autograd, gradient accumulation and optimizer updates. No external jobs or payments, GPU, target weights, blind/final examples, preferences, game build or live integration. No deployable adapter is supplied. The author of the next step/target is the synthetic #203/#226 data author; the trainer changes miniature weights, not game state. Actor in every receipt: fixture. No claim about intelligence, personal goals or behaviour.

## Input and isolation
See the base brief `docs/mind-benchmark/227.md`, local PLAN.md, FINALS.md, train-recipe.json, resources.json and manifest.json. #203 supplies exactly 960 teaching observations/targets; #226 supplies 40 teaching and 16 disjoint-family validation rows, each with complete target, both languages. There is no tunable path to test/synthetic closed families. #204 encode/target serializer is imported unchanged; wrapped tokenizer uses #209's pinned structured system framing. First four #208 primary profiles only; their original weights remain unread, and all lack training approval at these revisions. No other profile is implied. Inputs are loaded only after exact per-blob checks. Running the hash-pinned dependency code is only appropriate in an isolated trusted lab; not a sandbox for untrusted Python. Local checkpoint digest detects accidental edits, not a signature against a malicious author.

## Reproduce in an isolated Linux CPU environment
Use Python 3.12, one CPU thread, two pre-provisioned interpreters. Both: torch 2.6.0+cpu, tokenizers 0.22.2, Jinja2 3.1.6. Interpreter P457: transformers 4.57.3 / safetensors 0.6.2. P581: transformers 5.8.1 / safetensors 0.8.0. No GPU tooling required or used. The code fails on incompatible pinned model/tokenizer versions. The pure torch fallback for hybrid attention, not fused GPU kernels, was exercised. Require an existing local git object store containing the commits listed in inputs.py and a pre-provisioned #209 tokenizer/config cache: one subdirectory per immutable model revision; verify text metadata using #209's verifier. No automatic network, package installation or download.

```sh
cd lab/mind-benchmark/227
# Absolute paths: set REPOSITORY with the five pinned revisions locally;
# set P457 and P581 to the absolute interpreter paths described above.
export P457 P581 SNAPSHOTS REPOSITORY
export INPUTS="$(mktemp -d)/pinned-inputs"
python3 -B inputs.py "$REPOSITORY" "$INPUTS"       # exit 0. No git checkout/merge.
export OUT="$(mktemp -d)/replica"
sh repeat.sh                                     # expected exit 0
python3 -B validate.py                           # 5 receipt test methods
```

The driver first requires exits **2** for `--red` (wrong answer mask) and for `--device gpu`, `--mode full`, `--mode qlora`. It launches four isolated processes in series, verifies every locally regenerated report byte for byte and then validates the published manifest. For an individual profile run: `"$P581" -B probe.py --inputs "$INPUTS" --snapshots "$SNAPSHOTS" --index 2 --out "$OUT/individual"` in a new directory. Time limit is per trial **inside** the CPU trainer; not an external kill switch or real-provider approval. Reproduction check requires the recorded stack/CPU behaviour; disclose floating-point drift on other runtimes rather than rewriting receipts.

## What the trial shows
32 distinct interleaved teaching examples per profile (16 RU/16 UK, 16 #203/16 #226); microbatch 1, four optimizer steps of 8, separate seed-227 continuous, 2+2-step resumed and rotated-label runs. Same fresh original base and seed per profile. All 1,000 teaching + 16 validation examples fit 1,024 tokens on each tokenizer; zero length-based drops in every language/intent. Token counts (not character counts) are recorded, along with a fabricated budget-3 case that must be rejected. Native input IDs are projected deterministically into a 256-token fixture vocabulary without changing length or role-token boundaries. Collisions are intentional, so these are **not** truthful target-model distributions. Real answer mask from #204 excludes system, user and assistant prefix; only the complete target and final EOS score loss.

| Tiny native profile | trainable A/B scalars | max abs logit change | reload max difference | base / adapted / shuffled validation CE |
|---|---:|---:|---:|---|
| Qwen3 2507 | 896 | 0.000490664 | 0 | 5.567352 / 5.567330 / 5.567331 |
| ArityFlow | 896 | 0.000490648 | 0 | 5.567352 / 5.567330 / 5.567331 |
| Qwen3.5 | 1,152 | 0.000334814 | 0 | 5.554921 / 5.554894 / 5.554894 |
| Agents-A1 | 1,152 | 0.000334814 | 0 | 5.554921 / 5.554894 / 5.554894 |

Fresh zero adapter equals clean base bit-for-bit; frozen parameters retain their fingerprint, gradients reach only q/v A/B and all recorded norms are positive/finite. Targets listed for each profile: Qwen3 q/v in its one text layer; hybrid q/v in the full-attention layer only (the linear-attention layer and vision remain frozen). Exported miniature adapter has only A/B tensors; optimizer, scheduler, CPU RNG, elapsed budget and next row are kept in a separate private checkpoint. Fresh reload matches on recorded probe logits; continuation also matches optimizer trajectory, final weights and 16-sample CE exactly. Rotated labels affect adapter fingerprint in all four, while CE also declines: **loss alone is not a behavioural result or evidence for choosing any finalist**. Closely related profiles are not four independent architectures or samples.

## Audit, coverage and rollback
* 12 targeted negative controls per profile: scored prompt, truncated answer, overlength, deadline, injected OOM, injected nonfinite gradient, altered optimizer bytes, wrong training input on resume, duplicate completion, foreign revision, wrong base and bad adapter digest. Failures do not produce a valid completion receipt. OOM injection is a deterministic allocation-refusal path, not a GPU stress measurement.
* Independent self-check exposed an initial load of modified Adam moments that preserved step/shape and silently changed results. Added content-addressed checkpoint data, an atomic pointer, hash/size check before reading and a regression that mutates the first moment. Local checkpoints must remain private/trusted. No hard-power-loss, malicious-producer, filesystem durability/fsync or hardware GPU claim.
* Two earlier hybrid processes were terminated on the shared host without a Python exception. Exact cause not proven. Dropping the native tokenizer cache before model creation and checking time before model allocation permitted serial repeats on both hybrids. Do not interpret this as a GPU VRAM estimate. Initial setup lacking Jinja2 stopped before input loading; pinned working dependency versions above.
* Atlas 04: only training targets with a proposed plan/next step, not game execution, unmet obligations, unsupported or falsely claimed actions. Atlas 29: paired frozen-base/no-op/shuffle, identity/refusal checks and deterministic replay. No independent final scorer, live production distribution or actual world forks were run. No Windows, GPU, mixed precision, bitsandbytes, safety of derivative redistribution or closed-test verdict.
* Rollback: ignore this isolated lab folder/branch; it is neither imported by the game nor by #204. For an interrupted disposable CPU run, keep a private unchanged run directory to resume at committed optimizer step boundaries; otherwise discard only that private output and start with a fresh OUT. Never load its fixture adapter into the game, publish its optimizer state or retry an unknown external job. See FINALS.md for the independent next handoff.

