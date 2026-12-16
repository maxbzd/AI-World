//! TEMPORARY joint test. Real #83 Index, real #96 Policy, real #119 saves.
//! #81 accounts are NOT supplied by these branches. These identifiers are
//! a synthetic Gate fixture here only, never part of the playing path.
use aiworld_core::forums::{Action, Query, Request, Rules, Service, Session, Sort, Status};
use aiworld_core::mind::{Brain, CacheMode};
use aiworld_core::mock::MockMind;
use aiworld_core::pack::Pack;
use aiworld_core::policy as p;
use aiworld_core::sim::Sim;
use aiworld_core::social::reactions as rx;
use serde_json::Value;
use std::path::Path;
const APP: u64 = 119;
const W: &str = "joint-119";
fn pack() -> Pack {
    Pack::load(
        Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../data/world/kyiv-2019")
            .as_path(),
    )
    .unwrap()
}
fn account(id: u32) -> u64 {
    10_000 + u64::from(id)
}
struct Current<'a>(&'a Session, &'a [u32]);
impl Current<'_> {
    fn visible(&self, viewer: Option<u32>, id: u64) -> Option<Value> {
        let q = Query::Open {
            thread: id,
            archive: false,
            order: Sort::Top,
            offset: 0,
        };
        let page = self.0.view(W, viewer, q).ok()?;
        let root = &page["data"]["question"];
        (root["service_key"] == "reddit"
            && page["data"]["section"]["rules"]["members_only"] == false)
            .then(|| root.clone())
    }
}
impl rx::Gate for Current<'_> {
    fn controls(&self, id: u32, a: u64) -> bool {
        self.1.contains(&id) && a == account(id)
    }
    fn personal(&self, a: u64) -> bool {
        self.1.iter().any(|&r| account(r) == a)
    }
    fn profile(&self, _: Option<u64>, a: u64) -> Option<rx::Profile> {
        self.personal(a).then(|| rx::Profile {
            account_id: a,
            app_id: APP,
            service_key: "reddit".into(),
            display_name: format!("Тест {a}"),
            handle: format!("u{a}"),
        })
    }
    fn original(&self, viewer: Option<u64>, post: u32) -> Option<rx::Material> {
        let id = match viewer {
            Some(a) => Some(*self.1.iter().find(|&&r| account(r) == a)?),
            None => None,
        };
        let root = self.visible(id, u64::from(post))?;
        Some(rx::Material {
            post_id: post,
            app_id: APP,
            account_id: account(root["author"].as_u64()?.try_into().ok()?),
            format: "thread".into(),
            created_minute: root["at_minute"].as_i64()?,
            visibility: rx::Visibility::Public,
            text: root["text"].as_str()?.into(),
            origin_post_id: None,
            expires_minute: None,
            estimated_likes: None,
            estimated_comments: None,
        })
    }
    fn next_post_id(&self) -> Option<u32> {
        None
    }
}
impl p::Source for Current<'_> {
    fn head(&self) -> Option<p::Head<'_>> {
        let cat = self
            .0
            .view(
                W,
                None,
                Query::Sections {
                    service: Service::Reddit,
                    offset: 0,
                },
            )
            .ok()?;
        Some(p::Head {
            world_id: W,
            revision: cat["revision"].as_u64()?,
            at_minute: cat["at_minute"].as_i64()?,
        })
    }
    fn resolve(&self, x: p::Lookup<'_>) -> Option<p::Entry> {
        let t = x.target;
        if t.kind != p::Kind::Post
            || t.world_id != W
            || t.app_id != Some(APP)
            || t.version.is_some()
        {
            return None;
        }
        let who = match x.viewer {
            p::Viewer::Observer => None,
            p::Viewer::Resident(id) => Some(id),
            _ => return None,
        };
        let root = self.visible(who, t.id)?;
        Some(p::Entry {
            target: t.clone(),
            created_minute: root["at_minute"].as_i64()?,
            expires_minute: None,
            rights: p::Rights {
                readable: true,
                indexed: true,
                ..Default::default()
            },
            text: root["text"].as_str()?.into(),
            count: None,
            origin: None,
        })
    }
}
fn write(s: &mut Session, actor: u32, payload: Action) -> u64 {
    let r = Request {
        world_id: W.into(),
        request_id: format!("issue-{}", s.revision()),
        expected_revision: s.revision(),
        expected_minute: s.now().0,
        actor,
        payload,
    };
    let answer = s.execute(actor, r).unwrap();
    assert!(answer.accepted, "{answer:?}");
    answer.event_ids[0]
}
fn mind() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
#[test]
fn origin_rechecked_under_real_reactions_and_policy() {
    let path = std::env::temp_dir().join(format!("joint-forums119-{}.db", std::process::id()));
    let sim = Sim::create(&path, pack(), 11983, 32, mind()).unwrap();
    let ids: Vec<_> = sim
        .world
        .residents
        .values()
        .filter(|r| r.age(sim.world.now) >= 18)
        .map(|r| r.id)
        .collect();
    drop(sim);
    let open = || Session::open(&path, pack(), W, true).unwrap();
    let mut s = open();
    let section = write(
        &mut s,
        ids[0],
        Action::Create {
            service: Service::Reddit,
            title: "Мастерская".into(),
            rules: Rules {
                text: "По существу".into(),
                voting: true,
                members_only: false,
            },
        },
    );
    let q = write(
        &mut s,
        ids[1],
        Action::Ask {
            section,
            text: "Ткань для декораций".into(),
            batch: None,
        },
    );
    let mut index = rx::Index::default();
    let mut parent = q;
    let mut target = rx::Target::Post;
    for (actor, kind, text) in [
        (ids[2], rx::Kind::Comment, "У меня остался рулон"),
        (ids[3], rx::Kind::Reply, "Какой цвет?"),
    ] {
        let r = rx::Request {
            request_id: format!("issue-{}", s.revision()),
            world_id: W.into(),
            expected_revision: s.revision(),
            actor_account_id: account(actor),
            kind,
            target_kind: target,
            target_id: parent,
            payload: rx::Payload {
                text: Some(text.into()),
                ..Default::default()
            },
        };
        let c = rx::Context {
            world_id: W,
            now: s.now().0,
            revision: s.revision(),
            principal: actor,
        };
        let g = Current(&s, &ids);
        let prepared = index.prepare(&g, c, &r).unwrap();
        index.apply(&g, c, &prepared).unwrap();
        parent = write(
            &mut s,
            actor,
            Action::Reply {
                parent,
                text: text.into(),
                total_minor: None,
            },
        );
        assert_eq!(prepared.event_id, parent);
        target = rx::Target::Comment;
    }
    let pid = q.try_into().unwrap();
    let t = p::Target::post(W, APP, pid);
    let g = Current(&s, &ids);
    let visible = index.thread(&g, None, pid, 0, 0, 10).unwrap();
    assert_eq!(visible.counts.comments, 2);
    assert!(
        visible
            .comments
            .iter()
            .any(|r| r.event_id == parent && r.parent_id == Some(parent - 1))
    );
    let policy = p::Policy::new(Some(&g), p::Viewer::Observer);
    assert_eq!(policy.search(&[t.clone()], "ТКАНЬ").len(), 1);
    assert!(policy.open(&p::Target::post("fork", APP, pid)).is_none());
    let mut sim = Sim::open_saved(&path, pack(), mind()).unwrap();
    sim.run_until(sim.world.now.plus_minutes(15)).unwrap();
    assert!(policy.open(&t).is_none());
    let mut now = open();
    write(
        &mut now,
        ids[0],
        Action::Moderate {
            thread: q,
            status: Status::Closed,
        },
    );
    let reopened = open();
    let current = Current(&reopened, &ids);
    let after = p::Policy::new(Some(&current), p::Viewer::Observer);
    assert!(after.open(&t).is_none());
    assert!(after.refresh_hit(&t).is_none());
    assert!(after.search(&[t], "ткань").is_empty());
    assert!(index.thread(&current, None, pid, 15, 0, 10).is_none());
    drop(reopened);
    drop(now);
    drop(s);
    drop(sim);
    std::fs::remove_file(path).unwrap();
}
