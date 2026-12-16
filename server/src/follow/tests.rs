use super::*;
use aiworld_core::model::ResolvedAction;
use rusqlite::params;

struct Lab {
    c: Connection,
    w: World,
}
impl Lab {
    fn new() -> Self {
        let c = Connection::open_in_memory().unwrap();
        c.execute_batch(
            "CREATE TABLE events(seq INTEGER PRIMARY KEY,t INTEGER,kind TEXT,payload TEXT)",
        )
        .unwrap();
        let mut w = World::default();
        for id in 1..=3 {
            let born: Event = serde_json::from_value(json!({
                "type":"born","id":id,"name":"Тёзка","sex":"female","born":-20_000_000,
                "traits":{"openness":0.5,"conscientiousness":0.5,"extraversion":0.5,"agreeableness":0.5,"neuroticism":0.5},
                "body":{"health":80,"energy":90,"fitness":60,"appearance":50,"mood":70},
                "skill":20,"district":"old","profession":null,"wage_minor":0,
                "cash_minor":7777777,"owns_home":false,"lifestyle":"standard"
            })).unwrap();
            w.apply(SimTime(0), &born);
        }
        w.now = SimTime(100);
        Self { c, w }
    }

    fn append(&mut self, seq: i64, t: i64, ev: Event) {
        self.c
            .execute(
                "INSERT INTO events VALUES(?,?,?,?)",
                params![seq, t, ev.kind(), serde_json::to_string(&ev).unwrap()],
            )
            .unwrap();
        self.w.apply(SimTime(t), &ev);
    }
    fn project(&self, ids: &[u32]) -> Value {
        let q = Selection {
            world_id: "world1".into(),
            digest: "1".into(),
            now_minutes: self.w.now.0,
            ids: ids.to_vec(),
        };
        let v = edition(&self.c, &self.w, &q, &ids.iter().copied().collect()).unwrap();
        for secret in [
            "HIDDEN",
            "7777777",
            "diary",
            "intent",
            "note",
            "cause",
            "effects\":[",
        ] {
            assert!(!v.to_string().contains(secret), "{secret}: {v}");
        }
        v
    }
}

fn op(id: u32, primitive: Primitive, ok: bool, effects: Vec<(u32, Delta)>) -> Event {
    let mut a = ResolvedAction::new(primitive);
    a.ok = ok;
    a.note = "HIDDEN".into();
    a.effects = effects;
    Event::ActionResolved {
        id,
        intent: "HIDDEN".into(),
        actions: vec![a],
    }
}
fn action(ok: bool, effects: Vec<(u32, Delta)>) -> Event {
    op(
        1,
        Primitive::Move {
            to: "HIDDEN".into(),
        },
        ok,
        effects,
    )
}
fn died(id: u32) -> Event {
    Event::Died {
        id,
        cause: "HIDDEN".into(),
    }
}

#[test]
fn private_intentions_unfinished_and_rejected_actions_are_not_receipts() {
    let mut lab = Lab::new();
    lab.append(
        1,
        2,
        action(
            true,
            vec![
                (
                    1,
                    Delta::Remember {
                        text: "HIDDEN".into(),
                    },
                ),
                (
                    1,
                    Delta::Message {
                        to: 2,
                        text: "HIDDEN".into(),
                    },
                ),
                (
                    1,
                    Delta::MovePlan {
                        city: Some("HIDDEN".into()),
                    },
                ),
                (
                    1,
                    Delta::Trip {
                        city: "HIDDEN".into(),
                        until: SimTime(100),
                    },
                ),
                (1, Delta::Relation { with: 2, d: 0.8 }),
                (
                    1,
                    Delta::Raise {
                        wage_minor: 7777777,
                    },
                ),
            ],
        ),
    );
    lab.append(2, 3, action(false, vec![(1, Delta::Quit)]));
    lab.append(
        3,
        4,
        Event::WorkMonthly {
            id: 1,
            work: 1,
            income_minor: 7777777,
            finished_quality: None,
        },
    );
    assert_eq!(lab.project(&[1, 2])["rows"], json!([]));
}

