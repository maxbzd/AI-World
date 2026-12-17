// Appended to the isolated fixture suite only by joint.py.
#[test]
fn joint_book_reservation_reduces_what_the_patron_can_afford() {
    use aiworld_core::{
        events::Event,
        model::Delta,
        vocation::careers::{Record, Step, Terms},
    };
    let f = Fixture::new();
    let cash = |id| f.desk().read().unwrap().world.residents[&id].cash_minor;
    let initial = cash(f.buyer);
    let reserve = 12_345;
    let fee = initial - reserve + 1;
    let p = f.recorded(fee, true);
    f.at(f.slot + 45);
    let act = json!({"kind":"release","project":p});
    let step = |step: Step, amount| {
        let sim = Sim::open_saved(&f.db, pack(), brain()).unwrap();
        let rec = Record {
            order: 1,
            step,
            movement: Some((f.buyer, amount)),
        };
        let ev = Event::Effects {
            id: f.buyer,
            cause: "Отдельный заказ №67".into(),
            effects: vec![(
                f.buyer,
                Delta::Career {
                    record: Box::new(rec),
                },
            )],
        };
        sim.store.append(sim.world.now, &ev).unwrap()
    };
    let offer = step(
        Step::Offer {
            terms: Terms {
                client: f.buyer,
                worker: f.b,
                field: "singing".into(),
                sample: SimTime(f.slot - 100),
                request: "Отдельная запись вокала".into(),
                fee: reserve,
                target: 70,
                on_site: false,
            },
        },
        -reserve,
    );
    assert_eq!(cash(f.buyer), fee - 1);
    f.refuse(f.buyer, act.clone(), "InsufficientFunds");
    let cancel = Step::Cancel {
        reason: "отказ".into(),
    };
    let refund = step(cancel.clone(), reserve);
    step(cancel, reserve);
    assert_eq!(cash(f.buyer), initial);
    let result = f.ok(f.buyer, act.clone());
    assert_eq!(cash(f.buyer), reserve - 1);
    f.refuse(f.buyer, act, "Closed");
    let w = Sim::open_saved(&f.db, pack(), brain()).unwrap().world;
    assert!(w.careers.active.is_empty() && w.careers.earned.is_empty());
    assert_eq!(w.residents[&f.buyer].cash_minor, reserve - 1);
    println!(
        "buyer #{}: {} -> {} -> {} -> {}; offer #{offer}, refund #{refund}, release {}",
        f.buyer,
        initial,
        fee - 1,
        initial,
        reserve - 1,
        result["seq"]
    );
}
#[test]
fn joint_score_is_saved_once_and_withdrawal_closes_the_library_link() {
    use aiworld_core::library::{Access, Action, Item, Permit, Request as LibRequest};
    let f = Fixture::new();
    let p = f.recorded(0, true);
    f.at(f.slot + 45);
    let seq = f.ok(f.a, json!({"kind":"release","project":p}))["seq"]
        .as_i64()
        .unwrap();
    let s = f.desk().read().unwrap();
    let id = s.stamp.world_id.clone();
    let notes = s.catalog()[0]["mix"]["notes"]
        .as_array()
        .unwrap()
        .iter()
        .map(|x| x.to_string())
        .collect::<String>();
    let owner = Access::Player {
        world_id: &id,
        actor: f.a,
    };
    let listener = Access::Player {
        world_id: &id,
        actor: f.b,
    };
    let apply = |action: Action| {
        let mut sim = Sim::open_saved(&f.db, pack(), brain()).unwrap();
        let rev = sim.world.journal_revision;
        let req = LibRequest {
            world_id: id.clone(),
            request_id: format!("save-{rev}"),
            actor: f.a,
            expected_revision: rev,
            expected_minute: sim.world.now.0,
            action,
        };
        let result = sim.library_command(owner, req.clone()).unwrap();
        assert!(result.accepted);
        assert_eq!(
            sim.library_command(owner, req).unwrap().event_refs,
            result.event_refs
        );
        result
    };
    let save = |previous| Action::Save {
        previous,
        title: "Партитура".into(),
        note: format!("Выпуск №{seq}"),
        permit: Permit::Reuse,
        item: Item::Melody {
            notes: notes.clone(),
        },
    };
    let v1 = apply(save(None)).result.unwrap();
    let v2 = apply(save(Some(v1.clone()))).result.unwrap();
    assert_eq!(
        (v1.id, v1.version, v2.id, v2.version),
        (seq + 1, 1, seq + 1, 2)
    );
    let read = || {
        Sim::open_saved(&f.db, pack(), brain())
            .unwrap()
            .read_library(listener, |s| {
                [&v1, &v2].map(|t| {
                    (
                        s.article(t).map(|a| a.source_seq),
                        s.media(t).map(|m| m.bytes.len()),
                    )
                })
            })
            .unwrap()
    };
    let found = read();
    assert_eq!(found[0].0, Some(seq + 1));
    assert_eq!(found[1].0, Some(seq + 2));
    assert!(found[0].1.unwrap() > 44);
    assert_eq!(found[0].1, found[1].1);
    let n:i64=f.sql().query_row("SELECT count(*) FROM events WHERE kind='library' AND json_type(payload,'$.record.file')='object'",[],|r|r.get(0)).unwrap();
    assert_eq!(n, 1);
    let withdraw = apply(Action::Withdraw { target: v2.clone() });
    assert_eq!(read(), [(None, None); 2]);
    assert_eq!(f.desk().read().unwrap().catalog()[0]["release"], seq);
    println!(
        "score #{seq}; WAV {} B, 2 versions, {n} file; withdraw {:?}: no observer link or media",
        found[0].1.unwrap(),
        withdraw.event_refs
    );
}
