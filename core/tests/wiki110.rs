// Real R6 event journal, not a replacement wiki persistence layer.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    wiki::{Access, Action, Citation, Kind, Outcome, Reason, Request, Source, Target},
};
use rusqlite::Connection;
use serde_json::{Value, json};
use std::path::{Path, PathBuf};
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
struct Game(PathBuf);
impl Game {
    fn start(test: &str) -> (Self, Sim) {
        let dir = std::env::temp_dir().join(format!("wiki110-{}-{test}", std::process::id()));
        std::fs::create_dir(&dir).unwrap();
        let db = dir.join("world.db");
        let sim = Sim::create(&db, pack(), 11001, 24, brain()).unwrap();
        (Game(db), sim)
    }
    fn saved(&self) -> Sim {
        Sim::open_saved(&self.0, pack(), brain()).unwrap()
    }
}
impl Drop for Game {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(self.0.parent().unwrap());
    }
}
fn god(actor: u32) -> Access<'static> {
    Access::God {
        world_id: "trial",
        actor,
    }
}
fn request(s: &Sim, actor: u32, action: Action) -> Request {
    Request {
        world_id: "trial".into(),
        actor,
        request_id: format!("r{}", s.world.journal_revision),
        expected_minute: s.world.now.0,
        expected_revision: s.world.journal_revision,
        action,
    }
}
fn act(s: &mut Sim, actor: u32, action: Action) -> Outcome {
    let r = request(s, actor, action);
    s.wiki_command(god(actor), r).unwrap()
}
fn yes(s: &mut Sim, actor: u32, action: Action) -> i64 {
    let out = act(s, actor, action);
    assert_eq!(out.reason, Reason::Applied);
    assert_eq!((out.amount_minor, out.cost_minutes), (0, 0));
    assert_eq!(out.event_refs, vec![s.world.journal_revision]);
    out.event_refs[0]
}
fn view(s: &Sim, a: Access, id: Option<i64>) -> Value {
    s.wiki_view(a, id, None, None).unwrap()
}
fn people(s: &Sim) -> Vec<u32> {
    view(s, Access::Observe("trial"), None)["people"]
        .as_array()
        .unwrap()
        .iter()
        .map(|r| r["id"].as_u64().unwrap() as u32)
        .collect()
}
fn dispatch(s: &mut Sim, a: u32, text: &str, from: Option<Source>) -> Source {
    let id = yes(
        s,
        a,
        Action::Dispatch {
            text: text.into(),
            from,
        },
    );
    Source {
        kind: Kind::Dispatch,
        id,
        version: 1,
        site_id: None,
    }
}
fn cite(source: Source) -> Citation {
    Citation {
        source,
        against: false,
    }
}
fn write(target: Option<Target>, body: &str, sources: &[Source]) -> Action {
    Action::Write {
        target,
        title: "Открытие двора".into(),
        body: body.into(),
        reason: "Проверка расписания".into(),
        citations: sources.iter().copied().map(cite).collect(),
    }
}

#[test]
fn two_retellings_one_root_dispute_correction_and_late_reader() {
    let (db, mut s) = Game::start("study");
    let [author, b, c, d, reader, late, absent, ..] = people(&s)[..] else {
        panic!()
    };
    let original = dispatch(&mut s, author, "Откроют в пятницу", None);
    let mut echoes = vec![];
    for a in [b, c] {
        assert_eq!(
            act(
                &mut s,
                a,
                Action::Dispatch {
                    text: "Пятница".into(),
                    from: Some(original)
                }
            )
            .reason,
            Reason::Unread
        );
        yes(&mut s, a, Action::Inspect { source: original });
        let src = dispatch(&mut s, a, "В пятницу", Some(original));
        yes(&mut s, author, Action::Inspect { source: src });
        echoes.push(src);
    }
    let id = yes(&mut s, author, write(None, "Пятница", &echoes));
    let target = Target { id, version: 1 };
    let public = view(&s, Access::Observe("trial"), Some(id));
    assert!(public.get("notebook").is_none());
    assert_eq!(public["page"]["versions"][0]["roots"], 1);
    assert_eq!(public["page"]["sources"].as_array().unwrap().len(), 2);
    yes(&mut s, reader, Action::Read { target });
    let correction = dispatch(&mut s, d, "Нет, перенос на субботу", None);
    yes(&mut s, d, Action::Read { target });
    yes(
        &mut s,
        d,
        Action::Talk {
            target,
            text: "Предъявляю новый график".into(),
            citation: Citation {
                source: correction,
                against: true,
            },
        },
    );
    assert_eq!(
        view(&s, god(reader), Some(id))["notebook"]["read"][0]["disputed"],
        false
    );
    yes(&mut s, reader, Action::Read { target });
    assert_eq!(
        view(&s, god(reader), None)["notebook"]["read"][0]["disputed"],
        true
    );
    yes(&mut s, d, write(Some(target), "Суббота", &[correction]));
    let next = Target { id, version: 2 };
    assert_eq!(
        view(&s, god(reader), None)["notebook"]["read"][0]["target"]["version"],
        1
    );
    yes(&mut s, late, Action::Read { target: next });
    assert_eq!(
        view(&s, god(late), None)["notebook"]["read"][0]["prior_version"],
        Value::Null
    );
    yes(&mut s, reader, Action::Read { target: next });
    let known = view(&s, god(reader), Some(id));
    assert_eq!(known["notebook"]["read"][0]["view_changed"], true);
    assert_eq!(known["notebook"]["read"][0]["disputed"], false);
    assert_eq!(known["notebook"]["known"], json!([])); // not an automatic inspection
    assert_eq!(view(&s, god(absent), None)["notebook"]["read"], json!([]));
    assert_eq!(
        act(
            &mut s,
            reader,
            Action::Revert {
                target: next,
                restore: 1,
                reason: "test".into()
            }
        )
        .reason,
        Reason::Unread
    );
    yes(&mut s, author, Action::Read { target: next });
    yes(
        &mut s,
        author,
        Action::Revert {
            target: next,
            restore: 1,
            reason: "Сверить дату".into(),
        },
    );
    let now = view(&s, god(reader), Some(id));
    assert_eq!(now["page"]["versions"][2]["edition"]["restored"], 1);
    assert_eq!(now["page"]["comments"][0]["target"]["version"], 1);
    let digest = s.world.digest();
    drop(s);
    let mut s = db.saved();
    assert_eq!(s.world.digest(), digest);
    assert_eq!(view(&s, god(reader), Some(id)), now);
    let current = Target { id, version: 3 };
    assert!(!act(&mut s, b, Action::Close { target: current }).accepted);
    yes(&mut s, author, Action::Close { target: current });
    assert!(
        !view(&s, god(reader), Some(id))
            .to_string()
            .contains("Открытие двора")
    );
    assert!(view(&db.saved(), Access::Observe("trial"), Some(id))["page"].is_null());
}

