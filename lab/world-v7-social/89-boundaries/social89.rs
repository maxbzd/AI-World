//! Run in the isolated #81+#83 checkout. New, disposable saves only.
use a::{Command as A, Format as F, Viewer, Visibility as V};
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    social::{accounts as a, boundaries as b, reactions as r},
};
use b::{Command as C, NoticeKind as N, Target as T};
use r::Kind as K;
use serde_json::json;
use std::{path::Path, time::Instant};
fn pack() -> Pack {
    Pack::load(Path::new("data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn principal(id: u64) -> u32 {
    (id % 10) as u32
}
struct Lab {
    s: Sim,
    offset: u64,
    key: String,
}
impl Lab {
    fn setup(mut s: Sim, seed: u64) -> Self {
        assert!(!s.boundaries89);
        let key = format!("test89:{seed}");
        s.configure_social(Some(&key)).unwrap();
        s.reactions83 = true;
        s.boundaries89 = true;
        Self {
            s,
            key,
            offset: if seed == 8901 { 0 } else { seed * 100 },
        }
    }
    fn rev(&self) -> u64 {
        self.s
            .world
            .social_view(Viewer::Observer)
            .unwrap()
            .revision()
    }
    fn viewer(&self, id: u64) -> Viewer {
        Viewer::As {
            resident: principal(id),
            account: self.offset + id,
        }
    }
    fn req(&self, actor: u64, t: T, target: u64, c: C) -> b::Request {
        b::Request {
            world_id: self.key.clone(),
            request_id: format!("b:{}", self.rev()),
            expected_revision: self.rev(),
            actor_account_id: actor + self.offset,
            target_kind: t,
            target_id: target,
            command: c,
        }
    }
    fn change(&mut self, actor: u64, t: T, id: u64, c: C) -> bool {
        let req = self.req(actor, t, id, c);
        let old = self.rev();
        let res = self.s.boundary_change(principal(actor), req).unwrap();
        assert_eq!((res.amount_minor, res.cost_minutes), (0, 0));
        assert_eq!(self.rev(), old + u64::from(res.accepted));
        res.accepted
    }
    fn group(&mut self, actor: u64, id: u64, c: C) {
        assert!(self.change(actor, T::Group, id, c));
    }
    fn join(&mut self, who: u64, guest: u64, id: u64) {
        self.group(
            who,
            id,
            C::Invite {
                account_id: self.offset + guest,
            },
        );
        self.group(guest, id, C::Accept {});
    }
    fn notify(&mut self, id: u64, on: bool) {
        assert!(self.change(
            id,
            T::Account,
            self.offset + id,
            C::Notifications { enabled: on }
        ));
    }
    fn notices(&self, id: u64) -> Vec<b::Notice> {
        self.s
            .boundary_notices(self.viewer(id), None)
            .unwrap()
            .unwrap()
    }
    fn account(&mut self, p: u32, actor: Option<u64>, t: a::Target, target: u64, c: A) -> bool {
        let r = a::Request {
            world_id: self.key.clone(),
            request_id: format!("a:{}", self.rev()),
            expected_revision: self.rev(),
            actor_account_id: actor,
            target_kind: t,
            target_id: target,
            command: c,
        };
        self.s.social_change(p, r).unwrap().accepted
    }
    fn register(&mut self, id: u64, p: u32, app: u64, v: V) {
        assert!(self.account(
            p,
            None,
            a::Target::Account,
            id,
            A::CreateAccount {
                app_id: app,
                owner_kind: a::Owner::Resident,
                owner_id: p,
                details: a::Details {
                    handle: format!("fiction_{p}"),
                    display_name: format!("Житель {p}"),
                    bio: "Профиль игры".into(),
                    visibility: v,
                    disclose_owner: false
                }
            }
        ));
    }
    fn connect(&mut self, actor: u64, target: u64, c: A) {
        assert!(self.account(
            principal(actor),
            Some(actor + self.offset),
            a::Target::Account,
            target + self.offset,
            c
        ));
    }
    fn publish(&mut self, id: u64, v: V, f: F) -> u32 {
        let post = self.s.world.next_post_id();
        assert!(self.account(
            principal(id),
            Some(id + self.offset),
            a::Target::Post,
            post.into(),
            A::Publish {
                format: f,
                visibility: v,
                text: if v == V::Public {
                    "Музыкальная встреча".into()
                } else {
                    format!("CLOSED-89-{post}")
                }
            }
        ));
        post
    }
    fn reaction(&self, actor: u64, kind: K, target: u64, to: Option<u64>) -> r::Request {
        let mut payload = r::Payload::default();
        if matches!(kind, K::Comment | K::Reply | K::Quote | K::Copy) {
            payload.text = Some("С какой песни начнём?".into());
        }
        if kind == K::Share {
            payload.recipient_account_id = to.map(|v| v + self.offset);
        }
        if kind == K::Copy {
            payload.source_account_id = to.map(|v| v + self.offset);
        }
        r::Request {
            world_id: self.key.clone(),
            request_id: format!("r:{}", self.rev()),
            expected_revision: self.rev(),
            actor_account_id: actor + self.offset,
            kind,
            target_kind: match kind {
                K::Reply => r::Target::Comment,
                K::Delete => r::Target::Reaction,
                _ => r::Target::Post,
            },
            target_id: target,
            payload,
        }
    }
    fn act(&mut self, actor: u64, k: K, t: u64, to: Option<u64>, ok: bool) -> u64 {
        let r = self.reaction(actor, k, t, to);
        let res = self.s.reaction(principal(actor), r).unwrap();
        assert_eq!(res.accepted, ok, "{k:?} {res:?}");
        res.revision
    }
    fn link(&self, app_id: u64, post_id: u32) -> b::Link {
        b::Link {
            world_id: self.key.clone(),
            app_id,
            post_id,
        }
    }
    fn read(&self, id: u64, p: u32) -> bool {
        self.s
            .boundary_link(self.viewer(id), &self.link(id / 10, p))
            .unwrap()
            .is_some()
    }
    fn reopen(self, path: &Path, seed: u64) -> Self {
        let hash = self.s.world.digest();
        self.s.world.audit_social().unwrap();
        drop(self);
        let l = Self::setup(Sim::open_saved(path, pack(), brain()).unwrap(), seed);
        l.s.world.audit_social().unwrap();
        assert_eq!(hash, l.s.world.digest());
        l
    }
}
fn main() {
    let args: Vec<_> = std::env::args().collect();
    let path = Path::new(&args[1]);
    let seed = args[2].parse().unwrap();
    let n = args[3].parse().unwrap();
    match args[4].as_str() {
        "old" => {
            let mut s = Sim::open_saved(path, pack(), brain()).unwrap();
            let digest = s.world.digest();
            assert!(!s.boundaries89);
            s.configure_social(Some("temporary89")).unwrap();
            s.boundaries89 = true;
            assert!(
                s.boundary_notices(Viewer::Observer, None)
                    .unwrap()
                    .is_none()
            );
            s.configure_social(None).unwrap();
            assert_eq!(s.world.digest(), digest);
            return;
        }
        "invalid" => {
            assert!(Sim::open_saved(path, pack(), brain()).is_err());
            assert!(Sim::open(path, pack(), brain()).is_err());
            return;
        }
        _ => {}
    }
    assert!(!path.exists(), "use a new temporary file");
    let l = Lab::setup(Sim::create(path, pack(), seed, n, brain()).unwrap(), seed);
    if matches!(args[4].as_str(), "muted" | "listening") {
        return quiet(l, path, seed, args[4] == "listening");
    }
    if args[4] == "storm" {
        return storm(l, path, seed);
    }
    run(l, path, seed, n);
}
fn run(mut l: Lab, path: &Path, seed: u64, n: u32) {
    let d = l.offset;
    let mut ids = vec![
        11, 12, 13, 14, 17, 21, 23, 24, 25, 26, 31, 32, 37, 61, 62, 63, 64, 67, 71, 72, 73, 74, 77,
    ];
    if seed != 8901 {
        ids.reverse();
    }
    for i in ids {
        l.register(
            i + d,
            principal(i),
            i / 10,
            if i == 31 { V::Followers } else { V::Public },
        );
    }
    let initial = l.rev();
    for i in [12, 13, 14, 23, 24, 25, 26] {
        l.connect(i, i / 10 * 10 + 1, A::Follow {});
    }
    let a =
        l.s.checked_social_view(l.viewer(11))
            .unwrap()
            .unwrap()
            .audience(&[d + 11, d + 21])
            .unwrap();
    assert_eq!((a.links, a.unique_known), (7, 5));
    for i in [11, 12, 13, 17, 32, 62, 72, 73] {
        l.notify(i, true);
    }
    let same_request = l.req(11, T::Account, d + 11, C::Notifications { enabled: false });
    let mut foreign = same_request.clone();
    foreign.world_id = "foreign".into();
    assert_eq!(
        l.s.boundary_change(1, foreign).unwrap().reason,
        Some("wrong_world")
    );
    l.s.boundaries89 = false;
    assert_eq!(
        l.s.boundary_change(1, same_request.clone()).unwrap().reason,
        Some("off")
    );
    assert!(l.s.boundary_notices(l.viewer(11), None).unwrap().is_none());
    l.s.boundaries89 = true;
    assert!(l.s.configure_social(Some("foreign")).is_err());
    l.s.configure_social(Some(&l.key)).unwrap();
    assert!(!l.s.boundary_change(7, same_request).unwrap().accepted);
    let public = l.publish(11, V::Public, F::ShortText);
    let restricted = l.publish(11, V::Followers, F::ShortText);
    assert!(l.read(12, restricted) && !l.read(17, restricted) && !l.read(23, restricted));
    let like = l.reaction(13, K::Like, public.into(), None);
    let before = l.rev();
    let receipt = l.s.reaction(3, like.clone()).unwrap();
    assert!(receipt.accepted);
    assert_eq!(l.s.reaction(3, like).unwrap(), receipt);
    l.act(13, K::Like, public.into(), None, false);
    assert_eq!(l.notices(11)[0].count, 1);
    assert_eq!(l.rev(), before + 1);
    l.act(13, K::Unlike, public.into(), None, true);
    assert!(l.notices(11).is_empty());
    let comment = l.act(13, K::Comment, public.into(), None, true);
    let reply = l.act(14, K::Reply, comment, None, true);
    assert_eq!(l.notices(13)[0].kind, N::Reply);
    l.act(12, K::Share, restricted.into(), Some(17), true);
    assert!(
        l.notices(17).is_empty()
            && l.s
                .personal_links(l.viewer(17), 0, 50)
                .unwrap()
                .unwrap()
                .items
                .is_empty()
    );
    l.act(12, K::Share, restricted.into(), Some(23), false);
    l.act(12, K::Quote, restricted.into(), None, false);
    l.act(12, K::Repost, restricted.into(), None, false);
    l.act(23, K::Copy, restricted.into(), Some(13), false);
    l.act(23, K::Copy, public.into(), Some(13), true);
    l.act(12, K::Quote, public.into(), None, true);
    let quote = l.s.world.next_post_id() - 1;
    assert!(l.read(13, quote));
    l.act(12, K::Repost, public.into(), None, true);
    l.act(11, K::Share, restricted.into(), Some(12), true);
    assert!(l.change(
        11,
        T::Post,
        restricted.into(),
        C::Mention { account_id: d + 12 }
    ));
    assert_eq!(l.notices(12).len(), 2);
    assert_eq!(l.s.boundary_notices(Viewer::Observer, None).unwrap(), None);
    assert_eq!(
        l.s.boundary_notices(
            Viewer::As {
                resident: 7,
                account: d + 12
            },
            None
        )
        .unwrap(),
        None
    );
    let mut wrong = l.link(1, public);
    wrong.world_id = "another".into();
    assert!(l.s.boundary_link(l.viewer(12), &wrong).unwrap().is_none());
    let snapshot = l.s.world.digest();
    for _ in 0..5 {
        let _ = l.notices(12);
        assert_eq!(
            l.s.boundary_search(Viewer::Observer, 1, &[public, restricted], "CLOSED")
                .unwrap(),
            vec![]
        );
    }
    assert_eq!(l.s.world.digest(), snapshot);
    let mut l = l.reopen(path, seed);
    let stale = Lab::setup(Sim::open_saved(path, pack(), brain()).unwrap(), seed);
    assert_eq!(l.notices(12).len(), 2);
    l.connect(11, 12, A::Revoke {});
    assert!(stale.s.boundary_notices(stale.viewer(12), None).is_err());
    drop(stale);
    assert!(!l.read(12, restricted) && l.notices(12).is_empty());
    assert!(
        l.s.personal_links(l.viewer(12), 0, 50)
            .unwrap()
            .unwrap()
            .items
            .is_empty()
    );
    assert!(l.change(13, T::Post, public.into(), C::Hide {}));
    assert!(!l.read(13, quote) && !l.read(13, public) && l.read(14, quote));
    assert!(
        l.s.discussion(l.viewer(13), public, 0, 10)
            .unwrap()
            .is_none()
    );
    assert!(l.change(13, T::Post, public.into(), C::Unhide {}));
    assert!(l.read(13, quote));
    l.act(14, K::Delete, reply, None, true);
    assert!(!l.notices(13).iter().any(|q| q.kind == N::Reply));
    assert!(l.change(11, T::Post, public.into(), C::Delete {}));
    assert!(!l.read(13, quote) && !l.read(13, public));
    assert!(
        l.s.checked_social_view(Viewer::Observer)
            .unwrap()
            .unwrap()
            .material(1, d + 11, public)
            .is_none()
    );
    // Closed Instagram account: rejection does not grant access. A new request is necessary.
    let story = l.publish(31, V::Followers, F::Story);
    if seed != 8901 {
        // Block before approval in one independent world, after it in the other.
        l.connect(37, 31, A::FollowRequest {});
        if seed == 8941 {
            l.connect(31, 37, A::Approve {});
            assert!(l.read(37, story));
        }
        l.connect(31, 37, A::Block {});
        assert!(!l.read(37, story));
        l.connect(31, 37, A::Unblock {});
        assert!(!l.read(37, story));
        assert!(!l.account(1, Some(d + 31), a::Target::Account, d + 37, A::Approve {}));
    }
    l.connect(32, 31, A::FollowRequest {});
    assert!(!l.read(32, story));
    l.connect(31, 32, A::Reject {});
    assert!(!l.read(32, story));
    l.connect(32, 31, A::FollowRequest {});
    l.connect(31, 32, A::Approve {});
    assert!(l.read(32, story));
    assert!(l.change(31, T::Post, story.into(), C::Mention { account_id: d + 32 }));
    assert_eq!(l.notices(32).len(), 1);
    assert!(l.change(31, T::Post, story.into(), C::Delete {}));
    assert!(l.notices(32).is_empty() && !l.read(32, story));
    // Telegram: joining a discussion does not make one the publisher.
    l.group(61, 600, C::CreateGroup {});
    l.join(61, 62, 600);
    let channel = A::Publish {
        format: F::Channel,
        visibility: V::Public,
        text: "Запись канала".into(),
    };
    let pid = l.s.world.next_post_id().into();
    assert!(!l.account(2, Some(d + 61), a::Target::Post, pid, channel.clone()));
    assert!(l.account(1, Some(d + 61), a::Target::Resident, 2, A::GrantEditor {}));
    assert_eq!(
        l.s.social_role(&l.key, 2, 6, d + 61).unwrap(),
        Some(a::Role::Editor)
    );
    assert!(l.account(2, Some(d + 61), a::Target::Post, pid, channel.clone()));
    assert!(!l.change(62, T::Group, 600, C::Invite { account_id: d + 63 }));
    assert!(l.account(1, Some(d + 61), a::Target::Resident, 2, A::RevokeEditor {}));
    assert_eq!(l.s.social_role(&l.key, 2, 6, d + 61).unwrap(), None);
    assert!(!l.account(2, Some(d + 61), a::Target::Post, pid + 1, channel));
    assert!(l.account(1, Some(d + 61), a::Target::Resident, 4, A::GrantEditor {}));
    l.connect(61, 64, A::Block {});
    assert_eq!(l.s.social_role(&l.key, 4, 6, d + 61).unwrap(), None);
    assert!(!l.account(1, Some(d + 61), a::Target::Resident, 4, A::GrantEditor {}));
    l.connect(61, 64, A::Unblock {});
    assert_eq!(l.s.social_role(&l.key, 4, 6, d + 61).unwrap(), None);
    let original = l.publish(61, V::Followers, F::Channel);
    l.connect(62, 61, A::Follow {});
    l.join(61, 63, 600);
    let forwarded = l.s.world.next_post_id();
    let redirect = |origin| C::PublishGroup {
        group_id: 600,
        room_id: None,
        origin: Some(origin),
        text: None,
    };
    assert!(!l.change(
        62,
        T::Post,
        forwarded.into(),
        redirect(l.link(1, restricted))
    ));
    assert!(l.change(62, T::Post, forwarded.into(), redirect(l.link(6, original))));
    assert!(l.read(61, forwarded) && !l.read(63, forwarded));
    l.connect(61, 62, A::Revoke {});
    assert!(!l.read(61, forwarded));
    // Discord: an administrator outside a locked room sees no post or report.
    l.group(71, 700, C::CreateGroup {});
    l.group(71, 700, C::CreateRoom { room_id: 89 });
    l.group(71, 700, C::Invite { account_id: d + 72 });
    assert_eq!(l.notices(72)[0].kind, N::Invite);
    l.group(72, 700, C::Accept {});
    assert!(l.notices(72).is_empty());
    l.join(71, 73, 700);
    l.join(71, 74, 700);
    l.group(71, 700, C::GrantAdmin { account_id: d + 73 });
    let msg = l.s.world.next_post_id();
    assert!(l.change(
        71,
        T::Post,
        msg.into(),
        C::PublishGroup {
            group_id: 700,
            room_id: Some(89),
            text: Some("CLOSED-89-room".into()),
            origin: None
        }
    ));
    assert!(!l.read(72, msg) && !l.read(73, msg));
    l.act(72, K::Comment, msg.into(), None, false);
    assert!(l.s.boundary_reports(l.viewer(73), msg).unwrap().is_none());
    l.group(
        71,
        700,
        C::GrantRoom {
            room_id: 89,
            account_id: d + 72,
        },
    );
    assert!(l.read(72, msg));
    l.act(72, K::Comment, msg.into(), None, true);
    assert!(l.change(72, T::Post, msg.into(), C::Report {}));
    assert!(!l.change(72, T::Post, msg.into(), C::Report {}));
    assert_eq!(l.s.boundary_reports(l.viewer(71), msg).unwrap(), Some(1));
    assert_eq!(l.s.boundary_reports(l.viewer(72), msg).unwrap(), None);
    l.group(
        71,
        700,
        C::GrantRoom {
            room_id: 89,
            account_id: d + 73,
        },
    );
    assert_eq!(l.s.boundary_reports(l.viewer(73), msg).unwrap(), Some(1));
    assert!(l.change(71, T::Post, msg.into(), C::Mention { account_id: d + 72 }));
    let ticket = l.notices(72)[0].ticket;
    let defer = l.req(
        72,
        T::Notice,
        ticket,
        C::Snooze {
            until_minute: l.s.world.now.0 + 1,
        },
    );
    let q = l.s.boundary_change(2, defer.clone()).unwrap();
    assert!(q.accepted);
    assert_eq!(l.s.boundary_change(2, defer.clone()).unwrap(), q);
    assert!(!l.s.boundary_change(3, defer.clone()).unwrap().accepted);
    let mut mismatch = defer.clone();
    mismatch.command = C::Dismiss {};
    assert_eq!(
        l.s.boundary_change(2, mismatch).unwrap().reason,
        Some("request_conflict")
    );
    assert!(l.notices(72).is_empty());
    let mut l = l.reopen(path, seed);
    assert_eq!(l.s.boundary_change(2, defer).unwrap(), q);
    assert!(
        l.s.discussion(Viewer::Observer, msg, 0, 10)
            .unwrap()
            .is_none()
    );
    assert!(l.s.discussion(l.viewer(72), msg, 0, 10).unwrap().is_some());
    let end = l.s.world.now.plus_minutes(2);
    l.s.run_until(end).unwrap();
    assert_eq!(l.notices(72)[0].ticket, ticket);
    let offer =
        l.s.boundary_suggestion(l.viewer(72), b::Window::Free)
            .unwrap()
            .unwrap();
    assert_eq!((offer.target_id, offer.ticket), (u64::from(msg), ticket));
    let delayed = l.act(72, K::Comment, offer.target_id, None, true);
    assert!(l.change(72, T::Notice, ticket, C::Dismiss {}));
    // New material strictly after the initial minute; replay must use event time.
    let later = l.s.world.next_post_id();
    assert!(l.change(
        71,
        T::Post,
        later.into(),
        C::PublishGroup {
            group_id: 700,
            room_id: Some(89),
            text: Some("CLOSED-89-after-start".into()),
            origin: None
        }
    ));
    let late_comment = l.act(71, K::Comment, later.into(), None, true);
    let late_reply = l.act(72, K::Reply, late_comment, None, true);
    assert!(late_reply > late_comment);
    assert!(l.change(71, T::Post, later.into(), C::Mention { account_id: d + 72 }));
    assert_eq!(l.notices(72)[0].kind, N::Mention);
    assert_eq!(
        l.s.boundary_suggestion(l.viewer(72), b::Window::Work)
            .unwrap(),
        None
    );
    l.act(72, K::Comment, later.into(), None, true);
    l.notify(72, false);
    l.group(
        71,
        700,
        C::RevokeRoom {
            room_id: 89,
            account_id: d + 72,
        },
    );
    assert!(!l.read(72, msg));
    l.connect(71, 73, A::Block {});
    assert!(!l.read(73, msg));
    l.connect(71, 73, A::Unblock {});
    assert!(!l.read(73, msg));
    if seed != 8901 {
        l.group(71, 700, C::Invite { account_id: d + 77 });
        assert!(!l.read(77, msg));
    }
    l.group(71, 700, C::Transfer { account_id: d + 74 });
    assert!(!l.read(71, msg) && !l.read(74, msg));
    if seed != 8901 {
        assert!(!l.change(77, T::Group, 700, C::Accept {}));
    }
    assert!(!l.change(71, T::Group, 700, C::Dissolve {}));
    l.group(74, 700, C::Dissolve {});
    assert!(!l.change(71, T::Group, 700, C::CreateGroup {}));
    assert!(!l.read(72, msg));
    let l = l.reopen(path, seed);
    assert!(!l.read(72, msg) && !l.read(32, story) && !l.read(12, restricted));
    println!(
        "{}",
        json!({"mode":"contract","seed":seed,"residents":n,"offset":d,"links":a.links,"unique":a.unique_known,
        "initial":initial,"like":before+1,"comment":comment,"reply":reply,"restricted":restricted,
        "editor_post":pid,"group_forward":forwarded,"room_post":msg,"ticket":ticket,"delayed":delayed,"late_reply":late_reply,
        "revision":l.rev(),"digest":format!("{:016x}",l.s.world.digest()),"reopens":3})
    );
}

fn storm(mut l: Lab, path: &Path, seed: u64) {
    // 1,000 different synthetic residents on the same original, no fan-out.
    let d = l.offset;
    let begin = Instant::now();
    l.register(d + 11, 1, 1, V::Public);
    l.notify(11, true);
    let post = l.publish(11, V::Public, F::ShortText);
    for p in 2..=1001u32 {
        l.register(10000 + Id::from(p), p, 1, V::Public);
    }
    let start = l.rev();
    let time = l.s.world.now;
    let wallet = l.s.world.residents[&1].cash_minor;
    let start_t = Instant::now();
    let mut replay = Vec::new();
    for p in 2..=1001u32 {
        let mut r = l.reaction(13, K::Like, post.into(), None);
        r.actor_account_id = 10000 + Id::from(p);
        let q = l.s.reaction(p, r.clone()).unwrap();
        assert!(q.accepted);
        replay.push((p, r, q));
    }
    let written = start_t.elapsed().as_millis();
    assert_eq!(l.rev(), start + 1000);
    let snapshot = l.s.world.digest();
    let refresh = Instant::now();
    let n = l.notices(11);
    let read_us = refresh.elapsed().as_micros();
    assert_eq!((n.len(), n[0].count), (1, 1000));
    assert_eq!(
        l.s.discussion(l.viewer(11), post, 0, 1)
            .unwrap()
            .unwrap()
            .counts
            .likes,
        1000
    );
    for slot in [b::Window::Sleep, b::Window::Work] {
        assert_eq!(l.s.boundary_suggestion(l.viewer(11), slot).unwrap(), None);
    }
    assert_eq!(
        l.s.boundary_suggestion(l.viewer(11), b::Window::Free)
            .unwrap(),
        Some(n[0].clone())
    );
    assert_eq!(l.s.world.digest(), snapshot);
    let reopen_t = Instant::now();
    let mut l = l.reopen(path, seed);
    let reopen_ms = reopen_t.elapsed().as_millis();
    let saved = l.notices(11);
    assert_eq!(saved, n);
    let retry_t = Instant::now();
    for (p, r, q) in replay.iter().rev() {
        assert_eq!(l.s.reaction(*p, r.clone()).unwrap(), *q);
    }
    let retry_ms = retry_t.elapsed().as_millis();
    assert_eq!(l.s.world.digest(), snapshot);
    assert_eq!(l.rev(), start + 1000);
    assert_eq!(l.notices(11), n);
    assert_eq!(l.s.world.now, time);
    assert_eq!(l.s.world.residents[&1].cash_minor, wallet);
    assert!(l.account(1, Some(d + 11), a::Target::Account, 10011, A::Block {}));
    assert_eq!(l.notices(11)[0].count, 999);
    assert_eq!(
        l.s.discussion(l.viewer(11), post, 0, 1)
            .unwrap()
            .unwrap()
            .counts
            .likes,
        999
    );
    let mut undo = l.reaction(13, K::Unlike, post.into(), None);
    undo.actor_account_id = 10003;
    assert!(l.s.reaction(3, undo).unwrap().accepted);
    assert_eq!(l.notices(11)[0].count, 998);
    l.notify(11, false);
    let mut l = l.reopen(path, seed);
    l.notify(11, true);
    assert!(l.notices(11).is_empty());
    println!(
        "{}",
        json!({"mode":"storm","seed":seed,"actors":1000,"first_seq":start+1,"last_seq":start+1000,
        "retries":replay.len(),"extra_events":0,"rows":n.len(),"count_before_block_after_block_after_undo":[1000,999,998],
        "reopens":2,"writes_ms":written,"inbox_us":read_us,"reopen_ms":reopen_ms,"retries_ms":retry_ms,
        "total_ms":begin.elapsed().as_millis(),"digest":format!("{snapshot:016x}")})
    );
}
type Id = u64;

// Identical principal, world, actions and 14-day schedule; only the recipient
// preference differs. No follow edges to trigger #83's autonomous weekly like.
fn quiet(mut l: Lab, path: &Path, seed: u64, on: bool) {
    let d = l.offset;
    l.register(d + 11, 1, 1, V::Public);
    l.register(d + 12, 2, 1, V::Public);
    if on {
        l.notify(11, true);
    }
    let post = l.publish(11, V::Public, F::ShortText);
    l.act(12, K::Like, post.into(), None, true);
    let rev = l.rev();
    assert_eq!(l.notices(11).len(), usize::from(on));
    for slot in [b::Window::Sleep, b::Window::Work] {
        assert_eq!(l.s.boundary_suggestion(l.viewer(11), slot).unwrap(), None);
    }
    assert_eq!(
        l.s.boundary_suggestion(l.viewer(11), b::Window::Free)
            .unwrap()
            .is_some(),
        on
    );
    assert_eq!(rev, l.rev());
    let end = l.s.world.now.plus_days(14);
    l.s.run_until(end).unwrap();
    let l = l.reopen(path, seed);
    assert_eq!(l.s.world.now, end);
}
