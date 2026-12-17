use aiworld_core::{
    events::Event,
    maps::{self, Action::*, Hours, Listing, Request},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Delta,
    pack::Pack,
    sim::Sim,
};
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicUsize, Ordering},
};

fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
struct Temp(PathBuf);
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
fn setup() -> (Temp, Sim, u32, u32) {
    static N: AtomicUsize = AtomicUsize::new(0);
    let dir = Temp(std::env::temp_dir().join(format!(
        "places-{}-{}",
        std::process::id(),
        N.fetch_add(1, Ordering::Relaxed)
    )));
    std::fs::create_dir(&dir.0).unwrap();
    let mut s = Sim::create(&dir.0.join("world.db"), pack(), 156001, 64, brain()).unwrap();
    let mut ids = s
        .world
        .residents
        .values()
        .filter(|r| r.alive && !r.real && r.city == "kyiv" && r.age(s.world.now) >= 18)
        .map(|r| r.id);
    let owner = ids.next().unwrap();
    let actor = ids.next().unwrap();
    for (id, district) in [(901, "pecherskyi"), (902, "podilskyi")] {
        let ev = Event::Effects {
            id: owner,
            cause: "test".into(),
            effects: vec![(
                owner,
                Delta::FoundBusiness {
                    id,
                    name: "Атлас".into(),
                    archetype: "food_venue".into(),
                    pitch: "".into(),
                    fit: 0.5,
                    capital_minor: 5000,
                    city: "kyiv".into(),
                    district: district.into(),
                    target_staff: 1,
                    wage_minor: 1000,
                },
            )],
        };
        s.store.append(s.world.now, &ev).unwrap();
        s.world.apply(s.world.now, &ev);
    }
    (dir, s, owner, actor)
}
fn card(s: &Sim) -> serde_json::Value {
    let v = maps::snapshot(s, "world", "kyiv").unwrap();
    v["points"]
        .as_array()
        .unwrap()
        .iter()
        .find(|p| p["business"] == 901)
        .unwrap()
        .clone()
}
fn cmd(s: &Sim, actor: u32, action: maps::Action) -> Request {
    let revision = s.store.map_revision().unwrap();
    Request {
        world_id: "world".into(),
        request_id: format!("a-{revision}"),
        expected_revision: revision,
        expected_minute: s.world.now.0,
        actor,
        action,
        business: 901,
        version: card(s)["version"].as_i64().unwrap(),
    }
}
fn place(area: &str) -> Listing {
    Listing {
        district: area.into(),
        hours: Some(Hours {
            start: 600,
            end: 1300,
        }),
    }
}
#[test]
fn overnight_is_half_open() {
    for (a, b) in [(0, 1440), (600, 1300), (1320, 300), (1, 0)] {
        let h = Hours { start: a, end: b };
        let count = (0..1440).filter(|&m| h.open(m)).count();
        assert_eq!(count, if a < b { b - a } else { 1440 + b - a } as usize);
        assert!(h.open(a));
        if b < 1440 {
            assert!(!h.open(b));
        }
    }
}
#[test]
fn review_revision_and_transfer() {
    let (_d, mut s, o, a) = setup();
    for stars in [5, 3] {
        let r = cmd(&s, a, Rate { stars });
        maps::execute(&mut s, "world", r).unwrap();
    }
    assert_eq!(card(&s)["reviews"], serde_json::json!({"sum":3,"count":1}));
    let r = cmd(
        &s,
        o,
        Publish {
            listing: place("pecherskyi"),
        },
    );
    maps::execute(&mut s, "world", r).unwrap();
    assert_eq!(card(&s)["reviews"]["count"], 1);
    let r = cmd(
        &s,
        o,
        Publish {
            listing: place("obolonskyi"),
        },
    );
    maps::execute(&mut s, "world", r).unwrap();
    assert_eq!(card(&s)["reviews"]["count"], 0);
    assert_eq!(s.world.businesses[&901].district, "pecherskyi");
    s.world.businesses.get_mut(&901).unwrap().owner = a;
    assert_eq!(card(&s)["district"], "pecherskyi");
    assert!(card(&s)["hours"].is_null());
}
#[test]
fn consent_receipt_reopen() {
    let (d, mut s, o, a) = setup();
    let intent = cmd(
        &s,
        a,
        Suggest {
            listing: place("podilskyi"),
        },
    );
    let result = maps::execute(&mut s, "world", intent.clone()).unwrap();
    let proposal = result["revision"].as_i64().unwrap();
    assert_eq!(card(&s)["district"], "pecherskyi");
    assert!(!card(&s).to_string().contains("pending"));
    let r = cmd(
        &s,
        a,
        Decide {
            proposal,
            accept: true,
        },
    );
    assert!(maps::execute(&mut s, "world", r).is_err());
    let confirm = cmd(
        &s,
        o,
        Decide {
            proposal,
            accept: true,
        },
    );
    maps::execute(&mut s, "world", confirm).unwrap();
    let c = card(&s);
    assert_eq!(c["district"], "podilskyi");
    let revision = s.store.map_revision().unwrap();
    drop(s);
    let mut s = Sim::open_saved(&d.0.join("world.db"), pack(), brain()).unwrap();
    assert_eq!(card(&s), c);
    assert_eq!(
        maps::execute(&mut s, "world", intent.clone()).unwrap()["reason"],
        "replayed"
    );
    assert!(maps::execute(&mut s, "copy", intent.clone()).is_err());
    let mut conflict = intent;
    conflict.actor = o;
    assert!(maps::execute(&mut s, "world", conflict).is_err());
    assert_eq!(s.store.map_revision().unwrap(), revision);
}
#[test]
fn withdrawal_and_superseded_edits() {
    let (_d, mut s, o, a) = setup();
    let mut prop = 0;
    for area in ["pecherskyi", "podilskyi"] {
        let r = cmd(
            &s,
            a,
            Suggest {
                listing: place(area),
            },
        );
        let saved = maps::execute(&mut s, "world", r).unwrap();
        prop = saved["revision"].as_i64().unwrap();
    }
    for (actor, action) in [
        (
            o,
            Decide {
                proposal: prop - 1,
                accept: true,
            },
        ),
        (o, Withdraw { proposal: prop }),
    ] {
        let r = cmd(&s, actor, action);
        assert!(maps::execute(&mut s, "world", r).is_err());
    }
    let r = cmd(&s, a, Withdraw { proposal: prop });
    maps::execute(&mut s, "world", r).unwrap();
    assert_eq!(
        maps::desk(&s, "world", 901).unwrap()["pending"],
        serde_json::json!([])
    );
}
#[test]
fn failed_requests_do_not_write() {
    let (_d, mut s, o, a) = setup();
    let before = s.store.map_revision().unwrap();
    let ok = cmd(&s, a, Rate { stars: 4 });
    for (id, action) in [
        (
            a,
            Publish {
                listing: place("podilskyi"),
            },
        ),
        (o, Rate { stars: 4 }),
        (a, Rate { stars: 6 }),
        (a, Rate { stars: 0 }),
        (
            a,
            Suggest {
                listing: place("wola"),
            },
        ),
        (
            o,
            Publish {
                listing: Listing {
                    district: "podilskyi".into(),
                    hours: Some(Hours {
                        start: 1440,
                        end: 1441,
                    }),
                },
            },
        ),
    ] {
        let r = cmd(&s, id, action);
        assert!(maps::execute(&mut s, "world", r).is_err());
    }
    for r in [
        Request {
            expected_minute: ok.expected_minute + 1,
            ..ok.clone()
        },
        Request {
            expected_revision: 1,
            ..ok.clone()
        },
        Request {
            version: 12,
            ..ok.clone()
        },
        Request {
            request_id: String::new(),
            ..ok.clone()
        },
    ] {
        assert!(maps::execute(&mut s, "world", r).is_err());
    }
    s.world.businesses.get_mut(&901).unwrap().open = false;
    assert!(maps::execute(&mut s, "world", ok).is_err());
    assert!(maps::desk(&s, "world", 901).is_err());
    assert_eq!(s.store.map_revision().unwrap(), before);
}
#[test]
fn corrupt_actor_fails_replay() {
    let (d, mut s, _o, a) = setup();
    let r = cmd(&s, a, Rate { stars: 4 });
    maps::execute(&mut s, "world", r).unwrap();
    drop(s);
    let db = d.0.join("world.db");
    let con = rusqlite::Connection::open(&db).unwrap();
    assert_eq!(
        con.execute(
            "UPDATE events SET payload=json_set(payload,'$.entry.actor',99999) WHERE kind='map_v1'",
            []
        )
        .unwrap(),
        1
    );
    drop(con);
    assert!(Sim::open_saved(&db, pack(), brain()).is_err());
}

