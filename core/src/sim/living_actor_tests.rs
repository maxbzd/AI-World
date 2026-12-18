//! Test the live journal writer separately from the public judge and from replay.
use super::*;
use crate::mind::CacheMode;
use crate::mock::MockMind;

#[test]
fn prepared_action_is_refused_at_commit_but_estate_and_bequest_are_not() -> Result<()> {
    let path = std::env::temp_dir().join(format!(
        "aiworld-237-settlement-{}.sqlite",
        std::process::id()
    ));
    let pack =
        || Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"));
    let brain = || Brain::new(Box::new(MockMind), CacheMode::Record);
    let mut sim = Sim::create(&path, pack()?, 20, 8, brain())?;
    let t = sim.world.now;
    sim.god(
        vec![1],
        vec![
            GodOp::SetCash { uah: 1000. },
            GodOp::SetOwnsHome { value: true },
        ],
        "fixture",
    )?;
    sim.emit(
        t,
        Event::Effects {
            id: 1,
            cause: "synthetic heir".into(),
            effects: vec![(
                1,
                Delta::Couple {
                    with: 2,
                    status: Marital::Married,
                },
            )],
        },
    )?;
    let judge = Judge {
        pack: &sim.pack,
        brain: &sim.brain,
        store: &sim.store,
    };
    let ready = judge.resolve(
        &sim.world,
        1,
        "prepared",
        &[Primitive::Transfer {
            to: 2,
            amount_minor: 1,
        }],
        t,
        &DecisionContext::default(),
    )?;
    assert!(ready[0].ok);
    sim.emit(
        t,
        Event::Died {
            id: 1,
            cause: "synthetic natural-death event".into(),
            settlement: Settlement::LargestRemainderV1,
        },
    )?;
    let n = sim.store.load_events()?.len();
    let digest = sim.world.digest();
    let err = sim
        .emit(
            t,
            Event::ActionResolved {
                id: 1,
                intent: "late result".into(),
                actions: ready,
            },
        )
        .unwrap_err();
    assert_eq!(err.to_string(), "Resident 1 is dead");
    assert_eq!(
        (sim.store.load_events()?.len(), sim.world.digest()),
        (n, digest)
    );
    let r = &sim.world.residents[&1];
    let estate = r.cash_minor.max(0) + r.deposit_minor
        - r.loans.iter().map(|l| l.principal_minor).sum::<i64>();
    let heir = &sim.world.residents[&2];
    let (cash, homes) = (heir.cash_minor, heir.properties.len());
    assert!(estate > 0);
    sim.estate(t, 1)?;
    sim.bequeath(t, 1)?;
    let log = sim.store.load_events()?;
    assert!(
        matches!(&log[n].1, Event::Estate { from: 1, transfers } if transfers == &vec![(2, estate)])
    );
    assert!(matches!(
        &log[n + 1].1,
        Event::Bequest {
            from: 1,
            to: 2,
            home: true,
            ..
        }
    ));
    assert_eq!(sim.world.residents[&2].cash_minor, cash + estate);
    assert_eq!(sim.world.residents[&2].properties.len(), homes + 1);
    let digest = sim.world.digest();
    drop(sim);
    assert_eq!(
        Sim::open_saved(&path, pack()?, brain())?.world.digest(),
        digest
    );
    std::fs::remove_file(path)?;
    Ok(())
}
