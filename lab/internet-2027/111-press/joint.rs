//! Temporary test pasted only into server/src/press_joint.rs by joint.py.
use aiworld_core::{
    builder as b,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    press as p,
    sim::Sim,
};
use anyhow::{Result, ensure};
use serde_json::json;
use std::path::Path;

const W: &str = "march-111";
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn press(actor: Option<u32>) -> p::Access<'static> {
    p::Access::Enabled { world_id: W, actor }
}
fn page(actor: Option<u32>) -> b::Access<'static> {
    b::Access::Enabled { world_id: W, actor }
}
fn issue(s: &mut Sim, actor: u32, action: p::Action) -> Result<i64> {
    let rev = s.world.journal_revision;
    let r = s.press_command(
        press(Some(actor)),
        p::Request {
            actor,
            action,
            expected_revision: rev,
            expected_minute: s.world.now.0,
            request_id: format!("press:{rev}"),
            world_id: W.into(),
        },
    )?;
    ensure!(r.accepted && r.event_refs == [rev + 1]);
    Ok(r.event_refs[0])
}
fn site(s: &mut Sim, actor: u32, target: Option<u64>, action: b::Action) -> Result<u64> {
    let rev = s.world.journal_revision;
    let r = s.builder_command(
        page(Some(actor)),
        b::Request {
            actor,
            target,
            action,
            expected_revision: rev,
            expected_minute: s.world.now.0,
            world_id: W.into(),
            request_id: format!("builder:{rev}"),
        },
    )?;
    ensure!(
        r.accepted && r.event_refs == [rev + 1],
        "builder: {:?}",
        r.reason
    );
    Ok(r.page_id.unwrap())
}
fn page_ref(id: u64) -> b::PageRef {
    b::PageRef {
        world_id: W.into(),
        site_id: id,
        page_id: id,
        version: Some(1),
    }
}
fn follow(s: &Sim, id: u64) -> Result<Option<p::Article>> {
    let Some(published) = s.read_builder(page(None), |d| d.open(&page_ref(id)))? else {
        return Ok(None);
    };
    ensure!(published.author.is_none() && published.page.owner_id.is_none());
    let b::Block::Text { text } = &published.content.blocks[0] else {
        anyhow::bail!("not a link")
    };
    let link: p::Link = serde_json::from_str(text)?;
    s.press_open(press(None), &link)
}

