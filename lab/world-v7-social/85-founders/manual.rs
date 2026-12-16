use Command::*;
use aiworld_core::{
    casting::CastBrief,
    model::{Primitive, Sex},
    sim::PersonSpec,
};
use anyhow::ensure;
const WORLD: &str = "local-copy";
fn ask(s: &Sim, id: Id, command: Command) -> Request {
    let rev = s.world.founders.revision();
    Request {
        request_id: format!("step:{rev}"),
        world_id: WORLD.into(),
        expected_revision: rev,
        actor_account_id: None,
        target_kind: "app".into(),
        target_id: id,
        command,
    }
}
fn act(s: &mut Sim, me: u32, id: Id, c: Command) -> Result<Id> {
    let q = ask(s, id, c);
    let before = s.world.founders.revision();
    let preview = s.preview_product(me, &q)?;
    assert_eq!(s.world.founders.revision(), before);
    assert!(preview.event_ids.is_empty());
    let reply = s.product_change(me, q.clone())?;
    assert_eq!(
        (preview.cost_minutes, preview.amount_minor),
        (reply.cost_minutes, reply.amount_minor)
    );
    ensure!(reply.accepted, "rejected {:?}: {:?}", q, reply);
    assert_eq!(reply, s.product_change(me, q)?); // lost response
    assert_eq!(reply.event_ids, vec![s.world.founders.revision()]);
    Ok(reply.revision)
}
fn denied(s: &mut Sim, me: u32, id: Id, c: Command) -> Result<()> {
    let before = s.world.founders.revision();
    let q = ask(s, id, c);
    let reply = s.product_change(me, q.clone())?;
    ensure!(!reply.accepted, "unexpected success {:?}", q);
    assert_eq!(
        (before, 0, 0),
        (
            s.world.founders.revision(),
            reply.cost_minutes,
            reply.amount_minor
        )
    );
    Ok(())
}
fn restart(path: &Path) -> Result<Sim> {
    let mut s = open(path)?;
    assert!(s.checked_product(WORLD, None, FIRST).is_err());
    assert!(
        s.configure_founders(Some(("wrong", Policy::Manual)))
            .is_err()
    );
    s.configure_founders(Some((WORLD, Policy::Manual)))?;
    Ok(s)
}
fn manual(db: &Path, seed: u64, input: &str) -> Result<()> {
    let stock = db.with_extension("source.db");
    let mut source = Sim::create(&stock, pack()?, seed, 0, mind())?;
    for id in 1..=12 {
        source.add_person(PersonSpec {
            name: format!("Тест {id}"),
            age: 28,
            sex: if id % 2 == 0 { Sex::Male } else { Sex::Female },
            district: None,
            profession: None,
            cash_uah: Some(if id == 12 { 0. } else { 2_000_000. }),
            traits: None,
            real: false,
            brief: CastBrief::Realistic,
            about: "Синтетический герой".into(),
        })?;
    }
    let source_rev = source.world.founders.revision();
    assert!(!db.exists());
    source.fork(db, None)?;
    let mut s = open(db)?;
    let specs: Vec<Spec> = serde_json::from_str(&std::fs::read_to_string(input)?)?;
    let [net, club, meet, budget, biz] = [FIRST, FIRST + 1, FIRST + 2, FIRST + 3, FIRST + 4];
    let first = ask(&s, net, Found(specs[0].clone()));
    assert!(s.product_change(1, first).is_err());
    s.configure_founders(Some((WORLD, Policy::Manual)))?;
    let mut other = open(db)?;
    other.configure_founders(Some((WORLD, Policy::Manual)))?;
    let mut bad = ask(&s, net, Found(specs[0].clone()));
    bad.actor_account_id = Some(11);
    assert!(!s.product_change(1, bad)?.accepted);
    denied(&mut s, 12, net, Found(specs[0].clone()))?;
    denied(&mut s, 1, 3, Found(specs[0].clone()))?; // preinstalled ID
    let first = ask(&s, net, Found(specs[0].clone()));
    let cash = s.world.residents[&1].cash_minor;
    let receipt = s.product_change(1, first.clone())?;
    assert_eq!(receipt.cost_minutes, 240);
    assert_eq!(cash - s.world.residents[&1].cash_minor, 2500);
    assert_eq!(receipt.amount_minor, 2500);
    assert_eq!(receipt, s.product_change(1, first.clone())?);
    assert!(!s.product_change(2, first.clone())?.accepted);
    let mut collision = first.clone();
    collision.command = Close;
    assert!(!s.product_change(1, collision)?.accepted);
    let mut stale = first.clone();
    stale.request_id = "changed".into();
    assert!(!s.product_change(1, stale)?.accepted);
    assert!(other.checked_product(WORLD, None, net).is_err());
    assert!(other.product_change(1, first.clone()).is_err());
    drop(other);
    denied(&mut s, 1, club, Found(specs[1].clone()))?;
    for i in 1..4 {
        act(
            &mut s,
            (i + 1) as u32,
            FIRST + i as Id,
            Found(specs[i].clone()),
        )?;
    }
    let money = s.world.residents[&5].cash_minor;
    let a = s.act_now(
        5,
        "Open studio",
        vec![Primitive::StartBusiness {
            name: "Софт".into(),
            archetype: "software_startup".into(),
            pitch: "Семейный бюджет".into(),
            capital_uah: 600000.,
        }],
        s.world.now,
    )?;
    assert!(a[0].ok);
    let till = s.world.businesses[&1].cash_minor;
    assert_eq!(money - s.world.residents[&5].cash_minor, till);
    denied(&mut s, 6, biz, Found(specs[4].clone()))?;
    act(&mut s, 5, biz, Found(specs[4].clone()))?;
    assert_eq!(till - s.world.businesses[&1].cash_minor, 2500);
    assert_eq!(money - s.world.residents[&5].cash_minor, till);
    assert_eq!(
        s.world.product_view(biz, None).unwrap().card.service_key,
        format!("resident_app:{biz}")
    );
    assert!(s.world.product_view(3, None).is_none());
    assert!(s.world.product_view(2, None).is_none());
    denied(&mut s, 7, club, Join)?;
    act(
        &mut s,
        2,
        club,
        Invite {
            resident: 6,
            team: true,
        },
    )?;
    act(&mut s, 6, club, Join)?;
    act(
        &mut s,
        2,
        club,
        Invite {
            resident: 7,
            team: false,
        },
    )?;
    act(&mut s, 7, club, Join)?;
    act(
        &mut s,
        2,
        club,
        Invite {
            resident: 8,
            team: false,
        },
    )?;
    assert!(
        s.checked_product(WORLD, Some(8), club)?
            .unwrap()
            .access
            .unwrap()
            .invited
    );
    act(&mut s, 8, club, Decline)?;
    denied(
        &mut s,
        2,
        club,
        Invite {
            resident: 8,
            team: false,
        },
    )?;
    denied(&mut s, 8, club, Join)?;
    denied(
        &mut s,
        7,
        club,
        Write {
            text: "не готово".into(),
            parent_id: None,
        },
    )?;
    denied(&mut s, 6, club, Close)?;
    denied(&mut s, 2, club, Release)?;
    for id in [net, meet, budget, biz] {
        act(&mut s, 7, id, Join)?;
    }
    for _ in 0..2 {
        s.run_until(s.world.now.plus_days(1))?;
        for (who, id) in [
            (1, net),
            (2, club),
            (3, meet),
            (4, budget),
            (5, biz),
            (6, club),
        ] {
            act(&mut s, who, id, Contribute)?;
        }
    }
    let entry = act(
        &mut s,
        7,
        club,
        Write {
            text: "Только для участников".into(),
            parent_id: None,
        },
    )?;
    assert!(
        s.world
            .product_view(club, Some(8))
            .unwrap()
            .notes
            .is_empty()
    );
    assert_eq!(s.world.product_view(club, Some(6)).unwrap().notes.len(), 1);
    denied(&mut s, 8, club, Read { entry })?;
    act(&mut s, 6, club, Read { entry })?;
    assert_eq!(
        s.checked_product(WORLD, Some(6), club)?
            .unwrap()
            .access
            .unwrap()
            .last_read,
        Some(entry)
    );
    denied(&mut s, 7, net, Read { entry })?;
    let moment = s.world.now.0 + 180;
    let slot = act(&mut s, 7, club, Offer { at_minute: moment })?;
    act(&mut s, 6, club, Book { slot })?;
    denied(&mut s, 2, club, Book { slot })?;
    let slot2 = act(&mut s, 3, meet, Offer { at_minute: moment })?;
    act(&mut s, 8, meet, Join)?;
    denied(&mut s, 7, meet, Book { slot: slot2 })?;
    act(&mut s, 8, meet, Book { slot: slot2 })?;
    let literal = "<b onclick='false'>Встреча в субботу?</b>";
    act(
        &mut s,
        7,
        net,
        Write {
            text: literal.into(),
            parent_id: None,
        },
    )?;
    assert_eq!(
        s.world.product_view(net, Some(1)).unwrap().notes[0].text,
        literal
    );
    for id in [budget, biz] {
        let before = s.world.residents[&7].cash_minor;
        act(
            &mut s,
            7,
            id,
            Reserve {
                reserve_minor: 12345,
            },
        )?;
        let v = s.checked_product(WORLD, Some(7), id)?.unwrap();
        assert!(v.notes.is_empty() && v.slots.is_empty());
        assert_eq!(v.balance.unwrap().free_minor, before - 12345);
        assert_eq!(s.world.residents[&7].cash_minor, before);
        assert!(s.world.product_view(id, Some(4)).unwrap().balance.is_none());
        denied(
            &mut s,
            7,
            id,
            Write {
                text: "нет ленты".into(),
                parent_id: None,
            },
        )?;
    }
    let view = s.checked_product(WORLD, Some(7), club)?;
    assert_eq!(
        s.checked_product(WORLD, Some(2), club)?
            .unwrap()
            .card
            .active_7d,
        Some(1)
    );
    assert_eq!(
        s.checked_product(WORLD, None, club)?
            .unwrap()
            .card
            .active_7d,
        None
    );
    let seq = events_db::last_seq(db).unwrap();
    let (feed, _) = events_db::events_after(db, 0, seq).unwrap();
    let mut redacted = 0;
    for event in feed {
        if event["kind"] == "product85" {
            assert_eq!(event["payload"], json!({"type":"product85"}));
            assert!(event["subject"].is_null());
            redacted += 1;
        }
    }
    assert!(redacted > 20);
    let view2 = s.checked_product(WORLD, Some(7), club)?;
    assert_eq!(view, view2);
    assert_eq!(seq as u64, s.world.founders.revision());
    drop(s);
    s = restart(db)?;
    assert_eq!(view, s.checked_product(WORLD, Some(7), club)?);
    assert_eq!(receipt, s.product_change(1, first.clone())?);
    assert!(s.world.paths[&6].booking.is_some());
    s.run_until(s.world.now.plus_days(1))?;
    assert!(s.world.paths[&6].booking.is_none());
    assert!(
        s.world
            .product_view(club, Some(6))
            .unwrap()
            .notes
            .is_empty()
    );
    s.run_until(s.world.now.plus_days(186))?;
    let mut aid = vec![];
    for (i, id) in [net, club, meet, budget].into_iter().enumerate() {
        let owner = (i + 1) as u32;
        let before = s.world.residents[&owner].cash_minor;
        if before < 1000 {
            // A second synthetic input went into debt. Verify the failed
            // release first. The following gift is explicit, manual and
            // balanced to the cent; it is never part of natural play.
            let failed = ask(&s, id, Release);
            let revision = s.world.founders.revision();
            let no = s.product_change(owner, failed)?;
            assert_eq!(no.reason.as_deref(), Some("not enough cash"));
            assert!(!no.accepted && no.event_ids.is_empty());
            assert_eq!((no.cost_minutes, no.amount_minor), (0, 0));
            assert_eq!(s.world.founders.revision(), revision);
            assert_eq!(s.world.residents[&owner].cash_minor, before);
            assert_eq!(
                s.world.product_view(id, None).unwrap().card.status,
                Status::Prototype
            );
            let amount = 1000 - before;
            let donor = s
                .world
                .residents
                .values()
                .filter(|r| r.id >= 6 && r.id <= 11 && r.alive && r.cash_minor >= amount)
                .max_by_key(|r| r.cash_minor)
                .ok_or_else(|| anyhow::anyhow!("no donor; leave as prototype"))?;
            let from = donor.id;
            let cash = donor.cash_minor;
            let gift = s.act_now(
                from,
                "Ручная проверка после отказа: помощь из своего кошелька",
                vec![Primitive::Transfer {
                    to: owner,
                    amount_minor: amount,
                }],
                s.world.now,
            )?;
            assert!(gift[0].ok);
            assert_eq!(cash - s.world.residents[&from].cash_minor, amount);
            assert_eq!(s.world.residents[&owner].cash_minor, 1000);
            aid.push(json!({"from":from,"to":owner,"before_minor":before,"denied":no,"transfer_seq":s.world.founders.revision(),"amount_minor":amount}));
        }
        let cash = s.world.residents[&owner].cash_minor;
        act(&mut s, owner, id, Release)?;
        assert_eq!(s.world.residents[&owner].cash_minor, cash - 1000);
    }
    let cards: Vec<_> = (net..=budget)
        .map(|id| s.world.product_view(id, None).unwrap().card)
        .collect();
    let public = act(
        &mut s,
        7,
        net,
        Write {
            text: "Кто идёт?".into(),
            parent_id: None,
        },
    )?;
    act(
        &mut s,
        1,
        net,
        Write {
            text: "После обеда".into(),
            parent_id: Some(public),
        },
    )?;
    assert_eq!(s.world.product_view(net, None).unwrap().notes.len(), 2);
    let hidden = act(
        &mut s,
        2,
        club,
        Write {
            text: "Закрытый текст".into(),
            parent_id: None,
        },
    )?;
    assert!(s.world.product_view(club, None).unwrap().notes.is_empty());
    let v = s.checked_product(WORLD, Some(7), club)?.unwrap();
    assert_eq!(v.notes[0].entry, hidden);
    act(&mut s, 2, club, Revoke { resident: 7 })?;
    assert!(
        s.world
            .product_view(club, Some(7))
            .unwrap()
            .notes
            .is_empty()
    );
    denied(&mut s, 7, club, Read { entry: hidden })?;
    let mut rules = specs[1].rules.clone();
    rules.audience = Audience::Public;
    act(&mut s, 2, club, Update(rules.clone()))?;
    act(&mut s, 8, club, Join)?;
    assert!(
        s.world
            .product_view(club, Some(8))
            .unwrap()
            .notes
            .is_empty()
    );
    assert!(s.world.product_view(club, None).unwrap().notes.is_empty());
    denied(&mut s, 8, club, Read { entry: hidden })?;
    denied(&mut s, 2, club, Update(rules))?;
    act(&mut s, 1, net, Transfer { resident: 7 })?;
    denied(&mut s, 8, net, AcceptOwnership)?;
    act(&mut s, 7, net, AcceptOwnership)?;
    denied(&mut s, 1, net, Close)?;
    act(&mut s, 7, net, Pause)?;
    assert!(s.world.product_view(net, None).unwrap().notes.is_empty());
    act(&mut s, 7, net, Resume)?;
    act(&mut s, 7, net, Close)?;
    assert_eq!(s.world.product_view(net, None).unwrap().notes.len(), 2);
    denied(
        &mut s,
        7,
        net,
        Write {
            text: "нет".into(),
            parent_id: None,
        },
    )?;
    act(&mut s, 7, budget, Leave)?;
    assert!(
        s.world
            .product_view(budget, Some(7))
            .unwrap()
            .balance
            .is_none()
    );
    s.run_until(s.world.now.plus_days(36))?;
    drop(s);
    s = restart(db)?;
    assert_eq!(receipt, s.product_change(1, first)?);
    assert!(
        s.checked_product(WORLD, Some(7), club)?
            .unwrap()
            .notes
            .is_empty()
    );
    assert_eq!(s.world.product_view(net, None).unwrap().card.owner_id, 7);
    assert_eq!(s.world.product_view(club, None).unwrap().card.version, 2);
    assert_eq!(
        s.world.product_view(net, None).unwrap().card.status,
        Status::Closed
    );
    for n in 1..=5 {
        assert_eq!(s.world.residents[&n].works[0].income_minor, 0)
    }
    assert_eq!(open(&stock)?.world.founders.revision(), source_rev);
    println!(
        "{}",
        json!({"seed":seed,"base_revision":source_rev,"revision":s.world.founders.revision(),"cards_at_release":cards,"manual_aid_after_refusal":aid,"public_entry":public,"private_entry":hidden,"club_slot":slot,"other_slot":slot2,"initial_receipt":receipt})
    );
    Ok(())
}
