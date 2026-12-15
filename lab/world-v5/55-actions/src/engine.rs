//! Forked R6 world. No player data, new event kinds or paid model calls.
use aiworld_core::{
    casting::CastBrief,
    life::Choice,
    mind::*,
    mock::MockMind,
    model::{Primitive, Sex, WakeReason},
    pack::Pack,
    rng::mix,
    sim::{PersonSpec, Sim},
    time::{MIN_PER_DAY, MIN_PER_WEEK, SimTime},
};
use anyhow::{Result, ensure};
use std::{
    fs,
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
};

pub const MARK: &str = "55/решение";
pub const WEEKS: i64 = 10;
pub const CONTACTS: [u32; 2] = [2, 3];

/// Exactly one opportunity at the owner's weekly turn. The owner declines
/// unrelated proposals. No extra command from mail or deadline wake-ups.
/// Even the fixture partner is never called with a scripted yes or a project ID.
struct Slot(Option<Primitive>);
impl Mind for Slot {
    fn name(&self) -> &str {
        "lab55"
    }
    fn cacheable(&self) -> bool {
        false
    }
    fn reflect(&self, req: &ReflectRequest) -> Result<ReflectResponse> {
        if req.view.id != 1 {
            return MockMind.reflect(req);
        }
        let step = self.0.clone().filter(|_| req.reason == WakeReason::Weekly);
        Ok(ReflectResponse {
            lookup: None,
            thought: "Личный проект".into(),
            intents: step.iter().map(|_| MARK.to_string()).collect(),
            actions: step.into_iter().map(|p| vec![p]).collect(),
        })
    }
    fn social(&self, r: &SocialRequest) -> Result<f64> {
        MockMind.social(r)
    }
    fn decompose(&self, r: &DecomposeRequest) -> Result<Vec<Primitive>> {
        MockMind.decompose(r)
    }
}
pub fn brain(action: Option<Primitive>) -> Brain {
    Brain::new(Box::new(Slot(action)), CacheMode::Record)
}
pub fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../data/world/kyiv-2019"))
}
pub struct Scratch(pub PathBuf);
impl Scratch {
    pub fn new() -> Result<Self> {
        static SERIAL: AtomicU64 = AtomicU64::new(0);
        let path = std::env::temp_dir().join(format!(
            "aiworld55-{}-{}",
            std::process::id(),
            SERIAL.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path)?;
        Ok(Self(path))
    }
}
impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
/// The phase is private to core; check it against actual Reflected receipts.
pub fn slot(start: SimTime, week: i64) -> SimTime {
    let phase = (mix(0xFEED, 1) % 7) as i64 * MIN_PER_DAY + 420 + (mix(0xBEEF, 1) % 840) as i64;
    start
        .next_periodic(phase, MIN_PER_WEEK)
        .plus_days(7 * (week - 1))
}
pub fn source(path: &Path, seed: u64, cash: u32, compete: bool) -> Result<Sim> {
    let mut s = Sim::create(path, pack()?, seed, 0, brain(None))?;
    for (i, name) in ["Зоя Таль", "Лев Лист", "Мира Сад", "Ник Склон"]
        .into_iter()
        .enumerate()
    {
        s.add_person(PersonSpec {
            name: name.into(),
            sex: if i % 2 == 0 { Sex::Female } else { Sex::Male },
            age: 30,
            district: None,
            profession: None,
            cash_uah: Some(if i == 0 { cash as f64 } else { 60000. }),
            traits: None,
            about: String::new(),
            real: false,
            brief: CastBrief::Realistic,
        })?;
    }
    let t = s.world.now;
    for to in CONTACTS {
        let a = s.act_now(
            1,
            "Знакомство",
            vec![Primitive::Message {
                to,
                text: "Привет, мы соседи.".into(),
            }],
            t,
        )?;
        ensure!(a[0].ok, "fixture acquaintance failed");
    }
    if compete {
        let at = slot(t, 1).plus_minutes(-60);
        s.run_until(at)?;
        s.act_now(
            4,
            "Другая встреча",
            vec![
                Choice {
                    activity: "invite".into(),
                    who: 2,
                    text: "у башни".into(),
                    ..Default::default()
                }
                .primitive(),
            ],
            at,
        )?;
    }
    Ok(s)
}
pub fn reopen(s: Sim, path: &Path) -> Result<Sim> {
    let expected = (s.world.now, s.world.digest());
    let Sim { pack, store, .. } = s;
    drop(store);
    let restored = Sim::open_saved(path, pack, brain(None))?;
    ensure!(
        expected == (restored.world.now, restored.world.digest()),
        "reopen mismatch"
    );
    Ok(restored)
}
