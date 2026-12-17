//! Test fixture and repeatable operator route. All writes go through Sim's
//! judge or the public moderation API, never an insert into SQLite.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    moderation::{Action, Complaint, Finding, Host, Policy, Receipt, Request, View},
    pack::Pack,
    sim::Sim,
};
use serde_json::{Value, json};
use std::path::{Path, PathBuf};

pub fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
pub fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
pub struct Trial {
    pub db: PathBuf,
    pub host: Host,
    pub key: String,
    sim: Option<Sim>,
    pub trace: Vec<Value>,
    pub refused: Vec<&'static str>,
    pub minutes: i64,
}
impl Trial {
    pub fn open(db: &Path) -> Self {
        let sim = Sim::open_saved(db, pack(), brain()).unwrap();
        let host = Host::open(db, &sim.pack, true).unwrap();
        let key = host.status().unwrap()["world_id"]
            .as_str()
            .unwrap()
            .to_owned();
        Self {
            db: db.into(),
            host,
            key,
            sim: Some(sim),
            trace: vec![],
            refused: vec![],
            minutes: 0,
        }
    }
    pub fn sim(&self) -> &Sim {
        self.sim.as_ref().unwrap()
    }
    pub fn reload(&mut self) {
        let pack = self.sim.take().unwrap().pack;
        self.sim = Some(Sim::open_saved(&self.db, pack, brain()).unwrap());
    }
    pub fn advance(&mut self, minutes: i64) {
        self.reload();
        let sim = self.sim.as_mut().unwrap();
        sim.run_until(sim.world.now.plus_minutes(minutes)).unwrap();
    }
    pub fn group_action(&mut self, who: u32, prim: Primitive) -> i64 {
        let sim = self.sim.as_mut().unwrap();
        let a = sim
            .act_now(who, "Клуб · контрольное участие", vec![prim], sim.world.now)
            .unwrap();
        assert!(a.len() == 1 && a[0].ok, "{a:?}");
        a[0].minutes
    }
    pub fn clubs(&mut self) {
        assert!(self.sim().world.groups.is_empty());
        assert_eq!(self.sim().world.now, self.sim().world.start);
        for (i, name) in ["Мастерская", "Только авторское", "Обсуждаем вместе"]
            .iter()
            .enumerate()
        {
            let group = i as u32 + 1;
            let founding = self.group_action(
                1,
                Primitive::CreateGroup {
                    name: name.to_string(),
                    topic: "Керамика".to_string(),
                },
            );
            for id in 2..=if group == 1 { 7 } else { 8 } {
                assert!(self.group_action(id, Primitive::JoinGroup { group }) <= founding);
            }
            self.advance(founding);
        }
    }
    pub fn request(&self, actor: u32, group: u32, action: Action) -> Request {
        let s = self.host.status().unwrap();
        let revision = s["revision"].as_i64().unwrap();
        Request {
            world_id: self.key.clone(),
            request_id: format!("m-{actor}-{revision}"),
            actor,
            group,
            expected_revision: revision,
            expected_minute: s["at_minute"].as_i64().unwrap(),
            action,
        }
    }
    pub fn write(&mut self, a: u32, g: u32, action: Action) -> i64 {
        let r = self.request(a, g, action);
        let result = self.host.execute(a, &r).unwrap();
        assert!(result.accepted, "{r:?} {result:?}");
        assert!(!result.replayed);
        assert_eq!(result.amount_minor, 0);
        let seq = result.event_ids[0];
        assert_eq!(seq, r.expected_revision + 1);
        let applied = Host::open(&self.db, &self.sim().pack, true)
            .unwrap()
            .execute(a, &r)
            .unwrap();
        assert!(applied.accepted && applied.replayed && applied.event_ids == vec![seq]);
        assert_eq!(
            (applied.cost_minutes, applied.amount_minor, applied.revision),
            (0, 0, seq)
        );
        let kind = serde_json::to_value(&r.action).unwrap()["kind"].clone();
        self.trace.push(json!({"seq":seq,"actor":a,"group":g,"minute":r.expected_minute,"kind":kind,"cost":result.cost_minutes}));
        self.minutes += result.cost_minutes;
        self.advance(result.cost_minutes);
        seq
    }
    pub fn deny(&mut self, a: u32, g: u32, action: Action) -> Receipt {
        let r = self.request(a, g, action);
        let receipt = self.host.execute(a, &r).unwrap();
        assert!(!receipt.accepted && receipt.event_ids.is_empty(), "{r:?}");
        assert_eq!(
            (receipt.cost_minutes, receipt.amount_minor, receipt.revision),
            (0, 0, r.expected_revision)
        );
        assert_eq!(self.host.status().unwrap()["revision"], r.expected_revision);
        self.refused.push(receipt.reason);
        receipt
    }
    pub fn read(&self, a: u32, v: View) -> Option<Value> {
        match self.host.read(&self.key, a, v) {
            Ok(v) => Some(v["data"].clone()),
            Err(e) => {
                assert_eq!(e.to_string(), "unavailable");
                None
            }
        }
    }
    pub fn see(&self, a: u32, g: u32, item: i64) -> bool {
        self.read(a, View::Item { group: g, item }).is_some()
    }
    pub fn elect(&mut self, g: u32, policy: Policy, moderators: Vec<u32>) -> i64 {
        let proposal = self.write(1, g, Action::Nominate { policy, moderators });
        for actor in 2..=if g == 1 { 5 } else { 6 } {
            self.write(
                actor,
                g,
                Action::Ballot {
                    proposal,
                    approve: true,
                },
            );
        }
        let wall = self.read(1, View::Wall { group: g, after: 0 }).unwrap();
        assert_eq!(wall["charter"]["version"], proposal);
        proposal
    }
    pub fn prepare(&mut self) {
        self.clubs();
        for g in 1..=3 {
            self.elect(
                g,
                if g == 2 {
                    Policy::OriginalOnly
                } else {
                    Policy::CitedWelcome
                },
                vec![2, 3, 4, 5, 6],
            );
        }
    }
    pub fn exercise(&mut self) -> Value {
        use Action::*;
        let mut observed = json!({});
        let before = self
            .sim()
            .world
            .residents
            .values()
            .map(|r| r.cash_minor)
            .sum::<i64>();
        let source = self.write(
            2,
            1,
            Note {
                text: "Обжиг по четвергам".into(),
            },
        );
        let strict = self.write(3, 2, Quote { source });
        let loose = self.write(3, 3, Quote { source });
        assert!(self.see(7, 2, strict) && self.see(7, 3, loose));
        assert!(!self.see(8, 2, strict) && !self.see(8, 3, loose));
        self.write(
            7,
            3,
            Personal {
                item: loose,
                hidden: true,
            },
        );
        observed["personal"] = json!(self.see(7, 3, loose));
        observed["other"] = json!(self.see(6, 3, loose));
        assert!(!self.see(7, 3, loose) && self.see(6, 3, loose));
        self.write(
            7,
            3,
            Personal {
                item: loose,
                hidden: false,
            },
        );
        let cancel = self.write(
            4,
            1,
            Report {
                item: source,
                complaint: Complaint::Repost,
            },
        );
        self.write(4, 1, Cancel { case: cancel });
        let false_report = self.write(
            4,
            1,
            Report {
                item: source,
                complaint: Complaint::Repost,
            },
        );
        assert!(self.see(7, 1, source));
        observed["false_pending"] = json!(self.see(7, 1, source));
        self.write(
            5,
            1,
            Decide {
                case: false_report,
                finding: Finding::Original,
            },
        );
        assert!(self.see(7, 1, source));
        observed["false_decided"] = json!(self.see(7, 1, source));
        let c1 = self.write(
            4,
            2,
            Report {
                item: strict,
                complaint: Complaint::Repost,
            },
        );
        let c2 = self.write(
            4,
            3,
            Report {
                item: loose,
                complaint: Complaint::Repost,
            },
        );
        observed["strict_pending"] = json!(self.see(7, 2, strict));
        observed["loose_pending"] = json!(self.see(7, 3, loose));
        for conflicted in [2, 3, 4] {
            assert_eq!(
                self.deny(
                    conflicted,
                    2,
                    Decide {
                        case: c1,
                        finding: Finding::NoReposts
                    }
                )
                .reason,
                "recuse"
            );
        }
        self.deny(
            5,
            3,
            Decide {
                case: c2,
                finding: Finding::NoReposts,
            },
        );
        self.write(
            5,
            2,
            Decide {
                case: c1,
                finding: Finding::NoReposts,
            },
        );
        self.write(
            5,
            3,
            Decide {
                case: c2,
                finding: Finding::Cited,
            },
        );
        assert!(!self.see(7, 2, strict) && self.see(7, 3, loose) && self.see(7, 1, source));
        observed["strict"] = json!(self.see(7, 2, strict));
        observed["loose"] = json!(self.see(7, 3, loose));
        let another = self.write(1, 3, Quote { source });
        let challenge = self.write(
            4,
            3,
            Report {
                item: another,
                complaint: Complaint::OffTopic,
            },
        );
        let first = self.write(
            5,
            3,
            Decide {
                case: challenge,
                finding: Finding::OutsideTopic,
            },
        );
        assert!(!self.see(7, 3, another));
        observed["contested"] = json!(self.see(7, 3, another));
        let appeal = self.write(1, 3, Appeal { case: challenge });
        assert_eq!(
            self.deny(
                5,
                3,
                Review {
                    case: challenge,
                    finding: Finding::OnTopic
                }
            )
            .reason,
            "recuse"
        );
        let changed = self.elect(3, Policy::OriginalOnly, vec![6, 7]);
        self.deny(
            5,
            3,
            Review {
                case: challenge,
                finding: Finding::OnTopic,
            },
        );
        assert!(
            self.read(
                5,
                View::Case {
                    group: 3,
                    case: challenge
                }
            )
            .is_none()
        );
        let review = self.write(
            6,
            3,
            Review {
                case: challenge,
                finding: Finding::OnTopic,
            },
        );
        self.reload();
        observed["restored_member"] = json!(self.see(7, 3, another));
        observed["restored_outsider"] = json!(self.see(8, 3, another));
        assert!(self.see(7, 3, another) && !self.see(8, 3, another));
        assert!(
            self.read(
                8,
                View::Case {
                    group: 3,
                    case: challenge
                }
            )
            .is_none()
        );
        let card = self
            .read(
                1,
                View::Case {
                    group: 3,
                    case: challenge,
                },
            )
            .unwrap();
        assert_eq!(card["item"]["policy"], "cited_welcome");
        assert_eq!(card["review"]["team_version"], changed);
        assert_eq!(card["review"]["removed"], false);
        let withdrawn = self.write(2, 1, Withdraw { item: source });
        observed["withdrawn"] = json!(self.see(7, 3, another));
        for viewer in 1..=8 {
            assert!(
                !self.see(viewer, 1, source)
                    && !self.see(viewer, 3, another)
                    && !self.see(viewer, 3, loose)
            );
            assert!(
                self.read(
                    viewer,
                    View::Case {
                        group: 3,
                        case: challenge
                    }
                )
                .is_none()
            );
        }
        let after = self
            .sim()
            .world
            .residents
            .values()
            .map(|r| r.cash_minor)
            .sum::<i64>();
        assert_eq!(before, after);
        json!({"source":source,"strict":strict,"loose":loose,"false_report":false_report,"cancelled":cancel,
               "case":challenge,"first":first,"appeal":appeal,"review":review,"withdrawn":withdrawn,
               "rules_then":card["item"]["rules_version"],"rules_now":changed,
               "observed":observed,"cash_delta":after-before,"minutes":self.minutes,"denials":self.refused,"events":self.trace})
    }
}