#[test]
fn published_headlines_do_not_increase_rank_and_hidden_content_stays_hidden() -> Result<()> {
    for seed in [111031, 111032, 111033] {
        use p::Action::*;
        let tmp = tempfile::tempdir()?;
        let db = tmp.path().join("history.db");
        let mut s = Sim::create(&db, pack(), seed, 16, brain())?;
        let at = s.world.now;
        let mut staff: Vec<_> = s
            .world
            .residents
            .values()
            .filter(|r| r.age(at) >= 18)
            .map(|r| r.id)
            .collect();
        staff.sort_by_key(|id| s.world.residents[id].cash_minor);
        let hero = staff.pop().unwrap();
        let opened = s.act_now(
            hero,
            "Мастерская",
            vec![Primitive::StartBusiness {
                name: "Мастерская".into(),
                archetype: "consulting".into(),
                pitch: "Выбор материалов".into(),
                capital_uah: 5500.,
            }],
            at,
        )?;
        ensure!(opened[0].ok);
        let baseline = crate::digest::read(&s.world, &db, 7, Some(W))?;
        assert_eq!(baseline["cards"].as_array().unwrap().len(), 1);
        let source = s.press_snapshot(press(None), None)?.groups[0].source;
        let mut ids = vec![];
        for i in 0..3 {
            let writer = staff[i];
            let reviewer = staff[3 + i];
            let outlet = issue(
                &mut s,
                writer,
                Open {
                    name: format!("Листок {i}"),
                    reviewer,
                },
            )?;
            let article = issue(
                &mut s,
                writer,
                Gather {
                    outlet,
                    source,
                    notes: "private_notes".into(),
                },
            )?;
            issue(
                &mut s,
                writer,
                Ask {
                    article,
                    question: "private_question".into(),
                },
            )?;
            issue(
                &mut s,
                hero,
                Respond {
                    article,
                    public_quote: (i != 0).then(|| format!("Ответ {i}")),
                },
            )?;
            let draft_seq = issue(
                &mut s,
                writer,
                Edit {
                    article,
                    title: format!("Новости {i}"),
                    copy: format!("Оценка {i}"),
                    correction: None,
                },
            )?;
            issue(
                &mut s,
                reviewer,
                Review {
                    article,
                    draft_seq,
                    approve: true,
                },
            )?;
            issue(&mut s, writer, Publish { article, draft_seq })?;
            ids.push(article);
        }
        let d = crate::digest::read(&s.world, &db, 7, Some(W))?;
        assert_eq!(d, baseline);
        let coverage = s.press_coverage(press(None), &d)?;
        assert_eq!(coverage.len(), 1);
        assert_eq!(coverage[0]["editorial"].as_array().unwrap().len(), 3);
        assert_eq!(
            coverage[0]["editorial"][0]["current"]["comment_status"],
            "declined"
        );
        let snapshot = s.press_snapshot(press(None), None)?;
        let mut pages = vec![];
        for (i, a) in snapshot.groups[0].articles.iter().enumerate() {
            let text = serde_json::to_string(&a.link(W, source))?;
            assert!(!text.contains("Оценка"));
            let id = site(
                &mut s,
                staff[i],
                None,
                b::Action::Create {
                    site_id: None,
                    route: "/press".into(),
                    content: b::Content {
                        title: "К материалу".into(),
                        blocks: vec![b::Block::Text { text }],
                    },
                },
            )?;
            assert!(follow(&s, id)?.is_none());
            site(&mut s, staff[i], Some(id), b::Action::Publish)?;
            assert_eq!(follow(&s, id)?.as_ref(), Some(a));
            pages.push(id);
        }
        drop(s);
        let mut s = Sim::open_saved(&db, pack(), brain())?;
        for (i, id) in pages.iter().enumerate() {
            assert_eq!(follow(&s, *id)?.unwrap().article, ids[i]);
        }
        // Page hides the whole path without revoking the public original.
        site(&mut s, staff[2], Some(pages[2]), b::Action::Withdraw)?;
        assert!(follow(&s, pages[2])?.is_none());
        assert_eq!(
            s.press_snapshot(press(None), None)?.groups[0]
                .articles
                .len(),
            3
        );
        // Quote consent revocation hides the original, even with a visible page.
        issue(&mut s, hero, Withdraw { article: ids[1] })?;
        assert!(follow(&s, pages[1])?.is_none());
        let article = ids[0];
        s.run_until(at.plus_days(1))?;
        let prior = crate::digest::read(&s.world, &db, 7, Some(W))?;
        let draft_seq = issue(
            &mut s,
            staff[0],
            Edit {
                article,
                title: "Уточнение".into(),
                copy: "Сроки неизвестны.".into(),
                correction: Some("Нет подтверждения.".into()),
            },
        )?;
        issue(
            &mut s,
            staff[3],
            Review {
                article,
                draft_seq,
                approve: true,
            },
        )?;
        let corrected = issue(&mut s, staff[0], Publish { article, draft_seq })?;
        drop(s);
        let mut s = Sim::open_saved(&db, pack(), brain())?;
        assert!(follow(&s, pages[0])?.is_none());
        assert!(follow(&s, pages[1])?.is_none());
        assert!(follow(&s, pages[2])?.is_none());
        let d = crate::digest::read(&s.world, &db, 7, Some(W))?;
        assert_eq!(d, prior);
        let linked = s.press_coverage(press(None), &d)?;
        assert_eq!(
            linked[0]["editorial"][0]["current"]["published_seq"],
            corrected
        );
        assert_eq!(linked[0]["editorial"][0]["current"]["version"], 2);
        let (rows, _) = crate::events_db::events_after(&db, 0, 10000).unwrap();
        for r in rows
            .iter()
            .filter(|r| r["kind"] == "press_v1" || r["kind"] == "builder")
        {
            assert_eq!(r["payload"], json!({"type":r["kind"]}));
            assert!(r["subject"].is_null());
        }
        s.run_until(at.plus_days(8))?;
        let quiet = crate::digest::read(&s.world, &db, 7, Some(W))?;
        assert!(s.press_coverage(press(None), &quiet)?.is_empty());
        println!(
            "JOINT {}",
            json!({"seed":seed,"source":source,"initial":baseline["cards"],
            "pages":pages,"correction":corrected,"quiet_cards":quiet["cards"].as_array().unwrap().len(),
            "quiet_links":0,"visible_after_restart":3,"old_links_after_closure_or_correction":0})
        );
    }
    Ok(())
}
