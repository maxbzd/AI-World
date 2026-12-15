//! A narrated, synthetic counterexample, not a sample of autonomous reviewers.
//! Only the starting roster is a fixture. Proposals, consent, work, registration,
//! reviews and withdrawal all pass through Sim and the normal judge.
use aiworld_core::{
    discovery::{Action, Discovery, Domain, Method, Status},
    dossier::dossier,
    initiatives::{Action as Idea, Stage, Track},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use std::path::Path;

fn start() -> Sim {
    let pack =
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap();
    let mut sim = Sim::create(
        Path::new(":memory:"),
        pack,
        33,
        48,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
    .unwrap();
    for r in sim.world.residents.values_mut() {
        r.born = SimTime::from_ymd(1990, 1, 1);
        r.skill = 100.;
        r.traits.conscientiousness = 1.;
        r.cash_minor = 1_000_000;
        r.body.energy = 100.;
    }
    sim.world
        .residents
        .get_mut(&1)
        .unwrap()
        .relations
        .insert(2, 0.8);
    sim
}

fn next(sim: &mut Sim) {
    sim.world.now = sim.world.now.plus_days(1);
}

fn idea(sim: &mut Sim, who: u32, action: Idea) {
    let action = sim
        .act_now(
            who,
            "Исследование",
            vec![Primitive::Initiative { action }],
            sim.world.now,
        )
        .unwrap()
        .remove(0);
    assert!(action.ok, "{}", action.note);
}

fn science(sim: &mut Sim, who: u32, action: Action, success: bool) {
    let r = &sim.world.residents[&who];
    let before = (
        r.cash_minor,
        r.body.energy,
        sim.world.discovery.events().len(),
    );
    let expected = match action {
        Action::Register { .. } => (30, 2_000),
        Action::Review {
            method: Method::Replicate,
            ..
        } => (120, 12_000),
        Action::Review {
            method: Method::Critique,
            ..
        } => (60, 4_000),
        Action::Withdraw { .. } => (10, 0),
    };
    let a = sim
        .act_now(
            who,
            "Проверка",
            vec![Primitive::Discovery { action }],
            sim.world.now,
        )
        .unwrap()
        .remove(0);
    let r = &sim.world.residents[&who];
    assert_eq!(a.ok, success, "{}", a.note);
    let (minutes, paid) = if success { expected } else { (0, 0) };
    assert_eq!((a.minutes, a.cash_delta_for(who)), (minutes, -paid));
    assert_eq!(before.0 - r.cash_minor, paid);
    assert_eq!(before.1 - r.body.energy, minutes as f32 / 10.);
    assert_eq!(
        sim.world.discovery.events().len(),
        before.2 + usize::from(success)
    );
    assert_eq!(a.effects.is_empty(), !success);
}

fn review(id: u32) -> Action {
    Action::Review {
        id,
        method: Method::Replicate,
    }
}

fn publish(sim: &mut Sim, id: u32, owner: u32, domain: Domain, sources: &[u32]) {
    let (title, field) = match domain {
        Domain::Transit => ("Расписание пересадок", "transport"),
        Domain::Acoustics => ("Слышимость сигналов", "music"),
        Domain::Energy => ("Экономный сигнал на остановке", "engineering"),
        Domain::Education => ("Урок о сигналах", "teaching"),
    };
    let partner = (id == 1).then_some(2);
    idea(
        sim,
        owner,
        Idea::Propose {
            title: title.into(),
            field: field.into(),
            track: Track::Research,
            need: "Понятные пересадки".into(),
            method: format!("Сравнить: {title}"),
            parent: None,
            invite: partner,
        },
    );
    if let Some(peer) = partner {
        next(sim);
        idea(sim, peer, Idea::Reply { id, accept: true });
    }
    for step in 1..=9 {
        if sim.world.initiatives.items[&id].card.stage == Stage::Ready {
            break;
        }
        next(sim);
        let who = if step % 2 == 0 {
            partner.unwrap_or(owner)
        } else {
            owner
        };
        idea(
            sim,
            who,
            Idea::Work {
                id,
                note: format!("{title}, проба {step}"),
            },
        );
    }
    next(sim);
    idea(sim, owner, Idea::Publish { id, fee_uah: 0 });
    let card = &sim.world.initiatives.items[&id].card;
    assert_eq!(card.partner, partner);
    assert_eq!(card.partner_work, partner.is_some());
    assert!(card.owner_work);
    next(sim);
    science(
        sim,
        owner,
        Action::Register {
            id,
            domain,
            sources: sources.to_vec(),
            opposes: None,
        },
        true,
    );
}

#[test]
fn independent_objection_reopens_a_chain_and_removes_its_public_bonus() {
    let mut sim = start();
    let mut replay = sim.world.clone();
    let before = sim.store.load_events().unwrap().len();
    for (id, author, domain, sources, witnesses) in [
        (1, 1, Domain::Transit, &[][..], [8, 9]),
        (2, 3, Domain::Acoustics, &[], [12, 13]),
        (3, 4, Domain::Energy, &[1, 2], [16, 17]),
        (4, 5, Domain::Education, &[3], [14, 15]),
    ] {
        publish(&mut sim, id, author, domain, sources);
        for who in witnesses {
            science(&mut sim, who, review(id), true);
        }
        assert_eq!(
            sim.world.discovery.view(0, sim.world.now).findings[&id].status,
            Status::Confirmed
        );
    }
    let settled = sim.world.now;
    let original = sim.world.discovery.view(0, settled);
    assert_eq!(original.bonus_bps(Domain::Energy), 100);
    assert_eq!(original.findings[&3].paper.sources, [1, 2]);
    assert_eq!(original.bonus_bps(Domain::Education), 0);
    next(&mut sim);
    // Author, coauthor, previous reviewer, and downstream authors/reviewers
    // cannot launder a second vote by waiting out the 24-hour cooldown.
    for who in [1, 2, 8, 4, 5, 14, 16] {
        science(&mut sim, who, review(1), false);
    }
    science(&mut sim, 2, review(3), false);
    science(&mut sim, 8, review(4), false);
    science(&mut sim, 8, Action::Withdraw { id: 1 }, false);
    for (i, who) in [21, 38, 40, 45].into_iter().enumerate() {
        science(
            &mut sim,
            who,
            Action::Review {
                id: 1,
                method: Method::Critique,
            },
            true,
        );
        let view = sim.world.discovery.view(0, sim.world.now);
        assert_eq!(
            view.findings[&1].status,
            if i < 3 {
                Status::Disputed
            } else {
                Status::Refuted
            }
        );
        assert_eq!(view.findings[&2].status, Status::Confirmed);
        for id in [3, 4] {
            assert_eq!(view.findings[&id].status, Status::NeedsReview);
            assert_eq!(view.findings[&id].supporting, 2);
        }
        assert_eq!(view.bonus_bps(Domain::Energy), 0);
        next(&mut sim);
    }
    let challenged = sim.world.discovery.view(0, sim.world.now);
    assert_eq!(sim.world.discovery.view(0, settled), original);
    let events = sim.store.load_events().unwrap();
    let card = dossier(&sim.world, &sim.pack, 4, &events).unwrap();
    let finding = &card["initiative_details"]["3"]["finding"];
    assert_eq!(finding["status"], "needs_review");
    assert_eq!(finding["bonus_bps"], 0);
    assert!(finding["my_review"].is_null());
    assert!(!card.to_string().contains("\"sound\""));
    // Rebuild from journal, not from a cached verdict or a seed reroll.
    for (at, event) in &events[before..] {
        replay.apply(*at, event);
    }
    assert_eq!(replay.discovery, sim.world.discovery);
    assert_eq!(replay.initiatives.items, sim.world.initiatives.items);
    for (&id, r) in &replay.residents {
        let live = &sim.world.residents[&id];
        assert_eq!(
            (r.cash_minor, r.body.energy),
            (live.cash_minor, live.body.energy)
        );
    }
    let encoded = serde_json::to_vec(&replay.discovery).unwrap();
    // Negative control: forge a vote by a coauthor long after publication.
    let mut forged: serde_json::Value = serde_json::from_slice(&encoded).unwrap();
    let last = forged.as_array_mut().unwrap().last_mut().unwrap();
    assert_eq!(last["change"]["reviewed"]["id"], 1);
    last["who"] = 2.into();
    assert!(serde_json::from_value::<Discovery>(forged).is_err());
    let mut restored: Discovery = serde_json::from_slice(&encoded).unwrap();
    assert_eq!(restored.view(0, sim.world.now), challenged);
    assert!(
        restored
            .record(restored.events().last().unwrap().clone())
            .is_err()
    );
    assert_eq!(restored, sim.world.discovery);
    sim.world.discovery = restored;
    // A mistaken refutation is not final either. The coauthor can then
    // withdraw the original; the independent input is still usable.
    for who in [18, 19, 22, 32] {
        science(&mut sim, who, review(1), true);
    }
    let reinstated = sim.world.discovery.view(0, sim.world.now);
    assert_eq!(reinstated.bonus_bps(Domain::Energy), 100);
    assert_eq!(reinstated.findings[&4].status, Status::Confirmed);
    next(&mut sim);
    science(&mut sim, 2, Action::Withdraw { id: 1 }, true);
    science(&mut sim, 43, review(1), false);
    let withdrawn = sim.world.discovery.view(0, sim.world.now);
    assert_eq!(withdrawn.findings[&1].status, Status::Withdrawn);
    assert_eq!(withdrawn.findings[&2].status, Status::Confirmed);
    assert_eq!(withdrawn.findings[&3].status, Status::NeedsReview);
    assert_eq!(withdrawn.bonus_bps(Domain::Energy), 0);
    assert_eq!(sim.world.discovery.view(0, settled), original);
}

#[test]
fn review_is_atomic_at_the_money_energy_and_time_boundaries() {
    let mut sim = start();
    publish(&mut sim, 1, 1, Domain::Transit, &[]);
    let action = review(1);
    let set = |sim: &mut Sim, cash, energy| {
        let r = sim.world.residents.get_mut(&8).unwrap();
        r.cash_minor = cash;
        r.body.energy = energy;
    };
    for (cash, energy) in [(11_999, 22.), (12_000, 21.99), (12_000, f32::NAN)] {
        set(&mut sim, cash, energy);
        assert!(
            sim.world
                .discovery
                .validate(&sim.world, 8, 120, &action)
                .is_err()
        );
        if energy.is_finite() {
            science(&mut sim, 8, action.clone(), false);
        }
    }
    set(&mut sim, 12_000, 22.);
    assert!(
        sim.world
            .discovery
            .validate(&sim.world, 8, 119, &action)
            .is_err()
    );
    assert!(
        sim.world
            .discovery
            .validate(&sim.world, 8, 120, &action)
            .is_ok()
    );
    science(&mut sim, 8, action, true);
    assert_eq!(sim.world.residents[&8].cash_minor, 0);
    assert_eq!(sim.world.residents[&8].body.energy, 10.);
}