#[test]
fn exact_effect_id_not_initiator_or_namesake() {
    let mut lab = Lab::new();
    lab.append(
        1,
        3,
        action(
            true,
            vec![
                (
                    2,
                    Delta::SetJob {
                        profession: Some("Пекарь".into()),
                        wage_minor: 7777777,
                    },
                ),
                (
                    2,
                    Delta::MoveCity {
                        city: "berlin".into(),
                        district: "HIDDEN".into(),
                    },
                ),
                (
                    2,
                    Delta::Couple {
                        with: 3,
                        status: Marital::Married,
                    },
                ),
            ],
        ),
    );
    lab.append(
        2,
        10,
        Event::Effects {
            id: 2,
            cause: "HIDDEN".into(),
            effects: vec![(2, Delta::Uncouple { with: 3 })],
        },
    );
    let both = lab.project(&[2, 3]);
    assert_eq!(lab.project(&[1])["rows"], json!([]));
    assert_eq!(both["rows"].as_array().unwrap().len(), 4);
    let partner = lab.project(&[3]);
    let rows = partner["rows"].as_array().unwrap();
    assert_eq!(rows.len(), 2);
    assert_eq!(rows[0]["fact"]["kind"], "separated");
    assert_eq!(rows[1]["people"], json!([2, 3]));
    assert_eq!(rows[1]["date"], "2019-01-01 00:03");
}

#[test]
fn gap_window_future_and_backdated_arrival() {
    let mut lab = Lab::new();
    lab.append(1, 0, died(1));
    lab.append(WINDOW + 1, 101, died(2));
    lab.append(WINDOW + 2, 25, died(3));
    let first = lab.project(&[1, 2, 3]);
    assert_eq!(first["floor"], 2);
    assert_eq!(first["scanned"], 2);
    assert_eq!(first["pending"], 1);
    assert_eq!(first["missing"], WINDOW - 2);
    assert_eq!(first["rows"].as_array().unwrap().len(), 1);
    lab.w.now = SimTime(101);
    let next = lab.project(&[1, 2, 3]);
    assert_eq!(next["rows"][0]["people"], json!([2]));
    assert_eq!(next["rows"][1]["people"], json!([3]));
    assert_eq!(lab.project(&[1, 2, 3]), next);
}

#[test]
fn no_draft_until_the_final_contribution_is_due() {
    let mut lab = Lab::new();
    lab.append(
        1,
        1,
        op(
            1,
            Primitive::Collaborate {
                with: 2,
                title: "HIDDEN".into(),
                brief: "HIDDEN".into(),
            },
            true,
            vec![],
        ),
    );
    lab.append(
        2,
        2,
        op(
            2,
            Primitive::ProjectReply {
                project: 1,
                accept: true,
            },
            true,
            vec![],
        ),
    );
    for (seq, id, minutes, t) in [(3, 2, 120, 3), (4, 1, 60, 4), (5, 1, 60, 105)] {
        lab.append(
            seq,
            t,
            op(
                id,
                Primitive::Contribute {
                    project: 1,
                    entry: "HIDDEN".into(),
                    minutes,
                },
                true,
                vec![],
            ),
        );
        assert_eq!(lab.project(&[2])["rows"], json!([]));
    }
    lab.w.now = SimTime(105);
    let result = lab.project(&[1, 2]);
    assert_eq!(result["rows"].as_array().unwrap().len(), 1);
    assert_eq!(result["rows"][0]["seq"], 5);
    assert_eq!(
        result["rows"][0]["fact"],
        json!({"kind":"draft","project":1})
    );
    // The same author contributed twice on the finishing day. If the
    // final record vanishes between snapshot and scan, the earlier one
    // must not be called completion. Only this throwaway in-memory log
    // is damaged, never an application or player database.
    lab.append(6, 105, died(3));
    lab.c.execute("DELETE FROM events WHERE seq=5", []).unwrap();
    let gap = lab.project(&[1, 2, 3]);
    assert_eq!(gap["missing"], 1);
    assert_eq!(gap["rows"].as_array().unwrap().len(), 1);
    assert_eq!(gap["rows"][0]["seq"], 6);
}

#[test]
fn editorial_note_cannot_escape_and_later_death_does_not_erase_a_job() {
    let mut lab = Lab::new();
    lab.append(
        1,
        3,
        Event::God {
            targets: vec![1],
            ops: vec![
                GodOp::SetJob {
                    profession: Some("shepherd".into()),
                    wage_uah: 7777777.0,
                },
                GodOp::Memory {
                    text: "HIDDEN".into(),
                    replace: None,
                },
            ],
            note: "HIDDEN".into(),
        },
    );
    lab.append(2, 4, died(1));
    let result = lab.project(&[1]);
    assert_eq!(result["rows"][0]["fact"]["kind"], "died");
    assert_eq!(result["rows"][1]["fact"]["role"], "shepherd");
}

