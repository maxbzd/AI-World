//! Only compiled in the temporary #81 + #83 + #89 + #96 checkout.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    policy::{Action, Kind, Policy, Reason, Target, Viewer, boundaries::Social, r6::Archive},
    sim::Sim,
    social::{
        accounts::{self as a, Command as A, Format, Visibility as V},
        boundaries::{self as b, Command as B},
        reactions as rx,
    },
};
use serde_json::json;
use std::{path::Path, time::Instant};

fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Pack {
    Pack::load(Path::new("data/world/kyiv-2019")).unwrap()
}
fn person(id: u64) -> u32 {
    (id % 10) as u32
}

struct Game {
    sim: Sim,
    world: String,
    offset: u64,
}
impl Game {
    fn configure(mut sim: Sim, world: String, offset: u64) -> Self {
        assert!(!sim.boundaries89);
        sim.configure_social(Some(&world)).unwrap();
        sim.boundaries89 = true;
        sim.reactions83 = true;
        Self { sim, world, offset }
    }
    fn reopen(self, path: &Path) -> Self {
        let digest = self.sim.world.digest();
        let seq = self.rev();
        let minute = self.sim.world.now;
        self.sim.world.audit_social().unwrap();
        drop(self.sim);
        let game = Self::configure(
            Sim::open_saved(path, pack(), brain()).unwrap(),
            self.world,
            self.offset,
        );
        game.sim.world.audit_social().unwrap();
        assert_eq!(
            (seq, minute, digest),
            (game.rev(), game.sim.world.now, game.sim.world.digest())
        );
        game
    }
    fn source(&self) -> Social<'_> {
        Social {
            sim: &self.sim,
            world_id: &self.world,
        }
    }
    fn rev(&self) -> u64 {
        self.sim
            .world
            .social_view(a::Viewer::Observer)
            .unwrap()
            .revision()
    }
    fn viewer(&self, id: u64) -> Viewer {
        Viewer::Account {
            resident: person(id),
            account: self.offset + id,
        }
    }
    fn host(&self, id: u64) -> a::Viewer {
        a::Viewer::As {
            resident: person(id),
            account: self.offset + id,
        }
    }
    fn account(&self, id: u64) -> Target {
        Target {
            world_id: self.world.clone(),
            kind: Kind::Account,
            id: id + self.offset,
            app_id: Some(id / 10),
            version: None,
        }
    }
    fn post(&self, app: u64, id: u32) -> Target {
        Target::post(&self.world, app, id)
    }
    fn visible(&self, id: u64, key: &Target) -> bool {
        let src = self.source();
        let p = Policy::new(Some(&src), self.viewer(id));
        let ans = p.open(key);
        let allowed = ans.is_some();
        if !allowed {
            assert!(p.refresh_hit(key).is_none());
            assert_eq!(serde_json::to_string(&ans).unwrap(), "null");
            assert!(p.search(std::slice::from_ref(key), "Кружок").is_empty());
        }
        allowed
    }
    fn can(&self, who: Viewer, action: Action, key: &Target) -> bool {
        let src = self.source();
        let d = Policy::new(Some(&src), who).decide(action, key);
        assert_eq!(
            (d.revision, d.at_minute),
            (Some(self.rev()), Some(self.sim.world.now.0))
        );
        d.allowed
    }
    fn request(&self, actor: Option<u64>, kind: a::Target, target: u64, command: A) -> a::Request {
        a::Request {
            world_id: self.world.clone(),
            request_id: format!("a96:{}", self.rev()),
            expected_revision: self.rev(),
            actor_account_id: actor.map(|v| v + self.offset),
            target_kind: kind,
            target_id: target,
            command,
        }
    }
    fn write(&mut self, person: u32, req: a::Request, accepted: bool) {
        let rev = self.rev();
        let receipt = self.sim.social_change(person, req.clone()).unwrap();
        assert_eq!(receipt.accepted, accepted, "{req:?} => {receipt:?}");
        assert_eq!((receipt.cost_minutes, receipt.amount_minor), (0, 0));
        assert_eq!(self.rev(), rev + u64::from(accepted));
        if accepted {
            assert_eq!(receipt.event_ids, vec![rev + 1]);
            assert_eq!(self.sim.social_change(person, req).unwrap(), receipt);
            assert_eq!(self.rev(), rev + 1);
        } else {
            let expected = if req.expected_revision != rev {
                "stale_revision"
            } else {
                "forbidden"
            };
            assert_eq!(receipt.reason, Some(expected));
            assert!(receipt.event_ids.is_empty());
        }
    }
    fn grant(&mut self, actor: u64, target: u64, c: A) {
        let (t, id) = if matches!(c, A::GrantEditor {} | A::RevokeEditor {}) {
            (a::Target::Resident, target)
        } else {
            (a::Target::Account, target + self.offset)
        };
        self.write(person(actor), self.request(Some(actor), t, id, c), true)
    }
    fn setup(&mut self, reverse: bool) {
        let mut ids = vec![
            11, 12, 13, 14, 17, 21, 23, 24, 25, 26, 31, 32, 61, 62, 63, 64, 71, 72, 73,
        ];
        if reverse {
            ids.reverse();
        }
        for id in ids {
            let p = person(id);
            let cmd = A::CreateAccount {
                app_id: id / 10,
                owner_kind: a::Owner::Resident,
                owner_id: p,
                details: a::Details {
                    handle: format!("local_{p}"),
                    display_name: format!("Игрок {p}"),
                    bio: String::new(),
                    visibility: V::Public,
                    disclose_owner: false,
                },
            };
            self.write(
                p,
                self.request(None, a::Target::Account, id + self.offset, cmd),
                true,
            );
        }
        for a in [12, 13, 14, 23, 24, 25, 26] {
            self.grant(a, a / 10 * 10 + 1, A::Follow {});
        }
        self.audience();
    }
    fn audience(&self) {
        let a = self
            .sim
            .checked_social_view(self.host(11))
            .unwrap()
            .unwrap()
            .audience(&[11 + self.offset, 21 + self.offset])
            .unwrap();
        assert_eq!((a.links, a.unique_known), (7, 5));
    }
    fn publish(&mut self, id: u64, p: u32, v: V, body: &str) -> Target {
        let view = Viewer::Account {
            resident: p,
            account: id + self.offset,
        };
        assert!(self.can(view, Action::Publish, &self.account(id)));
        let post = self.sim.world.next_post_id();
        let format = match id / 10 {
            6 => Format::Channel,
            3 => Format::Story,
            _ => Format::ShortText,
        };
        let req = self.request(
            Some(id),
            a::Target::Post,
            post.into(),
            A::Publish {
                format,
                visibility: v,
                text: body.into(),
            },
        );
        self.write(p, req, true);
        self.post(id / 10, post)
    }
    fn interact(&mut self, id: u64, key: &Target, kind: rx::Kind, ok: bool) {
        let rev = self.rev();
        let mut payload = rx::Payload::default();
        if kind == rx::Kind::Quote {
            payload.text = Some("Кружок: цитата".into());
        }
        let req = rx::Request {
            world_id: self.world.clone(),
            request_id: format!("r96:{rev}"),
            expected_revision: rev,
            actor_account_id: id + self.offset,
            kind,
            target_kind: rx::Target::Post,
            target_id: key.id,
            payload,
        };
        let receipt = self.sim.reaction(person(id), req).unwrap();
        assert_eq!(receipt.accepted, ok, "{receipt:?}");
        assert_eq!((receipt.amount_minor, receipt.cost_minutes), (0, 0));
        assert_eq!(self.rev(), rev + u64::from(ok));
    }
    fn boundary(&mut self, actor: u64, t: b::Target, id: u64, cmd: B, ok: bool) {
        let rev = self.rev();
        let req = b::Request {
            world_id: self.world.clone(),
            request_id: format!("b96:{rev}"),
            expected_revision: rev,
            actor_account_id: actor + self.offset,
            target_kind: t,
            target_id: id,
            command: cmd,
        };
        let receipt = self
            .sim
            .boundary_change(person(actor), req.clone())
            .unwrap();
        assert_eq!(receipt.accepted, ok, "{req:?} => {receipt:?}");
        assert_eq!((receipt.cost_minutes, receipt.amount_minor), (0, 0));
        if ok {
            assert_eq!(
                self.sim.boundary_change(person(actor), req).unwrap(),
                receipt
            );
        }
        assert_eq!(self.rev(), rev + u64::from(ok));
    }
    fn group(&mut self, id: u64, g: u64, cmd: B) {
        self.boundary(id, b::Target::Group, g, cmd, true);
    }
    fn join(&mut self, owner: u64, g: u64, guest: u64) {
        self.group(
            owner,
            g,
            B::Invite {
                account_id: self.offset + guest,
            },
        );
        self.group(guest, g, B::Accept {});
    }
    fn forward(&mut self, actor: u64, group_id: u64, source: &Target, ok: bool) -> Target {
        let next = self.sim.world.next_post_id();
        let link = b::Link {
            world_id: source.world_id.clone(),
            app_id: source.app_id.unwrap(),
            post_id: source.id.try_into().unwrap(),
        };
        self.boundary(
            actor,
            b::Target::Post,
            next.into(),
            B::PublishGroup {
                group_id,
                room_id: None,
                text: None,
                origin: Some(link),
            },
            ok,
        );
        self.post(actor / 10, next)
    }
    fn wallets(&self) -> Vec<(u32, i64)> {
        self.sim
            .world
            .residents
            .iter()
            .map(|(&id, r)| (id, r.cash_minor))
            .collect()
    }
}

