use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    press::{Access, Action, Action::*, Receipt, Request, Snapshot, Source},
    sim::Sim,
};
use rusqlite::Connection;
use serde_json::{Value, json};
use std::path::{Path, PathBuf};
const WORLD: &str = "world-111";
fn access(actor: Option<u32>) -> Access<'static> {
    Access::Enabled {
        world_id: WORLD,
        actor,
    }
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
struct Case {
    db: PathBuf,
    sim: Sim,
    hero: u32,
    writer: u32,
    reviewer: u32,
    other: u32,
    source: Source,
}
impl Case {
    fn new(name: &str) -> Self {
        let nonce = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let dir =
            std::env::temp_dir().join(format!("press111-{}-{name}-{nonce}", std::process::id()));
        std::fs::create_dir(&dir).unwrap();
        let db = dir.join("test.db");
        let mut sim = Sim::create(&db, pack(), 111001, 16, brain()).unwrap();
        let now = sim.world.now;
        let mut ids: Vec<u32> = sim
            .world
            .residents
            .values()
            .filter(|r| r.age(now) >= 18)
            .map(|r| r.id)
            .collect();
        ids.sort_by_key(|id| sim.world.residents[id].cash_minor);
        let hero = ids.pop().unwrap();
        let a = sim
            .act_now(
                hero,
                "Открыть мастерскую",
                vec![Primitive::StartBusiness {
                    name: "Мастерская".into(),
                    archetype: "consulting".into(),
                    pitch: "Ремонт".into(),
                    capital_uah: 5500.,
                }],
                now,
            )
            .unwrap();
        assert!(a[0].ok, "{}", a[0].note);
        let source = sim.press_snapshot(access(None), None).unwrap().groups[0].source;
        Self {
            db,
            sim,
            hero,
            writer: ids[0],
            reviewer: ids[1],
            other: ids[2],
            source,
        }
    }
    fn reopen(&mut self) {
        self.sim = Sim::open_saved(&self.db, pack(), brain()).unwrap();
    }
    fn snap(&self) -> Snapshot {
        self.sim.press_snapshot(access(None), None).unwrap()
    }
    fn req(&self, actor: u32, action: Action) -> Request {
        let s = self.snap();
        Request {
            world_id: WORLD.into(),
            request_id: format!("cmd-{}", s.revision),
            actor,
            expected_revision: s.revision,
            expected_minute: s.now_minutes,
            action,
        }
    }
    fn send(&mut self, actor: u32, action: Action) -> anyhow::Result<Receipt> {
        let r = self.req(actor, action);
        self.sim.press_command(access(Some(actor)), r)
    }
    fn ok(&mut self, actor: u32, action: Action) -> i64 {
        let receipt = self.send(actor, action).unwrap();
        assert_eq!(receipt.reason, "applied");
        receipt.event_refs[0]
    }
    fn collect(&mut self) -> (i64, i64) {
        let outlet = self.ok(
            self.writer,
            Open {
                name: "Среда".into(),
                reviewer: self.reviewer,
            },
        );
        let article = self.ok(
            self.writer,
            Gather {
                outlet,
                source: self.source,
                notes: "secret_notes".into(),
            },
        );
        self.ok(
            self.writer,
            Ask {
                article,
                question: "secret_question".into(),
            },
        );
        (outlet, article)
    }
    fn draft(&mut self, quote: bool) -> (i64, i64, i64) {
        let (outlet, article) = self.collect();
        self.ok(
            self.hero,
            Respond {
                article,
                public_quote: quote.then(|| "quote_visible".into()),
            },
        );
        let draft_seq = self.ok(self.writer, edit(article));
        (outlet, article, draft_seq)
    }
    fn release(&mut self) -> (i64, i64, Request) {
        let (outlet, article, draft_seq) = self.draft(true);
        self.ok(
            self.reviewer,
            Review {
                article,
                draft_seq,
                approve: true,
            },
        );
        let r = self.req(self.writer, Publish { article, draft_seq });
        let rec = self
            .sim
            .press_command(access(Some(self.writer)), r.clone())
            .unwrap();
        assert_eq!((rec.cost_minutes, rec.amount_minor), (25, 0));
        (outlet, article, r)
    }
}
impl Drop for Case {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(self.db.parent().unwrap());
    }
}
fn edit(article: i64) -> Action {
    Edit {
        article,
        title: "Первая версия".into(),
        copy: "Мнение, не факт".into(),
        correction: None,
    }
}

