use super::*;
use rusqlite::Connection;
use std::{
    fs,
    path::PathBuf,
    sync::atomic::{AtomicUsize, Ordering},
};

struct Temp(PathBuf);
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(self.0.parent().unwrap());
    }
}
const S: &str = "test.world";
fn fresh() -> Result<(Temp, Sim, Vec<u32>)> {
    static NUM: AtomicUsize = AtomicUsize::new(0);
    let dir = std::env::temp_dir().join(format!(
        "builder102-{}-{}",
        std::process::id(),
        NUM.fetch_add(1, Ordering::SeqCst)
    ));
    fs::create_dir(&dir)?;
    let tmp = Temp(dir.join("game.db"));
    let s = Sim::create(&tmp.0, pack()?, 102009, 16, brain())?;
    let people = ids(&s);
    ensure!(people.len() >= 4);
    Ok((tmp, s, people))
}

#[test]
fn assigned_story_and_three_pinned_versions_survive_replay() -> Result<()> {
    let (db, mut s, _) = fresh()?;
    let trace = exercise(&mut s, S)?;
    assert_eq!(trace["wrong_release_abc"], json!([3, 0, 0]));
    assert_eq!(trace["overwrites_abc"], json!([1, 1, 0]));
    let digest = s.world.digest();
    drop(s);
    let s = open(&db.0)?;
    assert_eq!(s.world.digest(), digest);
    let id = trace["page_ids"][0].as_u64().unwrap();
    let start = s.world.journal_revision;
    for v in [1, 2, 3] {
        let k = key(S, id, v);
        assert_eq!(open_page(&s, &k)?.page.key, k);
    }
    assert_eq!(start, s.world.journal_revision);
    Ok(())
}
#[test]
fn no_write_as_observer_other_actor_other_world_or_while_disabled() -> Result<()> {
    let (_db, mut s, people) = fresh()?;
    let a = people[0];
    let cmd = request(&s, S, a, None, create(initial(a).remove(0)));
    let before = s.world.digest();
    for access in [
        access(S, None),
        access(S, Some(people[1])),
        access("copy", Some(a)),
        Access::Disabled,
    ] {
        assert!(!s.builder_command(access, cmd.clone())?.accepted);
    }
    assert!(s.read_builder(Access::Disabled, |_| ()).is_err());
    assert_eq!(before, s.world.digest());
    Ok(())
}
#[test]
fn bad_data_never_changes_a_page_or_creates_unsupported_mechanics() -> Result<()> {
    let (_db, mut s, people) = fresh()?;
    let a = people[0];
    let before = s.world.digest();
    for block in [
        Block::Product {
            title: "X".into(),
            amount_minor: -1,
        },
        Block::Gallery { images: vec![] },
        Block::Photo {
            image: Image {
                city: "unknown".into(),
                alt: "X".into(),
            },
        },
        Block::Photo {
            image: Image {
                city: "kyiv".into(),
                alt: " ".into(),
            },
        },
        Block::Schedule {
            title: "Set".into(),
            start_minute: i64::MAX,
            duration_minutes: 80,
        },
        Block::Contacts {
            resident_id: people[1],
        },
        Block::Document {
            title: "Name".into(),
            text: "x".repeat(8001),
        },
        Block::Text { text: " ".into() },
    ] {
        let c = Content {
            title: "Project".into(),
            blocks: vec![block],
        };
        let r = request(&s, S, a, None, create(c));
        assert_eq!(
            s.builder_command(access(S, Some(a)), r)?.reason,
            Reason::Invalid
        );
    }
    let c = Content {
        title: "Plan".into(),
        blocks: vec![Block::Text { text: "x".into() }; 25],
    };
    assert!(!c.valid(a));
    assert!(serde_json::from_str::<Block>(r#"{"kind":"form"}"#).is_err());
    assert!(serde_json::from_str::<Block>(r#"{"kind":"text","text":"x","option":0}"#).is_err());
    assert_eq!(before, s.world.digest());
    Ok(())
}
#[test]
fn registered_site_requires_live_registry_not_a_guessed_number() -> Result<()> {
    let (_db, mut s, people) = fresh()?;
    let a = people[0];
    let r = request(
        &s,
        S,
        a,
        None,
        Action::Create {
            site_id: Some(1),
            route: "/page".into(),
            content: initial(a).remove(0),
        },
    );
    assert_eq!(
        s.builder_command(access(S, Some(a)), r)?.reason,
        Reason::Unavailable
    );
    Ok(())
}
#[test]
fn retry_after_lost_reply_and_conflicting_reuse() -> Result<()> {
    let (db, mut s, people) = fresh()?;
    let a = people[0];
    let mut cmd = request(&s, S, a, None, create(initial(a).remove(0)));
    let receipt = s.builder_command(access(S, Some(a)), cmd.clone())?;
    drop(s);
    let mut s = open(&db.0)?;
    let outcome = s.builder_command(access(S, Some(a)), cmd.clone())?;
    assert_eq!(outcome.reason, Reason::Replayed);
    assert_eq!(outcome.revision, receipt.revision);
    assert_eq!(outcome.event_refs, receipt.event_refs);
    cmd.action = create(initial(a).remove(1));
    assert_eq!(
        s.builder_command(access(S, Some(a)), cmd)?.reason,
        Reason::Conflict
    );
    assert_eq!(journal(&s)?.1.len(), 1);
    Ok(())
}
#[test]
fn rollback_never_eats_draft_and_revocation_is_immediate() -> Result<()> {
    let (db, mut s, people) = fresh()?;
    let (a, b, c) = (people[0], people[1], people[2]);
    let id = perform(&mut s, S, a, None, create(initial(a).remove(0)))?;
    perform(&mut s, S, a, Some(id), Action::Publish)?;
    perform(
        &mut s,
        S,
        a,
        Some(id),
        Action::Collaborate {
            editor: b,
            allow: true,
        },
    )?;
    let save = Action::Save {
        content: initial(a).remove(1),
    };
    perform(&mut s, S, b, Some(id), save.clone())?;
    assert!(
        s.read_builder(access(S, Some(c)), |d| d.workspace(id))?
            .is_none()
    );
    assert!(
        s.read_builder(access(S, None), |d| d.workspace(id))?
            .is_none()
    );
    assert_ne!(open_page(&s, &key(S, id, 1))?.content, initial(a)[1]);
    for (actor, action, reason) in [
        (b, Action::Publish, Reason::Unavailable),
        (a, Action::Rollback { version: 1 }, Reason::Conflict),
    ] {
        let r = request(&s, S, actor, Some(id), action);
        assert_eq!(s.builder_command(access(S, Some(actor)), r)?.reason, reason)
    }
    perform(
        &mut s,
        S,
        a,
        Some(id),
        Action::Collaborate {
            editor: b,
            allow: false,
        },
    )?;
    drop(s);
    let mut s = open(&db.0)?;
    assert!(
        s.read_builder(access(S, Some(b)), |d| d.workspace(id))?
            .is_none()
    );
    let r = request(&s, S, b, Some(id), save);
    assert_eq!(
        s.builder_command(access(S, Some(b)), r)?.reason,
        Reason::Unavailable
    );
    perform(&mut s, S, a, Some(id), Action::Discard)?;
    assert_eq!(
        s.read_builder(access(S, Some(a)), |d| d.workspace(id))?
            .unwrap()
            .content,
        initial(a)[0]
    );
    Ok(())
}
#[test]
fn stale_handle_sql_failure_and_incomplete_replay() -> Result<()> {
    let (db, mut s, people) = fresh()?;
    let mut stale = open(&db.0)?;
    let a = people[0];
    let sql = Connection::open(&db.0)?;
    sql.execute_batch("CREATE TRIGGER fail_event BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT,'fixture'); END;")?;
    let before = s.world.digest();
    let request = request(&s, S, a, None, create(initial(a).remove(0)));
    assert!(
        s.builder_command(access(S, Some(a)), request.clone())
            .is_err()
    );
    assert_eq!(before, s.world.digest());
    assert_eq!(before, open(&db.0)?.world.digest());
    sql.execute_batch("DROP TRIGGER fail_event")?;
    assert_eq!(
        s.builder_command(access(S, Some(a)), request.clone())?
            .reason,
        Reason::Applied
    );
    assert_eq!(
        stale.builder_command(access(S, Some(a)), request)?.reason,
        Reason::Stale
    );
    assert!(
        stale
            .read_builder(access(S, None), |d| d.list(0, false))
            .is_err()
    );
    sql.execute("UPDATE events SET payload=json_set(payload,'$.record.payload_version',99) WHERE kind='builder'",[])?;
    assert!(open(&db.0).is_err());
    assert!(Sim::open(&db.0, pack()?, brain()).is_err());
    Ok(())
}
#[test]
fn withdrawal_does_not_resurrect_old_links_after_republication() -> Result<()> {
    let (db, mut s, people) = fresh()?;
    let a = people[0];
    let id = perform(&mut s, S, a, None, create(initial(a).remove(0)))?;
    perform(&mut s, S, a, Some(id), Action::Publish)?;
    let mut wrong = key(S, id, 1);
    wrong.site_id += 1;
    assert!(open_page(&s, &wrong).is_err());
    assert!(open_page(&s, &key("copy", id, 1)).is_err());
    perform(&mut s, S, a, Some(id), Action::Withdraw)?;
    assert!(
        s.read_builder(access(S, None), |d| d.list(0, false))?
            .is_empty()
    );
    perform(
        &mut s,
        S,
        a,
        Some(id),
        Action::Save {
            content: initial(a).remove(2),
        },
    )?;
    perform(&mut s, S, a, Some(id), Action::Publish)?;
    drop(s);
    let s = open(&db.0)?;
    assert!(open_page(&s, &key(S, id, 1)).is_err());
    assert_eq!(open_page(&s, &key(S, id, 2))?.content, initial(a)[2]);
    Ok(())
}
#[test]
fn diary_orders_public_editions_not_private_updates_or_site_ids() -> Result<()> {
    let (_db, mut s, people) = fresh()?;
    let a = people[0];
    let entry = |content| Action::Create {
        site_id: None,
        route: "/diary".into(),
        content,
    };
    let first = perform(&mut s, S, a, None, entry(initial(a).remove(0)))?;
    let second = perform(&mut s, S, a, None, entry(initial(a).remove(1)))?;
    let wix = perform(&mut s, S, a, None, create(initial(a).remove(2)))?;
    for id in [second, first, wix] {
        perform(&mut s, S, a, Some(id), Action::Publish)?;
    }
    perform(
        &mut s,
        S,
        a,
        Some(second),
        Action::Save {
            content: initial(a).remove(2),
        },
    )?;
    let cards = s.read_builder(access(S, None), |d| d.diary(a))?;
    assert_eq!(
        cards.iter().map(|c| c.key.page_id).collect::<Vec<_>>(),
        vec![first, second]
    );
    assert_eq!(cards[1].title, initial(a)[1].title);
    perform(&mut s, S, a, Some(first), Action::Withdraw)?;
    assert_eq!(s.read_builder(access(S, None), |d| d.diary(a))?.len(), 1);
    Ok(())
}
#[test]
fn unrelated_write_is_a_conservative_conflict_and_does_not_delete_the_form() -> Result<()> {
    let (_db, mut s, people) = fresh()?;
    let (a, b) = (people[0], people[1]);
    let original = initial(a).remove(0);
    let page = perform(&mut s, S, a, None, create(original.clone()))?;
    let pending = request(&s, S, a, Some(page), Action::Publish);
    perform(&mut s, S, b, None, create(initial(b).remove(1)))?;
    assert_eq!(
        s.builder_command(access(S, Some(a)), pending)?.reason,
        Reason::Stale
    );
    assert_eq!(
        s.read_builder(access(S, Some(a)), |d| d.workspace(page))?
            .unwrap()
            .content,
        original
    );
    perform(&mut s, S, a, Some(page), Action::Publish)?;
    Ok(())
}

#[test]
fn roster_confirmation_recounts_replaced_events() -> Result<()> {
    use aiworld_core::studio::Founder;
    let (tmp, _, _) = fresh()?;
    let path = tmp.0.with_file_name("roster.db");
    let mut s = Sim::create_studio(&path, pack()?, 102008, 12, brain())?;
    s.store.meta_set("studio", "pending")?;
    let a = ids(&s)[0];
    let draft = request(&s, S, a, None, create(initial(a).remove(0)));
    assert_eq!(
        s.builder_command(access(S, Some(a)), draft)?.reason,
        Reason::Unavailable
    );
    let people = vec![Founder::from_resident(&s.world.residents[&a], s.world.now)];
    let rev = format!("{:016x}", s.world.digest());
    s.start_cast(people, &rev)?;
    assert_eq!(
        s.world.journal_revision,
        s.store.load_events()?.len() as i64
    );
    perform(&mut s, S, a, None, create(initial(a).remove(0)))?;
    let digest = s.world.digest();
    drop(s);
    assert_eq!(open(&path)?.world.digest(), digest);
    Ok(())
}