#[test]
fn votes_can_be_removed_and_proposals_rejected() {
    let (_d, mut s, o, a) = setup();
    for stars in [1, 0] {
        let r = cmd(&s, a, Rate { stars });
        maps::execute(&mut s, "world", r).unwrap();
    }
    assert_eq!(card(&s)["reviews"]["count"], 0);
    let r = cmd(
        &s,
        a,
        Suggest {
            listing: place("podilskyi"),
        },
    );
    let proposal = maps::execute(&mut s, "world", r).unwrap()["revision"]
        .as_i64()
        .unwrap();
    let r = cmd(
        &s,
        o,
        Decide {
            proposal,
            accept: false,
        },
    );
    maps::execute(&mut s, "world", r).unwrap();
    let r = cmd(
        &s,
        o,
        Decide {
            proposal,
            accept: true,
        },
    );
    assert!(maps::execute(&mut s, "world", r).is_err());
    assert_eq!(card(&s)["district"], "pecherskyi");
    assert!(card(&s)["source_seq"].is_null());
}

#[test]
fn failed_append_leaves_no_vote_or_receipt() {
    let (dir, mut s, _o, a) = setup();
    let r = cmd(&s, a, Rate { stars: 3 });
    let n = r.expected_revision;
    let db = dir.0.join("world.db");
    let con = rusqlite::Connection::open(&db).unwrap();
    con.execute("CREATE TRIGGER prevent_map BEFORE INSERT ON events WHEN NEW.kind='map_v1' BEGIN SELECT RAISE(ABORT, 'simulated failure'); END",[]).unwrap();
    assert!(maps::execute(&mut s, "world", r.clone()).is_err());
    assert_eq!(s.store.map_revision().unwrap(), n);
    assert_eq!(card(&s)["reviews"]["count"], 0);
    con.execute("DROP TRIGGER prevent_map", []).unwrap();
    assert_eq!(
        maps::execute(&mut s, "world", r).unwrap()["revision"],
        n + 1
    );
}

