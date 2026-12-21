use super::model::*;
use std::collections::BTreeSet;

struct Demo {
    c: Channel,
    n: i64,
    s: Service,
}
impl Demo {
    fn new(s: Service) -> Self {
        Self {
            c: Channel::default(),
            n: 1,
            s,
        }
    }
    fn apply(&mut self, actor: u32, op: Op) -> anyhow::Result<i64> {
        let id = self.n;
        let r = Request {
            world_id: "a".repeat(32),
            request_id: format!("r{id}"),
            expected_revision: id - 1,
            actor,
            service: self.s,
            op,
        };
        self.c.apply(id, 100, &r, &BTreeSet::from([1, 2, 3, 4]))?;
        self.n += 1;
        Ok(id)
    }
    fn enrolled(&mut self) {
        for p in 1..=4 {
            self.apply(p, Op::Enrol).unwrap();
        }
    }
    fn link(&mut self, a: u32, b: u32) {
        let i = self.apply(a, Op::RequestContact { to: b }).unwrap();
        self.apply(
            b,
            Op::Reply {
                invitation: i,
                accept: true,
            },
        )
        .unwrap();
    }
}
#[test]
fn expired_at_exact_world_minute_and_private_read_epochs() {
    let mut d = Demo::new(Service::Whatsapp);
    d.enrolled();
    d.link(1, 2);
    let id = d
        .apply(
            1,
            Op::Send {
                room: Room::Direct(2),
                body: Body::Text("test".into()),
                ttl: Some(3),
            },
        )
        .unwrap();
    assert_eq!(d.c.view(1, 100)["messages"][0]["status"], "delivered");
    assert_eq!(d.c.view(2, 102)["messages"][0]["opened"], false);
    d.apply(2, Op::Read { message: id }).unwrap();
    assert_eq!(d.c.view(1, 102)["messages"][0]["status"], "read");
    d.apply(1, Op::Receipts { enabled: false }).unwrap();
    d.apply(1, Op::Receipts { enabled: true }).unwrap();
    assert_eq!(d.c.view(1, 102)["messages"][0]["status"], "delivered");
    assert_eq!(d.c.view(1, 103)["messages"], serde_json::json!([]));
}
#[test]
fn group_authority_and_non_retroactive_membership() {
    let mut d = Demo::new(Service::Viber);
    d.enrolled();
    let g = d
        .apply(
            1,
            Op::CreateGroup {
                name: "Circle".into(),
            },
        )
        .unwrap();
    let i = d.apply(1, Op::Invite { group: g, to: 2 }).unwrap();
    assert!(
        d.apply(
            3,
            Op::Reply {
                invitation: i,
                accept: true
            }
        )
        .is_err()
    );
    d.apply(
        2,
        Op::Reply {
            invitation: i,
            accept: true,
        },
    )
    .unwrap();
    let op = || Op::Send {
        room: Room::Group(g),
        body: Body::Text("members".into()),
        ttl: None,
    };
    assert!(d.apply(2, op()).is_err());
    d.apply(1, op()).unwrap();
    let i = d.apply(1, Op::Invite { group: g, to: 3 }).unwrap();
    d.apply(
        3,
        Op::Reply {
            invitation: i,
            accept: true,
        },
    )
    .unwrap();
    assert_eq!(d.c.view(3, 100)["messages"], serde_json::json!([]));
    d.apply(2, Op::Leave { group: g }).unwrap();
    assert_eq!(d.c.view(2, 100)["groups"], serde_json::json!([]));
    assert_eq!(d.c.view(2, 100)["messages"], serde_json::json!([]));
}
#[test]
fn request_bounds_no_malformed_or_unpermitted_voice() {
    let mut d = Demo::new(Service::Signal);
    d.enrolled();
    let cmd = |pcm_u8| Op::Send {
        room: Room::Direct(2),
        body: Body::Voice { pcm_u8 },
        ttl: None,
    };
    assert!(d.apply(1, cmd(vec![128; 80])).is_err());
    d.link(1, 2);
    for len in [0, 79, 16001] {
        assert!(d.apply(1, cmd(vec![128; len])).is_err());
    }
    let i = d.apply(1, cmd(vec![128; 80])).unwrap();
    assert_eq!(d.c.view(2, 100)["messages"][0]["id"], i);
    assert_eq!(d.c.view(2, 1540)["messages"], serde_json::json!([]));
    assert!(d.apply(2, Op::Read { message: 123456 }).is_err());
    assert!(
        d.apply(
            2,
            Op::Send {
                room: Room::Direct(1),
                body: Body::Text(" ".into()),
                ttl: None
            }
        )
        .is_err()
    );
}
#[test]
fn withdrawal_cancels_existing_invites_but_does_not_accept_new_ones() {
    let mut d = Demo::new(Service::Whatsapp);
    d.enrolled();
    let i = d.apply(1, Op::RequestContact { to: 2 }).unwrap();
    d.apply(2, Op::Refuse { person: 1 }).unwrap();
    d.apply(2, Op::Unblock { person: 1 }).unwrap();
    assert!(
        d.apply(
            2,
            Op::Reply {
                invitation: i,
                accept: true
            }
        )
        .is_err()
    );
    assert!(d.c.view(1, 100)["contacts"].as_array().unwrap().is_empty());
}

#[test]
fn forward_surfaces_earlier_source_deadline() {
    let mut d = Demo::new(Service::Whatsapp);
    d.enrolled();
    d.link(1, 2);
    let original = d
        .apply(
            1,
            Op::Send {
                room: Room::Direct(2),
                body: Body::Text("expires".into()),
                ttl: Some(5),
            },
        )
        .unwrap();
    let forwarded = d
        .apply(
            2,
            Op::Send {
                room: Room::Direct(1),
                body: Body::Forward(original),
                ttl: Some(90),
            },
        )
        .unwrap();
    assert_eq!(d.c.view(1, 104)["messages"][1]["id"], forwarded);
    assert_eq!(d.c.view(1, 104)["messages"][1]["expires"], 105);
    assert_eq!(d.c.view(1, 105)["messages"], serde_json::json!([]));
}
