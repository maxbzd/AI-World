//! A projection of *currently authorized* references. No journal, clock,
//! notification delivery or resident action. Host supplies scope and resolver;
//! neither permission nor the result of a previous read can be a client claim.
use crate::time::{MIN_PER_DAY, SimTime};
use serde::Serialize;
use std::collections::{BTreeMap, btree_map::Entry};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Viewer {
    Observer,
    Resident {
        resident: u32,
        app: u64,
        account: u64,
    },
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Scope<'a> {
    pub world_id: &'a str,
    pub viewer: Viewer,
}
#[derive(Clone, Debug, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(tag = "kind", content = "id", rename_all = "snake_case")]
pub enum Topic {
    Public(String),
    Thread(u32),
    Group(u64),
}

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Priority {
    Important,
    Normal,
}
#[derive(Clone, Debug, Eq, Ord, PartialEq, PartialOrd, Serialize)]
pub struct Key {
    pub priority: Priority,
    pub deadline: Option<i64>,
    pub author: Option<u64>,
    pub topic: Topic,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Kind {
    Post,
    Like,
    Comment,
    Reply,
    Repost,
    Quote,
    Share,
    Mention,
    Invite,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
pub struct Source {
    pub kind: Kind,
    /// R6 post ID or canonical inbox ticket of a live #89 bucket.
    pub ticket: u64,
    pub at: i64,
    pub count: usize,
}
#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
pub struct Group {
    pub key: Key,
    pub sources: Vec<Source>,
    pub count: usize,
}

const MAX: u64 = (1 << 53) - 1;
fn valid(id: u64) -> bool {
    (1..=MAX).contains(&id)
}

/// A fresh pass for a single viewer, app and world. Resolve each opaque
/// candidate against one current host snapshot *before* counting, even
/// when its ticket has already occurred. Reject inconsistent duplicates.
pub fn collect<'a, C>(
    scope: Scope<'a>,
    now: SimTime,
    refs: impl IntoIterator<Item = C>,
    mut resolve: impl FnMut(C) -> Option<(Scope<'a>, Key, Source)>,
) -> Result<Vec<Group>, &'static str> {
    if scope.world_id.is_empty()
        || now.0 < 0
        || matches!(
            scope.viewer, Viewer::Resident { resident, app, account }
                if resident == 0 || !valid(app) || !valid(account)
        )
    {
        return Err("invalid inbox scope");
    }
    let mut tickets = BTreeMap::new();
    for candidate in refs {
        let Some((owner, key, source)) = resolve(candidate) else {
            continue;
        };
        if owner != scope
            || source.at > now.0
            || source.at < 0
            || key.deadline.is_some_and(|t| t <= now.0)
        {
            continue;
        }
        let permitted = match (&key.topic, scope.viewer) {
            (Topic::Public(_), Viewer::Observer) => {
                key.author.is_some() && source.count == 1 && source.kind == Kind::Post
            }
            (Topic::Thread(id), Viewer::Resident { .. }) => {
                *id != 0
                    && key.author.is_some()
                    && !matches!(source.kind, Kind::Invite | Kind::Post)
            }
            (Topic::Group(id), Viewer::Resident { .. }) => {
                valid(*id) && source.kind == Kind::Invite
            }
            _ => false,
        };
        if !permitted {
            continue;
        }
        if !valid(source.ticket) || key.author.is_some_and(|id| !valid(id)) || source.count == 0 {
            return Err("invalid inbox reference");
        }
        match tickets.entry(source.ticket) {
            Entry::Vacant(v) => {
                v.insert((key, source));
            }
            Entry::Occupied(o) => {
                if o.get() != &(key, source) {
                    return Err("ambiguous inbox reference");
                }
            }
        }
    }
    let mut by_key: BTreeMap<Key, Vec<Source>> = BTreeMap::new();
    for (key, source) in tickets.into_values() {
        by_key.entry(key).or_default().push(source);
    }
    let mut groups = Vec::with_capacity(by_key.len());
    for (key, mut sources) in by_key {
        sources.sort_by_key(|s| std::cmp::Reverse((s.at, s.ticket)));
        let count = sources
            .iter()
            .try_fold(0usize, |acc, s| acc.checked_add(s.count))
            .ok_or("inbox count overflow")?;
        groups.push(Group {
            key,
            sources,
            count,
        });
    }
    groups.sort_by_key(|g| {
        let latest = &g.sources[0];
        (
            g.key.priority,
            g.key.deadline.unwrap_or(i64::MAX),
            std::cmp::Reverse((latest.at, latest.ticket)),
        )
    });
    Ok(groups)
}

/// Local game minutes in [start, end). Equal endpoints disable the
/// additional quiet window; this does not override sleep or #95 admission.
pub fn quiet(now: SimTime, start: i64, end: i64) -> bool {
    let t = now.minute_of_day();
    if !(0..MIN_PER_DAY).contains(&start) || !(0..MIN_PER_DAY).contains(&end) {
        return true;
    }
    if start <= end {
        start <= t && t < end
    } else {
        t >= start || t < end
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    const WHO: Scope = Scope {
        world_id: "studio",
        viewer: Viewer::Resident {
            resident: 4,
            app: 1,
            account: 11,
        },
    };
    fn row(ticket: u64) -> (Scope<'static>, Key, Source) {
        (
            WHO,
            Key {
                priority: Priority::Normal,
                deadline: None,
                author: Some(9),
                topic: Topic::Thread(21),
            },
            Source {
                kind: Kind::Mention,
                ticket,
                at: 23,
                count: 1,
            },
        )
    }
    #[test]
    fn replay_five_times_is_one_thousand_not_five_thousand() {
        let result = collect(
            WHO,
            SimTime(43200),
            (1..=1000).rev().cycle().take(5000),
            |t| Some(row(t)),
        )
        .unwrap();
        assert_eq!(result.len(), 1);
        assert_eq!(result[0].count, 1000);
        assert_eq!(result[0].sources[0].ticket, 1000);
    }
    #[test]
    fn no_aggregate_leak() {
        let mut cases: Vec<_> = (1..=10).map(row).collect();
        cases[1].0.world_id = "another";
        cases[2].0.viewer = Viewer::Observer;
        cases[3].0.viewer = Viewer::Resident {
            resident: 5,
            app: 1,
            account: 11,
        };
        cases[4].0.viewer = Viewer::Resident {
            resident: 4,
            app: 2,
            account: 11,
        };
        cases[5].0.viewer = Viewer::Resident {
            resident: 4,
            app: 1,
            account: 12,
        };
        cases[6].1.deadline = Some(43);
        cases[7].2.at = 44;
        cases[8].1.topic = Topic::Public("not personal".into());
        let result = collect(WHO, SimTime(43), cases, |v| (v.2.ticket != 10).then_some(v)).unwrap();
        assert_eq!(result[0].count, 1);
        assert_eq!(result.len(), 1);
        let ob = Scope {
            viewer: Viewer::Observer,
            ..WHO
        };
        assert!(
            collect(ob, SimTime(43), [row(1)], |(_, k, s)| Some((ob, k, s)))
                .unwrap()
                .is_empty()
        );
    }
    #[test]
    fn four_axes_order_and_rejection() {
        let mut cases: Vec<_> = (1..=6).map(row).collect();
        cases[1].1.deadline = Some(44);
        cases[2].1.priority = Priority::Important;
        cases[3].1.topic = Topic::Thread(22);
        cases[4].1.author = Some(12);
        cases[5].2.count = 3;
        let result = collect(WHO, SimTime(43), cases.clone(), Some).unwrap();
        assert_eq!(result.len(), 5);
        assert_eq!(result[0].key.priority, Priority::Important);
        assert_eq!(result[1].key.deadline, Some(44));
        assert_eq!(result[2].count, 4);
        cases[1].2.ticket = 1;
        assert!(collect(WHO, SimTime(43), cases, Some).is_err());
    }
    #[test]
    fn minute_boundaries() {
        for t in 0..2880 {
            let m = t % 1440;
            assert_eq!(quiet(SimTime(t), 1380, 420), !(420..1380).contains(&m));
            assert_eq!(quiet(SimTime(t), 420, 1380), (420..1380).contains(&m));
            assert!(!quiet(SimTime(t), 0, 0));
            assert!(quiet(SimTime(t), 0, 1440));
        }
    }
}
