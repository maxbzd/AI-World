//! Optional per-Sim diagnostics. No events, player data, clocks or persistent state.
//! Timings overlap (payday includes journal appends); do not sum as a breakdown.
use std::cell::Cell;
use std::time::Instant;

#[derive(Clone, Copy)]
pub(crate) enum Stage {
    Inbox,
    Threads,
    Feed,
    Decision,
    Judge,
    Payday,
    Append,
    Prefetch,
    JudgeView,
}
const N: usize = 9;
const NAMES: [&str; N] = [
    "inbox",
    "threads",
    "feed",
    "decision",
    "judge",
    "payday",
    "journal_append",
    "prefetch",
    "judge_view",
];
#[derive(Default)]
pub struct Counters {
    values: [Cell<(u64, u128)>; N],
}
impl Counters {
    pub(crate) fn finish(&self, s: Stage, t: Instant) {
        let v = &self.values[s as usize];
        let (n, ns) = v.get();
        v.set((
            n.saturating_add(1),
            ns.saturating_add(t.elapsed().as_nanos()),
        ));
    }
    pub fn report(&self) -> serde_json::Value {
        NAMES
            .iter()
            .enumerate()
            .map(|(i, &name)| {
                let (n, ns) = self.values[i].get();
                (
                    name.to_owned(),
                    serde_json::json!({"calls": n, "ns": u64::try_from(ns).unwrap_or(u64::MAX)}),
                )
            })
            .collect::<serde_json::Map<_, _>>()
            .into()
    }
}
pub(crate) fn start(c: Option<&Counters>) -> Option<Instant> {
    c.map(|_| Instant::now())
}
pub(crate) fn finish(c: Option<&Counters>, s: Stage, t: Option<Instant>) {
    if let (Some(c), Some(t)) = (c, t) {
        c.finish(s, t);
    }
}
