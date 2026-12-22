# Citycheck 163: pre-run protocol

Base: `5f3e190d7498f94ad6a0635a7e2181822f46b224`. Pin at the beginning, never float dependency checks, never commit neighboring code.

| Task | PR | Head |
|---:|---:|---|
| 155 | #237 | `83dcff935806278c35b92125cf9c29a1db864ee5` |
| 156 | #127 | `ce126ced21b5078d9d2d308b770fe0b6c0a9305c` |
| 157 | #135 | `a7e254388941aff8f4b6c1f486496433b7ba0835` |
| 158 | #136 | `c4178678fbe9a959626b805a1914045a1355f501` |
| 159 | #138 | `bb4bf210c5d51bad4cee2035d66b6b4d2afa9d7b` |
| 160 | #232 | `b98a9ab481ab2909b3a2b714e5a55bd44a830990` |
| 161 | #221 | `4ecdd86081003ab9cd11f10802e8d0756b446cc5` |
| 162 | #233 | `f72c9f60862c6aebe2cc4685889d72bacf936ae3` |

**Decision rule.** An isolated unit test, a screenshot and a successful build are each insufficient to accept the month. Require an observed in-game intent joined to payment, physical service and world-local data with fixed owners, units, place, time and evidence of capacity. Unknown is not zero. Stop on double booking, duplicate debit, accidental teleport, cross-world leakage, or missing/mismatched pins. A separate test oracle can reject corrupt traces; it does not implement the city or certify a game that did not run.

**Alternatives.** Counting reported PR test totals risks circular evidence. Rewriting other actions for an integrated demo silently tests replacements. Instead use three layers: replay real native base with fresh synthetic worlds, verify paired controls independently with a read-only oracle, then compose exact PR trees in a disposable copy, failing closed on real conflicts. Separate per-PR evidence, combined app, browser, Windows and CI.

**Registered before observations.** Synthetic seed 16301 (repeat), fresh 16319, varied 16373. Mock decisions only; sample 24 residents, one ordinary day and seven family days. Controlled copies differ only by explicitly named intervention or injected defect. Compare event payloads minus storage-only metadata; no hard timing claim based on these worlds. Two cities in UI, 390/768/1440 widths; identify limits when no physical or digital fact exists. Preserve the old input via copies; exercise restart, wrong world, repeated operation, missing service, concurrent last slot, inconsistent journey and repeated debit. Report observed numerator/denominator separately from unrun scenarios. No new wallet, gameplay log, clock, public release or merge.
