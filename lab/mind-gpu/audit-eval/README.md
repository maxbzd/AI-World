# GPU training and benchmark: independent acceptance, first pass

**Status: blocked, not launch approval.** Reviewer reproduced four benchmark defects at [#205](https://github.com/maxbzd/AI-World/pull/205), exact `4cbd21d413c80e7fffda2870e5640d35ab3d1b10`. Changes belong to the original implementation authors. The trainer was still being prepared: all LoRA observations below are explicitly provisional until an immutable published SHA receives the same independent acceptance. No model, GPU, paid/free provider, cloud, real user data, hidden test, release or merge was used. Cloud budget authorized here: zero.

## What actually ran

1. Independently obtained the seven public benchmark files from the nominated GitHub commit, executed its 22 tests (22 passed), then wrote new probes rather than accepting that suite alone.
2. Reparsed the complete frozen **open** #212 projection, SHA-256 `409936dd9ded2381cbb2c98230b07afee36111f86c8611d48ba0fc8330d8af08`: 192 cases / 48 families, 96 RU and 96 UK. Across six methods every actual wire body contained exactly the expected observation + ordered tool list and the same instruction: 1,152/1,152 local serializations. Rules consumed normal observations without an external model, not a success rate for actions.
3. The original protocol-only local commit `c297899efae84dc6131b0f90d72081b1cb8e5a07`, its [public mirror](https://github.com/maxbzd/AI-World/commit/4895329c48124a8c2b97f3ed4835e3a8f085e697) and the reviewed head had identical protocol bytes (SHA-256 `028c352f4babe2ba57d217da9be00aefce16ff35d1d5dd364ab51831b687bea0`). This is not evidence of a real contest or independent custody.
4. Two primary fixture errors plus two fallback texts remained two primary errors and no quality estimate. Missing ballots and unresolved disagreements did not become passes or zero quality. The scoring formula equal-weights observed roots, uses simultaneous conservative bounds and refuses estimates on an incomplete eligible stratum. Root independence and real human judgment are outside this evidence.
5. Four additional checks **failed**: (a) a substituted free-text “rules” primary was accepted despite the frozen implementation; (b) 8 old grades and attempts were accepted after changing the registered judges and root mapping while keeping the run label; (c) reversing a question in the panel rubric changed the review packet without changing the registration digest; (d) a non-null adjudicator vote after a missing primary reader was silently accepted and discarded rather than refused. Each example used invented decisions in this process only; no service submissions.

## Trainer: provisional, not exact-head acceptance

Provisional source in the original author's workspace only. A standalone second script pinned the three model IDs/revisions, snapshot sums and raw weight sizes, prepared six distinct size × LoRA/QLoRA plans on 9+9 invented entries, reconciled independent file hashes, rejected seven individually rehashed cross-split collisions, verified the prompt/response+EOS loss boundary, and refused training without a permit and without creating an output directory. It never imported Torch. A smoke test is not numerical equivalence or device evidence.

Two independent workflow findings were returned to the author:

- The initial transport-only manifest claimed `verified_local_run` while its own metrics said that training was not run. The evolving implementation separates fixture status and rejects direct promotion. Final exact-SHA receipt, strict step/dev checks and the consumer's handling are still needed.
- At t=10000 a valid synthetic 1,800s permit expiring at 11800 was accepted; on retry at 10060 the same still-live permit was refused even though 1,740s remained on the original unchanged deadline. A safe resume must use only the remainder, reject expiry or incompatible binding, and never mint a fresh time window.

No pretrained weight blobs were read; exact model revision strings, snapshot sums and pinned checks were examined, not proof of bytes staged on a GPU. No GPU preflight, optimizer steps, out-of-memory termination, numerical checkpoint restart, actual reload, hardware throughput, free quota, cost estimate for a specific account, or trained adapter can be certified by these tests. Dev CE, a file checksum, and fixture visibility are not an independent measure of game behavior. Do not count forecast rate ranges as measurements. No live requests to GPT, Claude, Gemini or any other model were made and no quality ranking is warranted.

## Reproduce (offline; requires already-supplied local Git objects)

From this report's directory; the test never fetches the repository or anything else:
```sh
W=$(mktemp -d)
B=4cbd21d413c80e7fffda2870e5640d35ab3d1b10
P=45e4cb9fc1c4dc345bd98eec875961f9880f5393
git -C "$REPO" archive "$B" lab/mind-gpu/benchmark | tar -x -C "$W"
git -C "$REPO" show "$P:lab/mind-benchmark/212/public.jsonl" > "$W/public.jsonl"
(cd "$W/lab/mind-gpu/benchmark" && python3 -B -m unittest -q)
python3 -B reproduce205.py "$W/lab/mind-gpu/benchmark" "$W/public.jsonl"
# Expected exit 1: exactly the four reproduced original implementation defects, shown as false gates.
# After publication, use a trusted checkout extracted AT the actual reviewed trainer SHA, not a branch guess:
python3 -B lora_checks.py "$PINNED_LORA_DIRECTORY" "$LORA_SHA"
```
