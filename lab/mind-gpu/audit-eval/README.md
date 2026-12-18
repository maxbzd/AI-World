# GPU training and benchmark: independent offline acceptance

**Initial snapshots failed; the fixed snapshots below pass offline checks only. No launch approval.** Reviewer reproduced four benchmark defects at [#205](https://github.com/maxbzd/AI-World/pull/205), exact `4cbd21d413c80e7fffda2870e5640d35ab3d1b10`. Changes belong to the original implementation authors. The notes below document initial findings; the final immutable SHA and reproduced fixes follow in the updated acceptance record. No model, GPU, paid/free provider, cloud, real user data, hidden test, release or merge was used. Cloud budget authorized here: zero.

## What actually ran

1. Independently obtained the seven public benchmark files from the nominated GitHub commit, executed its 22 tests (22 passed), then wrote new probes rather than accepting that suite alone.
2. Reparsed the complete frozen **open** #212 projection, SHA-256 `409936dd9ded2381cbb2c98230b07afee36111f86c8611d48ba0fc8330d8af08`: 192 cases / 48 families, 96 RU and 96 UK. Across six methods every actual wire body contained exactly the expected observation + ordered tool list and the same instruction: 1,152/1,152 local serializations. Rules consumed normal observations without an external model, not a success rate for actions.
3. The original protocol-only local commit `c297899efae84dc6131b0f90d72081b1cb8e5a07`, its [public mirror](https://github.com/maxbzd/AI-World/commit/4895329c48124a8c2b97f3ed4835e3a8f085e697) and the reviewed head had identical protocol bytes (SHA-256 `028c352f4babe2ba57d217da9be00aefce16ff35d1d5dd364ab51831b687bea0`). This is not evidence of a real contest or independent custody.
4. Two primary fixture errors plus two fallback texts remained two primary errors and no quality estimate. Missing ballots and unresolved disagreements did not become passes or zero quality. The scoring formula equal-weights observed roots, uses simultaneous conservative bounds and refuses estimates on an incomplete eligible stratum. Root independence and real human judgment are outside this evidence.
5. Four additional checks **failed**: (a) a substituted free-text “rules” primary was accepted despite the frozen implementation; (b) 8 old grades and attempts were accepted after changing the registered judges and root mapping while keeping the run label; (c) reversing a question in the panel rubric changed the review packet without changing the registration digest; (d) a non-null adjudicator vote after a missing primary reader was silently accepted and discarded rather than refused. Each example used invented decisions in this process only; no service submissions.

## Trainer: initial findings, before exact-head acceptance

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


## Fixed-head acceptance

**Verdict: the original benchmark and LoRA defects now pass independently on the exact Draft heads below. This is not GPU execution, external-provider readiness, model quality evidence, or authorization to train.**

| Surface | Immutable input | Actual result |
| --- | --- | --- |
| Benchmark [Draft #205](https://github.com/maxbzd/AI-World/pull/205) | `a376f41637a068887eca5fb10e778356b13cdab0` | 28/28 author tests replayed; four independent regression scenarios rechecked through CLI; complete local pipeline below. |
| LoRA [Draft #206](https://github.com/maxbzd/AI-World/pull/206) | `21730ee4d3318ddb57cdc2b218486d1d69246d4f` | 25/25 author tests replayed; six independent plans, seven split-collision negatives, prompt/answer+EOS mask, five permit negatives, nine measurement negatives and four receipt negatives. |

All 18 fetched source blobs matched their exact GitHub blob SHAs. The benchmark registration schema at preregistration commit `ef904f5d0d5005aa9b3554c309a5deb29c54e3c3` matched the published final schema blob `c875729a4d482a2a5ee74445500e03bbec41b364`. The shared experimental protocol bytes were unchanged.

**Benchmark full CLI:** registered 18 invented cases in 8 roots (9 RU and 9 UK); prepared separate packets, reconciled 36 synthetic grades, including exactly one valid adjudication, and scored the two fixture arms. Kept one deliberately scripted fallback outside primary quality. At the same run label the changed judges and family map rejected both old attempts and separately old grades; a fake rules primary was rejected despite correct metadata; changing the rubric file prevented packing; the attempted third vote with a missing first ballot was rejected before evaluation could be emitted. The synthetic root-weighted result was +0.75 (conservative interval about [−0.8202, 1], `fixture_only`); one missing grade suppressed the estimate. Separately the exact open file still rendered 192 × 6 identical canonical observation projections. **Zero real readers, real grades or inference.**

**LoRA:** prior `d45858f10d5dff4d84947d84911484bd35436099` had the fixed fixture flag and original resume window, but a deliberately interrupted atomic metrics write still left an unusable staging directory; `2abd3a1d588dda3d92510169e1ecc848f5ee3296` correctly recovered that staging, preserved old content, and rejected symlinks/unknown files. Its journal could still be shifted by editing both times with a loose outer TTL. At `21730ee4d3318ddb57cdc2b218486d1d69246d4f` both defects are closed: with a trusted t=10000 absolute start and 1,800s window, starting/resuming at t=10060 retained exactly 1,740s, never extending t=11800; deadline expiry and coordinated local timestamp edits failed even given an outer TTL with slack. A transport manifest passed in place of operator permit failed before spawning. A synthetic supervisor process confirmed it receives the unchanged deadline and incomplete workers cannot report completion. Explicit `synthetic_fixture` remains unpromotable, short optimizer/dev counts, unmatched reload/baseline, invalid CE, token counts and inconsistent evidence checks failed at the local contract. Producer-side values and hashes are checks, not external attestations.

### Reproduce fixed heads

```sh
W=$(mktemp -d)
B=a376f41637a068887eca5fb10e778356b13cdab0
L=21730ee4d3318ddb57cdc2b218486d1d69246d4f
P=45e4cb9fc1c4dc345bd98eec875961f9880f5393
git -C "$REPO" archive "$B" lab/mind-gpu/benchmark | tar -x -C "$W"
git -C "$REPO" archive "$L" lab/mind-gpu/lora | tar -x -C "$W"
git -C "$REPO" show "$P:lab/mind-benchmark/212/public.jsonl" > "$W/public.jsonl"
(cd "$W/lab/mind-gpu/benchmark" && python3 -B -m unittest -q)
(cd "$W/lab/mind-gpu/lora" && python3 -B -m unittest -q test_runner)
python3 -B benchmark_v2.py "$W/lab/mind-gpu/benchmark" "$W/public.jsonl"
python3 -B lora_checks.py "$W/lab/mind-gpu/lora" "$L"
python3 -B lora_fixed.py "$W/lab/mind-gpu/lora"
```

**Gate stays closed:** Independently confirm the exact provider account quota and infrastructure, real spend hard stop + lifecycle budget, immutable compatible CUDA environment, reviewed model bytes, approved reading of the training corpus, and a separately issued trusted operator permit. A caller who can replace the trusted permit can describe nonexistent approvals; a gate check never creates permission from a receipt. No credentials, trained weights, CUDA tests, numeric restart/reload equivalence, performance projection validation, holdout semantic independence, game evidence or full game integration were inspected by this offline replay. No cloud GPU, model/API calls or charges occurred. Do not rank models from these fixtures or start operations from this report.
