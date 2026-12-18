# №238 — One integer pool for firm settlement

**Scope.** Fictional money in the headless Rust game. No real transactions, model inference, external jobs, private saves or network calls during tests. Branch `ai/run-238` → draft for `ai/mind-first-run`. SHA of the published candidate and clean-run outcome belong in the PR, not in a self-referential manifest.

## Fixed inputs and stages

1. Base `0c489d9a5208e2b533baa528bb492a052d0966ab`, tree `397788c92705296259c91a2e425edf13d2d756ab`. №218 `2fe314955f0405b5f81cbdafad201d9d32138780`, tree `124ca2029db9de1e90a112d4052278db0dcbee11`. The checked-in commands are the eleven original `branches.firm[].command` entries, in order, from №218 lab `core.json`; the regression replays the first eight and tests the owner's close and its retry through `Sim::act_now`. New fictional SQLite DBs only, seed 21821; no in-place migration.
2. Reproduce on unchanged sources before correcting the game. The original close (firm:18) cleared 2,224,690 while the two wallets rose by 1,668,518 + 556,173 = **2,224,691**. A separate real monthly calculation found **2,565,958** credited with one owner versus **2,565,957** with 25% held by an investor at seed 3, with the same profit. Dividends previously debited the actual sum credited, so they distorted the target pool but did **not** mint money in the way closure did.
3. Trace the real paths. The judge emits `CloseBiz`; `World::apply_delta` closes the firm. Market/bankruptcy closure emits `BusinessClosed`; dying without an heir also liquidates firms in `Died`. A living partner, or oldest living adult child, still inherits the business instead. Monthly events already store concrete dividend payments.
4. Fix: compute the positive integer pool once. Split by largest remainder (smaller resident ID wins a tie; unnamed public float last). The owner holds the remainder after investor and public stakes; combine an explicit stake held by the same person. Exact for ordinary live f32 shares, integer u128 products, including an i64::MAX pool. All current market shares above the game's removal threshold are representable with the power-of-two scale. Tiny accumulated over-issuance up to 1 ppm normalizes by the actual total; material over-issuance, nonfinite/negative/out-of-range stakes or impossible wallet/counter credits are refused. No redistribution to creditors, no new public wallet. Public stake leaves the simulated company at closure; public dividend portion stays in the company, as before. Negative closing balance becomes zero without charging shareholders, as before.
5. New closing actions, automatic closures and deaths journal the named arithmetic version `largest_remainder_v1`; missing marker selects the exact legacy replay path. Old SQLite rows and their historically wrong one-unit totals are **not repaired**. Old monthly payments are still replayed as written. The judge refuses an invalid new close before accepting; automatic recording checks settlement before emitting, including cumulative credits if a death closes multiple firms.
6. Verify actual wallet deltas and earned counters, ids/acceptance and SQLite reload. Targeted tests include invalid data, lifetime and wallet overflow, zero/one/odd/debt, explicit public stake, multiple investors, owner also an investor, forced monthly closure and succession. An independent per-holder rank oracle covers **10,659** sixteen-part ownership configurations/pool combinations (969 share tuples × 11 pools), each in both insertion orders; 128 keyed actual monthly calculations compare ownership partitions. These are deterministic property cases, not 10,659 independent worlds.

## Reproduce

Linux, Rust/Cargo 1.100.1. From a clean working tree at the candidate SHA, ordinary offline Cargo registry with the locked dependencies already cached:

```sh
export CARGO_TARGET_DIR="$(mktemp -d)" CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
python3 lab/mind-first-run/238/verify.py
cargo test --locked --offline -j1 -p aiworld-core --test settlement238 -- --test-threads=1
cargo test --locked --offline -j1 -p aiworld-core --lib -- --test-threads=1
git diff --check
```

For the red comparison, use a **different, fresh** target directory and detached copy of the pinned base. Overlay **only** `core/tests/settlement238.rs` and `lab/mind-first-run/238/commands.json` from the candidate. Run the integration test filtered to `firm18_sqlite`, then `dividend_pool_is_not_rounded_per_recipient`; expect Cargo code 101 with the numerical mismatches above, not a compilation failure. Hashes and observations are in `manifest.json`. A Cargo target shared by independently modified worktrees produced a stale binary on one exploratory run: those results were discarded, not counted.

## Delivery, integration and rollback

For №243: integrate the enumerated game files from this exact draft into a separate candidate. Recheck `events.rs`, `model.rs`, `world.rs`, `sim.rs`, `judge.rs`, `business.rs`, `news.rs` and the compile-only example edits alongside the other agents; do not overwrite their changes. Run the fresh DB, old-wire replay and `--lib` tests on the resulting SHA. Include exact base/candidate heads when sending to independent reviewer №247.

No UI, Windows installer, live model, real save, integrated candidate or production release was tested here. Corrupt old journals are not repaired; this is not a complete integer-overflow audit of all economic operations. Tiny non-market stakes below 2^-63 cannot receive exact fractional weights and are below the effective traded-stake range. Old binaries cannot interpret the new version field: **do not open a post-change save with an older binary**. For rollback, retain the untouched pre-change save, return to the base code and reopen that copy. No release, merge, live data mutation or paid operation.
