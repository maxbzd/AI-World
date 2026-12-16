//! Real SQLite forks, synthetic residents and offline MockMind only.
use aiworld_core::{
    events::Event,
    life::{self, Change, Choice},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, GodOp},
    pack::Pack,
    sim::Sim,
};
use serde_json::{Value, json};
use std::path::{Path, PathBuf};

fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
struct Lab(PathBuf);
impl Lab {
    fn new(label: &str, seed: u64) -> (Self, Sim) {
        let dir = std::env::temp_dir().join(format!("god66-{}-{label}-{seed}", std::process::id()));
        std::fs::create_dir(&dir).unwrap();
        let sim = Sim::create(&dir.join("origin.db"), pack(), seed, 16, brain()).unwrap();
        (Self(dir), sim)
    }
    fn copy(&self, src: &Sim, label: &str) -> (PathBuf, Sim) {
        let path = self.0.join(format!("{label}.db"));
        src.fork(&path, None).unwrap();
        let sim = Sim::open(&path, pack(), brain()).unwrap();
        assert_eq!(src.world.digest(), sim.world.digest());
        (path, sim)
    }
}
impl Drop for Lab {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
fn edit(s: &mut Sim, id: u32, key: &str, v: Value) -> anyhow::Result<()> {
    s.god(
        vec![id],
        vec![GodOp::Edit {
            changes: [(key.to_owned(), v)].into(),
        }],
        "",
    )
}
fn value(s: &Sim, id: u32, key: &str) -> Value {
    s.world
        .editor_fields(&s.pack, &[id])
        .unwrap()
        .into_iter()
        .find(|f| f.key == key)
        .unwrap()
        .value
}

#[test]
fn trace_assigned_43() {
    let (lab, source) = Lab::new("assigned", 4301);
    for change in [false, true] {
        let (_, mut s) = lab.copy(&source, if change { "90" } else { "control" });
        let t = s.world.now;
        let id = 2;
        let key = life::field(&s.world.residents[&id]).to_string();
        let old = value(&s, id, "skill");
        if change {
            edit(&mut s, id, "skill", json!(90)).unwrap();
        }
        let base = value(&s, id, "skill");
        let effective = value(&s, id, "effective");
        if change {
            assert_eq!(base.as_f64(), Some(90.));
            assert_eq!(effective.as_f64(), Some(90.));
        }
        println!(
            "input={old} actual={base} effective={effective} topic={key} seq={}",
            s.store.last_seq().unwrap()
        );
        s.set_turn(
            id,
            Some(Choice {
                activity: "practice".into(),
                subject: key.clone(),
                ..Default::default()
            }),
        )
        .unwrap();
        let msg = Choice {
            activity: "message".into(),
            who: 1,
            text: "Как твой день?".into(),
            ..Default::default()
        };
        assert!(
            s.act_now(
                id,
                "Узнать как дела",
                vec![msg.primitive()],
                t.plus_minutes(1)
            )
            .unwrap()[0]
                .ok
        );
        for day in [1, 7, 30] {
            s.run_until(t.plus_days(day)).unwrap();
            let p = s.world.paths.get(&id).unwrap();
            println!(
                "d={day} pending={} last={:?} effective={}",
                p.pending.is_some(),
                p.last_player.as_ref().map(|e| e.change),
                value(&s, id, "effective")
            );
        }
        let mut seen = 0;
        for (i, (at, event)) in s.store.load_events().unwrap().into_iter().enumerate() {
            match event {
                Event::Reflected {
                    id: 2,
                    source: Some(src),
                    ..
                } if src == "player" => println!("player reflected #{} t={}", i + 1, at.0),
                Event::ActionResolved { id: 2, actions, .. } => {
                    for a in actions {
                        let entries: Vec<_> = a
                            .effects
                            .iter()
                            .filter_map(|(who, d)| match d {
                                Delta::Life { record } if *who == id => Some(record.as_ref()),
                                _ => None,
                            })
                            .collect();
                        if let Some(Change::Played { entry }) =
                            entries.iter().find(|c| matches!(c, Change::Played { .. }))
                        {
                            let session = entries.iter().find_map(|c| match c {
                                Change::Session { entry, .. } => Some(entry),
                                _ => None,
                            });
                            println!(
                                "resolved #{} t={} ok={} min={} note={} played={} session={:?}",
                                i + 1,
                                at.0,
                                a.ok,
                                a.minutes,
                                a.note,
                                entry.change,
                                session.map(|e| e.change)
                            );
                            assert_eq!(entry.activity, "practice");
                            assert_eq!(entry.change, 0.);
                            assert!(a.ok);
                            assert_eq!(a.minutes, 90);
                            let lesson =
                                session.expect("Session, not just Played with default zero");
                            assert_eq!(lesson.subject, key);
                            assert_eq!(lesson.change, 0.);
                            assert!(lesson.note.contains("не получилось разобраться"));
                            seen += 1;
                        }
                    }
                }
                _ => {}
            }
        }
        assert_eq!(seen, 1);
    }
}

// Compare plans actually submitted to the judge, not strings of private thoughts.
// A change in success, minutes or cost alone is not a change of choice.
fn decisions(
    events: &[(aiworld_core::time::SimTime, Event)],
    id: u32,
) -> (Vec<String>, Vec<String>, usize, usize) {
    let (mut choices, mut trace, mut refusals, mut thoughts) = (vec![], vec![], 0, 0);
    for (idx, (at, event)) in events.iter().enumerate() {
        match event {
            Event::Reflected { id: who, .. } if *who == id => thoughts += 1,
            Event::ActionResolved {
                id: who, actions, ..
            } if *who == id => {
                for action in actions {
                    let v = json!(action.primitive);
                    let signature = ["kind", "activity", "subject"]
                        .iter()
                        .filter_map(|k| v[*k].as_str())
                        .filter(|s| !s.is_empty())
                        .collect::<Vec<_>>()
                        .join("/");
                    if !action.ok {
                        refusals += 1;
                    }
                    trace.push(format!(
                        "#{}@{}:{}:{}",
                        idx + 1,
                        at.0,
                        signature,
                        if action.ok { "ok" } else { "refused" }
                    ));
                    choices.push(signature);
                }
            }
            _ => {}
        }
    }
    (choices, trace, refusals, thoughts)
}

fn primitives(
    events: &[(aiworld_core::time::SimTime, Event)],
    id: u32,
) -> impl Iterator<Item = &aiworld_core::model::Primitive> {
    events
        .iter()
        .filter_map(move |(_, ev)| match ev {
            Event::ActionResolved {
                id: who, actions, ..
            } if *who == id => Some(actions.iter()),
            _ => None,
        })
        .flatten()
        .map(|a| &a.primitive)
}

#[test]
fn seven_triples() {
    let seed = std::env::var("GOD66_SEED")
        .map(|v| v.parse().unwrap())
        .unwrap_or(4301);
    let (lab, source) = Lab::new("triples", seed);
    let t = source.world.now;
    let id = std::iter::once(2)
        .chain(source.world.residents.keys().copied())
        .find(|i| {
            let r = &source.world.residents[i];
            r.age(t) >= 18 && r.profession.is_some() && r.wage_minor > 0
        })
        .expect("adult paid worker");
    let me = &source.world.residents[&id];
    // Extra diagnostic, never submitted to the API: the same one-field Edit
    // diary entry and touch counter, *without changing the base skill*. This is
    // not the negative control above (the API must reject an equal value).
    // MockMind keys its RNG on the entire reflection, including the diary.
    let (journal_file, diagnostic) = lab.copy(&source, "diary-only");
    let same = GodOp::Edit {
        changes: [("skill".into(), json!(me.skill))].into(),
    };
    diagnostic
        .store
        .append(
            t,
            &Event::God {
                targets: vec![id],
                ops: vec![same],
                note: String::new(),
            },
        )
        .unwrap();
    drop(diagnostic);
    let mut journal = Sim::open(&journal_file, pack(), brain()).unwrap();
    let mut check = journal.world.residents[&id].clone();
    assert_eq!(check.life.god_touches, me.life.god_touches + 1);
    assert_eq!(check.diary.len(), me.diary.len() + 1);
    check.life.god_touches = me.life.god_touches;
    check.diary = me.diary.clone();
    assert_eq!(json!(check), json!(me));
    let mut placebo = vec![];
    for day in [1, 7, 30] {
        journal.run_until(t.plus_days(day)).unwrap();
        placebo.push(decisions(&journal.store.load_events().unwrap(), id));
    }
    let next_district = source
        .pack
        .migration
        .cities
        .iter()
        .find(|c| c.id == me.city)
        .unwrap()
        .districts
        .iter()
        .find(|d| *d != &me.district)
        .unwrap();
    let schedule = if value(&source, id, "schedule") == "part_time" {
        "full_time"
    } else {
        "part_time"
    };
    for (key, new) in [
        ("skill", json!(90)),
        (
            "extraversion",
            json!(if me.traits.extraversion > 0.5 { 0 } else { 1 }),
        ),
        (
            "portrait.goals.short_term",
            json!(["Найти время на кружок керамики"]),
        ),
        (
            "portrait.memories",
            json!(["Вчера из мастерской принесли зелёную чашку"]),
        ),
        ("schedule", json!(schedule)),
        ("district", json!(next_district)),
        ("cash", json!(0)),
    ] {
        let old = value(&source, id, key);
        let mut control = vec![];
        for variant in ["none", "repeat", "edit"] {
            let (file, mut s) = lab.copy(&source, &format!("{key}-{variant}"));
            let seq = s.store.last_seq().unwrap();
            match variant {
                "repeat" => {
                    let err = edit(&mut s, id, key, old.clone()).unwrap_err();
                    assert!(err.to_string().contains("уже установлено"), "{key}: {err}");
                    assert_eq!(seq, s.store.last_seq().unwrap());
                    assert_eq!(source.world.digest(), s.world.digest());
                }
                "edit" => {
                    edit(&mut s, id, key, new.clone()).unwrap();
                    assert_eq!(seq + 1, s.store.last_seq().unwrap());
                    let actual = value(&s, id, key);
                    assert!(
                        actual == new || actual.is_number() && actual.as_f64() == new.as_f64(),
                        "{key}: {actual} expected {new}"
                    );
                }
                _ => {}
            }
            for (idx, day) in [1, 7, 30].into_iter().enumerate() {
                s.run_until(t.plus_days(day)).unwrap();
                let events = s.store.load_events().unwrap();
                let digest = s.world.digest();
                if variant == "none" {
                    control.push((digest, events, value(&s, id, key)));
                } else {
                    let (hash, expected, snapshot) = &control[idx];
                    if variant == "repeat" {
                        assert_eq!(&digest, hash);
                        assert!(
                            &events == expected,
                            "{key} day {day} negative control differs"
                        );
                    } else {
                        let (a, ta, failed_a, reflect_a) = decisions(expected, id);
                        let (b, tb, failed_b, reflect_b) = decisions(&events, id);
                        let first = (0..a.len().max(b.len())).find(|i| a.get(*i) != b.get(*i));
                        println!(
                            "TRACE {}",
                            json!({
                                "seed":seed,"id":id,"field":key,"day":day,"input":[old,new],
                                "values":[snapshot,value(&s,id,key)],"choices":[a.len(),b.len()],
                                "reflections":[reflect_a,reflect_b],"refused":[failed_a,failed_b],
                                "choice_diff":first.map(|i|json!([ta.get(i),tb.get(i)])),
                                "source":seq+1,
                                "exact_primitive_changed":!primitives(expected,id).eq(primitives(&events,id)),
                                "diary_only_changed_choice":placebo[idx].0!=a,
                                "different_from_diary_only":placebo[idx].0!=b,
                                "diary_only_first":placebo[idx].1.first()
                            })
                        );
                    }
                }
            }
            let digest = s.world.digest();
            drop(s);
            let restored = Sim::open(&file, pack(), brain()).unwrap();
            assert_eq!(digest, restored.world.digest());
            assert_eq!(source.store.last_seq().unwrap(), seq);
        }
    }
}

#[test]
fn employer_delay_and_rollback() {
    let (lab, source) = Lab::new("contract", 4301);
    let t = source.world.now;
    let r = &source.world.residents[&2];
    // Create only the starting contract as a fixture. Actual future settlements
    // must come from the engine, never a fabricated Payday or mocked API.
    let contract = Event::Effects {
        id: 3,
        cause: "Условие опыта".into(),
        effects: vec![
            (
                3,
                Delta::FoundBusiness {
                    id: 66,
                    name: "Тихий двор".into(),
                    archetype: "bakery".into(),
                    pitch: String::new(),
                    fit: 0.6,
                    capital_minor: 30_000_000,
                    city: r.city.clone(),
                    district: r.district.clone(),
                    target_staff: 1,
                    wage_minor: 2_000_000,
                },
            ),
            (
                2,
                Delta::Employ {
                    business: 66,
                    wage_minor: 2_000_000,
                },
            ),
        ],
    };
    source.store.append(t, &contract).unwrap();
    drop(source);
    let source = Sim::open(&lab.0.join("origin.db"), pack(), brain()).unwrap();
    let backup = source.world.digest();
    for (label, target) in [
        ("none", 2_000_000),
        ("repeat", 2_000_000),
        ("edit", 3_000_000),
    ] {
        let (path, mut s) = lab.copy(&source, label);
        if label != "none" {
            let result = edit(&mut s, 2, "wage", json!(target / 100));
            assert_eq!(result.is_ok(), label == "edit");
        }
        let me = &s.world.residents[&2];
        assert_eq!(me.employer, Some(66));
        assert_eq!(me.wage_minor, target);
        assert_eq!(s.world.businesses[&66].employees[&2], target);
        for day in [1, 7, 30, 32] {
            s.run_until(t.plus_days(day)).unwrap();
            let events = s.store.load_events().unwrap();
            let mut salary = vec![];
            for (idx, (_, event)) in events.iter().enumerate() {
                match event {
                    Event::Payday { id: 2, .. } => panic!("unexpected second payer"),
                    Event::BusinessMonthly { id: 66, wages, .. } => {
                        for (who, amount) in wages {
                            if *who == 2 {
                                salary.push((idx + 1, *amount));
                            }
                        }
                    }
                    _ => {}
                }
            }
            println!("contract {label} d={day} transfers={salary:?}");
            assert_eq!(salary.len(), usize::from(day == 32));
            assert_eq!(
                salary.iter().map(|(_, v)| *v).sum::<i64>(),
                s.world.residents[&2].life.earned_wages
            );
        }
        let digest = s.world.digest();
        drop(s);
        assert_eq!(
            digest,
            Sim::open(&path, pack(), brain()).unwrap().world.digest()
        );
        let restored = Sim::open(&lab.0.join("origin.db"), pack(), brain()).unwrap();
        assert_eq!(restored.world.digest(), backup);
        assert_eq!(restored.world.residents[&2].wage_minor, 2_000_000);
    }
}

#[test]
fn effective_is_bounded_but_practice_is_a_separate_measurement() {
    let (_lab, mut s) = Lab::new("bounds", 4301);
    let topic = life::field(&s.world.residents[&2]).to_owned();
    edit(&mut s, 2, "skill", json!(90)).unwrap();
    assert_eq!(value(&s, 2, "effective"), json!(90.));
    let practice = format!("practice.{topic}");
    assert_eq!(value(&s, 2, &practice), json!(0.));
    edit(&mut s, 2, &practice, json!(50)).unwrap();
    assert!((value(&s, 2, "effective").as_f64().unwrap() - 93.04).abs() < 0.001);
    edit(&mut s, 2, "skill", json!(100)).unwrap();
    assert_eq!(value(&s, 2, "effective"), json!(100.));
    edit(&mut s, 2, &practice, json!(80)).unwrap();
    assert_eq!(value(&s, 2, "effective"), json!(100.));
    edit(&mut s, 2, &format!("error.{topic}"), json!(10)).unwrap();
    assert_eq!(value(&s, 2, "effective"), json!(93.));
    let before = s.store.last_seq().unwrap();
    assert!(edit(&mut s, 2, "effective", json!(99)).is_err());
    assert!(edit(&mut s, 2, "skill", json!(101)).is_err());
    assert_eq!(before, s.store.last_seq().unwrap());
}

#[test]
fn weighted_habits_exist_before_first_session_without_forging_experience() {
    let (lab, mut s) = Lab::new("habits", 4301);
    let actor = 2;
    let fields = s.world.editor_fields(&s.pack, &[actor]).unwrap();
    let habits = fields
        .iter()
        .filter(|f| f.key.starts_with("habit."))
        .collect::<Vec<_>>();
    assert_eq!(habits.len(), 15);
    assert!(habits.iter().all(|f| f.value == json!(0.)));
    assert_eq!(value(&s, actor, "practice_ceiling"), json!(40.));
    assert_eq!(value(&s, actor, "practice_cases"), 0);
    for (key, v) in [
        ("habit.practice", json!(0)),
        ("habit.practice", json!(1.1)),
        ("habit.undefined", json!(0.8)),
        ("practice_ceiling", json!(95)),
        ("practice_cases", json!(100)),
        ("personal.history", json!([])),
        ("personal.pending", json!("practice")),
    ] {
        assert!(edit(&mut s, actor, key, v).is_err(), "{key}");
    }
    let values = habits
        .iter()
        .map(|field| (field.key.clone(), json!(0.1)))
        .collect();
    s.god(vec![actor], vec![GodOp::Edit { changes: values }], "")
        .unwrap();
    let seq = s.store.last_seq().unwrap();
    let p = &s.world.paths[&actor];
    assert!(p.skills.is_empty() && p.history.is_empty() && p.last_session.is_none());
    assert_eq!(p.habits.len(), 15);
    assert!(p.habits.values().all(|v| *v == 0.1));
    assert!(edit(&mut s, actor, "habit.practice", json!(0.1)).is_err());
    assert!(
        s.god(
            vec![actor, 1],
            vec![GodOp::Edit {
                changes: [("habit.practice".into(), json!(0.9))].into()
            }],
            ""
        )
        .is_err()
    );
    assert_eq!(s.store.last_seq().unwrap(), seq);
    let digest = s.world.digest();
    drop(s);
    let restored = Sim::open(&lab.0.join("origin.db"), pack(), brain()).unwrap();
    assert_eq!(restored.world.digest(), digest);
    assert_eq!(restored.world.paths[&actor].habits.len(), 15);
}

#[test]
fn equality_uses_storage_precision_without_rounding_money_or_conflating_null() {
    let (_lab, mut s) = Lab::new("same", 4301);
    assert!(value(&s, 2, "portrait.mind.intelligence").is_null());
    edit(&mut s, 2, "portrait.mind.intelligence", json!(0)).unwrap();
    assert_eq!(value(&s, 2, "portrait.mind.intelligence"), json!(0.));
    edit(&mut s, 2, "openness", json!(0.1)).unwrap();
    let seq = s.store.last_seq().unwrap();
    assert!(edit(&mut s, 2, "openness", json!(0.1000000001)).is_err());
    assert_eq!(seq, s.store.last_seq().unwrap());
    edit(&mut s, 2, "openness", json!(0.100001)).unwrap();
    edit(&mut s, 2, "cash", json!(2000000.10)).unwrap();
    edit(&mut s, 2, "cash", json!(2000000.11)).unwrap();
    assert_eq!(s.world.residents[&2].cash_minor, 200000011);
}

#[test]
fn blocked_slot_is_not_a_zero_gain_and_a_success_can_hit_the_practice_cap() {
    let (lab, source) = Lab::new("slots", 4301);
    let t = source.world.now;
    let id = 2;
    let topic = life::field(&source.world.residents[&id]).to_owned();
    let practice = Choice {
        activity: "practice".into(),
        subject: topic.clone(),
        ..Default::default()
    };
    let (_, mut busy) = lab.copy(&source, "busy");
    let walk = Choice {
        activity: "walk".into(),
        ..Default::default()
    };
    assert!(
        busy.act_now(id, "Прогулка", vec![walk.primitive()], t.plus_minutes(5))
            .unwrap()[0]
            .ok
    );
    let actions = busy
        .act_now(
            id,
            "Попробовать практику",
            vec![practice.primitive()],
            t.plus_minutes(100),
        )
        .unwrap();
    let a = &actions[0];
    assert!(!a.ok);
    assert_eq!(a.minutes, 0);
    assert!(!a.effects.iter().any(
        |(_, d)| matches!(d,Delta::Life{record} if matches!(record.as_ref(),Change::Session{..}))
    ));
    println!(
        "busy #{} ok={} minutes={} note={}",
        busy.store.last_seq().unwrap(),
        a.ok,
        a.minutes,
        a.note
    );
    // Deliberately controlled act_now slots, NOT autonomous choices. Compare
    // identical clocks on two forks. Keep the surprising over-cap case visible.
    let (_, mut base) = lab.copy(&source, "base");
    let (_, mut above) = lab.copy(&source, "above");
    edit(&mut base, id, "skill", json!(90)).unwrap();
    edit(&mut above, id, &format!("practice.{topic}"), json!(90)).unwrap();
    let (mut grows, mut capped) = (false, false);
    for day in 0..14 {
        for (label, sim) in [("base", &mut base), ("above", &mut above)] {
            let at = t.plus_days(day).plus_minutes(240);
            let a = sim
                .act_now(id, "Проверка", vec![practice.primitive()], at)
                .unwrap();
            assert!(a[0].ok);
            let skill = &sim.world.paths[&id].skills[&topic];
            if label == "base" && !grows && skill.practice > 0. {
                println!(
                    "general 90: #{} d={day} practice={} {}",
                    sim.store.last_seq().unwrap(),
                    skill.practice,
                    a[0].note
                );
                grows = true;
            }
            if label == "above" && !capped && skill.practice <= 40. {
                println!(
                    "practice 90: #{} d={day} practice={} {}",
                    sim.store.last_seq().unwrap(),
                    skill.practice,
                    a[0].note
                );
                capped = true;
            }
        }
        if grows && capped {
            break;
        }
    }
    assert!(grows);
    // Detect a change in this engine limitation rather than silently republish
    // the old conclusion. A future formula change needs a new protocol.
    assert!(capped);
}
