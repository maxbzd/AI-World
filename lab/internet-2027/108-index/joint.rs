//! Disposable build only: actual #92 registry, #100 routes, #96 decisions,
//! one #108 index. All commands are assigned, not natural usage statistics.
use aiworld_core::{
    addresses as a, index as i,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    policy as p, registry as r,
    sim::Sim,
};
use anyhow::{Context, Result, ensure};
use serde_json::json;
use std::path::Path;

const WORLD: &str = "net108-joint";
const ADDRESS: &str = "circle108.sim";
fn pack() -> Result<Pack> {
    Pack::load(Path::new("data/world/kyiv-2019"))
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn reg(
    s: &mut Sim,
    actor: u32,
    target: Option<&r::ObjectRef>,
    action: r::Action,
) -> Result<r::ObjectRef> {
    let req = r::Request {
        request_id: format!("reg:{}", s.world.journal_revision),
        world_id: WORLD.into(),
        actor,
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        target: target.cloned(),
        action,
    };
    let out = s.registry_command(
        r::Access::Enabled {
            world_id: WORLD,
            actor: Some(actor),
        },
        req,
    )?;
    ensure!(out.accepted && out.reason == r::Reason::Applied, "{out:?}");
    out.result.context("registry reference")
}
fn address(s: &mut Sim, actor: u32, action: a::Action) -> Result<()> {
    let req = a::Request {
        request_id: format!("addr:{}", s.world.journal_revision),
        world_id: WORLD.into(),
        actor,
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        target: ADDRESS.into(),
        action,
    };
    let access = a::Access::Enabled {
        world_id: WORLD,
        actor: Some(actor),
    };
    let paid = s.address_command(access, req.clone())?;
    ensure!(
        paid.accepted && paid.reason == a::Reason::Applied,
        "{paid:?}"
    );
    let after = s.world.residents[&actor].cash_minor;
    let replay = s.address_command(access, req)?;
    ensure!(
        replay.accepted
            && replay.reason == a::Reason::Replayed
            && replay.event_ids == paid.event_ids
            && s.world.residents[&actor].cash_minor == after
    );
    Ok(())
}
fn bind(s: &mut Sim, actor: u32, site: &r::ObjectRef) -> Result<a::Link> {
    let page = a::ObjectRef {
        world_id: WORLD.into(),
        kind: a::Kind::Site,
        id: site.id,
        version: site.version.unwrap(),
        site_id: None,
    };
    address(s, actor, a::Action::Bind { page: page.clone() })?;
    let read = a::Access::Enabled {
        world_id: WORLD,
        actor: None,
    };
    let a::Resolution::Open { link } = s.read_addresses(read, |d| d.lookup(ADDRESS, None))? else {
        anyhow::bail!("address not open")
    };
    ensure!(link.destination == page);
    Ok(link)
}

struct Document {
    id: r::ObjectRef,
    source: u64,
    at: i64,
    link: Option<a::Link>,
}
impl Document {
    fn target(&self) -> i::Target {
        i::Target {
            world_id: self.id.world_id.clone(),
            kind: if self.id.kind == r::Kind::Site {
                i::Kind::Site
            } else {
                i::Kind::App
            },
            id: self.id.id,
            version: self.id.version.unwrap(),
            app_id: None,
        }
    }
    fn pin(&self) -> p::Target {
        serde_json::from_value(serde_json::to_value(self.target()).unwrap()).unwrap()
    }
}

struct Gate<'a> {
    sim: &'a Sim,
    rows: Vec<(&'a Document, Option<String>)>,
}
impl<'a> Gate<'a> {
    fn new(sim: &'a Sim, docs: &[&'a Document]) -> Self {
        let mut gate = Self { sim, rows: vec![] };
        for &d in docs {
            let name = gate.card(d, None).map(|c| c.name);
            gate.rows.push((d, name));
        }
        gate
    }
    fn card(&self, d: &Document, actor: Option<u32>) -> Option<r::Card> {
        if let Some(id) = actor
            && !self.sim.world.residents.get(&id)?.alive
        {
            return None;
        }
        match d.id.kind {
            r::Kind::Site => {
                let link = d.link.as_ref()?;
                let access = a::Access::Enabled {
                    world_id: WORLD,
                    actor,
                };
                let a::Resolution::Open { link: current } =
                    self.sim.read_addresses(access, |d| d.follow(link)).ok()?
                else {
                    return None;
                };
                if current != *link
                    || current.destination.id != d.id.id
                    || current.destination.kind != a::Kind::Site
                    || Some(current.destination.version) != d.id.version
                {
                    return None;
                }
            }
            r::Kind::App => (),
            _ => return None,
        }
        let access = r::Access::Enabled {
            world_id: WORLD,
            actor,
        };
        let r::Resolution::Open { card } = self
            .sim
            .read_registry(access, |dir| dir.resolve(&d.id))
            .ok()?
        else {
            return None;
        };
        (card.target == d.id).then_some(card)
    }
    fn policy(&self, v: i::Viewer) -> Option<p::Policy<'_>> {
        let viewer = match v {
            i::Viewer::Observer => p::Viewer::Observer,
            i::Viewer::Resident(id) => p::Viewer::Resident(id),
            _ => return None,
        };
        Some(p::Policy::new(Some(self), viewer))
    }
}
impl p::Source for Gate<'_> {
    fn head(&self) -> Option<p::Head<'_>> {
        let rev = u64::try_from(self.sim.world.journal_revision).ok()?;
        let archive = p::r6::Archive {
            sim: self.sim,
            world_id: WORLD,
            revision: rev,
        };
        let h = archive.head()?;
        Some(p::Head {
            world_id: WORLD,
            revision: h.revision,
            at_minute: h.at_minute,
        })
    }
    fn resolve(&self, q: p::Lookup<'_>) -> Option<p::Entry> {
        let actor = match q.viewer {
            p::Viewer::Observer => None,
            p::Viewer::Resident(id) => Some(id),
            _ => return None,
        };
        let &(d, _) = self.rows.iter().find(|(d, _)| d.pin() == *q.target)?;
        let card = self.card(d, actor)?;
        let indexed = match card.details {
            r::Details::App { status, .. } => status == "live",
            r::Details::Site { .. } => true,
        };
        Some(p::Entry {
            target: d.pin(),
            created_minute: d.at,
            expires_minute: None,
            rights: p::Rights {
                readable: true,
                indexed,
                ..Default::default()
            },
            text: card.name,
            count: None,
            origin: None,
        })
    }
}
impl i::Source for Gate<'_> {
    fn head(&self) -> Option<i::Head<'_>> {
        let h = p::Source::head(self)?;
        Some(i::Head {
            world_id: WORLD,
            revision: h.revision,
            at_minute: h.at_minute,
        })
    }
    fn keys(&self) -> Vec<i::Key> {
        self.rows.iter().map(|(d, _)| d.target().key()).collect()
    }
    fn find(&self, v: i::Viewer, key: i::Key) -> Option<i::Metadata> {
        let &(d, _) = self.rows.iter().find(|(d, _)| d.target().key() == key)?;
        self.policy(v)?
            .decide(p::Action::Find, &d.pin())
            .allowed
            .then(|| i::Metadata {
                target: d.target(),
                source_seq: d.source,
                published_minute: d.at,
                expires_minute: None,
                language: None,
                status: i::Status::Live,
                visibility: i::Visibility::Public,
                listed: true,
                public_context: true,
            })
    }
    fn open(&self, v: i::Viewer, target: &i::Target) -> Option<i::Content<'_>> {
        let (d, text) = self.rows.iter().find(|(d, _)| d.target() == *target)?;
        let current = self.policy(v)?.open(&d.pin())?;
        let title = text.as_deref()?;
        (current.text == title).then(|| i::Content {
            target: d.target(),
            title,
            text: "",
        })
    }
}