#[test]
fn refusal_is_not_a_quote_and_notes_stay_private() {
    let mut c = Case::new("decline");
    let (_, article) = c.collect();
    assert!(c.send(c.writer, edit(article)).is_err());
    assert!(
        c.send(
            c.other,
            Respond {
                article,
                public_quote: Some("fake".into())
            }
        )
        .is_err()
    );
    let question =
        serde_json::to_string(&c.sim.press_snapshot(access(Some(c.hero)), None).unwrap()).unwrap();
    assert!(question.contains("secret_question") && !question.contains("secret_notes"));
    c.ok(
        c.hero,
        Respond {
            article,
            public_quote: None,
        },
    );
    assert!(
        c.send(
            c.hero,
            Respond {
                article,
                public_quote: Some("late".into())
            }
        )
        .is_err()
    );
    let draft_seq = c.ok(c.writer, edit(article));
    c.ok(
        c.reviewer,
        Review {
            article,
            draft_seq,
            approve: true,
        },
    );
    c.ok(c.writer, Publish { article, draft_seq });
    c.reopen();
    let s = c.snap();
    let entry = &s.groups[0].articles[0].current;
    assert!(entry.public_quote.is_none());
    assert_eq!(entry.comment_status, "declined");
    let public = serde_json::to_string(&s).unwrap();
    for word in [
        "secret_question",
        "secret_notes",
        "desk",
        "public_quote",
        "request_id",
        "reviewer",
        "owner",
    ] {
        assert!(!public.contains(word), "{word}");
    }
    assert_eq!(
        s,
        c.sim.press_snapshot(access(Some(c.other)), None).unwrap()
    );
}
#[test]
fn withdrawn_quote_cannot_resurface_via_an_old_link() {
    let mut c = Case::new("quote");
    let (_, article, _) = c.release();
    let old = c.snap().groups[0].articles[0].link(WORLD, c.source);
    assert!(c.sim.press_open(access(None), &old).unwrap().is_some());
    for i in 0..5 {
        let mut bad = old.clone();
        match i {
            0 => bad.source.seq += 1,
            1 => bad.source.firm += 1,
            2 => bad.world_id.push('2'),
            3 => bad.version += 1,
            _ => bad.published_seq += 1,
        }
        assert!(c.sim.press_open(access(None), &bad).unwrap().is_none());
    }
    assert!(c.send(c.other, Withdraw { article }).is_err());
    c.ok(c.hero, Withdraw { article });
    c.reopen();
    assert!(c.sim.press_open(access(None), &old).unwrap().is_none());
    assert!(c.snap().groups[0].articles.is_empty());
    assert!(c.send(c.writer, edit(article)).is_err());
}
#[test]
fn rejected_or_replaced_draft_requires_a_fresh_independent_review() {
    let mut c = Case::new("edit");
    let (_, article, draft_seq) = c.draft(false);
    assert!(
        c.send(
            c.writer,
            Review {
                article,
                draft_seq,
                approve: true
            }
        )
        .is_err()
    );
    c.ok(
        c.reviewer,
        Review {
            article,
            draft_seq,
            approve: false,
        },
    );
    assert!(c.send(c.writer, Publish { article, draft_seq }).is_err());
    let updated = c.ok(c.writer, edit(article));
    assert!(
        c.send(
            c.reviewer,
            Review {
                article,
                draft_seq,
                approve: true
            }
        )
        .is_err()
    );
    c.ok(
        c.reviewer,
        Review {
            article,
            draft_seq: updated,
            approve: true,
        },
    );
    c.ok(c.writer, Discard { article });
    assert!(
        c.send(
            c.writer,
            Publish {
                article,
                draft_seq: updated
            }
        )
        .is_err()
    );
    assert!(c.snap().groups[0].articles.is_empty());
}
#[test]
fn retry_of_committed_request_is_not_a_second_session() {
    let mut c = Case::new("retry");
    let (outlet, _, r) = c.release();
    let same = c.snap();
    c.reopen();
    let receipt = c
        .sim
        .press_command(access(Some(c.writer)), r.clone())
        .unwrap();
    assert_eq!((receipt.reason, receipt.cost_minutes), ("replayed", 0));
    assert_eq!(c.snap(), same);
    assert_eq!(
        c.sim.world.paths[&c.writer]
            .history
            .iter()
            .filter(|e| e.activity == "press")
            .count(),
        1
    );
    assert!(
        c.sim
            .press_command(
                access(Some(c.writer)),
                Request {
                    action: Close { outlet },
                    ..r.clone()
                }
            )
            .is_err()
    );
    assert!(
        c.sim
            .press_command(access(Some(c.other)), r.clone())
            .is_err()
    );
    assert!(c.sim.press_command(Access::Disabled, r).is_err());
    c.ok(c.writer, Close { outlet });
    assert!(c.snap().groups[0].articles.is_empty());
}
#[test]
fn no_source_by_headline_foreign_world_or_wrong_firm() {
    let mut c = Case::new("source");
    let outlet = c.ok(
        c.writer,
        Open {
            name: "Среда".into(),
            reviewer: c.reviewer,
        },
    );
    let mut req = c.req(
        c.writer,
        Gather {
            source: c.source,
            outlet,
            notes: "Факт".into(),
        },
    );
    req.world_id = "world-112".into();
    assert!(c.sim.press_command(access(Some(c.writer)), req).is_err());
    let mut other = c.source;
    other.firm += 1;
    for source in [other, Source { seq: 1, ..c.source }] {
        assert!(
            c.send(
                c.writer,
                Gather {
                    source,
                    outlet,
                    notes: "Мастерская".into()
                }
            )
            .is_err()
        );
    }
    assert!(
        c.send(
            c.other,
            Gather {
                source: c.source,
                outlet,
                notes: "Мастерская".into()
            }
        )
        .is_err()
    );
    c.ok(
        c.writer,
        Gather {
            source: c.source,
            outlet,
            notes: "Мастерская".into(),
        },
    );
    assert!(
        c.send(
            c.writer,
            Gather {
                source: c.source,
                outlet,
                notes: "Другая".into()
            }
        )
        .is_err()
    );
}
#[test]
fn retry_after_failed_sqlite_insert_has_no_ghost_receipt() {
    let mut c = Case::new("db");
    let conn = Connection::open(&c.db).unwrap();
    conn.execute_batch("CREATE TRIGGER failpress BEFORE INSERT ON events WHEN NEW.kind='press_v1' BEGIN SELECT RAISE(ABORT,'stop'); END;").unwrap();
    c.reopen();
    let before = c.snap();
    let req = c.req(
        c.writer,
        Open {
            name: "Новый".into(),
            reviewer: c.reviewer,
        },
    );
    assert!(
        c.sim
            .press_command(access(Some(c.writer)), req.clone())
            .is_err()
    );
    assert_eq!(before, c.snap());
    conn.execute_batch("DROP TRIGGER failpress;").unwrap();
    c.reopen();
    assert_eq!(
        c.sim
            .press_command(access(Some(c.writer)), req)
            .unwrap()
            .event_refs[0],
        before.revision + 1
    );
}
#[test]
fn stale_projection_cannot_read_or_write_after_another_editor() {
    let mut c = Case::new("stale");
    let mut other = Sim::open_saved(&c.db, pack(), brain()).unwrap();
    let r = c.req(
        c.writer,
        Open {
            name: "Старая редакция".into(),
            reviewer: c.reviewer,
        },
    );
    c.collect();
    assert!(other.press_snapshot(access(None), None).is_err());
    assert!(
        other
            .press_command(access(Some(c.writer)), r.clone())
            .is_err()
    );
    assert!(c.sim.press_command(access(Some(c.writer)), r).is_err());
}
#[test]
fn false_approval_in_saved_log_rejected() {
    let mut c = Case::new("bad");
    let (_, _, r) = c.release();
    let conn = Connection::open(&c.db).unwrap();
    let raw: String = conn
        .query_row(
            "SELECT payload FROM events WHERE seq=?",
            [r.expected_revision],
            |r| r.get(0),
        )
        .unwrap();
    let mut obj: Value = serde_json::from_str(&raw).unwrap();
    obj["record"]["request"]["actor"] = json!(c.writer);
    conn.execute(
        "UPDATE events SET payload=? WHERE seq=?",
        rusqlite::params![obj.to_string(), r.expected_revision],
    )
    .unwrap();
    assert!(Sim::open_saved(&c.db, pack(), brain()).is_err());
    assert!(Sim::open(&c.db, pack(), brain()).is_err());
}
#[test]
fn coverage_does_not_mint_or_relabel_digest_facts() {
    let mut c = Case::new("digest");
    let (_, article, _) = c.release();
    let s = c.snap();
    let mut d = json!({"world_id":WORLD,"seed":s.seed,"now_minutes":s.now_minutes,"cards":[]});
    assert!(c.sim.press_coverage(access(None), &d).unwrap().is_empty());
    d["cards"] = json!([{"kind":"firm","id":c.source.firm,"sources":[{"seq":c.source.seq.to_string(),"fact":"opened"}]}]);
    for i in 0..3 {
        let mut bad = d.clone();
        match i {
            0 => bad["cards"][0]["id"] = json!(99),
            1 => bad["cards"][0]["sources"][0]["seq"] = json!("1"),
            _ => bad["cards"][0]["sources"][0]["fact"] = json!("price"),
        }
        assert!(c.sim.press_coverage(access(None), &bad).unwrap().is_empty());
    }
    assert_eq!(c.sim.press_coverage(access(None), &d).unwrap().len(), 1);
    c.ok(c.writer, Withdraw { article });
    assert!(c.sim.press_coverage(access(None), &d).unwrap().is_empty());
    d["world_id"] = json!("another");
    assert!(c.sim.press_coverage(access(None), &d).is_err());
}
#[test]
fn same_day_revision_cannot_double_book_the_editor() {
    let mut c = Case::new("busy");
    let (_, article, _) = c.release();
    assert!(c.send(c.writer, edit(article)).is_err());
    let draft_seq = c.ok(
        c.writer,
        Edit {
            article,
            title: "Поправка".into(),
            copy: "Изменение".into(),
            correction: Some("Ошибка в первом тексте".into()),
        },
    );
    c.ok(
        c.reviewer,
        Review {
            article,
            draft_seq,
            approve: true,
        },
    );
    let before = c.snap();
    assert_eq!(
        c.send(c.writer, Publish { article, draft_seq })
            .unwrap_err()
            .to_string(),
        "busy"
    );
    assert_eq!(c.snap(), before);
    c.reopen();
    assert_eq!(c.snap(), before);
}

