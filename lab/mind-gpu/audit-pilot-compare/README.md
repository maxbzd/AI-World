# Independent audit: one GPU pilot draft and a real, local-only CPU comparison

**Offline contracts verified, GPU launch remains disabled.** No training, provider request, billing change, cloud job, new model generation, upload, merge or release was performed in this audit. The eight model answers were already present in the published CPU run. This report contains no private approval or account data.

## #212: repaired 2+2 pilot

[Pilot Draft #212](https://github.com/maxbzd/AI-World/pull/212) final reviewed SHA `6a646e50238255523663ad53bcb3c01f12212fd7`; original `7667956922cdc6cad4f1cb6c1fdcc2abb9d955a1`. Extracted the five authored files from each exact commit and verified their Git blob IDs. Independently checked all six trainer byte pins against [#206](https://github.com/maxbzd/AI-World/pull/206) `21730ee4d3318ddb57cdc2b218486d1d69246d4f`, plus the manifest and both exported public data split digests from [#210](https://github.com/maxbzd/AI-World/pull/210) `9340350649847699e55991dfde364b8c8b67452f`. The fixed 0.5B recipe and worker overlay were unchanged; the supervisor overlay SHA-256 is `617af69920f9add80767e9720ad3667efd0dbe23a13bce41c3871beae3f711c2`.

- Replayed 13/13 original and 19/19 final author tests. The first snapshot could reach segment 2 after a generic noncompletion error with a valid marker, because the pinned parent did not preserve exit status. In the fixed snapshot the child must exit **75** after writing step 2; matching marker, baseline, nonce, step pointer and checkpoint bytes must all agree. My separate tests used real Linux SIGKILL/SIGTERM statuses from **empty Python processes**, not training. With an otherwise matching marker, both signals and codes 0/1/2/137 refused continuation. Code 75 with corrupt checkpoint refused; exact 75 with matching evidence continued once in a fake supervisor. No second provider allocation was submitted or attempted. The public command rejects before input paths/worker launch because both approval pins remain null.
- A controlled clock verified the one deadline (t=11800, 1,740 seconds remaining at t=10060). Eight separate negatives covered a conflicting provider deadline, substituted permit digest, nonzero billing, nonzero retry, egress allowed, different image, writable mounts and expiry. This is agreement between trusted local controls, not proof a service enforces the limit.
- **Actual CPU tokenization, no ML backend loaded:** matched Qwen tokenizer files to the pinned blob hashes and Transformers 4.53.2 / tokenizers 0.21.2; 32 training rows: 14,044 input incl. response, 3,451 response tokens, longest 552; 8 open dev: 3,336 / 869 and max 548. These are tokens, not responses or CUDA throughput. The full-corpus counts in #212 were not independently rerun here.
- Resource requirements are thresholds and forecasts: one NVIDIA GPU, 4 GiB available VRAM, 8 GiB host RAM, 999,597,690 bytes staged model snapshot, 60,130,749 bytes train/dev, and 2 GiB free after staging plus expanded image/cache. Base-image recipe is pinned; no built final OCI image or provider device was verified. 1,800 s = theoretical **0.50 GPU-hour window** covering the entire planned allocation, not free quota. Verified and authorized today: **0 GPU-seconds**. Keep zero-overage, available private result storage and externally enforced cutoff as independent prerequisites. CUDA kernels, numerical restart/reload and billing remain untested.

## #215: archive confirms 8 Qwen and 8 rules primary records; no comparative verdict

[Comparison Draft #215](https://github.com/maxbzd/AI-World/pull/215), SHA `49287891032613600306312ef9472504772fa3a2`. All 33 Git blobs checked; sealed replay and 15/15 mutation tests passed. Independently matched the identical registration blob in [preregistration](https://github.com/maxbzd/AI-World/commit/9f0215c5a512310b2be7e97d29a1b282809869d8), committed 13:41:48 UTC, and 25 identical raw blobs in [first evidence commit](https://github.com/maxbzd/AI-World/commit/20c3cf396d0430d0b837933b3d6a26ef78bd9a69), committed 13:44:28 UTC. Archived sequential timing: 13:43:12.795–13:43:31.353 UTC; later analysis commit at 13:46:26 UTC. These are repository timestamps plus collector receipts, not external signed timestamp or an independent inference witness.

- Re-selected the two earliest family IDs from the pinned open #212 public projection, verified 4 RU + 4 UK and 2 roots, matched every archived ChatML prompt to the same UTF-8 observation and tool list used by rules, matched request and response hashes and echoed settings, checked status/tokens and byte-level output with original attempt rows. All 16 attempts were primary; no fallback/retry is recorded. The collector has one POST per registered case; this is evidence about the published run, not a census of any earlier manual commands. Exactly 528 tokens generated, 3 verbatim observation echoes, all EOS. Median/max original duration 2.309/3.078 seconds.
- Existing local GGUF: rehashed 491,400,032 bytes without loading the model; SHA-256 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`. That matches the [official Qwen pinned LFS metadata](https://huggingface.co/api/models/Qwen/Qwen2.5-0.5B-Instruct-GGUF/revision/9217f5db79a29953eb74d5343926648285ec7e67?blobs=true) and registered Q4_K_M identity. The CPU archive and receipts cannot prove byte-for-byte future answers across different hardware. No model process was started by this audit.
- The comparison covers **two public families**, not eight independent roots or a closed holdout. No humans voted, game effects are absent, model quality remains `no_data`. “8/8 produced text” is availability, not an intent or utility score. No post-hoc ranking, no inference of training quality or GPU cost.
- Independent read-only access check: [Google AI Studio limits](https://aistudio.google.com/rate-limit) redirected to Google sign-in; [Claude Console billing](https://platform.claude.com/spending/billing) rendered an ended-session sign-in; [OpenAI API billing](https://platform.openai.com/settings/organization/billing/overview) reached a live login screen. **No remaining free quota, model entitlement or absence of billable overage could be verified.** Login screens are not zero balances. No credential, account mutation, form submission or API inference; no request to the owner to sign in for this audit.

## Reproduce from already-fetched exact Git objects (no network fallback)

```sh
W=$(mktemp -d)
P=6a646e50238255523663ad53bcb3c01f12212fd7
L=21730ee4d3318ddb57cdc2b218486d1d69246d4f
D=9340350649847699e55991dfde364b8c8b67452f
C=49287891032613600306312ef9472504772fa3a2
B=a376f41637a068887eca5fb10e778356b13cdab0
O=45e4cb9fc1c4dc345bd98eec875961f9880f5393
for pair in "$P:pilot" "$L:lora" "$D:dataset" "$C:real-compare" "$B:benchmark"; do
  git -C "$REPO" archive "${pair%:*}" "lab/mind-gpu/${pair#*:}" | tar -x -C "$W"
done
git -C "$REPO" show "$O:lab/mind-benchmark/212/public.jsonl" > "$W/public.jsonl"
S="$W/lab/mind-gpu"
(cd "$S/dataset" && python3 -B make.py export "$W/open-data")
python3 -I -B "$S/pilot/test_pilot.py" --src "$S/lora" --data "$W/open-data" -q
python3 -I -B audit_pilot.py "$S/pilot" "$S/lora" "$W/open-data"
# Optional already-staged tokenizer files only; use a pinned interpreter environment.
python3 -I -B "$S/pilot/pilot.py" preflight --src "$S/lora" --data "$W/open-data" --tokenizer "$PINNED_TOKENIZER"
python3 -B "$S/real-compare/compare.py" replay "$S/benchmark" "$S/real-compare/evidence" --sealed
BENCH205_DIR="$S/benchmark" python3 -B -m unittest discover -s "$S/real-compare" -p test_compare.py
python3 -B audit_compare.py "$S/real-compare" "$W/public.jsonl"  # optional third arg: already-staged GGUF, never downloads
```

Audit counters: **0 GPU jobs, 0 fresh model calls, spend $0**. Public read-only metadata/page checks were used only for artifact identity and availability. **Do not submit.**