#[test]
fn stale_projection_cannot_receive_votes_or_confirm_old_receipts() {
    let (d, mut s, _o, a) = setup();
    let r = cmd(&s, a, Rate { stars: 4 });
    let ans = maps::execute(&mut s, "world", r.clone()).unwrap();
    let saved = ans["revision"].as_i64().unwrap();
    assert_eq!(s.world.journal_revision, saved);
    let db = rusqlite::Connection::open(d.0.join("world.db")).unwrap();
    db.execute("UPDATE meta SET value='91' WHERE key='now'", [])
        .unwrap();
    assert!(maps::snapshot(&s, "world", "kyiv").is_err());
    assert!(maps::execute(&mut s, "world", r.clone()).is_err());
    db.execute(
        "UPDATE meta SET value=?1 WHERE key='now'",
        [s.world.now.0.to_string()],
    )
    .unwrap();
    assert_eq!(
        maps::execute(&mut s, "world", r.clone()).unwrap()["revision"],
        saved
    );
    db.execute("DELETE FROM events WHERE seq=?1", [saved])
        .unwrap();
    assert!(maps::execute(&mut s, "world", r).is_err());
    assert!(maps::desk(&s, "world", 901).is_err());
}

#[test]
fn desk_refuses_pending_studio_and_nonlocal_voters() {
    let (_d, mut s, _o, a) = setup();
    let r = cmd(&s, a, Rate { stars: 4 });
    s.store.meta_set("studio", "pending").unwrap();
    assert!(maps::desk(&s, "world", 901).is_err());
    assert!(maps::execute(&mut s, "world", r.clone()).is_err());
    s.store.meta_set("studio", "started").unwrap();
    s.world.residents.get_mut(&a).unwrap().city = "warsaw".into();
    assert!(maps::execute(&mut s, "world", r.clone()).is_err());
    assert_eq!(s.world.journal_revision, r.expected_revision);
}