#[test]
fn changed_draft_invalidates_digest_and_external_rewrite_invalidates_view() {
    let mut c = Case::new("rewrite");
    let before = c.sim.world.digest();
    c.collect();
    let after = c.sim.world.digest();
    assert_ne!(after, before);
    c.reopen();
    assert_eq!(after, c.sim.world.digest());
    let conn = Connection::open(&c.db).unwrap();
    let rev = c.snap().revision;
    let r = c.req(
        c.writer,
        Open {
            name: "Другая".into(),
            reviewer: c.reviewer,
        },
    );
    assert_eq!(
        conn.execute(
            "UPDATE events SET payload=replace(payload,'secret_question','edited') WHERE seq=?",
            [rev]
        )
        .unwrap(),
        1
    );
    assert!(c.sim.press_snapshot(access(Some(c.writer)), None).is_err());
    assert!(c.sim.press_command(access(Some(c.writer)), r).is_err());
}

#[test]
fn reseeded_studio_keeps_real_journal_offset() {
    let mut c = Case::new("studio");
    let path = c.db.with_file_name("studio.db");
    let fork = c.db.with_file_name("fork.db");
    let sim = Sim::create_studio(&path, pack(), 11106, 4, brain()).unwrap();
    sim.store.meta_set("studio", "pending").unwrap();
    sim.fork(&fork, Some(11109)).unwrap();
    c.db = fork;
    c.reopen();
    let s = c.snap();
    assert!(
        c.send(
            c.writer,
            Open {
                name: "Ранний доступ".into(),
                reviewer: c.reviewer
            }
        )
        .is_err()
    );
    assert_eq!(s, c.snap());
    let founders = c
        .sim
        .world
        .residents
        .values()
        .map(|p| aiworld_core::studio::Founder::from_resident(p, c.sim.world.now))
        .collect();
    let rev = format!("{:016x}", c.sim.world.digest());
    c.sim.start_cast(founders, &rev).unwrap();
    let after = c.snap();
    assert_eq!(after.revision, 2 + 4 * 2);
    c.reopen();
    assert_eq!(after, c.snap());
}

