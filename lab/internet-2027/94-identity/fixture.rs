//! Shared by the unmodified #81 probe and the joint check. Synthetic worlds only.
use aiworld_core::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Primitive},
    pack::Pack,
    sim::Sim,
    social::accounts::*,
};
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
};

static NEXT: AtomicU64 = AtomicU64::new(1);
pub const SAVE: &str = "sim-94";
pub struct Scratch(pub PathBuf);
impl Scratch {
    pub fn new() -> Self {
        let dir = std::env::temp_dir().join(format!(
            "identity94-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir(&dir).unwrap();
        Self(dir.join("world.db"))
    }
    pub fn create(&self, seed: Id, people: u32) -> Sim {
        Sim::create(&self.0, pack(), seed, people, brain()).unwrap()
    }
    pub fn open(&self, world: &str) -> Sim {
        let mut s = Sim::open_saved(&self.0, pack(), brain()).unwrap();
        assert!(s.world.social_view(Viewer::Observer).is_none());
        s.configure_social(Some(world)).unwrap();
        s
    }
}
impl Drop for Scratch {
    fn drop(&mut self) {
        if let Some(parent) = self.0.parent() {
            let _ = std::fs::remove_dir_all(parent);
        }
    }
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
pub fn apply(s: &mut Sim, effects: Vec<(u32, Delta)>) -> i64 {
    let e = Event::Effects {
        id: 1,
        cause: "scripted setup 94".into(),
        effects,
    };
    let t = s.world.now;
    let seq = s.store.append(t, &e).unwrap();
    s.world.apply(t, &e);
    seq
}
pub fn job() -> Delta {
    Delta::Employ {
        business: 1,
        wage_minor: 300_000,
    }
}
pub fn start(s: &mut Sim) -> i64 {
    let b = Delta::FoundBusiness {
        id: 1,
        name: "Условная мастерская".into(),
        archetype: "cafe".into(),
        pitch: "Лекции".into(),
        fit: 0.3,
        capital_minor: 500_000,
        city: "kyiv".into(),
        district: "podilskyi".into(),
        target_staff: 2,
        wage_minor: 300_000,
    };
    apply(s, vec![(1, b), (2, job()), (3, job())])
}
pub fn quit(s: &mut Sim) -> i64 {
    assert_eq!(s.world.residents[&2].employer, Some(1));
    let a = s
        .act_now(2, "Уйти из мастерской", vec![Primitive::Quit], s.world.now)
        .unwrap();
    assert!(a[0].ok && a[0].effects.iter().any(|e| matches!(e, (2, Delta::Quit))));
    assert!(s.world.residents[&2].employer.is_none());
    assert!(!s.world.businesses[&1].employees.contains_key(&2));
    a[0].minutes
}
pub fn details(name: &str, visibility: Visibility, disclose_owner: bool) -> Details {
    Details {
        handle: name.into(),
        display_name: format!("Профиль {name}"),
        bio: "Дневник".into(),
        visibility,
        disclose_owner,
    }
}
pub fn business() -> Command {
    Command::CreateAccount {
        app_id: 6,
        owner_kind: Owner::Business,
        owner_id: 1,
        details: details("atelier", Visibility::Public, false),
    }
}
pub fn post() -> Command {
    Command::Publish {
        format: Format::Channel,
        visibility: Visibility::Public,
        text: "Вечерняя лекция".into(),
    }
}
pub fn rev(s: &Sim) -> Id {
    s.world.social_view(Viewer::Observer).unwrap().revision()
}
pub fn req(s: &Sim, actor: Option<Id>, target: Id, command: Command) -> Request {
    let target_kind = match command {
        Command::GrantEditor {} | Command::RevokeEditor {} => Target::Resident,
        Command::Publish { .. } => Target::Post,
        _ => Target::Account,
    };
    Request {
        request_id: format!("id94-{}", rev(s)),
        world_id: SAVE.into(),
        expected_revision: rev(s),
        actor_account_id: actor,
        target_kind,
        target_id: target,
        command,
    }
}
pub fn issue(s: &mut Sim, p: u32, a: Option<Id>, target: Id, c: Command) -> Receipt {
    let r = req(s, a, target, c);
    let receipt = s.social_change(p, r).unwrap();
    assert!(receipt.accepted, "{:?}", receipt.reason);
    assert_eq!((receipt.cost_minutes, receipt.amount_minor), (0, 0));
    receipt
}
