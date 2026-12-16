//! Disposable public-directory controls. No fixture is in the game path.
use Viewer::{Observer, Resident};
use aiworld_core::discovery::web::*;
use std::cell::Cell;
use std::collections::BTreeSet;

fn page(n: u64) -> Target {
    Target {
        world_id: "a".into(),
        kind: Kind::Page,
        app_id: None,
        id: n,
        version: 1,
    }
}
fn doc(n: u64, site: u64, links: &[u64]) -> Edition {
    Edition {
        target: page(n),
        site_id: site,
        source_seq: n,
        published_minute: n as i64,
        topic: if n % 2 == 0 { "crafts" } else { "art" }.into(),
        likes: 1,
        links: links.iter().map(|n| page(*n)).collect(),
    }
}
struct Live {
    rows: Vec<Edition>,
    rev: Cell<u64>,
    save: &'static str,
    hidden: BTreeSet<u64>,
    deny: Option<u64>,
    race: bool,
}
impl Live {
    fn new(rows: Vec<Edition>) -> Self {
        Self {
            rows,
            rev: Cell::new(100),
            save: "a",
            hidden: BTreeSet::new(),
            deny: None,
            race: false,
        }
    }
    fn add(&mut self, mut d: Edition) {
        self.rev.set(self.rev.get() + 1);
        d.source_seq = self.rev.get();
        self.rows.push(d);
    }
}
impl Source for Live {
    fn head(&self) -> Option<Head<'_>> {
        Some(Head {
            world_id: self.save,
            revision: self.rev.get(),
            at_minute: 20000,
        })
    }
    fn visible(&self, v: Viewer) -> Option<Vec<Edition>> {
        Some(
            self.rows
                .iter()
                .filter(|d| {
                    !self.hidden.contains(&d.target.id) && (v != Resident(7) || d.target.id != 4)
                })
                .cloned()
                .collect(),
        )
    }
    fn resolve(&self, v: Viewer, t: &Target) -> Option<Edition> {
        if self.race {
            self.rev.set(self.rev.get() + 1);
        }
        if self.deny == Some(t.id) || self.hidden.contains(&t.id) || (v == Resident(7) && t.id == 4)
        {
            return None;
        }
        self.rows.iter().find(|d| d.target == *t).cloned()
    }
}
fn host() -> Discovery {
    Discovery::enable("a", Observer).unwrap()
}

