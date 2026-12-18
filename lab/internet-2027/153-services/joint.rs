//! Disposable #96 + #148 + #153 joint. Only the already filtered local owner view.
use aiworld_core::{
    composer as c,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    policy as p,
    services::{Kind, Op, Owner, Request, Source, Spec},
    sim::Sim,
    time::SimTime,
};
use anyhow::{Context, Result, ensure};
use std::path::Path;
struct Adapter<'a, 'b> {
    owner: &'a Owner<'b>,
    world: String,
    actor: u32,
    leaf: i64,
    created_minute: i64,
}
impl p::Source for Adapter<'_, '_> {
    fn head(&self) -> Option<p::Head<'_>> {
        let d = self.owner.desk(0).ok()?;
        (d.world_id == self.world).then_some(p::Head {
            world_id: &self.world,
            revision: d.revision as u64,
            at_minute: d.now,
        })
    }
    fn resolve(&self, l: p::Lookup<'_>) -> Option<p::Entry> {
        if l.viewer != p::Viewer::Resident(self.actor)
            || l.target.kind != p::Kind::Page
            || l.target.version != Some(1)
            || l.target.world_id != self.world
        {
            return None;
        }
        let id = i64::try_from(l.target.id).ok()?;
        if id != self.leaf {
            return None;
        }
        let d = self.owner.desk(id.checked_sub(1)?).ok()?;
        let v = d
            .cards
            .into_iter()
            .find(|x| x.id == id && l.target.app_id == Some(x.endpoint as u64))?;
        // A private leaf in #96's namespace, not an independent publication; #153
        // revalidates the underlying route and all grants before exposing ANY title.
        Some(p::Entry {
            target: l.target.clone(),
            created_minute: self.created_minute,
            expires_minute: None,
            rights: p::Rights {
                readable: true,
                ..Default::default()
            },
            text: v.title,
            count: None,
            origin: None,
        })
    }
}
fn op(o: &Owner<'_>, op: Op) -> Result<i64> {
    let d = o.desk(0)?;
    o.submit(
        Request {
            world_id: d.world_id,
            actor: d.actor,
            expected_revision: d.revision,
            expected_minute: d.now,
            request_id: format!("j{}", d.revision),
            op,
        },
        true,
    )?
    .event
    .context("no event")
}
fn act(o: &c::Owner<'_>, intent: c::Intent) -> Result<c::Reply> {
    let d = o.desk(0)?;
    let r = o.submit(c::Request {
        world_id: d.world_id,
        actor: d.actor,
        expected_revision: d.revision,
        expected_minute: d.now_minute,
        request_id: format!("cmp{}", d.revision),
        intent,
    })?;
    ensure!(r.accepted, "composer {}", r.reason);
    Ok(r)
}
fn main() -> Result<()> {
    let raw = std::env::args()
        .nth(1)
        .context("Fresh synthetic world file required")?;
    let db = Path::new(&raw);
    let pack = Pack::load(Path::new("data/world/kyiv-2019"))?;
    let mut sim = Sim::open_saved(
        db,
        Pack::load(Path::new("data/world/kyiv-2019"))?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    sim.run_until(SimTime(7095))?;
    let actor = sim
        .world
        .alive_ids()
        .into_iter()
        .find(|i| !sim.world.residents[i].real && sim.world.residents[i].age(sim.world.now) >= 18)
        .context("adult")?;
    drop(sim);
    let composer = c::Owner::open(db, &pack, actor, true)?;
    let spec: c::Spec = serde_json::from_value(
        serde_json::json!({"name":"Клуб идей","local_city":false,"slots":[{"role":"host","limit":1,"founder_only":true}],"routes":[{"key":"plan","for_role":"host","needs":[{"role":"host","people":1,"units":1}],"window":{"weekdays":[0,1,2,3,4,5,6],"from":420,"until":1380},"output":{"kind":"plan","goal":"Эскиз клуба","next":"Встреча","days":3}}]}),
    )?;
    let target = act(&composer, c::Intent::Publish { spec, source: None })?
        .target
        .context("target")?;
    act(
        &composer,
        c::Intent::Pledge {
            target,
            role: "host".into(),
            units: 1,
        },
    )?;
    let completed = act(
        &composer,
        c::Intent::Run {
            target,
            route: "plan".into(),
        },
    )?;
    ensure!(completed.event_refs.len() == 2 && completed.cost_minutes == 5);
    let a = Owner::open(db, &pack, actor, true)?;
    let b_id = if actor == 2 { 3 } else { 2 };
    let b = Owner::open(db, &pack, b_id, true)?;
    let d = a.desk(0)?;
    let plan = d
        .sources
        .into_iter()
        .find(|x| matches!(x, Source::Plan { .. }))
        .context("no R6 plan")?;
    let e = op(
        &a,
        Op::Endpoint {
            label: "Кружок".into(),
        },
    )?;
    let f = op(
        &b,
        Op::Endpoint {
            label: "Календарь".into(),
        },
    )?;
    let obj = op(
        &a,
        Op::Object {
            endpoint: e,
            source: plan,
            share: true,
        },
    )?;
    let l = op(
        &a,
        Op::Link {
            spec: Spec {
                from: e,
                to: f,
                input: Kind::Booking,
                output: Kind::Calendar,
            },
        },
    )?;
    op(
        &a,
        Op::Permit {
            root: obj,
            to: f,
            allow: true,
        },
    )?;
    op(
        &b,
        Op::Consent {
            link: l,
            version: 1,
            accept: true,
        },
    )?;
    let leaf = op(
        &a,
        Op::Deliver {
            link: l,
            version: 1,
            object: obj,
        },
    )?;
    let adapter = Adapter {
        owner: &b,
        world: b.desk(0)?.world_id,
        actor: b_id,
        leaf,
        created_minute: b.desk(0)?.now,
    };
    let policy = p::Policy::new(Some(&adapter), p::Viewer::Resident(b_id));
    let t = p::Target {
        world_id: adapter.world.clone(),
        kind: p::Kind::Page,
        id: leaf as u64,
        version: Some(1),
        app_id: Some(f as u64),
    };
    ensure!(policy.open(&t).context("missing timeline item")?.text == "Эскиз клуба");
    ensure!(
        !policy.decide(p::Action::Forward, &t).allowed
            && !policy.decide(p::Action::Find, &t).allowed
    );
    ensure!(
        p::Policy::new(Some(&adapter), p::Viewer::Observer)
            .open(&t)
            .is_none()
    );
    op(
        &a,
        Op::Permit {
            root: obj,
            to: f,
            allow: false,
        },
    )?;
    ensure!(policy.open(&t).is_none());
    println!(
        "{}",
        serde_json::json!({"composer_events":completed.event_refs,"minutes":completed.cost_minutes,"root":obj,"route":l,"calendar":leaf,"policy_open_before":true,"search":false,"forward":false,"observer":false,"open_after_revoke":false})
    );
    Ok(())
}
