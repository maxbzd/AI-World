//! Pure, in-memory contrasts for the fictional game. SQLite acceptance
//! using the actual adapters lives in policy96 and policy96_joint.
use aiworld_core::policy::*;
use std::cell::Cell;

fn target(id: u64) -> Target {
    Target {
        world_id: "world-96".into(),
        kind: Kind::Page,
        id,
        version: None,
        app_id: None,
    }
}
fn all() -> Rights {
    Rights {
        readable: true,
        indexed: true,
        public_reference: true,
        protected_pointer: true,
        edit: true,
        publish: true,
    }
}
struct Book {
    minute: Cell<i64>,
    rev: Cell<u64>,
    public: Cell<Rights>,
    change_mid_call: Cell<bool>,
    redirected: Cell<bool>,
    resolve_calls: Cell<usize>,
}
impl Default for Book {
    fn default() -> Self {
        Self {
            minute: Cell::new(10),
            rev: Cell::new(12),
            public: Cell::new(all()),
            change_mid_call: Cell::new(false),
            redirected: Cell::new(false),
            resolve_calls: Cell::new(0),
        }
    }
}
impl Book {
    fn refresh(&self, r: Rights) {
        self.public.set(r);
        self.rev.set(self.rev.get() + 1);
    }
    fn reader(&self) -> Policy<'_> {
        Policy::new(Some(self), Viewer::Resident(3))
    }
}
impl Source for Book {
    fn head(&self) -> Option<Head<'_>> {
        Some(Head {
            world_id: "world-96",
            revision: self.rev.get(),
            at_minute: self.minute.get(),
        })
    }
    fn resolve(&self, lookup: Lookup<'_>) -> Option<Entry> {
        let (viewer, k) = (lookup.viewer, lookup.target);
        self.resolve_calls.set(self.resolve_calls.get() + 1);
        if self.change_mid_call.replace(false) {
            self.rev.set(self.rev.get() + 1);
        }
        let mut rights = if k.id == 1 { self.public.get() } else { all() };
        if viewer == Viewer::Resident(7) {
            rights = Rights::default();
        }
        let mut row = target(k.id);
        row.version = Some(2);
        if self.redirected.get() {
            row.id += 1;
        }
        Some(Entry {
            target: row,
            created_minute: 5,
            expires_minute: Some(12),
            rights,
            text: "Кружок".repeat(50),
            count: if k.id == 3 { None } else { Some(12) },
            origin: match k.id {
                1 | 3 | 100..=700 => None,
                2 => Some(target(1)),
                4 => Some(target(2)),
                5 => Some(target(6)),
                6 => Some(target(5)),
                7 => Some(Target {
                    world_id: "foreign".into(),
                    ..target(1)
                }),
                8 => Some(Target {
                    version: Some(1),
                    ..target(1)
                }),
                9 => Some(target(99)),
                10..=30 => Some(target(k.id + 1)),
                31 => None,
                _ => return None,
            },
        })
    }
}

#[test]
fn action_matrix_and_observer_are_not_the_same_role() {
    let b = Book::default();
    for i in 0..64 {
        let r = Rights {
            readable: i & 1 != 0,
            indexed: i & 2 != 0,
            public_reference: i & 4 != 0,
            protected_pointer: i & 8 != 0,
            edit: i & 16 != 0,
            publish: i & 32 != 0,
        };
        b.refresh(r);
        for (a, yes) in [
            (Action::Open, r.readable),
            (Action::Find, r.readable && r.indexed),
            (Action::Reference, r.readable && r.public_reference),
            (Action::Forward, r.readable && r.protected_pointer),
            (Action::Edit, r.edit),
            (Action::Publish, r.publish),
        ] {
            assert_eq!(b.reader().decide(a, &target(1)).allowed, yes);
            assert_eq!(
                Policy::new(Some(&b), Viewer::Observer)
                    .decide(a, &target(1))
                    .allowed,
                yes && matches!(a, Action::Open | Action::Find)
            );
        }
    }
}
#[test]
fn old_result_rechecks_both_index_and_read() {
    let b = Book::default();
    let p = b.reader();
    let key = target(1);
    let hits = p.search(&[key.clone(), key], "  КРУЖОК ");
    assert_eq!(hits.len(), 1);
    let stale = &hits[0];
    assert_eq!(
        (stale.preview.chars().count(), stale.count),
        (160, Some(12))
    );
    b.refresh(Rights {
        indexed: false,
        ..all()
    });
    assert!(p.open(&stale.target).is_some());
    assert!(p.refresh_hit(&stale.target).is_none());
    b.refresh(Rights {
        readable: false,
        ..all()
    });
    assert!(p.open(&stale.target).is_none());
    let wire = serde_json::to_string(&(
        p.open(&stale.target),
        p.refresh_hit(&stale.target),
        p.search(&[target(1), target(2), target(4)], "кружок"),
    ))
    .unwrap();
    assert_eq!(wire, "[null,null,[]]");
    assert_eq!(
        p.decide(Action::Open, &target(1)).reason,
        p.decide(Action::Open, &target(99)).reason
    );
    b.refresh(all());
    assert!(p.open(&stale.target).is_some());
    assert!(
        Policy::new(Some(&b), Viewer::Resident(7))
            .open(&stale.target)
            .is_none()
    );
}

