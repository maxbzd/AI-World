# First actual CUDA training pilot, **prepared; not run**

Not the older generation-only Kaggle experiment. This bundle issues no cloud requests and creates no private permission. The only public entry point defaults to refusal. GPU allocations, optimizer updates, trained adapters, measured GPU speed/memory and incurred provider charges in this preparation: **none**. No benchmark/quality improvement is claimed.

## Fixed experiment

* Source: [trainer #206 at 21730ee](https://github.com/maxbzd/AI-World/tree/21730ee4d3318ddb57cdc2b218486d1d69246d4f/lab/mind-gpu/lora); data: [#210 at 9340350](https://github.com/maxbzd/AI-World/tree/9340350649847699e55991dfde364b8c8b67452f/lab/mind-gpu/dataset). Preserve the boundaries from [#207](https://github.com/maxbzd/AI-World/pull/207), [#208](https://github.com/maxbzd/AI-World/pull/208) and [#209](https://github.com/maxbzd/AI-World/pull/209). Distinct, read-only checkouts; no merge or cross-branch import search. Every byte of the six trusted trainer files, raw manifest and both splits is hash-checked. Only the verified modules are loaded. A four-hook overlay over that exact worker captures timing, restore and a deliberate checkpoint pause. Its SHA256 is `258fff51d54705c4d39bcd5272aacf42cb375f111202dd16951950cace5a3081`; record the **pilot** SHA separately from the upstream artifact's #206 code SHA. The exact pinned supervisor overlay SHA256 is `617af69920f9add80767e9720ad3667efd0dbe23a13bce41c3871beae3f711c2`; the private operator envelope binds both overlays.
* Original [Qwen/Qwen2.5-0.5B-Instruct at 7ae5576](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct/tree/7ae557604adf67be50417f59c2c2f167def9a775), 494,032,768 params, one pinned safetensors shard (988,097,824 bytes). No GGUF, random miniature, alternative model, remote code, CPU fallback or runtime download.
* One visible NVIDIA CUDA device, capability >=7.0; available 4 GiB device memory, 8 GiB host memory; NF4, double quantization, native BF16 else FP16 + grad scaler. FP32 rank-8 q/v LoRA, alpha 16, dropout 0, AdamW lr 0.0001, microbatch 1, 8 accumulated rows/step, max 1024 tokens without truncation. Seed 1701. Exactly 4 completed optimizer updates: **1–2, destroy process, restore checkpoint 2 in a fresh process on the same allocation, 3–4**. The parent proceeds only if the actual joined first worker exited with exact status **75** and checkpoint digest, step, run nonce, runtime and marker agree. A signal, OOM kill, normal early exit or any other status is terminal, even if all markers exist. The second worker must exit 0 and have an export; its status 75 is a failure. Never submit a second provider job. No permit to try an alternative backend on failure.
* Fixed train and open dev subsets: select by SHA256(seed:case_id), first 32 / 8. Both ordered subset digests are checked; eight dev rows come from an independently audited, held-out-by-story public split, not an independent closed exam. No hidden exam, prompts, reference answers or weights are checked into this PR. #210 contains 28 train stories; this is not a thousand-story training corpus or sufficient quality evidence.
* Epoch baseline/eval: objective is response-only CE; record base, neutral adapter, tuned, disabled, fresh base and fresh reloaded adapter. The learner requires step-specific optimizer state, restored adapter/RNG/scaler, equal tuned vs fresh reload and baseline vs disabled, and a nonzero finite probe delta. A failed check invalidates the run, even if an adapter file exists. Does **not** establish equality to an additional uninterrupted four-step run; that would be a separately authorized test.
* Each completed real CUDA step records synchronized wall ns before forward/backward and after optimizer, wall ns including checkpoint I/O, input/response token counts and CUDA peak allocated/reserved. Excludes allocations outside PyTorch. Upstream metrics record final peak reserved and overall elapsed; keep provider startup, billing meter, teardown, hardware memory telemetry and account usage as separate evidence. No fake timing fallback. Receipt contains both training-source identities and private adapter hash; no path automatically uploads anything.

## Reproduce without a GPU or model weights

Use isolated checkouts. The operator, not the owner, obtains files from the exact commits; no manual file transfer. In a Git clone with both commit objects:

```sh
repo=$PWD
work=$(mktemp -d); chmod 700 "$work"
git -C "$repo" worktree add --detach "$work/trainer" 21730ee4d3318ddb57cdc2b218486d1d69246d4f
git -C "$repo" worktree add --detach "$work/datarepo" 9340350649847699e55991dfde364b8c8b67452f
src="$work/trainer/lab/mind-gpu/lora"; data="$work/export"
(cd "$work/datarepo/lab/mind-gpu/dataset" && python3 -B make.py export "$data")
python3 -I -B lab/mind-gpu/pilot/pilot.py preflight --src "$src" --data "$data"
python3 -I -B lab/mind-gpu/pilot/test_pilot.py --src "$src" --data "$data" -v
python3 -I -B lab/mind-gpu/pilot/pilot.py run     # expected rejection, exit 2
```

Optional precise token preflight: append `--tokenizer "$tokdir"` to `preflight`; the directory must contain **only** the upstream-pinned tokenizer.json and tokenizer_config.json; use Transformers 4.53.2 and tokenizers 0.21.2. No pretrained weight shard required.

An independent audit found that using the upstream generic worker error could continue on a valid marker after SIGKILL. The corrected exact-SHA tests use real Linux child exits and cover 75, SIGKILL (-9), SIGTERM (-15), 0, 1, 2, 74, 76 and 137; missing or stale marker, corrupted checkpoint, and a second-segment 75 also fail closed. These are CPU process-control regressions, not cloud or CUDA tests.

### Observations from local CPU, not forecasts

| Scope | Rows | Full input tokens incl. supervised response | Supervised tokens | Max length |
|---|---:|---:|---:|---:|
| Selected training | 32 | 14,044 | 3,451 | 552 |
| Selected open dev | 8 | 3,336 | 869 | 548 |
| Entire public train (one epoch) | 23,264 | 10,136,139 | 2,550,264 | 643 |
| Entire public development split | 8,152 | 3,578,022 | 909,241 | 596 |

Actual pinned tokenizer and #206 encoding, full corpus pass, offline. Immutable recipe `15c8015bc8a7962f06e8f0403899e1274e5732002fd5ff889b1b86978dae1d98`; counts are not throughput or a claim of semantic generalization.

## Runtime image, resources and cost gate

Dockerfile.operator pins the [upstream linux/amd64 image](https://hub.docker.com/layers/pytorch/pytorch/2.6.0-cuda12.4-cudnn9-runtime/images/sha256-77f17f843507062875ce8be2a6f76aa6aa3df7f9ef1e31d9d7432f4b0f563dee), manifest `sha256:77f17f843507062875ce8be2a6f76aa6aa3df7f9ef1e31d9d7432f4b0f563dee`, config `sha256:40472de84a38292fd1a8f38fbd75ca2e96804c314a18601ec1ccd06bacb525fc`. Registry-reported compressed bytes **3,314,094,972**, not expanded disk. Pinned direct/transitive Python wheels use SHA256 from official PyPI release metadata. Torch/CUDA and preexisting system libraries come from the pinned base. The recipe is **not** evidence of a successfully built, compatible, available final image; no image was pulled, built or published here. CPU build must verify pip check, target platform, imports and final OCI identity. Attest immutable final digest + external, separately pinned read-only pilot mount. Never resolve a mutable tag at GPU runtime. If a provider cannot run or attest that runtime, do not launch there.

* Weights+tokenizer snapshot 999,597,690 bytes, plaintext train/dev 60,130,749 bytes. Allow the image **expanded** and wheel/staging caches separately, plus 2 GiB available **after** staging (1 GiB private output cap + 1 GiB reserve). Preserve private scratch and network-deny; limit CPU/RAM/disk externally and 1 GPU, not 2. Do not use the image compressed size as disk capacity.
* Absolute 1,800-second window = at most 0.50 GPU-hours, covering scheduling/startup/fetch, both processes and teardown. Compare rounding/minimums with actual platform policy. Approved today: **0 GPU-hours; out-of-pocket maximum $0**. No pricing estimates can establish free capacity. If an external hard cutoff or zero-overage guarantee is not verified, do not submit.
* Pilot work = 14,044 train tokens + 8 × 3,336 forward-only dev tokens across two processes = 40,732 total tokens presented. Train and evaluation tokens have different compute costs. If an *assumed* blended rate is 100–700 tokens/s, pure model time is about 58–407 s; adds quantization/load/checkpoint/resume/scheduler/teardown. Not a measured device performance or assurance the pilot will fit.
* Full epoch would take 2,908 updates at effective batch 8. Indicative pure-train assumption of 100–700 input tokens/s: 4.02–28.16 GPU-hours **excluding** eval, staging, checkpoint and overhead. Not an approved queue reservation. After a real pilot, use per-step compute+checkpoint timing ×2,908 and selected-token throughput vs exact corpus tokens; separate measured startup/dev and teardown. No estimate for larger models from a 0.5B pilot, no confidence interval from four updates, no automatic full training. If the bound does not fit a verified free window, segment only with fresh authorization.

## How actual runs stay blocked

No workflow, dispatch, credential setter, provider client, service simulator or upload job. Both trusted-control digest and final-image pin are null; **no shell flag, env var, sample permit or JSON supplied by a job can enable this revision**. An operator must deliver preflight proof **before** any allocation: actual account-quota/expiry, exact GPU availability, no-overage/billing mechanism and granularity, verified $0 including storage/network, job-level enforced external wall cutoff (no retries), image digest, source revisions, verified private storage and a separate owner decision. No billing settings may be changed.

If approved in a subsequent separately reviewed revision: seal the final image independently of the read-only launcher; issue one immutable private control+trainer permit from the operator. Mount verified code, Git proof, operator permit/control, data, and curated model read-only, nonroot with network disabled, private empty writable output. Before submission, use #206 `code_proof.py` to create the exact upstream proof. Launch the image only through the independently verified provider operator; `/pilot/pilot.py run` accepts local `--src --data --snapshot --out --control --permit --code-proof`. One absolute external deadline from initial reservation to teardown, not a new window after resume; two internal worker processes, never two provider allocations. Receipt/shards/checkpoints private. The provider operator, not a Python attestation, must enforce actual spend and external teardown including failures. Never retry ambiguous submission. A hard crash outside the deliberate pause is not authority to start a new provider allocation.

**Not verified here:** final image build/pull, available provider GPU and quota, CUDA kernels/peak memory, optimizer success, checkpoint numerical continuity, PEFT reload on real CUDA, billing meter, external stop, private result retrieval, closed-exam or in-game quality. The independent reviewer should rerun the source/bytes/token/negative tests on the exact PR SHA and verify the eventual control/entrypoint, not accept screenshots or a generated adapter as proof.