fn main() {
    let args: Vec<_> = std::env::args().collect();
    assert_eq!(args.len(), 4, "NEW_DB seed fresh|old");
    let path = Path::new(&args[1]);
    assert!(!path.exists());
    let seed: u64 = args[2].parse().unwrap();
    let special = seed != 96001;
    let old = args[3] == "old";
    let sim = if old {
        std::fs::copy(path.parent().unwrap().join("stock.db"), path).unwrap();
        Sim::open_saved(path, pack(), brain()).unwrap()
    } else {
        assert_eq!(args[3], "fresh");
        Sim::create(path, pack(), seed, 24, brain()).unwrap()
    };
    assert_eq!(sim.world.seed, seed);
    let world = format!("sim96:{}.{}", seed, args[3]);
    let mut g = Game::configure(sim, world.clone(), if special { seed * 100 } else { 0 });
    if special {
        g.sim.run_until(g.sim.world.now.plus_minutes(3)).unwrap();
    }
    let legacy = g
        .sim
        .world
        .posts
        .iter()
        .find(|p| p.at <= g.sim.world.now)
        .map(|p| g.post(a::HISTORY, p.id));
    if old {
        assert!(legacy.is_some());
    }
    let before = g.rev();
    let start = g.sim.world.now;
    let wallets = g.wallets();
    g.setup(special);
    let public = g.publish(11, 1, V::Public, "Кружок — встреча в пятницу");
    let publish_seq = g.rev();
    let second = g.publish(21, 1, V::Public, "Кружок — обсуждение");
    let closed = g.publish(11, 1, V::Followers, "Кружок — закрытая запись");
    assert!(g.visible(13, &public) && g.visible(23, &second) && g.visible(13, &closed));
    assert!(!g.visible(23, &public) && !g.visible(17, &closed));
    assert!(g.can(g.viewer(12), Action::Reference, &public));
    assert!(!g.can(g.viewer(12), Action::Reference, &closed));
    assert!(!g.can(g.viewer(12), Action::Find, &closed));
    g.interact(12, &closed, rx::Kind::Quote, false);
    g.interact(14, &public, rx::Kind::Like, true);
    g.interact(12, &public, rx::Kind::Quote, true);
    let quote = g.post(1, g.sim.world.next_post_id() - 1);
    assert!(g.visible(13, &quote));
    let cached = {
        let src = g.source();
        let p = Policy::new(Some(&src), g.viewer(13));
        let rows = p.search(
            &[
                public.clone(),
                closed.clone(),
                quote.clone(),
                public.clone(),
            ],
            "КРУЖОК",
        );
        assert_eq!(rows.len(), 2);
        assert_eq!(rows[0].count, Some(1));
        assert_eq!(rows[1].target, quote);
        assert!(!rows[0].preview.is_empty());
        assert!(
            p.open(&Target::post("other", 1, public.id as u32))
                .is_none()
        );
        assert!(
            p.open(&Target::post(&g.world, 2, public.id as u32))
                .is_none()
        );
        assert!(
            p.open(&Target {
                version: Some(1),
                ..public.clone()
            })
            .is_none()
        );
        assert!(
            !Policy::new(Some(&src), Viewer::Observer)
                .decide(Action::Publish, &g.account(11))
                .allowed
        );
        assert!(Policy::new(None, g.viewer(13)).open(&public).is_none());
        rows
    };
    let g = g.reopen(path);
    g.audience();
    assert!(g.visible(13, &quote));
    let stale = Game::configure(
        Sim::open_saved(path, pack(), brain()).unwrap(),
        world.clone(),
        g.offset,
    );
    let mut g = g;
    g.boundary(13, b::Target::Post, public.id, B::Hide {}, true);
    let hide_seq = g.rev();
    assert_eq!(
        Policy::new(Some(&stale.source()), stale.viewer(13))
            .decide(Action::Open, &public)
            .reason,
        Reason::NoCurrentSnapshot
    );
    drop(stale);
    let stale_cards = cached
        .iter()
        .filter(|hit| !hit.preview.is_empty() && hit.count.is_some())
        .count();
    assert_eq!(stale_cards, 2);
    let refreshed = cached
        .iter()
        .filter(|hit| {
            Policy::new(Some(&g.source()), g.viewer(13))
                .refresh_hit(&hit.target)
                .is_some()
        })
        .count();
    assert_eq!(refreshed, 0);
    for item in &cached {
        assert!(!g.visible(13, &item.target));
    }
    assert!(g.visible(14, &public) && g.visible(14, &quote));
    g.boundary(13, b::Target::Post, public.id, B::Unhide {}, true);
    assert!(g.visible(13, &quote));
    g.grant(11, 13, A::Revoke {});
    assert!(!g.visible(13, &closed));
    g.boundary(11, b::Target::Post, public.id, B::Delete {}, true);
    assert!(!g.visible(14, &quote));

    let owner = g.viewer(61);
    let delegated = Viewer::Account {
        resident: 2,
        account: g.offset + 61,
    };
    let channel = g.account(61);
    assert!(g.can(owner, Action::Edit, &channel));
    assert!(!g.can(delegated, Action::Publish, &channel));
    g.grant(61, 2, A::GrantEditor {});
    assert!(
        g.can(delegated, Action::Publish, &channel) && !g.can(delegated, Action::Edit, &channel)
    );
    let edit = || A::EditAccount {
        details: a::Details {
            handle: "local_1".into(),
            display_name: "Редакция игры".into(),
            bio: "Игровая группа".into(),
            visibility: V::Public,
            disclose_owner: false,
        },
    };
    g.write(
        2,
        g.request(Some(61), a::Target::Account, channel.id, edit()),
        false,
    );
    g.write(
        1,
        g.request(Some(61), a::Target::Account, channel.id, edit()),
        true,
    );
    let edit_seq = g.rev();
    let changed = g
        .sim
        .checked_social_view(g.host(61))
        .unwrap()
        .unwrap()
        .account(channel.id)
        .unwrap();
    assert_eq!(changed.display_name, "Редакция игры");
    let private = g.publish(61, 1, V::Followers, "Заметка канала");
    assert!(!g.can(delegated, Action::Open, &private));
    let via_editor = g.publish(61, 2, V::Public, "Кружок канала");
    let editor_seq = g.rev();
    let mut pending = g.request(
        Some(61),
        a::Target::Post,
        g.sim.world.next_post_id().into(),
        A::Publish {
            format: Format::Channel,
            visibility: V::Public,
            text: "После отзыва".into(),
        },
    );
    // Use an independent ID so a lost role is not mistaken for a duplicate.
    pending.request_id = "draft96.pending_publish".into();
    let prior = g.rev();
    g.sim.world.validate_social(2, &pending).unwrap();
    assert_eq!(g.rev(), prior); // canceled preflight has no effect
    g.grant(61, 2, A::RevokeEditor {});
    let revoke_seq = g.rev();
    assert!(!g.can(delegated, Action::Publish, &channel));
    g.write(2, pending.clone(), false); // stale expected revision
    g.write(
        2,
        g.request(
            Some(61),
            a::Target::Post,
            pending.target_id,
            pending.command,
        ),
        false,
    );
    assert!(g.visible(62, &via_editor));

    g.group(61, 601, B::CreateGroup {});
    g.group(64, 602, B::CreateGroup {});
    g.join(61, 601, 62);
    g.join(64, 602, 62);
    g.join(64, 602, 63);
    g.grant(62, 61, A::Follow {});
    g.grant(64, 61, A::Follow {});
    assert!(g.can(g.viewer(62), Action::Forward, &private));
    assert!(!g.can(g.viewer(62), Action::Reference, &private));
    let first = g.forward(62, 601, &private, true);
    assert!(!g.can(g.viewer(62), Action::Forward, &first));
    g.forward(62, 602, &first, false); // no forwarding a group message into another group
    let second_link = g.forward(62, 602, &private, true);
    let forward_seq = g.rev();
    assert!(g.visible(61, &first) && !g.visible(64, &first) && !g.visible(61, &second_link));
    assert!(g.visible(64, &second_link) && !g.visible(63, &second_link));
    let ptr = Policy::new(Some(&g.source()), g.viewer(64))
        .open(&second_link)
        .unwrap();
    assert_eq!(ptr.origin.as_ref(), Some(&private));
    assert!(ptr.text.is_empty() && ptr.card.count.is_none());
    g.grant(61, 62, A::Revoke {});
    assert!(g.visible(64, &private) && !g.visible(64, &second_link) && !g.visible(61, &first));

    g.group(71, 701, B::CreateGroup {});
    g.group(71, 701, B::CreateRoom { room_id: 99 });
    g.join(71, 701, 72);
    g.join(71, 701, 73);
    g.group(
        71,
        701,
        B::GrantRoom {
            room_id: 99,
            account_id: g.offset + 72,
        },
    );
    let room = g.post(7, g.sim.world.next_post_id());
    g.boundary(
        71,
        b::Target::Post,
        room.id,
        B::PublishGroup {
            group_id: 701,
            room_id: Some(99),
            text: Some("Кружок — только в комнате".into()),
            origin: None,
        },
        true,
    );
    g.interact(72, &room, rx::Kind::Like, true);
    let local = g
        .sim
        .boundary_search(g.host(72), 7, &[room.id as u32], "Кружок")
        .unwrap()
        .len();
    assert_eq!(local, 1);
    let src = g.source();
    let global = Policy::new(Some(&src), g.viewer(72))
        .search(std::slice::from_ref(&room), "Кружок")
        .len();
    assert_eq!(global, 0);
    let read = Policy::new(Some(&src), g.viewer(72)).open(&room).unwrap();
    assert_eq!(read.card.count, Some(1));
    assert!(!read.card.preview.is_empty());
    assert!(!g.can(g.viewer(72), Action::Find, &room) && !g.visible(73, &room));
    g.group(
        71,
        701,
        B::RevokeRoom {
            room_id: 99,
            account_id: g.offset + 72,
        },
    );
    let room_revoke_seq = g.rev();
    assert!(!g.visible(72, &read.card.target) && g.visible(71, &room));

    assert_eq!(g.wallets(), wallets);
    assert_eq!(g.sim.world.now, start);
    let mut g = g.reopen(path);
    assert_eq!(g.wallets(), wallets);
    assert!(g.visible(23, &second) && !g.visible(13, &closed) && !g.visible(13, &quote));
    assert!(!g.visible(72, &room) && !g.visible(64, &second_link));
    assert!(!g.can(delegated, Action::Publish, &channel));
    if let Some(key) = legacy {
        let observer = g.source();
        let archive = Policy::new(Some(&observer), Viewer::Observer);
        assert!(archive.open(&key).is_some());
        for post in g.sim.world.posts.iter().filter(|p| p.at <= g.sim.world.now) {
            let restored = archive.open(&g.post(a::HISTORY, post.id)).unwrap();
            assert_eq!(restored.card.count, Some(post.likes.into()));
            assert_eq!(restored.text, post.text);
        }
        let fallback = Archive {
            sim: &g.sim,
            world_id: &world,
            revision: g.rev(),
        };
        assert!(
            Policy::new(Some(&fallback), Viewer::Observer)
                .open(&key)
                .is_none()
        );
    }
    let digest = g.sim.world.digest();
    let seq = g.rev();
    let start_lookup = Instant::now();
    for _ in 0..500 {
        assert!(g.visible(23, &second));
        assert!(!g.visible(72, &room));
    }
    let lookup_us = start_lookup.elapsed().as_micros();
    assert_eq!((seq, digest), (g.rev(), g.sim.world.digest()));
    g.sim.boundaries89 = false;
    assert!(
        Policy::new(Some(&g.source()), g.viewer(23))
            .open(&second)
            .is_none()
    );
    g.sim.boundaries89 = true;
    let story = g.publish(31, 1, V::Public, "Кружок завтра");
    let expires = g.sim.world.now.plus_days(1);
    assert!(g.visible(32, &story));
    g.sim.run_until(expires).unwrap();
    assert!(!g.visible(32, &story));
    let g = g.reopen(path);
    assert!(!g.visible(32, &story) && !g.visible(72, &room));
    println!(
        "{}",
        json!({"seed":seed,"world_id":world,"old":old,"start":start.0,"before":before,
        "publish_seq":publish_seq,"target_ref":public,"hide_seq":hide_seq,"editor_seq":editor_seq,
        "revoke_seq":revoke_seq,"forward_seq":forward_seq,"room_revoke_seq":room_revoke_seq,
        "cache_after_hide":stale_cards,"refreshed":refreshed,"edit_seq":edit_seq,"local_room_hits":local,"global_room_hits":global,"after":seq,
        "reads_us":lookup_us,"after_day":g.rev(),"now":g.sim.world.now.0,"digest":format!("{:016x}",g.sim.world.digest())})
    );
}