#[test]
fn publisher_cannot_expand_the_audience_of_a_restricted_origin() {
    let b = Book::default();
    let p = b.reader();
    let derivative = target(4);
    assert!(p.decide(Action::Publish, &derivative).allowed);
    b.refresh(Rights {
        indexed: false,
        public_reference: false,
        ..all()
    });
    assert!(p.open(&derivative).is_some());
    assert!(p.decide(Action::Forward, &derivative).allowed);
    for a in [Action::Reference, Action::Find, Action::Publish] {
        assert!(!p.decide(a, &derivative).allowed, "{a:?}");
    }
    b.refresh(Rights::default());
    assert!(p.open(&derivative).is_none());
    assert!(!p.decide(Action::Edit, &derivative).allowed);
}

#[test]
fn missing_origin_cycle_and_excess_depth_never_render_partial_text() {
    let b = Book::default();
    let p = b.reader();
    for id in [5, 6, 7, 8, 9, 10, 14] {
        assert!(p.open(&target(id)).is_none());
    }
    for id in [1, 2, 4, 15] {
        assert!(p.open(&target(id)).is_some());
    }
}
#[test]
fn versions_scope_and_retargeting_are_checked() {
    let b = Book::default();
    let p = b.reader();
    let k = target(1);
    for incorrect in [
        Target {
            world_id: "elsewhere".into(),
            ..k.clone()
        },
        Target { id: 0, ..k.clone() },
        Target {
            id: 1 << 53,
            ..k.clone()
        },
        Target {
            app_id: Some(0),
            ..k.clone()
        },
        Target {
            kind: Kind::Post,
            ..k.clone()
        },
        Target {
            version: Some(0),
            ..k.clone()
        },
    ] {
        assert!(p.open(&incorrect).is_none());
    }
    assert_eq!(b.resolve_calls.get(), 0);
    for incorrect in [
        Target {
            version: Some(1),
            ..k.clone()
        },
        Target {
            kind: Kind::Site,
            ..k.clone()
        },
        Target {
            app_id: Some(2),
            ..k.clone()
        },
    ] {
        assert!(p.open(&incorrect).is_none());
    }
    assert!(
        p.open(&Target {
            version: Some(2),
            ..k.clone()
        })
        .is_some()
    );
    b.redirected.set(true);
    assert!(p.open(&k).is_none());
}
#[test]
fn cutoff_and_mid_render_changes_close_the_entire_result() {
    let b = Book::default();
    let p = b.reader();
    let t = target(1);
    for (time, visible) in [
        (-1, false),
        (4, false),
        (5, true),
        (11, true),
        (12, false),
        (13, false),
    ] {
        b.minute.set(time);
        assert_eq!(p.open(&t).is_some(), visible);
    }
    b.minute.set(9);
    b.change_mid_call.set(true);
    assert_eq!(p.decide(Action::Open, &t).reason, Reason::NoCurrentSnapshot);
    b.change_mid_call.set(true);
    assert!(
        p.search(&[target(1), target(2), target(3)], "кру")
            .is_empty()
    );
    assert_eq!(p.search(&[target(1), target(2), target(3)], "кру").len(), 3);
}

#[test]
fn unknown_count_is_absent_and_search_is_bounded() {
    let b = Book::default();
    let p = b.reader();
    let card = p.refresh_hit(&target(3)).unwrap();
    assert!(!serde_json::to_string(&card).unwrap().contains("count"));
    let keys: Vec<_> = (100..700).map(target).collect();
    assert_eq!(p.search(&keys, "кру").len(), 50);
    b.resolve_calls.set(0);
    assert!(p.search(&keys, "no match").is_empty());
    assert_eq!(b.resolve_calls.get(), 512);
    assert!(p.search(&keys, "  ").is_empty());
    assert!(p.search(&keys, &"я".repeat(257)).is_empty());
    assert_eq!(b.resolve_calls.get(), 512);
}
#[test]
fn off_invalid_identity_and_disabled_revision_never_produce_cards() {
    let b = Book::default();
    assert!(
        Policy::new(None, Viewer::Resident(3))
            .open(&target(1))
            .is_none()
    );
    for viewer in [
        Viewer::Resident(0),
        Viewer::Account {
            resident: 0,
            account: 1,
        },
        Viewer::Account {
            resident: 4,
            account: 0,
        },
        Viewer::Account {
            resident: 4,
            account: 1 << 53,
        },
    ] {
        assert!(Policy::new(Some(&b), viewer).open(&target(1)).is_none());
    }
    b.rev.set(0);
    assert!(b.reader().open(&target(1)).is_none());
    assert_eq!(b.resolve_calls.get(), 0);
}
