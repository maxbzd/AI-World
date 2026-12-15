//! Two isolated probes using the unchanged aiworld_core. No network and no user saves.
use aiworld_core::{
    casting::CastBrief,
    events::Event,
    initiatives::{self, Action},
    life::{Booking, Change, Choice},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Primitive, Sex},
    pack::Pack,
    sim::{PersonSpec, Sim},
    store::Store,
    world::World,
};
use std::{collections::BTreeSet, env, io, path::Path};

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

fn pack() -> Pack {
    Pack::load(Path::new("data/world/kyiv-2019")).unwrap()
}

fn audit(db: &Path) {
    // Replay the *unmodified* prefix. Changing only title and method keeps
    // availability, skill, partner and track identical across counterfactuals.
    let store = Store::open(db).unwrap();
    let mut world = World::default();
    let lines: Vec<String> = io::stdin().lines().collect::<Result<_, _>>().unwrap();
    let mut rows = lines.iter().peekable();
    for (index, (t, event)) in store.load_events().unwrap().into_iter().enumerate() {
        let seq = (index + 1).to_string();
        while let Some(row) = rows.next_if(|s| s.split('\t').next() == Some(&seq)) {
            let cols: Vec<_> = row.split('\t').collect();
            assert_eq!(cols.len(), 5);
            let Event::ActionResolved { id, actions, .. } = &event else { panic!("bad event") };
            assert_eq!(actions.len(), 1);
            assert!(actions[0].ok);
            assert_eq!(id.to_string(), cols[1]);
            let Primitive::Initiative { action } = &actions[0].primitive else { panic!("bad action") };
            let mut offer = action.clone();
            let Action::Propose { title, method, .. } = &mut offer else { panic!("not Propose") };
            *title = cols[3].into();
            *method = cols[4].into();
            if cols[2] == "A" {
                assert_eq!(&offer, action);
            }
            let who = *id;
            let cash = world.residents[&who].cash_minor;
            let ok = match initiatives::resolve(&world, who, t, cash, &offer) {
                Ok(a) => a.ok && a.minutes == 30 && a.price.is_none() && a.cash_delta_for(who) == 0,
                Err(_) => false,
            };
            println!("{} {} {}", seq, cols[2], u8::from(ok));
        }
        world.apply(t, &event);
    }
    assert!(rows.next().is_none());
}

fn outcome(events: &[(aiworld_core::time::SimTime, Event)], booking: &Booking) -> bool {
    let mut pair = BTreeSet::new();
    let mut met = None;
    for (time, event) in events {
        let Event::Effects { id, cause, effects } = event else { continue };
        if *time != booking.when || *id != booking.host || cause != "Встреча" { continue; }
        for (person, delta) in effects {
            let Delta::Life { record } = delta else { continue };
            if let Change::Calendar { other, attended, failed, booking: None, .. } = record.as_ref() {
                assert!(pair.insert((*person, *other)));
                assert_ne!(attended, failed);
                assert_eq!(met.get_or_insert(*attended), attended);
            }
        }
    }
    assert_eq!(pair, BTreeSet::from([(booking.host, booking.guest), (booking.guest, booking.host)]));
    met.unwrap()
}

fn club(db: &Path, seed: u64, seats: &[i32]) {
    assert_eq!(seats.len(), 6);
    let mut guests = BTreeSet::new();
    let mut sim = Sim::create(db, pack(), seed, 0, brain()).unwrap();
    for id in 1..=12 {
        let added = sim.add_person(PersonSpec {
            name: format!("Участник {id}"),
            age: 30,
            sex: Sex::Female,
            district: Some("obolonskyi".into()),
            profession: None,
            cash_uah: Some(5_000.),
            traits: None,
            about: String::new(),
            real: false,
            brief: CastBrief::Realistic,
        }).unwrap();
        assert_eq!(added, id);
    }
    let initial = sim.world.digest();
    let mut booked = vec![];
    for (i, &seat) in seats.iter().enumerate() {
        if seat == -1 { continue; }
        assert!((0..6).contains(&seat) && guests.insert(seat));
        let host = i as u32 + 1;
        let guest = seat as u32 + 7;
        let invite = Choice {
            activity: "invite".into(),
            who: guest,
            text: "Клуб: знакомство".into(),
            ..Default::default()
        };
        let action = sim.act_now(host, "Пригласить в клуб", vec![invite.primitive()], sim.world.now).unwrap();
        assert_eq!(action.len(), 1);
        let a = &action[0];
        assert!(a.ok && a.minutes == 10 && a.price.is_none(), "{a:?}");
        assert!(!a.effects.iter().any(|(_, d)| matches!(d, Delta::Cash { .. })));
        let b = &sim.world.paths[&host].booking;
        assert_eq!(b, &sim.world.paths[&guest].booking);
        if let Some(b) = b {
            assert_eq!((host, guest), (b.host, b.guest));
            booked.push(b.clone());
        }
    }
    let before = sim.world.digest();
    drop(sim);
    let mut resumed = Sim::open_saved(db, pack(), brain()).unwrap();
    assert_eq!(before, resumed.world.digest());
    for b in &booked {
        for id in [b.host, b.guest] {
            assert_eq!(resumed.world.paths[&id].booking.as_ref(), Some(b));
        }
    }
    resumed.run_until(resumed.world.now.plus_days(5)).unwrap();
    let after = resumed.world.digest();
    drop(resumed);
    let checked = Sim::open_saved(db, pack(), brain()).unwrap();
    assert_eq!(after, checked.world.digest());
    let events = checked.store.load_events().unwrap();
    let met = booked.iter().filter(|b| outcome(&events, b)).count();
    println!("{initial:016x} {} {} {met} {after:016x}", guests.len(), booked.len());
}

fn main() {
    let args: Vec<_> = env::args().collect();
    let root = Path::new(&args[2]).canonicalize().unwrap();
    assert!(root.starts_with(env::temp_dir().canonicalize().unwrap()));
    assert!(root.file_name().unwrap().to_str().unwrap().starts_with("ideas58-"));
    match args[1].as_str() {
        "audit" => audit(&root.join("world.db")),
        "club" => {
            for (i, line) in io::stdin().lines().enumerate() {
                let line = line.unwrap();
                let mut cells = line.split_whitespace();
                let seed = cells.next().unwrap().parse().unwrap();
                let seats: Vec<i32> = cells.map(|s| s.parse().unwrap()).collect();
                club(&root.join(format!("club-{i}.db")), seed, &seats);
            }
        }
        _ => panic!("audit or club"),
    }
}
