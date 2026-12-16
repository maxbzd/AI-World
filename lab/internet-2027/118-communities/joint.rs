//! Compiled only over the pinned accounts + reactions + boundaries + #118.
use aiworld_core::{
    communities::{Answer, Command as Club},
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    social::{accounts as a, boundaries as b},
    time::SimTime as T,
};
use b::Command as B;
use serde_json::json;
use std::path::Path;
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Pack {
    Pack::load(Path::new("data/world/kyiv-2019")).unwrap()
}
fn rev(s: &Sim) -> u64 {
    s.world.social_view(a::Viewer::Observer).unwrap().revision()
}
fn configure(s: &mut Sim, key: &str) {
    s.configure_social(Some(key)).unwrap();
    s.reactions83 = true;
    s.boundaries89 = true;
}
fn issue(s: &mut Sim, p: u32, id: Option<u64>, op: Club) -> u64 {
    let board = s.community_board(Some(p)).unwrap().unwrap();
    assert_eq!(board.revision, rev(s));
    let receipt = s
        .community_change(p, board.intent(p, format!("club:{}", rev(s)), id, op))
        .unwrap();
    assert!(receipt.accepted, "{receipt:?}");
    receipt.revision
}
fn main() {
    let args: Vec<_> = std::env::args().collect();
    let db = Path::new(&args[1]);
    assert!(!db.exists());
    let seed = args[2].parse::<u64>().unwrap();
    let mut s = Sim::create(db, pack(), seed, 96, brain()).unwrap();
    s.enable_communities(true).unwrap();
    let key = s.community_board(None).unwrap().unwrap().world_id;
    configure(&mut s, &key);
    let ids: Vec<_> = s
        .world
        .residents
        .values()
        .filter(|r| !r.real && r.age(s.world.now) >= 18)
        .take(3)
        .map(|r| r.id)
        .collect();
    let mut acc = vec![];
    for (i, &person) in ids.iter().enumerate() {
        let account = seed * 100 + i as u64;
        let req = a::Request {
            world_id: key.clone(),
            request_id: format!("a:{}", rev(&s)),
            expected_revision: rev(&s),
            actor_account_id: None,
            target_kind: a::Target::Account,
            target_id: account,
            command: a::Command::CreateAccount {
                app_id: 7,
                owner_kind: a::Owner::Resident,
                owner_id: person,
                details: a::Details {
                    handle: format!("fiction_{person}"),
                    display_name: format!("Житель {person}"),
                    bio: "Игра AI World".into(),
                    visibility: a::Visibility::Public,
                    disclose_owner: false,
                },
            },
        };
        let rec = s.social_change(person, req).unwrap();
        assert!(rec.accepted, "{rec:?}");
        acc.push(account);
    }
    let c = issue(
        &mut s,
        ids[0],
        None,
        Club::Found {
            channel: "Местная редакция".into(),
            local: false,
        },
    );
    let group = |s: &mut Sim, i: usize, command| {
        let req = b::Request {
            request_id: format!("b:{}", rev(s)),
            world_id: key.clone(),
            expected_revision: rev(s),
            actor_account_id: acc[i],
            target_kind: b::Target::Group,
            target_id: c,
            command,
        };
        let rec = s.boundary_change(ids[i], req).unwrap();
        assert!(rec.accepted, "{rec:?}");
    };
    group(&mut s, 0, B::CreateGroup {});
    group(&mut s, 0, B::CreateRoom { room_id: c });
    issue(
        &mut s,
        ids[0],
        Some(c),
        Club::Voice {
            person: ids[0],
            on: true,
        },
    );
    for i in 1..=2 {
        group(&mut s, 0, B::Invite { account_id: acc[i] });
        group(&mut s, i, B::Accept {});
        issue(&mut s, ids[0], Some(c), Club::Invite { person: ids[i] });
        issue(&mut s, ids[i], Some(c), Club::Join { accept: true });
        issue(
            &mut s,
            ids[0],
            Some(c),
            Club::Voice {
                person: ids[i],
                on: true,
            },
        );
        assert!(
            s.community_board(Some(ids[i])).unwrap().unwrap().clubs[&c]
                .get("room")
                .is_none()
        );
        group(
            &mut s,
            0,
            B::GrantRoom {
                room_id: c,
                account_id: acc[i],
            },
        );
        assert!(
            s.community_board(Some(ids[i])).unwrap().unwrap().clubs[&c]
                .get("room")
                .is_some()
        );
    }
    let t = T(1200);
    let mt = issue(
        &mut s,
        ids[0],
        Some(c),
        Club::Schedule {
            title: "CLOSED-118".into(),
            start: t,
            minutes: 30,
            voice: true,
        },
    );
    for &p in &ids {
        issue(
            &mut s,
            ids[0],
            Some(c),
            Club::Ask {
                meeting: mt,
                person: p,
            },
        );
        issue(
            &mut s,
            p,
            Some(c),
            Club::Respond {
                meeting: mt,
                answer: Answer::Yes,
            },
        );
        assert!(s.world.community_busy(p, t, 30));
    }
    group(
        &mut s,
        0,
        B::RevokeRoom {
            room_id: c,
            account_id: acc[2],
        },
    );
    assert!(!s.world.community_busy(ids[2], t, 30));
    drop(s);
    let mut s = Sim::open_saved(db, pack(), brain()).unwrap();
    configure(&mut s, &key);
    let rights = ids
        .iter()
        .map(|&p| {
            let board = s.community_board(Some(p)).unwrap().unwrap();
            let json = serde_json::to_string(&board).unwrap();
            let access = board.clubs[&c].get("room").is_some();
            assert_eq!(access, json.contains("CLOSED-118"));
            access
        })
        .collect::<Vec<_>>();
    assert_eq!(rights, vec![true, true, false]);
    s.run_until(t).unwrap();
    let entry = s.community_board(Some(ids[0])).unwrap().unwrap().clubs[&c]["events"]
        [mt.to_string()]
    .clone();
    assert_eq!(entry["attendance"], 2);
    assert!(!s.world.community_busy(ids[2], t, 30));
    println!(
        "{}",
        json!({"seed":seed,"club":c,"room":c,"accounts":acc,"people":ids,"rights":rights,"meeting":mt,"attended":entry["attendance"],"source_seq":entry["source_seq"],"start_minute":entry["start_minute"],"duration_minutes":entry["duration_minutes"]})
    );
}