#[test]
fn omission_is_not_a_refusal_and_out_of_schema_data_is_not_an_action() {
    for bad in [
        json!({"kind":"respond","article":2}),
        json!({"kind":"respond","article":2,"public_quote":null,"fake":true}),
        json!({"kind":"gather","outlet":1,"source":{"seq":2,"firm":4,"title":"fake"},"notes":"a"}),
        json!({"kind":"publish","article":2,"draft_seq":1,"approve":true}),
    ] {
        assert!(serde_json::from_value::<Action>(bad).is_err());
    }
    assert_eq!(
        serde_json::from_value::<Action>(json!({"kind":"respond","article":2,"public_quote":null}))
            .unwrap(),
        Respond {
            article: 2,
            public_quote: None
        }
    );
}

#[test]
fn link_to_a_corrected_article_does_not_silently_open_the_new_text() {
    let mut c = Case::new("late");
    let (_, article, _) = c.release();
    let before = c.snap();
    let old = before.groups[0].articles[0].link(WORLD, c.source);
    let deadline = c.sim.world.now.plus_days(1);
    c.sim.run_until(deadline).unwrap();
    c.reopen();
    let draft_seq = c.ok(
        c.writer,
        Edit {
            article,
            title: "Поправка".into(),
            copy: "Оценка пересмотрена".into(),
            correction: Some("Изменилась оценка".into()),
        },
    );
    assert!(c.sim.press_open(access(None), &old).unwrap().is_some());
    c.ok(
        c.reviewer,
        Review {
            article,
            draft_seq,
            approve: true,
        },
    );
    c.ok(c.writer, Publish { article, draft_seq });
    c.reopen();
    assert!(c.sim.press_open(access(None), &old).unwrap().is_none());
    let snapshot = c.snap();
    let row = &snapshot.groups[0].articles[0];
    assert_eq!(row.current.previous_seq, Some(old.published_seq));
    assert_eq!(row.current.version, 2);
    assert_eq!(
        c.sim
            .press_open(access(None), &row.link(WORLD, c.source))
            .unwrap()
            .as_ref(),
        Some(row)
    );
    let deadline = c.sim.world.now.plus_days(7);
    c.sim.run_until(deadline).unwrap();
    c.reopen();
    let week = c.sim.press_snapshot(access(None), Some(7)).unwrap();
    assert!(!week.groups.iter().any(|g| g.source == c.source));
    assert!(c.sim.press_snapshot(access(None), Some(0)).is_err());
}