#[test]
fn no_free_sources_false_links_stale_versions_or_implicit_commands() {
    let (_db, mut s) = Game::start("validation");
    let [a, b, ..] = people(&s)[..] else { panic!() };
    let first = dispatch(&mut s, a, "Афиша", None);
    assert_eq!(
        act(&mut s, a, write(None, "Мнение", &[])).reason,
        Reason::NoSource
    );
    assert_eq!(
        act(&mut s, b, write(None, "Мнение", &[first])).reason,
        Reason::Unread
    );
    assert!(!act(&mut s, a, write(None, "Дубль", &[first, first])).accepted);
    for source in [
        Source {
            version: 2,
            ..first
        },
        Source {
            id: first.id + 1,
            ..first
        },
        Source {
            kind: Kind::Document,
            ..first
        },
        Source {
            kind: Kind::Page,
            ..first
        },
    ] {
        assert_eq!(
            act(&mut s, a, Action::Inspect { source }).reason,
            Reason::NoSource
        );
    }
    let r = request(&s, a, write(None, "Мнение", &[first]));
    let before = s.world.digest();
    for access in [
        Access::Disabled,
        Access::Observe("trial"),
        god(b),
        Access::God {
            world_id: "twin",
            actor: a,
        },
    ] {
        assert!(!s.wiki_command(access, r.clone()).unwrap().accepted);
    }
    let mut old = r.clone();
    old.expected_minute += 1;
    assert_eq!(s.wiki_command(god(a), old).unwrap().reason, Reason::Stale);
    assert_eq!(s.world.digest(), before);
    let id = s.wiki_command(god(a), r.clone()).unwrap().event_refs[0];
    let after = s.world.digest();
    assert_eq!(
        s.wiki_command(god(a), r.clone()).unwrap().reason,
        Reason::Replayed
    );
    let changed = Request {
        action: write(None, "Не тот текст", &[first]),
        ..r
    };
    assert_eq!(
        s.wiki_command(god(a), changed).unwrap().reason,
        Reason::Conflict
    );
    assert!(
        !act(
            &mut s,
            b,
            Action::Read {
                target: Target { id, version: 2 }
            }
        )
        .accepted
    );
    assert_eq!(s.world.digest(), after);
}

#[test]
fn withdrawal_hides_descendants_and_fails_closed_for_stale_handle() {
    let (db, mut s) = Game::start("revocation");
    let [a, b, ..] = people(&s)[..] else { panic!() };
    let first = dispatch(&mut s, a, "Закрытый источник", None);
    yes(&mut s, b, Action::Inspect { source: first });
    let second = dispatch(&mut s, b, "Наследник", Some(first));
    let id = yes(&mut s, b, write(None, "Новая запись", &[second]));
    let mut stale = db.saved();
    yes(&mut s, a, Action::Withdraw { source: first });
    assert!(
        stale
            .wiki_view(god(b), Some(id), Some(second), None)
            .is_err()
    );
    assert!(
        stale
            .wiki_command(god(b), request(&stale, b, write(None, "новое", &[second])))
            .is_err()
    );
    let v = view(&db.saved(), god(b), Some(id));
    assert_eq!(v["pages"], json!([]));
    assert_eq!(v["notebook"]["known"], json!([]));
    assert!(!v.to_string().contains("Наследник"));
    assert_eq!(
        act(&mut s, b, write(None, "Дубль", &[second])).reason,
        Reason::NoSource
    );
}

