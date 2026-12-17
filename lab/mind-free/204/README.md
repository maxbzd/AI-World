# №204 · Offline LoRA module, not approval to train or deploy

Base: ai/mind-free-pilot at 7f52067868f66684344427d2b84f7f0b0e8907f9, game at 5f3e190d7498f94ad6a0635a7e2181822f46b224. All changes are inside this folder. Nothing is enabled. The only model trained here was a tiny randomly initialized Qwen3 on synthetic fixture targets. The 4B quality result is **unknown**.

## Reproduce locally

From this directory in an isolated Python 3.12 environment with pinned dependencies:

    python -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.6.0
    python -m pip install -r requirements.txt
    python -m unittest discover -v
    python cpu_fixture.py /tmp/unique-204-full
    python cpu_fixture.py /tmp/unique-204-resume --pause-after 1
    python cpu_fixture.py /tmp/unique-204-resume --resume

Use new directories. Dependency installation is a distinct setup step; neither the library nor its test command installs/downloads anything. A Kaggle/Colab session is NOT required. In a staged notebook install *only audited offline wheels*. The experiment does not access GitHub, secrets, telemetry or external loggers.

## Hand-off to №202

Embed the reviewed train204.py and the verified component manifests with the notebook. The live adapter API is:

    data = dataset_from(staged_data_dir, SHA_203, INPUT_SHA256)
    factory = make_4b_factory(local_snapshot_dir, MODELS["baseline"], verify_weights)
    result = run(factory, data, private_run_dir, Config(), rule_fn, score_fn)

MODELS and verify_weights here are the pinned artifacts from №202 commit 1bf3db780b8813d467f9a08b646d12c8e47f6447. A changed snapshot manifest fails closed. The caller supplies literal audited SHA_203 and expected digests, not values calculated from untrusted incoming files. For fixtures only the deliberately impossible all-zero revision and tiny local model are used. Never present fixture results as a real trained adapter.

- data directory: train.jsonl and train_targets.jsonl (case_id plus output), validation.jsonl. No test path is opened or accepted. Families and ids cannot overlap. Only visible input and the assistant response go into the optimizer. Validation rows with rubrics are passed only to the scorer. Pass №203 score(row, output) directly: binary pass, status scored/unresolved/invalid, flags. Reports retain per-case flags and differences against both rules and base; a new direct violation blocks any recommendation, regardless of the average. The scalar fixture scorer is rejected outside fixture mode. Rule function maps the visible input to the four-field answer. Test set/ratings are for the independent auditor, not this loop.
- Compare rule/base **before** optimizing, with the same fixed validation cases and settings as adapter. Generation is greedy as in №202 (seed 202, default 96 new tokens), while the CPU fixture deliberately uses 8. Malformed replies stay in the denominator at zero. Raw outputs passed to rule/scorer only locally; no data uploader. A status of complete describes local computation, not successful quality/safety/fitness.
- GPU path: one checked 4B snapshot Qwen/Qwen3-4B-Instruct-2507, revision cdbee75f17c01a7cc42f958dc650907174af0554, local_files_only and no remote code, tensors on cuda:0 only. Verify individual file digests at each load; ≥10 GiB free on device 0 is an entry check, **not** a fit guarantee. BF16 if supported; otherwise FP16 + loss scaling on capable hardware. This is LoRA, not QLoRA. No second-device pooling or automatic fallback.
- Defaults: 3 optimizer steps first, batch 1, 4 microbatches/step, q_proj/v_proj only, rank 4, alpha 8, dropout 0, AdamW. Fixed seeded sample order and interleaved validation languages. Every encoded answer + end token must survive the sequence budget. We reject overflow instead of training on a prefix-only or half-JSON target. System, user and assistant prompt prefix tokens never contribute to loss. Masks operate on separately tokenized continuation after the actual inference prefix; no search for marker strings.
- Progress after every step: elapsed step seconds, projected remaining training time, CUDA peak allocated bytes. Total local budget covers generation, training and reload; checks are cooperative, so a single long kernel/read may overrun. **Require operator wall-clock cap independently**. Estimate excludes evaluation and queue overhead. Never silently move to rented hardware on error. OOM or an exception means no accepted adapter. On application-level inference failure read attempts.jsonl; an interrupted evaluation can have partial rows, not a success.
- Caller-provided private empty output directory; one process per directory. Checkpoint is local trusted process state only, separate from results: checkpoint.pt (LoRA tensors + optimizer, scaler, progress, fingerprint). No external checkpoint ingestion. Resume only with the same code/model/data/configuration/seed; checkpoints are not general cross-version interchange. Checkpoint not needed to load exports; never upload it.
- Output private adapter.zip (fixture-adapter.zip for the control only): adapter_config.json, adapter_model.safetensors, manifest.json with digests, pins, revision, license, limitations and config. No embeddings, baseline weights, optimizer, raw data or scores in archive. Round trip actually reads the ZIP members and compares logits after loading on a fresh base. Cases with new code, stale snapshot or altered weights require new independent review. Notebook owns report.json/summary.csv and eligibility for #207: do not approve a run using this function's state alone.
- Rollback: do not embed/call this module; keep №202 training blocked. Remove only your **private** scratch output when no longer needed. No changes to the game, weights, providers, saves, default settings, workflows or accounts.

## Evidence and limits

16 CPU tests; 4 optimizer steps measured separately (batch 1, accum 2). Batch loss 5.567342 → 5.566953; max next-token logit change with versus without the trained adapter 0.00170186. Reload reproduced the adapted logits exactly; after interruption, restored optimizer also reproduced uninterrupted losses, logits and adapter member bytes. Intentional wrong clean baseline, NaN score, oversized answer, family leakage, changed config, corrupted input hash, deadline and simulated disk-full were rejected. After disk-full, the last optimizer checkpoint sufficed even with the advisory progress JSON missing. A network-denied fixture run passed. See evidence.json: timings are observations, not throughput claims.

Rules 2/2, base 0/2, adapter 0/2 on a **format exercise**, not a proof rules outperform a real model. The fixture intentionally scores one literal target; the tiny model never generated a valid JSON decision, and its short output cap cannot represent a full target. No population simulation, blind rating, training on the official dataset, real pretrained model call, 4B GPU, Windows, Kaggle or Colab run. No external quota or money used. No independent admission. More training is not recommended until the actual 4B baseline has been measured on disjoint families and the regression gates from №206 are satisfied.

Previous work: PRs #37, #94 and #70 motivate checking rejection, preservation of stated intentions and rule comparisons; their numerical outcomes are not transferred to this training set.
