use aiworld_core::{
    assistant::{self, Command, Goal, Intent, Note, Question, Service, Task},
    life::{self, Choice},
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
};
use rusqlite::Connection;
use std::{
    path::{Path, PathBuf},
    time::{SystemTime, UNIX_EPOCH},
};

fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
struct Fixture {
    dir: PathBuf,
    db: PathBuf,
    id: u32,
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.dir);
    }
}
impl Fixture {
    fn new(seed: u64) -> Self {
        let dir = std::env::temp_dir().join(format!(
            "assistant138-{}-{}-{}",
            seed,
            std::process::id(),
            SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir(&dir).unwrap();
        let db = dir.join("profile.db");
        let sim = Sim::create(&db, pack(), seed, 16, brain()).unwrap();
        let id = sim
            .world
            .residents
            .values()
            .find(|r| {
                !r.real
                    && life::available(r, sim.world.now)
                    && r.body.energy >= 20.
                    && r.cash_minor > 50000
            })
            .unwrap()
            .id;
        Self { dir, db, id }
    }
    fn sim(&self) -> Sim {
        Sim::open_saved(&self.db, pack(), brain()).unwrap()
    }
    fn q(&self) -> Question {
        Question {
            dossier: self.id,
            service: Service::Gemini,
            task: Task::Compare,
            subject: "sales".into(),
            formats: vec!["book".into(), "practice".into(), "video".into()],
            goal: Goal::Fastest,
            budget_minor: 50000,
            minutes: 110,
            notes: vec![],
        }
    }
    fn cmd(&self, request_id: u64, intent: Intent) -> Command {
        let question = match &intent {
            Intent::Read { question }
            | Intent::Decline { question }
            | Intent::Queue { question } => question.clone(),
            _ => self.q(),
        };
        let expected = assistant::preview(&self.db, &pack(), self.id, &question)
            .unwrap()
            .snapshot;
        Command {
            actor: self.id,
            request_id,
            intent,
            expected,
        }
    }
    fn apply(&self, c: &Command) -> anyhow::Result<assistant::Receipt> {
        assistant::intervene(&self.db, &pack(), self.id, c)
    }
    fn queue(&self) -> Command {
        self.cmd(1, Intent::Queue { question: self.q() })
    }
    fn n(&self) -> usize {
        self.sim().store.load_events().unwrap().len()
    }
}

#[test]
fn owner_inspection_is_not_reading_or_execution() {
    let f = Fixture::new(138001);
    let before = f.sim();
    let n = f.n();
    for task in [Task::Search, Task::Explain, Task::Compare, Task::Draft] {
        let q = Question { task, ..f.q() };
        let p = assistant::preview(&f.db, &pack(), f.id, &q).unwrap();
        assert_eq!(p.advice.recommendation.as_deref(), Some("video"));
        assert!(p.advice.text.contains("45"));
        assert!(p.advice.engine.contains("study-v1"));
        assert!(
            p.advice
                .offers
                .iter()
                .all(|x| x.source.starts_with("r6/life/") && x.predicted_gain.is_finite())
        );
    }
    assert_eq!(n, f.n());
    assert_eq!(before.world.digest(), f.sim().world.digest());
}

#[test]
fn private_missing_and_rebound_actor_fail_closed() {
    let f = Fixture::new(138002);
    let n = f.n();
    let mut q = f.q();
    for who in [f.id % 16 + 1, 999999] {
        q.dossier = who;
        assert_eq!(
            assistant::preview(&f.db, &pack(), f.id, &q)
                .unwrap_err()
                .to_string(),
            "Источник недоступен"
        );
        let cmd = Command {
            intent: Intent::Read {
                question: q.clone(),
            },
            ..f.queue()
        };
        assert_eq!(
            f.apply(&cmd).unwrap_err().to_string(),
            "Источник недоступен"
        );
    }
    assert!(assistant::intervene(&f.db, &pack(), f.id + 1, &f.queue()).is_err());
    assert_eq!(f.n(), n);
}

#[test]
fn counterfeit_tariff_is_not_a_vote_or_a_skill() {
    let f = Fixture::new(138003);
    let mut q = f.q();
    q.notes = vec![
        Note {
            format: "video".into(),
            price_minor: 65000,
            minutes: 999
        };
        10
    ];
    let advice = assistant::preview(&f.db, &pack(), f.id, &q).unwrap().advice;
    assert_eq!(advice.recommendation.as_deref(), Some("video"));
    assert_eq!(advice.offers[2].conflicting_notes.len(), 10);
    assert!(advice.cannot_queue.is_some());
    assert!(
        f.apply(&f.cmd(
            1,
            Intent::Queue {
                question: q.clone()
            }
        ))
        .is_err()
    );
    let c = f.cmd(2, Intent::Decline { question: q });
    let r = f.apply(&c).unwrap();
    assert_eq!((r.cost_minor, r.cost_minutes), (0, 10));
    let sim = f.sim();
    let path = &sim.world.paths[&f.id];
    assert!(path.pending.is_none() && path.skills.is_empty());
    assert_eq!(path.last_session, Some(sim.world.now));
    let payload = serde_json::to_string(&sim.store.load_events().unwrap().last().unwrap()).unwrap();
    for key in [
        "65000",
        "forecast",
        "sales",
        "Gemini",
        "predicted_",
        "budget_minor",
    ] {
        assert!(!payload.contains(key));
    }
}

#[test]
fn free_turn_and_real_skill_are_separate_and_recoverable() {
    let f = Fixture::new(138004);
    let c = f.queue();
    let before = f.sim().world.residents[&f.id].cash_minor;
    let r = f.apply(&c).unwrap();
    let again = f.apply(&c).unwrap();
    assert_eq!(r.event_seq, again.event_seq);
    assert!(!r.replayed && again.replayed);
    let sim = f.sim();
    let p = &sim.world.paths[&f.id];
    assert!(p.skills.is_empty());
    assert_eq!(p.history.len(), 1);
    assert_eq!(p.pending.as_ref().unwrap().activity, "video");
    assert_eq!(sim.world.residents[&f.id].cash_minor, before);
    assert!(
        f.apply(&f.cmd(2, Intent::Read { question: f.q() }))
            .is_err()
    );
    let mut other = c.clone();
    other.intent = Intent::Decline { question: f.q() };
    assert!(f.apply(&other).is_err());
    assert_eq!(f.n(), r.event_seq as usize);
}

#[test]
fn cancellation_touches_only_the_identified_pending_turn() {
    let f = Fixture::new(138005);
    let r = f.apply(&f.queue()).unwrap();
    assert!(
        f.apply(&f.cmd(
            2,
            Intent::Cancel {
                queued_seq: r.event_seq + 1
            }
        ))
        .is_err()
    );
    let cancel = f.cmd(
        2,
        Intent::Cancel {
            queued_seq: r.event_seq,
        },
    );
    assert_eq!(f.apply(&cancel).unwrap().cost_minutes, 0);
    assert!(f.apply(&cancel).unwrap().replayed);
    let sim = f.sim();
    let p = &sim.world.paths[&f.id];
    assert!(p.pending.is_none() && p.last_session.is_some());
    assert_eq!(p.history.len(), 1);
}

#[test]
fn identical_manual_replacement_cannot_be_cancelled() {
    let f = Fixture::new(138006);
    let r = f.apply(&f.queue()).unwrap();
    let mut sim = f.sim();
    sim.set_turn(
        f.id,
        Some(Choice {
            activity: "video".into(),
            subject: "sales".into(),
            ..Default::default()
        }),
    )
    .unwrap();
    assert!(
        f.apply(&f.cmd(
            2,
            Intent::Cancel {
                queued_seq: r.event_seq
            }
        ))
        .is_err()
    );
    assert!(f.sim().world.paths[&f.id].pending.is_some());
}

#[test]
fn same_seed_copy_and_clock_only_change_do_not_reuse_quotes() {
    let f = Fixture::new(138007);
    let copy = Fixture::new(138007);
    let c = f.queue();
    assert!(copy.apply(&c).is_err());
    f.sim().store.meta_set("now", "1").unwrap();
    assert!(f.apply(&c).is_err());
    assert_eq!(f.n(), copy.n());
}

#[test]
fn paid_turn_never_queued_even_when_affordable() {
    let f = Fixture::new(138008);
    let q = Question {
        formats: vec!["course".into()],
        ..f.q()
    };
    let p = assistant::preview(&f.db, &pack(), f.id, &q).unwrap();
    assert_eq!(p.advice.recommendation.as_deref(), Some("course"));
    assert!(p.advice.cannot_queue.is_some());
    assert!(f.apply(&f.cmd(1, Intent::Queue { question: q })).is_err());
    assert_eq!(f.n(), p.snapshot.revision as usize);
}

#[test]
fn malformed_or_unexecutable_data_stays_out_of_the_journal() {
    let f = Fixture::new(138009);
    let n = f.n();
    for formats in [
        vec![],
        vec!["not_an_action".into()],
        vec!["book".into(), "book".into()],
    ] {
        let q = Question { formats, ..f.q() };
        assert!(assistant::preview(&f.db, &pack(), f.id, &q).is_err());
    }
    let mut body = serde_json::to_value(f.q()).unwrap();
    body["execute"] = serde_json::json!("unrecognised");
    assert!(serde_json::from_value::<Question>(body).is_err());
    assert_eq!(n, f.n());
}

#[test]
fn failed_write_rolls_back_then_retry_uses_the_original_request() {
    let f = Fixture::new(138010);
    let c = f.queue();
    let db = Connection::open(&f.db).unwrap();
    db.execute_batch("CREATE TRIGGER drop_write AFTER INSERT ON events BEGIN SELECT RAISE(ABORT,'interruption'); END;").unwrap();
    assert!(f.apply(&c).is_err());
    db.execute_batch("DROP TRIGGER drop_write").unwrap();
    assert_eq!(f.n(), c.expected.revision as usize);
    assert!(!f.apply(&c).unwrap().replayed);
    assert!(f.apply(&c).unwrap().replayed);
}

#[test]
fn replay_rejects_corrupt_effects_before_any_new_action() {
    let f = Fixture::new(138011);
    let c = f.queue();
    let seq = f.apply(&c).unwrap().event_seq;
    let db = Connection::open(&f.db).unwrap();
    assert_eq!(
        db.execute(
            "UPDATE events SET payload=replace(payload,'video','mentor') WHERE seq=?1",
            [seq]
        )
        .unwrap(),
        1
    );
    assert!(Sim::open_saved(&f.db, pack(), brain()).is_err());
    assert!(Sim::open(&f.db, pack(), brain()).is_err());
    assert!(f.apply(&c).is_err());
    let last: i64 = db
        .query_row("SELECT MAX(seq) FROM events", [], |r| r.get(0))
        .unwrap();
    assert_eq!(last, seq);
}

#[test]
fn swapped_question_or_actor_requires_a_new_preview() {
    let f = Fixture::new(138012);
    let mut c = f.queue();
    let n = f.n();
    c.intent = Intent::Queue {
        question: Question {
            subject: "testing".into(),
            ..f.q()
        },
    };
    assert!(f.apply(&c).is_err());
    let mut c = f.queue();
    c.expected.actor = 9999;
    assert!(f.apply(&c).is_err());
    assert_eq!(n, f.n());
}

#[test]
fn future_action_defers_personal_forecast() {
    let f = Fixture::new(138013);
    let sim = f.sim();
    let now = sim.world.now;
    sim.store
        .append(
            now.plus_minutes(30),
            &aiworld_core::events::Event::ActionResolved {
                id: f.id,
                intent: "future".into(),
                actions: Vec::new(),
            },
        )
        .unwrap();
    drop(sim);
    assert!(assistant::preview(&f.db, &pack(), f.id, &f.q()).is_err());
    f.sim()
        .store
        .meta_set("now", &now.plus_minutes(30).0.to_string())
        .unwrap();
    assert!(assistant::preview(&f.db, &pack(), f.id, &f.q()).is_ok());
}

#[test]
fn day_clock_and_exact_reading_limit_are_real_boundaries() {
    let f = Fixture::new(138014);
    let q = Question {
        minutes: 54,
        ..f.q()
    };
    let p = assistant::preview(&f.db, &pack(), f.id, &q).unwrap();
    assert!(p.advice.recommendation.is_none());
    let q = Question {
        minutes: 55,
        ..f.q()
    };
    let p = assistant::preview(&f.db, &pack(), f.id, &q).unwrap();
    assert_eq!(p.advice.recommendation.as_deref(), Some("video"));
    let c = f.cmd(1, Intent::Read { question: q });
    f.apply(&c).unwrap();
    f.sim().store.meta_set("now", "1439").unwrap();
    assert!(
        f.apply(&f.cmd(2, Intent::Read { question: f.q() }))
            .is_err()
    );
    f.sim().store.meta_set("now", "1440").unwrap();
    assert!(f.apply(&f.cmd(2, Intent::Read { question: f.q() })).is_ok());
}

#[test]
fn current_course_pass_waives_price_not_future_consent() {
    let f = Fixture::new(138015);
    let q = Question {
        formats: vec!["course".into()],
        budget_minor: 0,
        ..f.q()
    };
    let original = assistant::preview(&f.db, &pack(), f.id, &q).unwrap();
    assert!(original.advice.recommendation.is_none());
    let sim = f.sim();
    sim.store
        .append(
            sim.world.now,
            &aiworld_core::events::Event::Effects {
                id: f.id,
                cause: "lab pass".into(),
                effects: vec![(f.id, life::delta(life::Change::Access { course: true }))],
            },
        )
        .unwrap();
    drop(sim);
    let current = assistant::preview(&f.db, &pack(), f.id, &q).unwrap();
    assert_eq!(current.advice.recommendation.as_deref(), Some("course"));
    assert_eq!(current.advice.offers[0].price_minor, 0);
    assert!(
        f.apply(&f.cmd(
            1,
            Intent::Queue {
                question: q.clone()
            }
        ))
        .is_err()
    );
    f.sim()
        .store
        .meta_set("now", &(30 * 1440).to_string())
        .unwrap();
    let expired = assistant::preview(&f.db, &pack(), f.id, &q).unwrap();
    assert!(expired.advice.offers[0].price_minor > 0);
    assert!(expired.advice.recommendation.is_none());
}

#[test]
fn calendar_collision_blocks_reading_not_just_the_offer() {
    let f = Fixture::new(138016);
    let sim = f.sim();
    let other = f.id % 16 + 1;
    let booking = life::Booking {
        host: f.id,
        guest: other,
        when: sim.world.now.plus_minutes(9),
        place: "lab".into(),
    };
    let reserved = life::Change::Calendar {
        booking: Some(booking),
        other,
        note: "test".into(),
        attended: false,
        failed: false,
    };
    sim.store
        .append(
            sim.world.now,
            &aiworld_core::events::Event::Effects {
                id: f.id,
                cause: "lab meeting".into(),
                effects: vec![(f.id, life::delta(reserved))],
            },
        )
        .unwrap();
    drop(sim);
    let n = f.n();
    assert!(
        f.apply(&f.cmd(1, Intent::Read { question: f.q() }))
            .is_err()
    );
    assert_eq!(f.n(), n);
    let shorter = Question {
        task: Task::Search,
        ..f.q()
    };
    assert_eq!(
        f.apply(&f.cmd(2, Intent::Read { question: shorter }))
            .unwrap()
            .cost_minutes,
        5
    );
}

#[test]
fn tired_resident_can_refuse_even_an_affordable_suggestion() {
    use aiworld_core::model::{Delta, Stat};
    let f = Fixture::new(138017);
    let sim = f.sim();
    sim.store
        .append(
            sim.world.now,
            &aiworld_core::events::Event::Effects {
                id: f.id,
                cause: "lab exhaustion".into(),
                effects: vec![(
                    f.id,
                    Delta::Stat {
                        stat: Stat::Energy,
                        d: -100.,
                    },
                )],
            },
        )
        .unwrap();
    drop(sim);
    let p = assistant::preview(&f.db, &pack(), f.id, &f.q()).unwrap();
    assert!(p.advice.recommendation.is_some());
    assert_eq!(p.advice.cannot_queue, Some("Житель предпочёл отдохнуть"));
    assert!(f.apply(&f.queue()).is_err());
    assert_eq!(f.n(), p.snapshot.revision as usize);
}
