//! Author-controlled publications. No payload is embedded in a saved link.
//! Time and actor identity come from the local simulation/host, not the read request.
use crate::{events::Event, sim::Sim, time::SimTime, world::World};
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum Audience {
    Public,
    Private,
    Readers(Vec<u32>),
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Policy {
    pub audience: Audience,
    pub expires: Option<i64>,
    pub reuse: bool,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Change {
    Publish {
        text: String,
        policy: Policy,
    },
    SetPolicy {
        id: u32,
        version: u64,
        stamp: String,
        policy: Policy,
    },
    Withdraw {
        id: u32,
        version: u64,
        stamp: String,
    },
    Close {
        preview_revision: u64,
        publication_count: u32,
    },
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Command {
    pub world: String,
    pub request_id: String,
    pub expected: u64,
    pub change: Change,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    // Accidental corruption check only; a local DB owner is trusted.
    checksum: u64,
    stamp: String,
    pub schema: u8,
    pub author: u32,
    pub command: Command,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Link {
    pub world: String,
    pub id: u32,
    pub version: u64,
    pub stamp: String,
}
#[derive(Debug, Copy, Clone, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Surface {
    Link,
    Collection,
    Archive,
    Export,
    Cache,
    History,
    Reuse,
}
#[derive(Debug, PartialEq, Eq, Serialize)]
pub struct Card<'a> {
    pub link: Link,
    pub author: u32,
    pub text: &'a str,
}
#[derive(Debug, PartialEq, Eq, Serialize)]
pub struct Preview {
    pub revision: u64,
    pub publications: u32,
    pub currently_visible: u32,
    pub reusable: u32,
    pub closed: bool,
}
#[derive(Debug, Clone, PartialEq, Eq)]
struct Entry {
    stamp: String,
    author: u32,
    version: u64,
    at: i64,
    text: String,
    policy: Policy,
    withdrawn: bool,
}
#[derive(Debug, Clone, Default)]
pub struct Book {
    scope: Option<String>,
    revision: u64,
    entries: BTreeMap<u32, Entry>,
    closed: BTreeSet<u32>,
    // Retry receipts contain the command already present in the private world log. Never serialize Book into network output.
    receipts: BTreeMap<(u32, String), (Command, Option<Link>)>,
}
pub fn valid_key(x: &str) -> bool {
    !x.is_empty()
        && x.len() <= 80
        && x.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"-_".contains(&b))
}
impl Book {
    pub fn revision(&self) -> u64 {
        self.revision
    }
    pub fn origin(&self) -> Option<&str> {
        self.scope.as_deref()
    }
    pub fn matches_world(&self, world: &str) -> bool {
        valid_key(world) && self.scope.as_deref().is_none_or(|s| s == world)
    }
    fn active(&self, p: &Entry, at: i64) -> bool {
        !self.closed.contains(&p.author)
            && !p.withdrawn
            && p.at <= at
            && p.policy.expires.is_none_or(|end| at < end)
    }
    pub fn preview(&self, author: u32, at: i64) -> Preview {
        let mut v = Preview {
            revision: self.revision,
            publications: 0,
            currently_visible: 0,
            reusable: 0,
            closed: self.closed.contains(&author),
        };
        for p in self.entries.values().filter(|p| p.author == author) {
            v.publications += 1;
            if self.active(p, at) && !matches!(p.policy.audience, Audience::Private) {
                v.currently_visible += 1;
                if p.policy.reuse {
                    v.reusable += 1;
                }
            }
        }
        v
    }
    pub fn resolve(
        &self,
        link: &Link,
        viewer: Option<u32>,
        at: i64,
        surface: Surface,
    ) -> Option<Card<'_>> {
        if self.scope.as_deref() != Some(&link.world) {
            return None;
        }
        let p = self.entries.get(&link.id)?;
        if p.version != link.version || p.stamp != link.stamp || !self.active(p, at) {
            return None;
        }
        let sees = viewer == Some(p.author)
            || match &p.policy.audience {
                Audience::Public => true,
                Audience::Private => false,
                Audience::Readers(readers) => {
                    viewer.is_some_and(|r| readers.binary_search(&r).is_ok())
                }
            };
        if !sees || (matches!(surface, Surface::Reuse | Surface::Export) && !p.policy.reuse) {
            return None;
        }
        Some(Card {
            link: link.clone(),
            author: p.author,
            text: &p.text,
        })
    }
    pub fn list(&self, world: &str, viewer: Option<u32>, at: i64, after: u32) -> Vec<Link> {
        if !self.matches_world(world) {
            return vec![];
        }
        self.entries
            .range((std::ops::Bound::Excluded(after), std::ops::Bound::Unbounded))
            .filter_map(|(&id, e)| {
                let l = Link {
                    world: world.into(),
                    id,
                    version: e.version,
                    stamp: e.stamp.clone(),
                };
                self.resolve(&l, viewer, at, Surface::Link).map(|c| c.link)
            })
            .take(33)
            .collect()
    }
    fn validate<F: Fn(u32) -> bool>(&self, r: &Record, at: i64, eligible: F) -> Result<()> {
        let c = &r.command;
        ensure!(
            r.schema == 1
                && r.stamp.len() == 32
                && r.stamp.bytes().all(|c| c.is_ascii_hexdigit())
                && eligible(r.author)
                && self.matches_world(&c.world)
                && valid_key(&c.request_id),
            "invalid header"
        );
        ensure!(
            self.revision == c.expected
                && self.revision < 1_000_000
                && !self.closed.contains(&r.author),
            "stale or closed"
        );
        ensure!(
            !self
                .receipts
                .contains_key(&(r.author, c.request_id.clone())),
            "repeated request"
        );
        let policy = match &c.change {
            Change::Publish { text, policy } => {
                ensure!(
                    !text.trim().is_empty()
                        && text.len() <= 2048
                        && !text.chars().any(|ch| ch.is_control() && ch != '\n')
                        && self.entries.len() < 100_000,
                    "invalid publication"
                );
                Some(policy)
            }
            Change::SetPolicy {
                id,
                version,
                stamp,
                policy,
            } => {
                self.owned(*id, *version, stamp, r.author)?;
                Some(policy)
            }
            Change::Withdraw { id, version, stamp } => {
                self.owned(*id, *version, stamp, r.author)?;
                None
            }
            Change::Close {
                preview_revision,
                publication_count,
            } => {
                let p = self.preview(r.author, at);
                ensure!(
                    *preview_revision == p.revision && *publication_count == p.publications,
                    "preview changed"
                );
                None
            }
        };
        if let Some(p) = policy {
            ensure!(
                p.expires
                    .is_none_or(|t| t > at && t <= SimTime::from_ymd(9999, 12, 31).0),
                "invalid retention"
            );
            if let Audience::Readers(v) = &p.audience {
                ensure!(
                    !v.is_empty()
                        && v.len() <= 128
                        && v.windows(2).all(|a| a[0] < a[1])
                        && v.iter().all(|&i| i != r.author && eligible(i)),
                    "invalid readers"
                );
            }
        }
        Ok(())
    }
    fn owned(&self, id: u32, version: u64, stamp: &str, a: u32) -> Result<()> {
        ensure!(
            self.entries.get(&id).is_some_and(|e| e.author == a
                && e.version == version
                && e.stamp == stamp
                && !e.withdrawn),
            "unavailable"
        );
        Ok(())
    }
    pub(crate) fn fold(&mut self, r: &Record, at: i64) {
        let c = &r.command;
        self.revision += 1;
        self.scope.get_or_insert_with(|| c.world.clone());
        let id = match &c.change {
            Change::Publish { text, policy } => {
                let id = self.entries.len() as u32 + 1;
                self.entries.insert(
                    id,
                    Entry {
                        stamp: r.stamp.clone(),
                        author: r.author,
                        at,
                        version: self.revision,
                        text: text.clone(),
                        policy: policy.clone(),
                        withdrawn: false,
                    },
                );
                Some(id)
            }
            Change::SetPolicy { id, policy, .. } => {
                if let Some(e) = self.entries.get_mut(id) {
                    e.policy = policy.clone();
                    e.version = self.revision;
                    e.stamp = r.stamp.clone();
                }
                Some(*id)
            }
            Change::Withdraw { id, .. } => {
                if let Some(e) = self.entries.get_mut(id) {
                    e.withdrawn = true;
                    e.version = self.revision;
                    e.stamp = r.stamp.clone();
                }
                None
            }
            Change::Close { .. } => {
                self.closed.insert(r.author);
                None
            }
        };
        let link = id.map(|id| Link {
            world: c.world.clone(),
            id,
            version: self.revision,
            stamp: r.stamp.clone(),
        });
        self.receipts
            .insert((r.author, c.request_id.clone()), (c.clone(), link));
    }
}
fn checksum(r: &Record, at: SimTime) -> Result<u64> {
    Ok(crate::rng::fnv1a(&serde_json::to_vec(&(
        r.schema, r.author, at.0, &r.command, &r.stamp,
    ))?))
}
pub(crate) fn validate_replay(w: &World, r: &Record, at: SimTime) -> Result<()> {
    ensure!(r.checksum == checksum(r, at)?, "invalid protected record");
    w.consent167.validate(r, at.0, |id| {
        w.residents.get(&id).is_some_and(|p| p.alive && !p.real)
    })
}
#[derive(Debug, Serialize)]
pub struct Receipt {
    pub revision: u64,
    pub link: Option<Link>,
    pub repeated: bool,
}
pub fn command(sim: &mut Sim, host_world: &str, author: u32, c: Command) -> Result<Receipt> {
    ensure!(
        sim.store.consent167_fresh()?,
        "world changed; reopen before access"
    );
    ensure!(
        host_world == c.world && sim.world.consent167.matches_world(host_world),
        "wrong world"
    );
    if let Some((old, link)) = sim
        .world
        .consent167
        .receipts
        .get(&(author, c.request_id.clone()))
    {
        ensure!(old == &c, "request conflict");
        return Ok(Receipt {
            revision: old.expected + 1,
            link: link.clone(),
            repeated: true,
        });
    }
    let key = (author, c.request_id.clone());
    let mut r = Record {
        checksum: 0,
        stamp: sim.store.consent167_stamp()?,
        schema: 1,
        author,
        command: c,
    };
    let at = sim.world.now;
    r.checksum = checksum(&r, at)?;
    validate_replay(&sim.world, &r, at)?;
    let ev = Event::Consent167 {
        record: Box::new(r),
    };
    sim.store
        .consent167_append(at, &ev, sim.world.consent167.revision)?;
    sim.world.apply(at, &ev);
    sim.stats.events += 1;
    Ok(Receipt {
        revision: sim.world.consent167.revision,
        link: sim.world.consent167.receipts[&key].1.clone(),
        repeated: false,
    })
}
#[cfg(test)]
mod tests {
    use super::*;
    fn pol(a: Audience, expires: Option<i64>, reuse: bool) -> Policy {
        Policy {
            audience: a,
            expires,
            reuse,
        }
    }
    fn op(b: &mut Book, author: u32, at: i64, change: Change) -> Result<()> {
        let r = Record {
            checksum: 0,
            stamp: format!("{:032x}", b.revision() + 1),
            schema: 1,
            author,
            command: Command {
                world: "world".into(),
                expected: b.revision(),
                request_id: format!("r{}", b.revision()),
                change,
            },
        };
        b.validate(&r, at, |id| (1..=3).contains(&id))?;
        b.fold(&r, at);
        Ok(())
    }
    fn pub1(b: &mut Book) {
        op(
            b,
            1,
            20,
            Change::Publish {
                text: "PRIVATE SENTINEL".into(),
                policy: pol(Audience::Public, Some(100), true),
            },
        )
        .unwrap()
    }
    fn link(ver: u64) -> Link {
        Link {
            world: "world".into(),
            id: 1,
            version: ver,
            stamp: format!("{ver:032x}"),
        }
    }
    const ROUTES: [Surface; 7] = [
        Surface::Link,
        Surface::Collection,
        Surface::Archive,
        Surface::Export,
        Surface::Cache,
        Surface::History,
        Surface::Reuse,
    ];
    #[test]
    fn expiration_is_exclusive_and_cannot_travel_back_before_publication() {
        let mut b = Book::default();
        pub1(&mut b);
        for r in ROUTES {
            assert!(b.resolve(&link(1), None, 19, r).is_none());
            assert!(b.resolve(&link(1), None, 99, r).is_some());
            assert!(b.resolve(&link(1), Some(1), 100, r).is_none());
        }
    }
    #[test]
    fn stale_links_never_reacquire_rights() {
        let mut b = Book::default();
        pub1(&mut b);
        op(
            &mut b,
            1,
            21,
            Change::SetPolicy {
                id: 1,
                version: 1,
                stamp: format!("{:032x}", 1),
                policy: pol(Audience::Private, None, false),
            },
        )
        .unwrap();
        op(
            &mut b,
            1,
            22,
            Change::SetPolicy {
                id: 1,
                version: 2,
                stamp: format!("{:032x}", 2),
                policy: pol(Audience::Public, None, true),
            },
        )
        .unwrap();
        for r in ROUTES {
            assert!(b.resolve(&link(1), None, 22, r).is_none());
            assert!(b.resolve(&link(2), Some(1), 22, r).is_none());
            assert!(b.resolve(&link(3), None, 22, r).is_some());
        }
    }
    #[test]
    fn readers_and_reuse_are_separate() {
        let mut b = Book::default();
        pub1(&mut b);
        op(
            &mut b,
            1,
            21,
            Change::SetPolicy {
                id: 1,
                version: 1,
                stamp: format!("{:032x}", 1),
                policy: pol(Audience::Readers(vec![2]), None, false),
            },
        )
        .unwrap();
        for r in ROUTES {
            assert!(b.resolve(&link(2), Some(3), 21, r).is_none());
            assert_eq!(
                b.resolve(&link(2), Some(2), 21, r).is_some(),
                !matches!(r, Surface::Export | Surface::Reuse)
            );
        }
    }
    #[test]
    fn mutations_reject_stale_ownership_and_invalid_terms_without_changing_book() {
        let mut b = Book::default();
        pub1(&mut b);
        for (actor, v, p) in [
            (2, 1, pol(Audience::Public, None, true)),
            (1, 0, pol(Audience::Public, None, true)),
            (1, 1, pol(Audience::Readers(vec![2, 2]), None, true)),
            (1, 1, pol(Audience::Readers(vec![4]), None, true)),
            (1, 1, pol(Audience::Private, Some(22), true)),
        ] {
            assert!(
                op(
                    &mut b,
                    actor,
                    22,
                    Change::SetPolicy {
                        id: 1,
                        version: v,
                        stamp: format!("{:032x}", v),
                        policy: p
                    }
                )
                .is_err()
            );
            assert_eq!(b.revision(), 1);
        }
    }
    #[test]
    fn closure_requires_current_preview_and_is_final_for_this_author() {
        let mut b = Book::default();
        pub1(&mut b);
        let before = b.preview(1, 21);
        assert_eq!(
            (
                before.publications,
                before.currently_visible,
                before.reusable
            ),
            (1, 1, 1)
        );
        assert!(
            op(
                &mut b,
                1,
                22,
                Change::Close {
                    preview_revision: 1,
                    publication_count: 2
                }
            )
            .is_err()
        );
        op(
            &mut b,
            1,
            22,
            Change::Close {
                preview_revision: 1,
                publication_count: 1,
            },
        )
        .unwrap();
        assert!(b.preview(1, 22).closed);
        for r in ROUTES {
            assert!(b.resolve(&link(1), Some(1), 22, r).is_none());
        }
        assert!(
            op(
                &mut b,
                1,
                22,
                Change::Publish {
                    text: "again".into(),
                    policy: pol(Audience::Public, None, true)
                }
            )
            .is_err()
        );
        assert!(
            op(
                &mut b,
                2,
                22,
                Change::Publish {
                    text: "other author".into(),
                    policy: pol(Audience::Public, None, true)
                }
            )
            .is_ok()
        );
    }
    #[test]
    fn withdrawal_is_distinct_from_edit_and_other_world_fails() {
        let mut b = Book::default();
        pub1(&mut b);
        let mut other = link(1);
        other.world = "other".into();
        assert!(b.resolve(&other, Some(1), 21, Surface::Link).is_none());
        op(
            &mut b,
            1,
            21,
            Change::Withdraw {
                id: 1,
                version: 1,
                stamp: format!("{:032x}", 1),
            },
        )
        .unwrap();
        assert!(
            op(
                &mut b,
                1,
                22,
                Change::SetPolicy {
                    id: 1,
                    version: 2,
                    stamp: format!("{:032x}", 2),
                    policy: pol(Audience::Public, None, true)
                }
            )
            .is_err()
        );
    }
    #[test]
    fn replay_rejects_duplicate_key_and_unknown_schema() {
        let mut b = Book::default();
        pub1(&mut b);
        let mut r = Record {
            checksum: 0,
            stamp: format!("{:032x}", b.revision() + 1),
            schema: 1,
            author: 1,
            command: Command {
                world: "world".into(),
                request_id: "r0".into(),
                expected: 1,
                change: Change::Withdraw {
                    id: 1,
                    version: 1,
                    stamp: format!("{:032x}", 1),
                },
            },
        };
        assert!(b.validate(&r, 21, |_| true).is_err());
        r.command.request_id = "new".into();
        r.schema = 2;
        assert!(b.validate(&r, 21, |_| true).is_err());
    }
}
