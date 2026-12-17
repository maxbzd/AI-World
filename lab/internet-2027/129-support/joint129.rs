//! Only mounted by joint.py in an isolated, version-pinned assembly.
include!("support129.rs");

#[test]
fn joined_clock_wallet_and_withdrawal() {
    use aiworld_core::{adoption as store, library as lib, model::Primitive};
    let g = Game::new();
    let mut sim = g.sim();
    let t = sim.world.now;
    let acted = sim
        .act_now(
            1,
            "Календарь",
            vec![Primitive::CreateWork {
                work: "app".into(),
                title: "Календарь".into(),
            }],
            t,
        )
        .unwrap();
    assert!(acted[0].ok);
    sim.run_until(t.plus_days(190)).unwrap();
    let app = sim.world.residents[&1]
        .works
        .iter()
        .find(|w| w.title == "Календарь" && w.published.is_some())
        .unwrap();
    let app_id = store::FIRST_LOCAL;
    let offer = store::Offer {
        name: app.title.clone(),
        city: "kyiv".into(),
        founder: 1,
        work_id: app.id,
        team: vec![store::Share {
            owner: store::Owner::Resident(1),
            bps: 10000,
        }],
        edition: store::Edition {
            price: store::Price::Subscription { amount_minor: 207 },
            minutes: 6,
            reserve_pct: 10,
            horizon_days: 28,
            note: "Бюджет".into(),
        },
    };
    let wid = g.desk(1).world_id().to_owned();
    let session = store::Session { enabled: true };
    let market = |s: &mut Sim, actor, cmd| {
        let req = s.world.market.request(
            &wid,
            &format!("store-{}", s.world.market.revision()),
            app_id,
            cmd,
        );
        let result = session.send(s, actor, req).unwrap();
        assert!(result.accepted, "{result:?}");
        result
    };
    use store::Principal::*;
    market(&mut sim, Publisher, store::Command::List(offer));
    market(&mut sim, Publisher, store::Command::Support);
    market(&mut sim, Resident(2), store::Command::Install);
    market(&mut sim, Resident(2), store::Command::Register);
    let before = sim.world.residents[&2].cash_minor;
    let sr = market(&mut sim, Resident(2), store::Command::Subscribe);
    let after = sim.world.residents[&2].cash_minor;
    assert_eq!(sr.amount_minor, 207);
    assert_eq!(before - after, 207);
    let save = |s: &mut Sim, id: &str, action: lib::Action| {
        let req = lib::Request {
            world_id: wid.clone(),
            request_id: id.into(),
            actor: 1,
            expected_revision: s.world.journal_revision,
            expected_minute: s.world.now.0,
            action,
        };
        let result = s
            .library_command(
                lib::Access::Player {
                    actor: 1,
                    world_id: &wid,
                },
                req,
            )
            .unwrap();
        assert!(result.accepted, "{result:?}");
        result
    };
    let song = save(
        &mut sim,
        "edition",
        lib::Action::Save {
            previous: None,
            title: "Линия".into(),
            note: "Демо".into(),
            permit: lib::Permit::Reuse,
            item: lib::Item::Melody {
                notes: "12341234".into(),
            },
        },
    );
    let target = song.result.unwrap();
    assert_eq!(
        sim.read_library(lib::Access::Observer(&wid), |s| s
            .article(&target)
            .unwrap()
            .bytes)
            .unwrap(),
        8044
    );
    drop(sim);

    let c = g.open(Service::Substack);
    let i = g.promise(c, Member);
    assert!(
        g.view(2, c).get("membership").is_none(),
        "store subscription is not a newsletter grant"
    );
    let p = g.ok(2, c, 101, Join { tier: Member });
    assert_eq!(g.balance(2), after - 101);
    let doc = Document {
        world_id: wid.clone(),
        id: target.id,
        version: target.version,
        source_seq: song.event_refs[0],
    };
    let publish = |d| Publish {
        issue: i,
        body: "support content".into(),
        document: Some(d),
    };
    g.no(
        1,
        c,
        0,
        publish(Document {
            world_id: "other".into(),
            ..doc.clone()
        }),
    );
    g.no(
        1,
        c,
        0,
        publish(Document {
            version: 2,
            ..doc.clone()
        }),
    );
    g.no(
        1,
        c,
        0,
        publish(Document {
            source_seq: doc.source_seq + 1,
            ..doc.clone()
        }),
    );
    g.ok(1, c, 0, publish(doc));
    let old = g.desk(2);
    assert_eq!(
        old.view(Some(c), 0).unwrap()["archive"][0]["document"]["id"],
        target.id
    );
    assert!(g.view(3, c)["archive"].as_array().unwrap().is_empty());
    let mut sim = g.sim();
    let refund = market(
        &mut sim,
        Publisher,
        store::Command::Refund {
            payment: sr.revision,
        },
    );
    // #86 reports a signed reversal (trade.rs::Refund), not an unsigned charge.
    assert_eq!(refund.amount_minor, -207);
    assert_eq!(sr.amount_minor + refund.amount_minor, 0);
    assert_eq!(sim.world.residents[&2].cash_minor, before - 101);
    assert_eq!(g.view(2, c)["inbox"].as_array().unwrap().len(), 1);
    let pre = g.desk(2);
    let withdrawal = save(
        &mut sim,
        "withdraw",
        lib::Action::Withdraw {
            target: target.clone(),
        },
    );
    assert!(
        sim.read_library(lib::Access::Observer(&wid), |s| s.article(&target))
            .unwrap()
            .is_none()
    );
    drop(sim);
    assert!(old.view(Some(c), 0).is_err() && pre.view(Some(c), 0).is_err());
    let v = g.view(2, c);
    assert!(
        v["archive"].as_array().unwrap().is_empty() && v["inbox"].as_array().unwrap().is_empty()
    );
    assert!(!v.to_string().contains("support content"));
    assert_eq!(g.view(1, c)["payments"][0]["outstanding"][0], i);
    g.promise(c, Member);
    assert_eq!(
        g.no(3, c, 101, Join { tier: Member }),
        "unresolved obligation"
    );
    let reversed = g.ok(1, c, 101, Refund { payment: p });
    assert_eq!(g.balance(2), before);
    let sim = g.sim();
    assert_eq!(sim.world.journal_revision, sim.world.market_seq);
    println!(
        "store seq={:?} refund={:?} support={p} refund={reversed} document={} withdrawn={:?} reader={before}->{after}->{}->{}->{before} seq={}",
        sr.event_ids,
        refund.event_ids,
        target.id,
        withdrawal.event_refs,
        after - 101,
        before - 101,
        sim.world.journal_revision
    );
}
