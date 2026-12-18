# №237: living actors only

**Scope:** local CPU, deterministic synthetic residents, real game core and temporary SQLite saves, no LLM network, no GPU. Not a release or a combined game candidate. The PR records the exact delivered revision outside the artifact.

## What failed and what changed

1. Pinned game `0c489d9a5208e2b533baa528bb492a052d0966ab`; pinned №216 `06231b6fcc8d0c6986438640efc27c7810b6beb3`. The unmodified 216/08.4 `social216.rs life` (seed 20, eight residents) killed #1 via God mode, yet #1 sent a message to #2: **event 13, 3 minutes, 5 effects, one inbox entry**, still present after reopening. `legacy_event.json` is just this synthetic event, not a saved game.
2. Separate fixed-cash control (100000 minor units per resident): posting a 12345 transfer after #1 died used to produce **87655 / 112345**, 10 minutes and one new event (11→12). Unknown actor #99 panicked building the view. A prepared, otherwise valid transfer passed direct judgment after death. Three unaffected baseline cases and four failing cases are asserted explicitly by the reproducer.
3. One predicate checks the **current actor**, not the recipient or proposed timestamp. `act_now` calls it before even updating price or constructing the view. Direct `Judge::resolve` checks before decomposition and charges. `Sim::emit` checks newly originated `ActionResolved` only, immediately before journal append: even an already prepared successful result can't slip through. Unknown ID and dead actor are distinct errors. A living sender addressing a dead recipient still receives the pre-existing judged refusal, not an actor error.
4. After the fix, each rejected direct attempt preserves both balances, price, world digest, clock, accumulated actor minutes, sender/recipient counts, inbox/wake, model-call count and journal size. A living control sends the message (3 minutes) and moves 12345 (10 minutes), and a newly authorized command after revival works. The exact old event still replays through **both** opening paths, unchanged. An independently prepared result that reaches the live writer after death is rejected; actual `estate`/`bequeath` execution transfers cash and home to the synthetic heir, including after reopen. Never apply the new guard in `World::apply`, saved replay or `Store::append`.

## Call-site audit and handoff

- Manual player turn: server's `turn` handler routes to `Sim::set_turn`; `Choice::validate` checks actor availability. Weekly turns, deadline and mail wakes hit `reflect → can_reflect` first. Eight simulated days with pre-death mail wake, deadline and player turn produce no new reflection/action for #1, in both the existing queue and a reopened save. System cancellation of pending choices is not a resident action. Historical agendas/receipts are not deleted.
- The scheduler owns a single mutable world: an asynchronous prefetch caches an answer, it does not write a game action. A stale response is tested as a prepared plan against the current judge and as an already resolved action against the live journal writer (not a real network race). Optional routine checks `life::available`; subscription reading checks availability and the judge; both finish through `Sim::emit`. Calendar no-show processing is system bookkeeping, not a successful action by an absent person.
- №239/243: keep the living-actor check on a **new** transfer; do not rejudge a historical receipt. Preserve the guard before price/view creation if changing `act_now`. All primitive-specific transfer code, receipts, storage schema, arbitrary God operations, replay logic and inheritance algorithms were left alone. No cross-branch merges; №243 must run acceptance on its own combined SHA, then hand off to №247.
- Not measured: Windows/Desktop UI, live model transport, long-run balance, every combination of all primitives, and a combined candidate with the other fixes. This changes *new admission*, not historical physics; God-mode revival is not defined here as a fresh identity.

## Repeat

Rust 1.100.1 / Cargo 1.100.1, Linux; locked dependencies cached. Start in the repo root. Give each job its own target parent; the script creates distinct subdirectories for baseline and candidate. Tests spend **$0**, no external jobs or submissions. Squash/merge/release are not involved.

```sh
# Once if the source objects aren't present in this clone:
git fetch origin 0c489d9a5208e2b533baa528bb492a052d0966ab 06231b6fcc8d0c6986438640efc27c7810b6beb3
export CARGO_TARGET_DIR="$(mktemp -d)"
bash lab/mind-first-run/237/reproduce.sh baseline     # exit 0: 216 reproduced + designated 4 red, 3 green (inner cargo 101)
bash lab/mind-first-run/237/reproduce.sh candidate    # exit 0: hashes, actor/settlement, existing agenda/bequest and replay checks
# The full library suite (includes two existing ignored tests):
key=$(cat core/src/judge.rs core/src/sim.rs core/tests/living_actor.rs | sha256sum | cut -c1-16)
CARGO_TARGET_DIR="$CARGO_TARGET_DIR/run237-candidate-$key" CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 cargo test --offline --locked -p aiworld-core --lib -- --test-threads=1
```

No save migration: to roll back discard this unmerged branch or revert its isolated change on a test copy; do not rewrite journals or delete old events. See `manifest.json` for input/output hashes. For an integrated candidate where shared source files intentionally changed, review the diff against the pinned baseline and rerun the named Rust tests on that SHA rather than expecting standalone file hashes to match.