#[test]
fn aborted_transaction_receipt_and_tampered_replay() {
    let (db, mut s) = Game::start("aborted");
    let a = people(&s)[0];
    let conn = Connection::open(&db.0).unwrap();
    conn.execute_batch("CREATE TRIGGER interrupted BEFORE INSERT ON events WHEN NEW.kind='wiki' BEGIN SELECT RAISE(ABORT,'test'); END").unwrap();
    let r = request(
        &s,
        a,
        Action::Dispatch {
            text: "Репетиция".into(),
            from: None,
        },
    );
    let before = s.world.digest();
    assert!(s.wiki_command(god(a), r.clone()).is_err());
    assert_eq!(before, s.world.digest());
    assert_eq!(before, db.saved().world.digest());
    conn.execute_batch("DROP TRIGGER interrupted").unwrap();
    assert_eq!(
        s.wiki_command(god(a), r.clone()).unwrap().reason,
        Reason::Applied
    );
    drop(s);
    assert_eq!(
        db.saved().wiki_command(god(a), r).unwrap().reason,
        Reason::Replayed
    );
    conn.execute("UPDATE events SET payload=json_set(payload,'$.record.request.expected_revision',0) WHERE kind='wiki'",[]).unwrap();
    assert!(Sim::open_saved(&db.0, pack(), brain()).is_err());
    assert!(Sim::open(&db.0, pack(), brain()).is_err());
}

#[test]
fn swapping_one_valid_known_link_for_another_is_detected() {
    let (db, mut s) = Game::start("substitution");
    let author = people(&s)[0];
    let a = dispatch(&mut s, author, "Первый", None);
    let b = dispatch(&mut s, author, "Второй", None);
    let article = yes(&mut s, author, write(None, "Выбор автора", &[a]));
    drop(s);
    let conn = Connection::open(&db.0).unwrap();
    conn.execute("UPDATE events SET payload=json_set(payload,'$.record.request.action.citations[0].source.id',?1) WHERE seq=?2",[b.id,article]).unwrap();
    assert!(Sim::open_saved(&db.0, pack(), brain()).is_err());
}

#[test]
fn descendant_of_hidden_record_can_still_be_withdrawn_by_its_author() {
    let (_db, mut s) = Game::start("revoke_child");
    let [a, b, ..] = people(&s)[..] else { panic!() };
    let root = dispatch(&mut s, a, "Справка", None);
    yes(&mut s, b, Action::Inspect { source: root });
    let echo = dispatch(&mut s, b, "Пересказ", Some(root));
    yes(&mut s, a, Action::Withdraw { source: root });
    assert_eq!(
        act(&mut s, a, Action::Withdraw { source: echo }).reason,
        Reason::Unavailable
    );
    yes(&mut s, b, Action::Withdraw { source: echo });
    assert_eq!(
        act(&mut s, b, Action::Withdraw { source: echo }).reason,
        Reason::Unavailable
    );
}

#[test]
fn public_post_survives_feed_eviction_but_future_text_is_not_a_source() {
    use aiworld_core::model::Primitive;
    let (db, mut s) = Game::start("posts");
    let [a, b, ..] = people(&s)[..] else { panic!() };
    let now = s.world.now;
    let post = |text: &str| Primitive::Post {
        text: text.into(),
        topic: "Кружок".into(),
    };
    assert!(
        s.act_now(a, "Объявить", vec![post("Принесите книги")], now)
            .unwrap()[0]
            .ok
    );
    let first = Source {
        kind: Kind::Post,
        id: i64::from(s.world.posts.last().unwrap().id),
        version: 1,
        site_id: None,
    };
    assert_eq!(
        act(&mut s, b, write(None, "Встреча", &[first])).reason,
        Reason::Unread
    );
    yes(&mut s, b, Action::Inspect { source: first });
    let article = yes(&mut s, b, write(None, "Встреча", &[first]));
    // R6 allows a scheduled ActionResolved beyond the visible date. Force
    // exactly one feed-window turnover without advancing the simulated clock.
    for day in 1..=401 {
        let at = now.plus_days(day);
        assert!(
            s.act_now(a, "Афиша", vec![post("Ещё не видно")], at)
                .unwrap()[0]
                .ok
        );
    }
    assert!(s.world.posts.iter().all(|p| i64::from(p.id) != first.id));
    let future = Source {
        id: i64::from(s.world.posts.last().unwrap().id),
        ..first
    };
    assert_eq!(
        act(&mut s, b, Action::Inspect { source: future }).reason,
        Reason::NoSource
    );
    let reopened = db.saved();
    let result = view(&reopened, Access::Observe("trial"), Some(article));
    assert_eq!(result["page"]["sources"][0]["text"], "Принесите книги");
    assert!(!result.to_string().contains("Ещё не видно"));
}