#[test]
fn overflow_cuts_before_a_whole_event_instead_of_truncating_the_people() {
    let mut lab = Lab::new();
    lab.append(
        1,
        4,
        Event::God {
            targets: vec![1, 2, 3],
            ops: vec![
                GodOp::SetJob {
                    profession: None,
                    wage_uah: 0.0
                };
                700
            ],
            note: "HIDDEN".into(),
        },
    );
    lab.append(2, 5, died(3));
    let a = lab.project(&[1, 2, 3]);
    assert_eq!(a["floor"], 1);
    assert_eq!(a["rows"].as_array().unwrap().len(), 1);
    assert_eq!(a["missing"], 0);
}

#[test]
fn invalid_payload_does_not_silently_consume_the_window() {
    let lab = Lab::new();
    lab.c
        .execute("INSERT INTO events VALUES(1,0,'effects','HIDDEN')", [])
        .unwrap();
    let q = Selection {
        world_id: "a".into(),
        digest: "1".into(),
        now_minutes: 100,
        ids: vec![1],
    };
    assert!(edition(&lab.c, &lab.w, &q, &BTreeSet::from([1])).is_err());
}

#[test]
fn public_release_and_publication_use_confirmed_work_ids_not_notes_or_revenue() {
    use aiworld_core::{
        initiatives::{Card, Track},
        model::Work,
    };
    let mut lab = Lab::new();
    lab.append(
        1,
        1,
        action(
            true,
            vec![(
                1,
                Delta::StartWork {
                    work: Work {
                        id: 8,
                        title: "Витраж".into(),
                        kind: "art".into(),
                        quality: 0.0,
                        months_left: 2,
                        published: None,
                        income_minor: 7777777,
                    },
                },
            )],
        ),
    );
    let month = |work| Event::WorkMonthly {
        id: 1,
        work,
        income_minor: 7777777,
        finished_quality: Some(90.),
    };
    lab.append(2, 2, month(8)); // early, still one month left
    lab.append(3, 3, month(9)); // missing work
    let mut card = Card {
        id: 27,
        owner: 2,
        partner: Some(1),
        invite: None,
        title: "Общий сад".into(),
        need: "HIDDEN".into(),
        method: "HIDDEN".into(),
        field: "HIDDEN".into(),
        track: Track::Civic,
        parent: None,
        stage: Stage::Ready,
        created: SimTime(1),
        updated: SimTime(4),
        attempts: 2,
        fee_uah: 0,
        users: 0,
        owner_work: true,
        partner_work: true,
    };
    let save = |card: Card| {
        action(
            true,
            vec![(
                2,
                Delta::Initiative {
                    record: Box::new(Record::Save { card, step: None }),
                },
            )],
        )
    };
    lab.append(4, 4, save(card.clone()));
    assert_eq!(lab.project(&[1, 2])["rows"], json!([]));
    lab.append(5, 5, month(8));
    card.updated = SimTime(6);
    card.stage = Stage::Published;
    lab.append(6, 6, save(card));
    let result = lab.project(&[1]);
    assert_eq!(result["rows"].as_array().unwrap().len(), 2);
    assert_eq!(result["rows"][0]["people"], json!([2, 1]));
    assert_eq!(
        result["rows"][0]["fact"],
        json!({"kind":"published","project":27,"title":"Общий сад"})
    );
    assert_eq!(result["rows"][1]["seq"], 5);
    assert_eq!(
        result["rows"][1]["fact"],
        json!({"kind":"released","work":8,"title":"Витраж"})
    );
    assert_eq!(lab.project(&[2])["rows"].as_array().unwrap().len(), 1);
    assert_eq!(lab.project(&[3])["rows"], json!([]));
}

#[test]
fn public_job_and_pair_are_explicit_not_guesswork_from_affinity() {
    let mut lab = Lab::new();
    lab.append(
        1,
        1,
        action(
            true,
            vec![
                (
                    2,
                    Delta::Employ {
                        business: 47,
                        wage_minor: 7777777,
                    },
                ),
                (
                    2,
                    Delta::Couple {
                        with: 3,
                        status: Marital::Dating,
                    },
                ),
                (1, Delta::Relation { with: 3, d: 0.7 }),
            ],
        ),
    );
    lab.append(2, 2, action(true, vec![(2, Delta::Quit)]));
    let selection = lab.project(&[2]);
    assert_eq!(selection["rows"][0]["fact"], json!({"kind":"quit"}));
    assert_eq!(
        selection["rows"][1]["fact"],
        json!({"kind":"hired","company":47})
    );
    assert_eq!(selection["rows"][2]["fact"], json!({"kind":"dating"}));
    assert_eq!(lab.project(&[1])["rows"], json!([]));
    assert_eq!(lab.project(&[3])["rows"].as_array().unwrap().len(), 1);
}
