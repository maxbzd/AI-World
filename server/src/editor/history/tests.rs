use super::*;
use aiworld_core::{
    life::Choice,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::WakeReason,
};
use tempfile::TempDir;

struct Fixture {
    sim: Sim,
    dir: TempDir,
    pack: PathBuf,
}
impl Fixture {
    fn new() -> Self {
        let dir = tempfile::tempdir().unwrap();
        let pack = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
        let brain = Brain::new(Box::new(MockMind), CacheMode::Record);
        let sim = Sim::create(
            &dir.path().join("test.db"),
            Pack::load(&pack).unwrap(),
            4301,
            16,
            brain,
        )
        .unwrap();
        Self { sim, dir, pack }
    }
    fn submit(&mut self, ids: &[u32], changes: Value) -> i64 {
        self.sim
            .god(
                ids.to_vec(),
                vec![GodOp::Edit {
                    changes: serde_json::from_value(changes).unwrap(),
                }],
                "Текст заметки",
            )
            .unwrap();
        self.head()
    }
    fn head(&self) -> i64 {
        self.sim.store.last_seq().unwrap()
    }
    fn read(&self, id: u32, before: Option<i64>, seq: Option<i64>) -> Value {
        let head = self.head();
        let digest = self.sim.world.digest();
        let v = read(
            &self.dir.path().join("test.db"),
            &self.pack,
            head,
            id,
            before,
            seq,
        )
        .unwrap()
        .unwrap();
        assert_eq!(self.head(), head);
        assert_eq!(digest, self.sim.world.digest());
        v
    }
}
fn field<'a>(v: &'a Value, key: &str) -> &'a Value {
    v["fields"]
        .as_array()
        .unwrap()
        .iter()
        .find(|r| r["key"] == key)
        .unwrap()
}

#[test]
fn no_older_or_unrelated_turn_and_no_other_profiles() {
    let mut f = Fixture::new();
    let old = f.sim.world.residents[&2].skill;
    let seq = f.submit(&[2], json!({"skill":90}));
    assert_eq!(f.read(1, None, Some(seq)), Value::Null);
    assert_eq!(f.read(2, None, Some(seq - 1)), Value::Null);
    let pending = f.read(2, None, Some(seq));
    assert_eq!(field(&pending, "skill")["before"], json!(old));
    assert_eq!(field(&pending, "skill")["after"], json!(90.));
    assert_eq!(field(&pending, "effective")["explicit"], false);
    assert_eq!(field(&pending, "practice.retail")["after"], json!(0.));
    assert_eq!(field(&pending, "practice_cases")["after"], 0);
    assert_eq!(field(&pending, "practice_ceiling")["after"], json!(40.));
    assert!(pending["turn"].is_null());
    let second = f.submit(&[2], json!({"skill":65}));
    f.submit(&[1], json!({"portrait.memories":["Данные соседа"]}));
    let t = f.sim.world.now;
    let msg = Choice {
        activity: "message".into(),
        who: 1,
        text: "Личное сообщение".into(),
        ..Default::default()
    };
    f.sim
        .act_now(
            2,
            "Текст намерения",
            vec![msg.primitive()],
            t.plus_minutes(1),
        )
        .unwrap();
    let waiting = f.read(2, None, Some(seq));
    assert!(waiting["turn"].is_null());
    assert_eq!(waiting["prior_actions"], 1);
    let topic = aiworld_core::life::field(&f.sim.world.residents[&2]).to_string();
    f.sim
        .set_turn(
            2,
            Some(Choice {
                activity: "practice".into(),
                subject: topic,
                ..Default::default()
            }),
        )
        .unwrap();
    f.sim.run_until(t.plus_days(30)).unwrap();
    let receipt = f.read(2, None, Some(seq));
    assert_eq!(receipt["other_edits"], json!([second]));
    assert_eq!(field(&receipt, "skill")["next"], json!(65.));
    assert!(receipt["turn"]["seq"].as_i64().unwrap() > second);
    let events = f.sim.store.load_events().unwrap();
    let start = receipt["turn"]["seq"].as_u64().unwrap() as usize;
    assert!(matches!(
        events[start - 1].1,
        Event::Reflected { id: 2, .. }
    ));
    for action in receipt["actions"].as_array().unwrap() {
        let n = action["seq"].as_u64().unwrap() as usize;
        assert!(matches!(
            events[n - 1].1,
            Event::ActionResolved { id: 2, .. }
        ));
    }
    for private in [
        "Данные соседа",
        "Текст заметки",
        "Личное сообщение",
        "Текст намерения",
    ] {
        assert!(!receipt.to_string().contains(private));
    }
}

