// Temporary combination only. Drive the production #161 current projection,
// through the actual #96 policy for both direct open and discoverability.
use aiworld_core::{
    connections161::{self as c, Input, Service},
    policy::{Action, Entry, Head, Kind, Lookup, Policy, Rights, Source, Target, Viewer},
};
use anyhow::{Result, ensure};
use serde_json::{Value, json};
use std::path::Path;
struct Live<'a> {
    db: &'a Path,
    pack: &'a Path,
    actor: u32,
    stamp: String,
}
impl Live<'_> {
    fn read(&self) -> Option<Value> {
        c::handle(
            self.db,
            self.pack,
            Input::View {
                actor: self.actor,
                service: Service::Tinder,
            },
        )
        .ok()
    }
}
impl Source for Live<'_> {
    fn head(&self) -> Option<Head<'_>> {
        let r = self.read()?;
        if !r["on"].as_bool()? || r["scope"].as_str()? != self.stamp {
            return None;
        }
        Some(Head {
            world_id: &self.stamp,
            // Both monotone counters matter: the game can change eligibility without a private choice.
            revision: r["head"].as_u64()?.checked_add(r["rev"].as_u64()?)?,
            at_minute: r["minute"].as_i64()?,
        })
    }
    fn resolve(&self, q: Lookup<'_>) -> Option<Entry> {
        if q.viewer != Viewer::Resident(self.actor)
            || q.target.kind != Kind::Resident
            || q.target.version.is_some()
            || q.target.app_id != Some(161)
            || q.target.world_id != self.stamp
        {
            return None;
        }
        let v = self.read()?;
        let a = v["view"]["cards"]
            .as_array()?
            .iter()
            .find(|v| v["id"].as_u64() == Some(q.target.id))?;
        Some(Entry {
            target: q.target.clone(),
            created_minute: 0,
            expires_minute: None,
            rights: Rights {
                readable: true,
                indexed: true,
                ..Default::default()
            },
            text: a["name"].as_str()?.to_string(),
            count: None,
            origin: None,
        })
    }
}
fn main() -> Result<()> {
    let d = std::env::args().nth(1).unwrap();
    let db = Path::new(&d);
    let pack = Path::new("data/world/kyiv-2019");
    let status = || c::handle(db, pack, Input::Status);
    let h = status()?;
    let ids = h["actors"].as_array().unwrap();
    let (a, b) = (
        ids[0]["id"].as_u64().unwrap() as u32,
        ids[1]["id"].as_u64().unwrap() as u32,
    );
    let mut n = 0;
    let mut step = |actor: u32, act: Value| -> Result<Value> {
        let h = status()?;
        n += 1;
        c::handle(
            db,
            pack,
            serde_json::from_value(
                json!({"kind":"apply","request":{"id":format!("joint{n}"),"scope":h["scope"],"head":h["head"],"rev":h["rev"],"minute":h["minute"],"actor":actor,"service":"tinder","act":act}}),
            )?,
        )
    };
    step(0, json!({"kind":"switch","on":true}))?;
    ensure!(
        step(a, json!({"kind":"join","mode":"dating","autonomous":false})).is_err(),
        "#76 Off ignored"
    );
    for id in [a, b] {
        step(
            id,
            json!({"kind":"join","mode":"friends","autonomous":false}),
        )?;
    }
    let live = Live {
        db,
        pack,
        actor: a,
        stamp: h["scope"].as_str().unwrap().into(),
    };
    let key = Target {
        world_id: live.stamp.clone(),
        kind: Kind::Resident,
        id: b as u64,
        version: None,
        app_id: Some(161),
    };
    let policy = Policy::new(Some(&live), Viewer::Resident(a));
    ensure!(policy.refresh_hit(&key).is_some() && policy.open(&key).is_some());
    ensure!(!policy.decide(Action::Forward, &key).allowed);
    let mut versioned = key.clone();
    versioned.version = Some(1);
    ensure!(policy.open(&versioned).is_none());
    ensure!(
        Policy::new(Some(&live), Viewer::Resident(b))
            .open(&key)
            .is_none()
    );
    ensure!(
        Policy::new(Some(&live), Viewer::Observer)
            .open(&key)
            .is_none()
    );
    step(b, json!({"kind":"block","peer":a}))?;
    ensure!(policy.refresh_hit(&key).is_none() && policy.open(&key).is_none());
    println!(
        "actual #76 fixture: Off denies dating, allows friendship; actual #96: find/open allowed before block, observer/forward denied, stale target hidden after block"
    );
    Ok(())
}
