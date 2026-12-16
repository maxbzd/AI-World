//! This file is the only local substitute. See social89.rs for real SQLite input.
use boundaries89::{Command::*, Target::*, *};
use serde_json::json;
use std::{collections::BTreeSet as Set, hint::black_box, time::Instant};

#[derive(Clone)]
struct Fixture {
    world: &'static str,
    seq: Id,
    minute: i64,
    post: PostId,
    blocked: Set<(Id, Id)>,
    readers: Set<Id>,
}
impl Default for Fixture {
    fn default() -> Self {
        Self {
            seq: 0,
            world: "rehearsal",
            minute: 23,
            post: 110,
            blocked: Set::new(),
            readers: Set::from([12, 13, 14]),
        }
    }
}
impl Gate for Fixture {
    fn revision(&self) -> Id {
        self.seq
    }
    fn now(&self) -> i64 {
        self.minute
    }
    fn world_id(&self) -> &str {
        self.world
    }
    fn next_post(&self) -> Option<PostId> {
        Some(self.post + 1)
    }
    fn controls(&self, p: u32, a: Id) -> bool {
        a == Id::from(p)
    }
    fn personal_app(&self, a: Id) -> Option<Id> {
        match a {
            11..=19 | 1000..=1999 => Some(1),
            21..=29 => Some(2),
            31..=39 => Some(3),
            61..=69 => Some(6),
            71..=79 => Some(7),
            _ => None,
        }
    }
    fn service_key(&self, app: Id) -> Option<&str> {
        match app {
            1 => Some("x"),
            2 => Some("threads"),
            3 => Some("instagram"),
            6 => Some("telegram"),
            7 => Some("discord"),
            _ => None,
        }
    }
    fn reachable(&self, who: Id, to: Id) -> bool {
        self.personal_app(who).is_some()
            && self.personal_app(who) == self.personal_app(to)
            && !self.blocked.contains(&(who, to))
            && !self.blocked.contains(&(to, who))
    }
    fn external(&self, viewer: Option<Id>, post: PostId) -> Option<Material> {
        let (account_id, visibility) = match post {
            101 => (11, "public"),
            102 => (11, "followers"),
            103 => (11, "private"),
            104 => (31, "public"),
            105 => (61, "followers"),
            106 => (61, "public"),
            _ => return None,
        };
        if viewer.is_some_and(|v| !self.reachable(v, account_id)) {
            return None;
        }
        let owner = viewer == Some(account_id);
        if !owner
            && visibility != "public"
            && !(visibility == "followers" && viewer.is_some_and(|v| self.readers.contains(&v)))
        {
            return None;
        }
        Some(Material {
            post_id: post,
            account_id,
            app_id: self.personal_app(account_id)?,
            visibility: visibility.into(),
            created_minute: 20,
            origin_post_id: None,
            format: if post == 104 { "story" } else { "short_text" }.into(),
            expires_minute: (post == 104).then_some(1460),
            text: format!("Материал {post}"),
        })
    }
}
fn link(app_id: Id, post_id: PostId) -> Link {
    Link {
        world_id: "rehearsal".into(),
        app_id,
        post_id,
    }
}
fn send(s: &mut State, g: &mut Fixture, actor: Id, t: Target, id: Id, c: Command) -> Check<Id> {
    let r = Request {
        request_id: format!("cmd:{}", g.seq),
        world_id: g.world_id().into(),
        expected_revision: g.seq,
        actor_account_id: actor,
        target_kind: t,
        target_id: id,
        command: c,
    };
    let e = s.prepare(g, actor as u32, &r)?;
    let raw = serde_json::to_vec(&e).unwrap();
    let restored = serde_json::from_slice::<Confirmed>(&raw).unwrap();
    assert_eq!(e, restored);
    s.apply(g, &restored)?;
    if matches!(e.request.command, PublishGroup { .. }) {
        g.post += 1;
    }
    g.seq += 1;
    Ok(g.seq)
}
fn text(group_id: Id, room_id: Option<Id>) -> Command {
    PublishGroup {
        group_id,
        room_id,
        text: Some("Только для встречи".into()),
        origin: None,
    }
}
fn matrix() -> usize {
    let mut s = State::default();
    let mut g = Fixture::default();
    g.blocked.insert((11, 15));
    let mut checks = 0;
    for (who, allow) in [
        (None, [true, false, false]),
        (Some(11), [true, true, true]),
        (Some(12), [true, true, false]),
        (Some(15), [false, false, false]),
        (Some(17), [true, false, false]),
        (Some(21), [false, false, false]),
    ] {
        for (post, ok) in [101, 102, 103].into_iter().zip(allow) {
            assert_eq!(s.open(&g, who, &link(1, post)).is_some(), ok);
            assert_eq!(
                s.search(&g, who, 1, &[post, post], "материал").len(),
                usize::from(ok)
            );
            assert_eq!(s.open(&g, who, &link(2, post)), None);
            checks += 3;
        }
    }
    for (app, owner) in [(6, 61), (7, 71)] {
        let group = app + 10;
        send(&mut s, &mut g, owner, Group, group, CreateGroup {}).unwrap();
        for i in 1..=4 {
            let guest = owner + i;
            send(
                &mut s,
                &mut g,
                owner,
                Group,
                group,
                Invite { account_id: guest },
            )
            .unwrap();
            if i != 4 {
                send(&mut s, &mut g, guest, Group, group, Accept {}).unwrap();
            }
        }
        send(
            &mut s,
            &mut g,
            owner,
            Group,
            group,
            GrantAdmin {
                account_id: owner + 1,
            },
        )
        .unwrap();
        assert_eq!(
            send(
                &mut s,
                &mut g,
                owner,
                Group,
                group,
                CreateRoom { room_id: 4 }
            )
            .is_ok(),
            app == 7
        );
        if app == 7 {
            send(
                &mut s,
                &mut g,
                owner,
                Group,
                group,
                GrantRoom {
                    room_id: 4,
                    account_id: owner + 2,
                },
            )
            .unwrap();
        }
        let post_id = g.post + 1;
        send(
            &mut s,
            &mut g,
            owner,
            Post,
            post_id.into(),
            text(group, None),
        )
        .unwrap();
        if app == 7 {
            send(
                &mut s,
                &mut g,
                owner,
                Post,
                Id::from(post_id + 1),
                text(group, Some(4)),
            )
            .unwrap();
        }
        g.blocked.insert((owner + 3, owner));
        for (who, allowed, admin, room) in [
            (owner, true, true, true),
            (owner + 1, true, true, false),
            (owner + 2, true, false, true),
            (owner + 3, false, false, false),
            (owner + 4, false, false, false),
            (owner + 5, false, false, false),
        ] {
            for (r, want) in [(None, allowed), (Some(4), app == 7 && room)] {
                let p = post_id + u32::from(r.is_some());
                assert_eq!(s.open(&g, Some(who), &link(app, p)).is_some(), want);
                assert_eq!(
                    s.search(&g, Some(who), app, &[p], "встречи").len() == 1,
                    want
                );
                assert_eq!(
                    send(
                        &mut s.clone(),
                        &mut g.clone(),
                        who,
                        Post,
                        (g.post + 1).into(),
                        text(group, r)
                    )
                    .is_ok(),
                    want
                );
                assert_eq!(
                    send(
                        &mut s.clone(),
                        &mut g.clone(),
                        who,
                        Post,
                        p.into(),
                        Mention {
                            account_id: owner + 6
                        }
                    )
                    .is_ok(),
                    want
                );
                assert_eq!(
                    send(
                        &mut s.clone(),
                        &mut g.clone(),
                        who,
                        Post,
                        p.into(),
                        Delete {}
                    )
                    .is_ok(),
                    want && admin
                );
                assert_eq!(s.reports_for(&g, who, p).is_some(), want && admin);
                checks += 6;
            }
            assert_eq!(
                send(
                    &mut s.clone(),
                    &mut g.clone(),
                    who,
                    Group,
                    group,
                    Invite {
                        account_id: owner + 6
                    }
                )
                .is_ok(),
                admin
            );
            assert_eq!(
                send(
                    &mut s.clone(),
                    &mut g.clone(),
                    who,
                    Group,
                    group,
                    Dissolve {}
                )
                .is_ok(),
                owner == who
            );
            checks += 2;
        }
    }
    checks
}
fn storm() -> serde_json::Value {
    let mut g = Fixture::default();
    let mut s = State::default();
    send(
        &mut s,
        &mut g,
        11,
        Account,
        11,
        Notifications { enabled: true },
    )
    .unwrap();
    let mut events = Vec::new();
    for sender in 1000..2000 {
        g.seq += 1;
        events.push(Pulse {
            event_id: g.seq,
            at_minute: g.minute,
            actor_account_id: sender,
            target_account_id: 11,
            post_id: 101,
            kind: NoticeKind::Like,
        });
    }
    let mut times = Vec::new();
    let mut visible = Vec::new();
    let mut snapshots = Vec::new();
    let mut links = Vec::new();
    for &p in &events {
        snapshots.push((p.actor_account_id, g.external(Some(11), 101).unwrap().text));
        links.push((p.actor_account_id, link(1, 101)));
        s.notify(p);
    }
    for &p in events.iter().rev() {
        s.notify(p);
    }
    for expected in [1000, 999] {
        if expected == 999 {
            g.blocked.insert((11, 1540));
        }
        let n = s.notices(&g, 11, None);
        assert_eq!(n.len(), 1);
        assert_eq!(n[0].count, expected);
        assert!(
            s.suggest(&g, 11, Window::Sleep).is_none() && s.suggest(&g, 11, Window::Work).is_none()
        );
        assert_eq!(s.suggest(&g, 11, Window::Free), Some(n[0].clone()));
        let mut measure = |mut read: Box<dyn FnMut() -> usize + '_>| {
            let mut samples = Vec::new();
            visible.push(read());
            for _ in 0..21 {
                let t = Instant::now();
                black_box(read());
                samples.push(t.elapsed().as_nanos());
            }
            samples.sort();
            times.push(samples[10]);
        };
        measure(Box::new(|| {
            snapshots
                .iter()
                .filter(|v| !black_box(&v.1).is_empty())
                .count()
        }));
        measure(Box::new(|| {
            links
                .iter()
                .filter(|(sender, l)| {
                    g.reachable(11, *sender)
                        && s.open(&g, Some(*sender), l).is_some()
                        && s.open(&g, Some(11), l).is_some()
                })
                .count()
        }));
        measure(Box::new(|| s.notices(&g, 11, None)[0].count));
    }
    assert_eq!(visible, [1000, 1000, 1000, 1000, 999, 999]);
    let t = g.seq;
    send(&mut s, &mut g, 11, Notice, t, Snooze { until_minute: 24 }).unwrap();
    assert!(s.notices(&g, 11, None).is_empty());
    g.minute = 24;
    assert_eq!(s.notices(&g, 11, None)[0].count, 999);
    send(&mut s, &mut g, 11, Notice, t, Dismiss {}).unwrap();
    for &p in &events {
        s.notify(p);
    }
    assert!(s.notices(&g, 11, None).is_empty());
    json!({"fixture":true,"accepted_events":1000,"redelivery":1000,"duplicate_after_dismiss":1000,
        "A_B_C_before_after":visible,"rows_before":[1000,1000,1],"read_ns_median_21":times})
}
fn main() {
    println!("{}", json!({"role_checks":matrix(),"storm":storm()}));
}
#[cfg(test)]
mod tests;