#[test]
fn real_links_do_not_buy_votes_in_a_cycle_or_by_volume() {
    // 1→2→3→1; 1 and 2 both link to 9, so does site 4 from two pages.
    let s = Live::new(vec![
        doc(1, 1, &[1, 2, 9, 9]),
        doc(2, 2, &[3, 9]),
        doc(3, 3, &[1]),
        doc(4, 4, &[9]),
        doc(5, 4, &[9]),
        doc(9, 9, &[]),
    ]);
    for i in 1..=3 {
        assert_eq!(host().open(&s, None, &page(i)).unwrap().incoming_groups, 0);
    }
    let ranked = host().browse(&s, None, Order::Popular, 20).unwrap();
    assert_eq!(ranked[0].target, page(9));
    assert_eq!(ranked[0].incoming_groups, 2);
    assert_eq!(host().incoming(&s, &page(9)).unwrap().len(), 4);
    assert!(host().open(&s, Some(&page(3)), &page(1)).is_some());
    assert!(host().open(&s, Some(&page(3)), &page(2)).is_none());
    assert!(host().open(&s, Some(&page(1)), &page(1)).is_none());
    assert_eq!(host().outgoing(&s, &page(1)).unwrap().len(), 2);
}
#[test]
fn exact_topics_and_one_slot_per_source_per_round() {
    let s = Live::new(vec![
        doc(2, 2, &[]),
        doc(4, 4, &[]),
        doc(6, 4, &[]),
        doc(3, 3, &[]),
        doc(8, 4, &[]),
    ]);
    let ids = |ord| {
        host()
            .browse(&s, Some("crafts"), ord, 2)
            .unwrap()
            .into_iter()
            .map(|d| d.target.id)
            .collect::<Vec<_>>()
    };
    assert_eq!(ids(Order::Popular), [8, 6]);
    assert_eq!(ids(Order::Rotate(0)), [2, 8]);
    assert_eq!(ids(Order::Rotate(1)), [8, 2]);
    assert!(
        host()
            .browse(&s, Some("cra"), Order::Rotate(2), 32)
            .unwrap()
            .is_empty()
    );
    for n in [0, 33, usize::MAX] {
        assert!(host().browse(&s, None, Order::Popular, n).is_none());
    }
}
#[test]
fn notification_reopen_cancel_retry_and_multiple_unread_editions() {
    let mut s = Live::new(vec![doc(1, 1, &[])]);
    let mut a = host();
    assert_eq!(a.subscribe(&s, &page(1)), Some(true));
    assert!(a.updates(&s).unwrap().is_empty());
    let profile = a.save().unwrap();
    let mut a = Discovery::restore("a", Observer, &profile).unwrap();
    s.add(doc(4, 1, &[]));
    s.add(doc(3, 1, &[]));
    assert_eq!(a.subscribe(&s, &page(1)), Some(false));
    let updates = a.updates(&s).unwrap();
    assert_eq!(updates.len(), 2);
    assert_eq!(a.acknowledge(&s, &updates[1]), Some(false));
    assert_eq!(a.acknowledge(&s, &updates[0]), Some(true));
    assert_eq!(a.acknowledge(&s, &updates[0]), Some(false));
    assert_eq!(a.updates(&s).unwrap(), &updates[1..]);
    s.hidden.insert(3);
    assert!(a.updates(&s).unwrap().is_empty());
    assert!(a.acknowledge(&s, &updates[1]).is_none());
    assert!(a.cancel());
    assert!(!a.cancel());
    s.hidden.clear();
    assert!(a.updates(&s).unwrap().is_empty());
}
#[test]
fn audience_and_sites_never_mix_across_apps_or_worlds() {
    let mut left = doc(1, 11, &[]);
    left.target.app_id = Some(1);
    let mut right = left.clone();
    right.target.app_id = Some(2);
    let mut s = Live::new(vec![left.clone(), right.clone()]);
    let mut a = host();
    assert_eq!(a.subscribe(&s, &left.target), Some(true));
    right.target.id = 2;
    s.add(right);
    assert!(a.updates(&s).unwrap().is_empty());
    left.target.id = 2;
    s.add(left);
    assert_eq!(a.updates(&s).unwrap().len(), 1);
    let data = a.save().unwrap();
    assert!(Discovery::restore("a", Resident(1), &data).is_none());
    assert!(Discovery::restore("b", Observer, &data).is_none());
    s.save = "b";
    assert!(a.updates(&s).is_none());
    assert!(host().browse(&s, None, Order::Popular, 3).is_none());
    assert!(
        Discovery::default()
            .browse(&s, None, Order::Popular, 3)
            .is_none()
    );
}
#[test]
fn deny_stale_endpoints_future_metadata_and_mid_read_change() {
    let mut s = Live::new(vec![doc(1, 1, &[4]), doc(4, 4, &[1])]);
    let b = Discovery::enable("a", Resident(7)).unwrap();
    assert!(b.open(&s, None, &page(4)).is_none());
    assert!(b.outgoing(&s, &page(1)).unwrap().is_empty());
    assert!(b.incoming(&s, &page(1)).unwrap().is_empty());
    s.hidden.insert(1);
    assert!(host().open(&s, Some(&page(1)), &page(4)).is_none());
    s.hidden.clear();
    s.rows[1].target.version = 2;
    assert!(host().open(&s, Some(&page(1)), &page(4)).is_none());
    assert!(host().outgoing(&s, &page(1)).unwrap().is_empty());
    s.deny = Some(4);
    assert!(host().browse(&s, None, Order::Popular, 3).is_none());
    s.deny = None;
    s.race = true;
    assert!(host().open(&s, None, &page(1)).is_none());
    s.race = false;
    s.rows[1].published_minute = 20001;
    assert!(host().open(&s, None, &page(1)).is_none());
}
#[test]
fn malformed_input_fails_closed() {
    for t in ["", " ", "a/b"] {
        assert!(Discovery::enable(t, Observer).is_none());
    }
    assert!(Discovery::enable("a", Resident(0)).is_none());
    assert!(Discovery::restore("a", Observer, b"{").is_none());
    let bad = Live::new(vec![doc(1, 1, &[]), doc(1, 2, &[])]);
    assert!(host().browse(&bad, None, Order::Popular, 1).is_none());
    let mut foreign = doc(2, 2, &[]);
    foreign.target.world_id = "b".into();
    let bad = Live::new(vec![doc(1, 1, &[]), foreign]);
    assert!(host().browse(&bad, None, Order::Popular, 1).is_none());
}
#[test]
fn syntax_is_inert_and_canonical() {
    let text = "x[[page:3:1]] https://invalid.sim/[[page:4:1]] [[page:5:0]] [[page:+5:1]] [[page:06:1]] [[page:7:1]] [[page:7:1]]";
    assert_eq!(Target::page_links("a", text), BTreeSet::from([page(7)]));
    assert!(Target::page_links("a", "[[page:9007199254740992:1]]").is_empty());
}
#[test]
fn large_cycle_does_not_recurse() {
    let mut s = Live::new((1..=10_000).map(|i| doc(i, i, &[1 + i % 10_000])).collect());
    s.rev.set(10_000);
    let top = host().browse(&s, None, Order::Popular, 32).unwrap();
    assert_eq!(top.len(), 32);
    assert!(top.iter().all(|t| t.incoming_groups == 0));
    s.add(doc(10_001, 1, &[]));
    assert!(host().browse(&s, None, Order::Popular, 32).is_none());
}

