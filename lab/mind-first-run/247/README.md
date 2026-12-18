# №247 — independent audit of the combined game

Candidate [#192](https://github.com/maxbzd/AI-World/pull/192), `40c128c9f56b36f2f0b097295c4b86c3638c445a`, tree `1fd28ce5afa18c517e00271fdb395c5fe5ab79cd`; against `0c489d9a5208e2b533baa528bb492a052d0966ab`. [Frozen controls](PREREG.md) were committed at `e00e867a1eb48e2d966ed4c5533b9b28bcf35d86` first. The dispatcher disclosed the intended cross-case; this is an independent implementation/test, not a blind study. Unit of money below: **minor unit**, not UAH. No changes to the game.

| Source PR | Measured in real Linux binaries | Verdict and next action |
|---|---|---|
| [#182 / 237](https://github.com/maxbzd/AI-World/pull/182) | After death, unkeyed transfer on base still moved −173/+173. Candidate refused, four wallets and 12-event raw journal unchanged. Alive control: two intentional bare transfers still move −346/+346. Additional 7 original actor regressions re-executed. | Pass measured actor boundary; keep regression with historical receipt from #186. |
| [#184 / 238](https://github.com/maxbzd/AI-World/pull/184) | 75/25 closure with till 2,224,694: base distributes 2,224,695, candidate 1,668,521+556,173. Odd pool 2,212,347 conserves in both. Repeated close does not pay; wallets and till reopen unchanged. Independent monthly model control: 128 pairs (owner-only vs 3/8,2/8,3/8; identical randomness per pair); original misallocates 64, candidate 0. | Pass these closure/rounding and projected dividends. Preserve old event interpretation; monthly arithmetic test is not a 128-month SQLite run. |
| [#186 / 239](https://github.com/maxbzd/AI-World/pull/186) | First receipt discarded; transfer debits/credits 173 at seq 16. Two CLI clients with a **separate** key, 211 at seq 17 once. SIGKILL → no third payment. Then genuine Desktop death, A→B→A, restart: historic seq 16 and original resolved result recovered, no write. In B, changed amount/recipient or previously uncommitted key after death do not return that receipt. Altering just one cent of the historical credit in a disposable DB also rejected. | Pass tested ordinary CLI; legacy commands without intent deliberately do not offer exactly-once delivery. Recount both wallets: −384/+384, exactly two indexed transactions' resolved events. |
| [#185 / 240](https://github.com/maxbzd/AI-World/pull/185) | Three direct purchases across two DBs per version; buyer −12,347, firm +12,347, other three residents 0 each. Diagnostic #240 evidence for two seeds separately recounted: −12,345/+12,000/+345; refund restores all three, replay shares original refund seq 45. | **Direct sale pass; marketplace NOT integrated / NOT re-executed**. Treat fee/refund as a separate opt-in candidate requiring its own live audit before adoption. |
| [#189 / 241](https://github.com/maxbzd/AI-World/pull/189) | Racing Desktop clients: base bare command credits twice. Candidate one protected key → one credit 1,351; second key → another 1,351. A and B share resident IDs, B unchanged; stale view 412, retry after restart recovers. Also reran author's Linux Chromium 158 UI harness at a new seed: cold form unavailable, selected resident correct without dossier fetch, 13.37 accepted, fractional cent refused. | Pass protected Desktop path; don't extrapolate to arbitrary legacy or third-party clients. Windows not run. |

**Failure controls.** Five named audit assertions reject minimally altered measurements: post-death write, incorrect remaining till, duplicate receipt, short seller credit, foreign-wallet credit. Actual product receipt validation also refuses a 1-cent corrupted SQLite credit instead of claiming success. Independent dividend and refund checkers reject an extra cent/short refund. The terminal SIGKILL targeted our own test CLI while SQLite held its writer lock; a test-only slow tag trigger widens the interval. The process was killed before COMMIT, not physical power loss, corruption of storage, or an OS crash during fsync.

**Evidence:** [manifests/hashes](manifest.json), [base](base.json), [candidate](candidate.json), [paired raw dividend rows on base](dividend-base.csv) and [candidate](dividend-src.csv), [measured totals / diagnostic-only recount](extra.json), [baseline browser](ui-base.json), [candidate browser](ui-src.json). Journal hash = SHA-256 of compact sorted-key UTF-8 JSON over `seq,t,kind,subject,decoded payload`, ordered by seq. Transfer nonce, filename and Desktop port are not evidence of events; excluded from this canonical content hash. Indexed key uniqueness checked separately. Current balances observed after reopen through actual binaries, sale/invest/till sums reconstructed from raw journal effects, liquidation allocation recomputed from till and shares, and checked against game wallets. The close event records an algorithm version, not individual payout rows. No private DB is shipped.

## Reproduction

With pinned Git objects (including the #196 helper), offline Cargo cache, Git, Rust, Python 3, Playwright and Chromium on a local Linux workstation:

```sh
export CHROMIUM=/path/to/chromium
bash lab/mind-first-run/247/reproduce.sh /path/to/pinned-repository /new/disposable/directory
```

Cold build wrapper is supplied for portability; here I did **not** rebuild the game independently: #243 was running the workspace. I verified the exact clean source tree and compared the build source's tracked core/app/server/data/viewer/manifests to both SHAs; read the Cargo dependencies for the binaries, verified the probe source bytes against #218 and hashed each executable before testing. The test code, fault injection, DBs, decisions and accountant are independent. The small dividend harness was freshly compiled and linked against each exact existing core under the shared build lock; native build/reference hashes are in the manifest. No reliance on an author's claimed pass count. Commands used in the warm run:

```sh
python3 -B audit.py --root "$BASE_TREE" --exe "$BASE_DESKTOP" --game "$BASE_CLI" --probe "$BASE_PROBE" --base
python3 -B audit.py --root "$CANDIDATE_TREE" --exe "$CANDIDATE_DESKTOP" --game "$CANDIDATE_CLI" --probe "$CANDIDATE_PROBE"
# One per variant; cold-build example uses the same dividend.rs
bash link.sh dividend.rs "$OUT/probe" "$CARGO_TARGET" "$EXACT_RLIB"
"$OUT/probe" "$TREE/data/world/kyiv-2019" > "$OUT/dividend.csv"
python3 -B extra.py "$CANDIDATE_TREE" "$BASE_CSV" "$CANDIDATE_CSV"
```

Both top-level auditors and the validator exited 0. Deliberate negative command return codes are recorded in JSON. Both browser harness runs, seven bundled actor tests and two bundled ownership tests exited 0. Reference helper code only: #218 synthetic init/read/step, #196 local Desktop life cycle. Browser scenario is reused from #241 and labelled as such. No new production defect confirmed on the pinned candidate in these scopes. No conclusion on full workspace/long simulation until #243 finishes; no Windows/installer, real player save, network game, energy loss or platform certification. External computing $0; local synthetic CPU and loopback only. No release/merge/update. Rollback: ignore the draft and discard its disposable worktrees/profiles. Next: retain this SHA pending #243 workspace result, then repeat on any changed source SHA. Do not ship the experimental marketplace on this evidence.