#[test]
fn mixed_group_is_projected_per_resident_and_meeting_is_not_lost() {
    let mut f = Fixture::new();
    let old = f.sim.world.residents[&2].skill;
    let seq = f.submit(&[1, 2], json!({"skill":old}));
    let p = f.read(2, None, Some(seq));
    assert_eq!(field(&p, "skill")["changed"], false);
    let q = f.read(1, None, Some(seq));
    assert_eq!(field(&q, "skill")["changed"], true);
    assert_eq!(q["count"], 2);
    let meet = f.submit(&[1, 2], json!({"meeting":"Тема встречи"}));
    let result = f.read(1, None, Some(meet));
    assert_eq!(field(&result, "meeting")["action"], true);
    assert_eq!(result["count"], 2);
    assert_eq!(f.read(3, None, Some(meet)), Value::Null);
}

#[test]
fn page_skips_other_residents_and_read_is_bound_to_watermark() {
    let mut f = Fixture::new();
    let mut seqs = vec![];
    for n in 1..=PAGE + 1 {
        seqs.push(f.submit(&[2], json!({"cash":n})));
        f.submit(&[1], json!({"cash":n+50}));
    }
    let page = f.read(2, None, None);
    assert_eq!(page["entries"].as_array().unwrap().len(), PAGE);
    assert_eq!(page["entries"][0]["seq"], *seqs.last().unwrap());
    let next = f.read(2, page["before"].as_i64(), None);
    assert_eq!(next["entries"].as_array().unwrap().len(), 1);
    assert!(next["before"].is_null());
    assert_eq!(next["entries"][0]["seq"], seqs[0]);
    assert!(
        read(
            &f.dir.path().join("test.db"),
            &f.pack,
            f.head() - 1,
            2,
            None,
            None
        )
        .unwrap()
        .is_none()
    );
}

#[test]
fn zero_is_not_assumed_for_a_missing_lesson_and_later_actions_are_not_imported() {
    let mut f = Fixture::new();
    let seq = f.submit(&[2], json!({"skill":90}));
    let t = f.sim.world.now;
    // Deliberately synthetic: refused action with Played.change default zero,
    // but no Session, followed by another decision. A receipt must stop.
    let reflect = Event::Reflected {
        id: 2,
        reason: WakeReason::Weekly,
        thought: "Внутренний текст".into(),
        intents: vec![],
        recalled: vec![],
        lookup: None,
        source: Some("player".into()),
    };
    let mut action = ResolvedAction::new(
        Choice {
            activity: "practice".into(),
            subject: "retail".into(),
            ..Default::default()
        }
        .primitive(),
    );
    action.note = "Свободное время уже занято".into();
    action.effects.push((
        2,
        aiworld_core::life::delta(Change::Played {
            entry: aiworld_core::life::Entry {
                at: t,
                activity: "practice".into(),
                subject: "retail".into(),
                note: action.note.clone(),
                minutes: 0,
                change: 0.,
            },
        }),
    ));
    let ev = Event::ActionResolved {
        id: 2,
        intent: String::new(),
        actions: vec![action],
    };
    let store = &f.sim.store;
    store.append(t, &reflect).unwrap();
    let last = store.append(t, &ev).unwrap();
    // Same resident and adjacent seq, but not the same scheduled clock.
    store.append(t.plus_days(3), &ev).unwrap();
    store.append(t, &reflect).unwrap();
    store.append(t, &ev).unwrap();
    let data = f.read(2, None, Some(seq));
    assert_eq!(data["last"], last);
    assert_eq!(data["actions"].as_array().unwrap().len(), 1);
    assert_eq!(data["actions"][0]["ok"], false);
    assert_eq!(data["actions"][0]["sessions"], json!([]));
    assert!(!data.to_string().contains("Внутренний текст"));
}

#[test]
fn an_offer_is_not_payment_and_work_cases_cannot_cross_topics() {
    let mut f = Fixture::new();
    let wage = f.submit(&[2], json!({"wage":32_000}));
    let offer = f.read(2, None, Some(wage));
    assert_eq!(field(&offer, "wage")["after"], json!(32_000.));
    assert_eq!(field(&offer, "earnings")["after"], json!(0.));
    let seq = f.submit(&[2], json!({"skill":90}));
    let change = f.submit(&[2], json!({"field":"coding"}));
    let t = f.sim.world.now;
    f.sim.run_until(t.plus_days(1)).unwrap();
    let original = f.read(2, None, Some(seq));
    assert!(original["turn"].is_object());
    assert_eq!(field(&original, "practice_cases")["missing"], true);
    let moved = f.read(2, None, Some(change));
    assert_eq!(field(&moved, "field")["before"], "retail");
    assert_eq!(field(&moved, "field")["after"], "coding");
    assert!(
        !moved["fields"]
            .as_array()
            .unwrap()
            .iter()
            .any(|f| f["key"] == "practice_ceiling" || f["key"] == "practice_cases")
    );
}