#[test]
fn two_pages_in_one_event_are_never_lost_by_acknowledging_one() {
    let mut s = Live::new(vec![doc(1, 1, &[]), doc(2, 2, &[])]);
    let mut a = host();
    assert_eq!(a.subscribe(&s, &page(1)), Some(true));
    assert_eq!(a.subscribe(&s, &page(2)), Some(true));
    s.add(doc(4, 1, &[]));
    let mut sibling = doc(3, 1, &[]);
    sibling.source_seq = s.rev.get();
    s.rows.push(sibling);
    s.add(doc(5, 2, &[]));
    let notices = a.updates(&s).expect("three visible, two in one event");
    assert_eq!(notices.len(), 3);
    assert_eq!(a.acknowledge(&s, &notices[0]), Some(true));
    let mut a = Discovery::restore("a", Observer, &a.save().unwrap()).unwrap();
    assert_eq!(a.updates(&s).unwrap(), notices[1..]);
    assert_eq!(a.unsubscribe(&s, &page(2)), Some(true));
    assert_eq!(a.unsubscribe(&s, &page(2)), Some(false));
    assert_eq!(a.updates(&s).unwrap(), notices[1..2]);
}

#[test]
fn member_only_metadata_must_not_appear_in_a_public_collection() {
    struct Unequal;
    impl Source for Unequal {
        fn head(&self) -> Option<Head<'_>> {
            Some(Head {
                world_id: "a",
                revision: 10,
                at_minute: 10,
            })
        }
        fn visible(&self, v: Viewer) -> Option<Vec<Edition>> {
            Some(vec![self.resolve(v, &page(1))?])
        }
        fn resolve(&self, v: Viewer, _: &Target) -> Option<Edition> {
            let mut d = doc(1, 1, &[]);
            if v != Observer {
                d.topic = "private owner category".into();
            }
            Some(d)
        }
    }
    let b = Discovery::enable("a", Resident(1)).unwrap();
    assert!(b.browse(&Unequal, None, Order::Popular, 1).is_none());
    assert!(host().browse(&Unequal, None, Order::Popular, 1).is_some());
}

#[test]
fn seven_site_watches_are_not_seven_people() {
    let mut left = doc(1, 11, &[]);
    left.target.app_id = Some(11);
    let mut right = doc(1, 21, &[]);
    right.target.app_id = Some(21);
    let s = Live::new(vec![left.clone(), right.clone()]);
    let mut people = BTreeSet::new();
    let mut watches = 0;
    for n in 2..=6 {
        let mut profile = Discovery::enable("a", Resident(n)).unwrap();
        for (show, page) in [(n <= 4, &left.target), (n >= 3, &right.target)] {
            if show && profile.subscribe(&s, page) == Some(true) {
                watches += 1;
                people.insert(n);
            }
        }
    }
    assert_eq!((watches, people.len()), (7, 5));
}
