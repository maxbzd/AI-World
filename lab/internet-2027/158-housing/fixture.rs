//! Test-only setup; no fixture mutations are available through the housing CLI.
use aiworld_core::{
    housing::*,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive},
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use std::{path::Path, sync::OnceLock};
pub fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
pub fn shared() -> &'static Pack {
    static PACK: OnceLock<Pack> = OnceLock::new();
    PACK.get_or_init(pack)
}
pub fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
pub fn open(db: &Path) -> Sim {
    Sim::open_saved(db, pack(), brain()).unwrap()
}
pub fn visit(now: SimTime) -> Filter {
    Filter {
        dates: Dates {
            start: now.plus_days(1),
            end: now.plus_days(3),
        },
        stay: Stay::Visit,
        city: Some("kyiv".into()),
        district: None,
        service: None,
        max_total_minor: None,
    }
}
pub fn lease(now: SimTime) -> Filter {
    let start = now.next_monthly(1, 0);
    Filter {
        stay: Stay::Move,
        dates: Dates {
            start,
            end: start.next_monthly(1, 0),
        },
        ..visit(now)
    }
}
pub fn cmd(c: &Catalog, actor: u32, id: &str, action: Action) -> Request {
    Request {
        request_id: id.into(),
        world_id: c.world_id.clone(),
        actor,
        expected_revision: c.revision,
        now_minute: c.now_minute,
        action,
    }
}
pub fn terms(service: Service, stay: Stay) -> Terms {
    let (nightly_minor, deposit_minor) = match service {
        Service::Airbnb => (6000, 345),
        Service::Booking => (5100, 5000),
        Service::Classifieds => (5200, 0),
    };
    Terms {
        service,
        stay,
        nightly_minor,
        deposit_minor,
    }
}

#[derive(serde::Serialize)]
pub struct Actors {
    pub owner: u32,
    pub guest: u32,
    pub rival: u32,
    pub property: u32,
    pub from: String,
    pub to: String,
    pub now: SimTime,
    pub normalized: Vec<u32>,
}

pub fn prepare(sim: &mut Sim) -> Actors {
    let t = sim.world.now;
    let mut ids: Vec<_> = sim
        .world
        .residents
        .values()
        .filter(|r| r.alive && !r.real && r.age(t) >= 18)
        .map(|r| r.id)
        .collect();
    ids.sort_by_key(|id| {
        let r = &sim.world.residents[id];
        (r.city != "kyiv", !r.owns_home)
    });
    let owner = ids.remove(0);
    ids.sort_by_key(|id| {
        let r = &sim.world.residents[id];
        (r.city != "kyiv", r.owns_home)
    });
    let (guest, rival) = (ids[0], ids[1]);
    let mut normalized = vec![];
    for id in [owner, guest, rival] {
        let r = &sim.world.residents[&id];
        let mut ops = vec![];
        if r.city != "kyiv" {
            ops.push(GodOp::MoveCity {
                city: "kyiv".into(),
                district: "darnytskyi".into(),
            });
            ops.push(GodOp::SetCitizenship {
                country: "UA".into(),
            });
        }
        if r.owns_home != (id == owner) || r.city != "kyiv" {
            ops.push(GodOp::SetOwnsHome { value: id == owner });
            normalized.push(id);
        }
        ops.push(GodOp::SetCash {
            uah: if id == owner { 50_000_000.0 } else { 50_000.0 },
        });
        sim.god(
            vec![id],
            ops,
            "№158 · назначенные условия для проверки на копии",
        )
        .unwrap();
    }
    let from = sim.world.residents[&guest].district.clone();
    let to = if from == "pecherskyi" {
        "podilskyi"
    } else {
        "pecherskyi"
    }
    .to_string();
    let a = sim
        .act_now(
            owner,
            "Вторая квартира",
            vec![Primitive::BuyProperty {
                what: "flat".into(),
                district: to.clone(),
            }],
            t,
        )
        .unwrap();
    assert!(a[0].ok, "{}", a[0].note);
    let prop = sim.world.residents[&owner].properties.last().unwrap();
    assert_eq!(prop.district, to);
    Actors {
        owner,
        guest,
        rival,
        property: prop.id,
        from,
        to,
        now: t,
        normalized,
    }
}