fn check(
    s: &Sim,
    reader: u32,
    idx: &mut i::Index,
    app: &Document,
    site: &Document,
    query: &str,
    visible: bool,
) -> Result<()> {
    let gate = Gate::new(s, &[app, site]);
    let viewer = i::Viewer::Resident(reader);
    let policy = gate.policy(viewer).unwrap();
    ensure!(
        policy.open(&app.pin()).is_some() && !policy.decide(p::Action::Find, &app.pin()).allowed
    );
    ensure!(policy.decide(p::Action::Find, &site.pin()).allowed == visible);
    let before = (s.world.digest(), s.world.journal_revision, s.world.now);
    idx.sync(&gate).unwrap();
    let list = idx.page(&gate, viewer, None, None, 50).unwrap();
    let hits = idx.page(&gate, viewer, Some(query), None, 50).unwrap();
    ensure!(list == hits && hits.len() == usize::from(visible));
    if visible {
        ensure!(hits[0].target == site.target() && hits[0].source_seq == site.source);
    }
    ensure!(idx.resolve(&gate, viewer, &site.target()).is_some() == visible);
    ensure!(idx.resolve(&gate, viewer, &app.target()).is_none());
    ensure!(before == (s.world.digest(), s.world.journal_revision, s.world.now));
    Ok(())
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    let seed: u64 = args[1].parse()?;
    let db = Path::new(&args[2]);
    let mut s = Sim::create(db, pack()?, seed, 12, brain())?;
    let author = s
        .world
        .residents
        .values()
        .find(|r| r.alive && (20..=45).contains(&r.age(s.world.now)))
        .context("adult")?
        .id;
    let p = s.act_now(
        author,
        "игровой прототип",
        vec![Primitive::CreateWork {
            work: "app".into(),
            title: "Макет108".into(),
        }],
        s.world.now,
    )?;
    ensure!(p.len() == 1 && p[0].ok);
    s.run_until(s.world.now.plus_days(200))?;
    let at = s.world.now.0;
    let reader = s
        .world
        .residents
        .values()
        .find(|r| r.id != author && r.alive && r.age(s.world.now) >= 18)
        .context("reader")?
        .id;
    let app_id = reg(
        &mut s,
        author,
        None,
        r::Action::PublishWork {
            work_id: 1,
            business_id: None,
            visibility: r::Visibility::Public,
        },
    )?;
    let app = Document {
        id: app_id,
        source: s.world.journal_revision as u64,
        at,
        link: None,
    };
    let site_id = reg(
        &mut s,
        author,
        None,
        r::Action::CreateSite {
            name: "Кружок108".into(),
            app: None,
            business_id: None,
            visibility: r::Visibility::Public,
        },
    )?;
    let seq = s.world.journal_revision as u64;
    let before = s.world.residents[&author].cash_minor;
    address(
        &mut s,
        author,
        a::Action::Register {
            days: 1,
            amount_minor: 100,
        },
    )?;
    let site = Document {
        link: Some(bind(&mut s, author, &site_id)?),
        id: site_id,
        source: seq,
        at,
    };
    let mut idx = i::Index::enabled(WORLD);
    check(&s, reader, &mut idx, &app, &site, "КРУЖОК108", true)?;
    let old = site.target();
    drop(s);
    let mut s = Sim::open_saved(db, pack()?, brain())?;
    let mut fresh = i::Index::enabled(WORLD);
    check(&s, reader, &mut fresh, &app, &site, "кружок108", true)?;
    ensure!(fresh == idx);
    let edited = reg(
        &mut s,
        author,
        Some(&site.id),
        r::Action::Rename {
            name: "Майстерня108".into(),
        },
    )?;
    check(&s, reader, &mut idx, &app, &site, "кружок108", false)?;
    let seq = s.world.journal_revision as u64;
    let new = Document {
        link: Some(bind(&mut s, author, &edited)?),
        id: edited,
        source: seq,
        at,
    };
    check(&s, reader, &mut idx, &app, &new, "майстерня108", true)?;
    let gate = Gate::new(&s, &[&new, &app]);
    ensure!(
        idx.resolve(&gate, i::Viewer::Resident(reader), &old)
            .is_none()
    );
    ensure!(
        idx.page(
            &gate,
            i::Viewer::Resident(reader),
            Some("кружок108"),
            None,
            50
        )
        .unwrap()
        .is_empty()
    );
    let hidden = reg(
        &mut s,
        author,
        Some(&new.id),
        r::Action::Visibility {
            visibility: r::Visibility::Private,
        },
    )?;
    check(&s, reader, &mut idx, &app, &new, "майстерня108", false)?;
    drop(s);
    let mut s = Sim::open_saved(db, pack()?, brain())?;
    check(
        &s,
        reader,
        &mut i::Index::enabled(WORLD),
        &app,
        &new,
        "майстерня108",
        false,
    )?;
    let restored = reg(
        &mut s,
        author,
        Some(&hidden),
        r::Action::Visibility {
            visibility: r::Visibility::Public,
        },
    )?;
    let seq = s.world.journal_revision as u64;
    let again = Document {
        link: Some(bind(&mut s, author, &restored)?),
        id: restored,
        source: seq,
        at,
    };
    check(&s, reader, &mut idx, &app, &again, "майстерня108", true)?;
    address(&mut s, author, a::Action::Unbind)?;
    check(&s, reader, &mut idx, &app, &again, "майстерня108", false)?;
    let cost = before - s.world.residents[&author].cash_minor;
    ensure!(cost == 100 && at == s.world.now.0);
    println!(
        "{}",
        json!({"seed":seed,"stage":"joint","world_id":WORLD,"actor":author,"reader":reader,
        "at_minute":at,"site":site.target(),"source_seq":site.source,"edited_seq":new.source,"restored_seq":again.source,
        "app":app.target(),"prototype_indexed":false,"route_cost_minor_with_replays":cost,
        "open_reopen_old_edited_private_reopen_restored_unbound":[1,1,0,1,0,0,1,0]})
    );
    Ok(())
}
