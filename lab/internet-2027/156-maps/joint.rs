// Disposable joint build only. All steps are assigned; no real-world lookups.
use aiworld_core::{
    events::Event,
    index as i, maps as m,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Delta,
    pack::Pack,
    registry as r,
    sim::Sim,
};
use anyhow::{Context, Result, ensure};
use serde_json::json;
use std::path::Path;
const WORLD: &str = "maps-156";
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Result<Pack> {
    Pack::load(Path::new("data/world/kyiv-2019"))
}
fn reg(
    s: &mut Sim,
    actor: u32,
    action: r::Action,
    target: Option<r::ObjectRef>,
) -> Result<r::ObjectRef> {
    let req = r::Request {
        world_id: WORLD.into(),
        actor,
        request_id: format!("r:{}", s.world.journal_revision),
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        action,
        target,
    };
    let a = s.registry_command(
        r::Access::Enabled {
            world_id: WORLD,
            actor: Some(actor),
        },
        req,
    )?;
    ensure!(a.accepted, "{a:?}");
    a.result.context("no registry result")
}
struct Current<'a> {
    sim: &'a Sim,
    site: r::ObjectRef,
    // Built solely from map and registry public projections, not raw contacts.
    title: String,
    district: String,
    source: u64,
    business: u32,
}
impl<'a> Current<'a> {
    fn new(s: &'a Sim, site: &r::ObjectRef, business: u32) -> Result<Self> {
        let all = m::snapshot(s, WORLD, "kyiv")?;
        let row = all["points"]
            .as_array()
            .unwrap()
            .iter()
            .find(|row| row["business"] == business)
            .context("no card")?;
        Ok(Self {
            sim: s,
            site: site.clone(),
            title: row["name"].as_str().unwrap().to_owned(),
            district: row["district"].as_str().unwrap().to_owned(),
            source: row["source_seq"].as_u64().context("missing edition")?,
            business,
        })
    }
    fn allowed(&self) -> bool {
        self.sim
            .read_registry(
                r::Access::Enabled {
                    world_id: WORLD,
                    actor: None,
                },
                |d| {
                    d.by_owner(r::Owner::Business(self.business))
                        .into_iter()
                        .any(|c| c.target == self.site && c.name == self.title)
                },
            )
            .unwrap_or(false)
    }
    fn target(&self) -> i::Target {
        i::Target {
            world_id: WORLD.into(),
            kind: i::Kind::Site,
            id: self.site.id,
            version: self.source,
            app_id: None,
        }
    }
}
impl i::Source for Current<'_> {
    fn head(&self) -> Option<i::Head<'_>> {
        Some(i::Head {
            world_id: WORLD,
            revision: self.sim.world.journal_revision as u64,
            at_minute: self.sim.world.now.0,
        })
    }
    fn keys(&self) -> Vec<i::Key> {
        vec![self.target().key()]
    }
    fn find(&self, viewer: i::Viewer, key: i::Key) -> Option<i::Metadata> {
        (viewer == i::Viewer::Observer && key == self.target().key() && self.allowed()).then(|| {
            i::Metadata {
                target: self.target(),
                source_seq: self.source,
                published_minute: self.sim.world.now.0,
                expires_minute: None,
                language: None,
                status: i::Status::Live,
                visibility: i::Visibility::Public,
                public_context: true,
                listed: true,
            }
        })
    }
    fn open(&self, viewer: i::Viewer, target: &i::Target) -> Option<i::Content<'_>> {
        (viewer == i::Viewer::Observer && *target == self.target() && self.allowed()).then(|| {
            i::Content {
                target: target.clone(),
                title: &self.title,
                text: &self.district,
            }
        })
    }
}
fn main() -> Result<()> {
    let dir = std::env::args().nth(1).context("pass empty directory")?;
    for seed in [
        156001, 156002, 156101, 156102, 156103, 156104, 156105, 156106,
    ] {
        let db = Path::new(&dir).join(format!("joint-{seed}.db"));
        let mut s = Sim::create(&db, pack()?, seed, 64, brain())?;
        let owner = s
            .world
            .residents
            .values()
            .find(|r| r.age(s.world.now) >= 18 && !r.real && r.city == "kyiv")
            .context("adult")?
            .id;
        let business = s.world.businesses.keys().copied().max().unwrap_or(0) + 1;
        let name = "Тихий двор";
        let e = Event::Effects {
            id: owner,
            cause: "test".into(),
            effects: vec![(
                owner,
                Delta::FoundBusiness {
                    id: business,
                    name: name.into(),
                    archetype: "food_venue".into(),
                    pitch: "".into(),
                    fit: 0.5,
                    capital_minor: 5000,
                    city: "kyiv".into(),
                    district: "pecherskyi".into(),
                    target_staff: 1,
                    wage_minor: 1000,
                },
            )],
        };
        s.store.append(s.world.now, &e)?;
        s.world.apply(s.world.now, &e);
        let site = reg(
            &mut s,
            owner,
            r::Action::CreateSite {
                name: name.into(),
                app: None,
                business_id: Some(business),
                visibility: r::Visibility::PublicWithOwner,
            },
            None,
        )?;
        let mut index = i::Index::enabled(WORLD);
        let mut prev = None;
        let mut version = 0;
        for district in ["podilskyi", "obolonskyi"] {
            let req = m::Request {
                world_id: WORLD.into(),
                request_id: format!("p:{version}"),
                expected_revision: s.world.journal_revision,
                expected_minute: s.world.now.0,
                actor: owner,
                business,
                version,
                action: m::Action::Publish {
                    listing: m::Listing {
                        district: district.into(),
                        hours: None,
                    },
                },
            };
            version = m::execute(&mut s, WORLD, req)?["revision"]
                .as_i64()
                .unwrap();
            let view = Current::new(&s, &site, business)?;
            if let Some(old) = &prev {
                ensure!(index.resolve(&view, i::Viewer::Observer, old).is_none());
            }
            index.sync(&view)?;
            let hits = index.page(&view, i::Viewer::Observer, Some(district), None, 4)?;
            ensure!(hits.len() == 1 && hits[0].text == district && hits[0].target.id == site.id);
            ensure!(i::Index::enabled("foreign").sync(&view).is_err());
            prev = Some(view.target());
        }
        drop(s);
        let mut s = Sim::open_saved(&db, pack()?, brain())?;
        ensure!(
            index
                .resolve(
                    &Current::new(&s, &site, business)?,
                    i::Viewer::Observer,
                    prev.as_ref().unwrap()
                )
                .is_some()
        );
        let hidden = reg(
            &mut s,
            owner,
            r::Action::Visibility {
                visibility: r::Visibility::Public,
            },
            Some(site.clone()),
        )?;
        let denied = Current::new(&s, &hidden, business)?;
        ensure!(!denied.allowed());
        ensure!(
            index
                .resolve(&denied, i::Viewer::Observer, prev.as_ref().unwrap())
                .is_none()
        );
        index.sync(&denied)?;
        ensure!(
            index
                .page(&denied, i::Viewer::Observer, Some("obolonskyi"), None, 4)?
                .is_empty()
        );
        println!(
            "{}",
            json!({"seed":seed,"site":site.id,"business":business,"revision":version,"hits":2,"foreign_denials":2,"restored":true,"after_withdrawal":0})
        );
    }
    Ok(())
}
