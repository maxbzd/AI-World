//! Temporary assembly only. #89's host accounts are synthetic; #119 and #166
//! are real events in the same save. No forum text is copied into a club.
#[path = "../../lab/internet-2027/166-moderation/rig.rs"]
mod rig;
use aiworld_core::{
    forums as f,
    moderation::{Action, Complaint, Finding, View},
    sim::Sim,
    social::boundaries as social,
};
use rig::{Trial, brain, pack};
use serde_json::json;

fn forum(t: &mut Trial, actor: u32, payload: f::Action) -> u64 {
    let mut host = f::Session::open(&t.db, pack(), &t.key, true).unwrap();
    let request = f::Request {
        actor,
        payload,
        world_id: t.key.clone(),
        request_id: format!("f-{}", host.revision()),
        expected_revision: host.revision(),
        expected_minute: host.now().0,
    };
    let result = host.execute(actor, request).unwrap();
    assert!(result.accepted, "{result:?}");
    drop(host);
    t.advance(result.cost_minutes.into());
    result.event_ids[0]
}

/// A single test link, never a generic cast between engine and platform IDs.
/// This is an adapter for assessing the intersection, not a new authority.
struct Link<'a> {
    t: &'a Trial,
    thread: u64,
    quote: i64,
}
const APP: u64 = 1200;
const POST: u32 = 234;
impl social::Gate for Link<'_> {
    fn world_id(&self) -> &str {
        &self.t.key
    }
    fn revision(&self) -> u64 {
        self.t.host.status().unwrap()["revision"].as_u64().unwrap()
    }
    fn now(&self) -> i64 {
        self.t.sim().world.now.0
    }
    fn next_post(&self) -> Option<u32> {
        None
    }
    fn controls(&self, principal: u32, account: u64) -> bool {
        (1..=16).contains(&principal) && u64::from(principal) + 1000 == account
    }
    fn personal_app(&self, account: u64) -> Option<u64> {
        (1001..=1016).contains(&account).then_some(APP)
    }
    fn service_key(&self, app: u64) -> Option<&str> {
        (app == APP).then_some("local")
    }
    fn reachable(&self, _: u64, _: u64) -> bool {
        false
    }
    fn external(&self, viewer: Option<u64>, post: u32) -> Option<social::Material> {
        if post != POST {
            return None;
        }
        let viewer = viewer?;
        let id = u32::try_from(viewer.checked_sub(1000)?).ok()?;
        if !self.controls(id, viewer) {
            return None;
        }
        let card = self
            .t
            .host
            .read(
                &self.t.key,
                id,
                View::Item {
                    group: 3,
                    item: self.quote,
                },
            )
            .ok()?;
        let host = f::Session::open(&self.t.db, pack(), &self.t.key, true).ok()?;
        let question = host
            .view(
                &self.t.key,
                Some(id),
                f::Query::Open {
                    thread: self.thread,
                    archive: false,
                    order: f::Sort::New,
                    offset: 0,
                },
            )
            .ok()?;
        if card["revision"] != question["revision"] || card["at_minute"] != question["at_minute"] {
            return None;
        }
        Some(social::Material {
            post_id: POST,
            app_id: APP,
            account_id: 1003,
            format: "link".into(),
            visibility: "members".into(),
            created_minute: card["data"]["minute"].as_i64()?,
            origin_post_id: None,
            expires_minute: None,
            text: question["data"]["question"]["text"].as_str()?.to_owned(),
        })
    }
}
impl Link<'_> {
    fn check(&self, s: &social::State, visible: [bool; 3]) {
        let link = social::Link {
            world_id: self.t.key.clone(),
            app_id: APP,
            post_id: POST,
        };
        assert!(s.open(self, None, &link).is_none());
        for (a, ok) in [1001, 1007, 1008].into_iter().zip(visible) {
            assert_eq!(s.open(self, Some(a), &link).is_some(), ok);
            assert_eq!(
                s.search(self, Some(a), APP, &[POST, POST], "летняя").len(),
                usize::from(ok)
            );
        }
    }
    fn filter(&self, s: &mut social::State, command: social::Command) {
        use social::Gate;
        let req = social::Request {
            world_id: self.t.key.clone(),
            request_id: format!("b-{}", self.revision()),
            expected_revision: self.revision(),
            actor_account_id: 1007,
            target_kind: social::Target::Post,
            target_id: POST.into(),
            command,
        };
        let e = s.prepare(self, 7, &req).unwrap();
        s.apply(self, &e).unwrap();
    }
}
fn main() {
    assert_eq!(std::env::var("AIWORLD_MODERATION").as_deref(), Ok("1"));
    let mut args = std::env::args().skip(1);
    let dir = std::path::PathBuf::from(args.next().unwrap());
    std::fs::create_dir(&dir).unwrap();
    for (i, close_first) in [false, true].into_iter().enumerate() {
        let db = dir.join(format!("joint{i}.db"));
        let seed = 16641 + i as u64;
        drop(Sim::create(&db, pack(), seed, 16, brain()).unwrap());
        let mut t = Trial::open(&db);
        t.prepare();
        let section = forum(
            &mut t,
            10,
            f::Action::Create {
                service: f::Service::Local,
                title: "Керамика".into(),
                rules: f::Rules {
                    text: "Только учебные вопросы".into(),
                    voting: false,
                    members_only: false,
                },
            },
        );
        let thread = forum(
            &mut t,
            11,
            f::Action::Ask {
                section,
                text: "Летняя школа: когда встречаемся?".into(),
                batch: None,
            },
        );
        let source = t.write(
            2,
            1,
            Action::Note {
                text: format!("Обсуждение №{thread}"),
            },
        );
        let quote = t.write(3, 3, Action::Quote { source });
        let mut s = social::State::default();
        macro_rules! link {
            () => {
                Link {
                    t: &t,
                    thread,
                    quote,
                }
            };
        }
        link!().check(&s, [true, true, false]);
        link!().filter(&mut s, social::Command::Hide {});
        link!().check(&s, [true, false, false]);
        let case = t.write(
            4,
            3,
            Action::Report {
                item: quote,
                complaint: Complaint::OffTopic,
            },
        );
        let first = t.write(
            5,
            3,
            Action::Decide {
                case,
                finding: Finding::OutsideTopic,
            },
        );
        link!().check(&s, [false, false, false]);
        let appeal = t.write(3, 3, Action::Appeal { case });
        let close = |t: &mut Trial| {
            forum(
                t,
                10,
                f::Action::Moderate {
                    thread,
                    status: f::Status::Closed,
                },
            )
        };
        let mut closed = if close_first { close(&mut t) } else { 0 };
        let review = t.write(
            6,
            3,
            Action::Review {
                case,
                finding: Finding::OnTopic,
            },
        );
        link!().check(&s, [!close_first, false, false]);
        link!().filter(&mut s, social::Command::Unhide {});
        link!().check(&s, [!close_first, !close_first, false]);
        if !close_first {
            closed = close(&mut t);
        }
        t.reload();
        link!().check(&s, [false, false, false]);
        println!(
            "{}",
            json!({"seed":seed,"section":section,"thread":thread,"source":source,
            "quote":quote,"case":case,"first":first,"appeal":appeal,"review":review,"forum_closed":closed})
        );
    }
}
