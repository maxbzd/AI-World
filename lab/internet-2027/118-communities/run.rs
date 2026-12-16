//! Acceptance driver only. No test populations or interventions in gameplay.
use aiworld_core::{
    communities::{Answer, Board, Command as C, Id, Receipt, Request},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Activity, GodOp, Primitive},
    pack::Pack,
    sim::Sim,
    time::SimTime as T,
};
use serde_json::{Value, json};
use std::{path::Path, time::Instant};
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn pack() -> Pack {
    // Cargo launches an example test in core/, not the workspace root.
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    Pack::load(&root.join("../data/world/kyiv-2019")).unwrap()
}
fn reopen(path: &Path) -> Sim {
    Sim::open_saved(path, pack(), brain()).unwrap()
}
fn board(s: &Sim, p: u32) -> Board {
    s.community_board(Some(p)).unwrap().unwrap()
}
fn intent(s: &Sim, p: u32, id: Id, c: C) -> Request {
    let b = s.community_board(None).unwrap().unwrap();
    b.intent(
        p,
        format!("club:{}", b.revision),
        (id != 0).then_some(id),
        c,
    )
}
fn submit(s: &mut Sim, p: u32, id: Id, c: C) -> Receipt {
    let r = intent(s, p, id, c);
    let v = s.community_change(p, r.clone()).unwrap();
    assert_eq!(v.amount_minor, 0);
    if v.accepted {
        assert_eq!(s.community_change(p, r).unwrap(), v);
    } else {
        assert!(v.event_refs.is_empty());
        assert_eq!(v.cost_minutes, 0)
    }
    v
}
fn ok(s: &mut Sim, p: u32, id: Id, c: C) -> Id {
    let v = submit(s, p, id, c.clone());
    assert!(v.accepted, "#{p} {c:?} {v:?}");
    v.event_refs[0]
}
fn denied(s: &mut Sim, p: u32, id: Id, c: C) {
    let prev = board(s, p);
    assert!(!submit(s, p, id, c).accepted);
    assert_eq!(board(s, p), prev);
}
fn money(s: &Sim) -> i64 {
    s.world.residents.values().map(|r| r.cash_minor).sum()
}
fn people(s: &Sim) -> Vec<u32> {
    s.world
        .residents
        .values()
        .filter(|r| r.alive && !r.real && r.age(s.world.now) >= 18)
        .map(|r| r.id)
        .collect()
}
fn club(s: &mut Sim, p: &[u32]) -> Id {
    let owner = p[0];
    let id = ok(
        s,
        owner,
        0,
        C::Found {
            channel: "Мастерская звука".into(),
            local: false,
        },
    );
    for &x in &p[1..=50] {
        ok(s, x, id, C::Subscribe { on: true });
    }
    for &x in &p[1..12] {
        ok(s, owner, id, C::Invite { person: x });
        ok(s, x, id, C::Join { accept: true });
        if x == p[1] {
            assert!(board(s, x).clubs[&id].get("room").is_none());
        }
        ok(
            s,
            owner,
            id,
            C::Voice {
                person: x,
                on: true,
            },
        );
    }
    assert_eq!(board(s, owner).clubs[&id]["channel"]["subscribers"], 50);
    assert_eq!(board(s, owner).clubs[&id]["discussion"]["members"], 12);
    assert!(board(s, p[20]).clubs[&id].get("discussion").is_none());
    id
}
fn answer(s: &mut Sim, p: u32, id: Id, meeting: Id, answer: Answer) {
    ok(s, p, id, C::Respond { meeting, answer });
}
fn event(s: &mut Sim, p: u32, id: Id, t: T) -> Id {
    ok(
        s,
        p,
        id,
        C::Schedule {
            title: "CLOSED-118: проба".into(),
            start: t,
            minutes: 30,
            voice: true,
        },
    )
}
fn check(s: &Sim, p: u32, id: Id, meeting: Id) -> Value {
    board(s, p).clubs[&id]["events"][meeting.to_string()].clone()
}
fn energy(s: &mut Sim, who: &[u32], n: f32) {
    s.god(
        who.to_vec(),
        vec![GodOp::SetStat {
            stat: "energy".into(),
            value: n,
        }],
        "Контроль №118, не естественное решение",
    )
    .unwrap()
}

fn run(path: &Path, seed: u64, mode: &str) -> Value {
    let start = Instant::now();
    assert!(!path.exists());
    let mut s = Sim::create(path, pack(), seed, 96, brain()).unwrap();
    assert!(s.community_board(None).unwrap().is_none());
    let p = people(&s);
    let owner = p[0];
    let end = T(21 * 60);
    if mode == "off" {
        s.run_until(end).unwrap();
        return json!({"seed":seed,"mode":mode,"digest":s.world.digest().to_string(),"money":money(&s),"wall_ms":start.elapsed().as_millis()});
    }
    s.enable_communities(true).unwrap();
    let cash = money(&s);
    let id = club(&mut s, &p);
    let t = T(20 * 60 + 15);
    let scripted = mode != "auto";
    let meeting = event(&mut s, owner, id, t);
    if scripted {
        // The group doesn't grant channel publishing, or voice when room access is lost.
        denied(
            &mut s,
            p[1],
            id,
            C::Draft {
                text: "Не публиковать".into(),
            },
        );
        ok(
            &mut s,
            owner,
            id,
            C::Moderator {
                person: p[1],
                on: true,
            },
        );
        let trial = event(&mut s, owner, id, t);
        ok(
            &mut s,
            owner,
            id,
            C::Ask {
                meeting: trial,
                person: p[2],
            },
        );
        answer(&mut s, p[2], id, trial, Answer::Yes);
        assert!(s.world.community_busy(p[2], t, 30));
        assert!(!s.world.community_busy(p[2], t.plus_minutes(30), 1));
        ok(
            &mut s,
            owner,
            id,
            C::Ask {
                meeting,
                person: p[2],
            },
        );
        denied(
            &mut s,
            p[2],
            id,
            C::Respond {
                meeting,
                answer: Answer::Yes,
            },
        );
        ok(&mut s, owner, id, C::Cancel { meeting: trial });
        assert!(!s.world.community_busy(p[2], t, 30));
        assert_eq!(check(&s, owner, id, trial)["status"], "cancelled");
        for &x in &[p[1], p[3], p[4], p[5], p[6]] {
            ok(&mut s, owner, id, C::Ask { meeting, person: x });
        }
        for &x in &[p[1], p[2], p[4], p[6]] {
            answer(&mut s, x, id, meeting, Answer::Yes);
        }
        answer(&mut s, p[3], id, meeting, Answer::Later);
        answer(&mut s, p[5], id, meeting, Answer::No);
        assert!(!s.world.community_busy(p[3], t, 1) && !s.world.community_busy(p[5], t, 1));
        let stale = reopen(path);
        ok(
            &mut s,
            owner,
            id,
            C::Voice {
                person: p[6],
                on: false,
            },
        );
        assert!(stale.community_board(Some(p[6])).is_err());
        assert!(!s.world.community_busy(p[6], t, 1));
        assert!(
            !serde_json::to_string(&board(&s, p[6]))
                .unwrap()
                .contains("CLOSED-118")
        );
        denied(
            &mut s,
            p[6],
            id,
            C::Respond {
                meeting,
                answer: Answer::Yes,
            },
        );
        denied(&mut s, p[6], id, C::Cancel { meeting });
    } else {
        for &x in &p[1..12] {
            ok(&mut s, owner, id, C::Ask { meeting, person: x });
        }
    }
    assert_eq!(cash, money(&s));
    let next = s.world.now.plus_minutes(70);
    s.run_until(next).unwrap();
    if scripted {
        assert_eq!(check(&s, p[3], id, meeting)["answer"], "later");
        answer(&mut s, p[3], id, meeting, Answer::Yes);
        s.run_until(t.plus_minutes(-1)).unwrap();
        energy(&mut s, &p[1..4], 90.);
        energy(&mut s, &[p[4]], 0.);
    }
    let before = check(&s, owner, id, meeting);
    assert!(before.get("attendance").is_none());
    if mode == "restart" {
        let old = board(&s, owner);
        drop(s);
        s = reopen(path);
        assert_eq!(old, board(&s, owner));
    }
    let wall = Instant::now();
    s.run_until(t).unwrap();
    let tick_us = wall.elapsed().as_micros();
    let after = check(&s, owner, id, meeting);
    let a = after["accepted"].as_u64().unwrap();
    let h = after["attendance"].as_u64().unwrap();
    let mut mins = 0;
    let mut late = 0;
    let mut no = 0;
    for &x in &p[1..12] {
        let rows = s.world.paths.get(&x).map_or(0, |path| {
            path.history
                .iter()
                .filter(|e| e.at == t && e.activity == "club_session")
                .map(|e| e.minutes)
                .sum::<i64>()
        });
        let v = check(&s, x, id, meeting);
        assert_eq!(rows, if v["present"] == true { 30 } else { 0 });
        mins += rows;
        late += u32::from(v["answer"] == "later");
        no += u32::from(v["answer"] == "no");
    }
    assert_eq!(mins, h as i64 * 30);
    if scripted {
        assert_eq!((a, h, mins), (4, 3, 90));
        assert_eq!(after["status"], "started");
        assert!(s.world.community_busy(p[1], t, 30));
        assert!(!s.world.community_busy(p[4], t, 30));
        denied(&mut s, owner, id, C::Cancel { meeting });
        let blocked = s
            .act_now(
                p[1],
                "отдохнуть",
                vec![Primitive::SpendTime {
                    activity: Activity::Relax,
                    minutes: 15,
                }],
                t,
            )
            .unwrap();
        assert!(!blocked[0].ok && blocked[0].effects.is_empty());
    }
    s.run_until(end).unwrap();
    let snapshot = board(&s, owner);
    let digest = s.world.digest();
    drop(s);
    s = reopen(path);
    assert_eq!(snapshot, board(&s, owner));
    assert_eq!(digest, s.world.digest());
    assert_eq!(after, check(&s, owner, id, meeting));
    assert!(
        !serde_json::to_string(&s.community_board(None).unwrap())
            .unwrap()
            .contains("CLOSED-118")
    );
    json!({"seed":seed,"mode":mode,"club":id,"meeting":meeting,"when":t,"source_seq":after["source_seq"],
        "channel":snapshot.clubs[&id]["channel"]["subscribers"],"group":snapshot.clubs[&id]["discussion"]["members"],
        "yes":a,"no":no,"later":late,"arrived":h,"minutes":mins,"amount_minor":0,"money":money(&s),"tick_us":tick_us,
        "digest":digest.to_string(),"wall_ms":start.elapsed().as_millis()})
}
fn main() {
    let args: Vec<_> = std::env::args().collect();
    assert_eq!(args.len(), 4, "DB SEED off|script|restart|auto");
    assert!(matches!(
        args[3].as_str(),
        "off" | "script" | "restart" | "auto"
    ));
    println!(
        "{}",
        run(Path::new(&args[1]), args[2].parse().unwrap(), &args[3])
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use rusqlite::Connection;
    use std::{fs, path::PathBuf};

    struct Dir(PathBuf);
    impl Dir {
        fn new(label: &str) -> Self {
            let path =
                std::env::temp_dir().join(format!("communities-{}-{label}", std::process::id()));
            fs::create_dir(&path).unwrap();
            Self(path)
        }
        fn db(&self) -> PathBuf {
            self.0.join("world.db")
        }
        fn setup(&self) -> (Sim, Vec<u32>, Id) {
            let mut s = Sim::create(&self.db(), pack(), 118001, 96, brain()).unwrap();
            s.enable_communities(true).unwrap();
            let p = people(&s);
            let id = ok(
                &mut s,
                p[0],
                0,
                C::Found {
                    channel: "Канал".into(),
                    local: false,
                },
            );
            for &x in &p[1..5] {
                ok(&mut s, p[0], id, C::Invite { person: x });
                ok(&mut s, x, id, C::Join { accept: true });
                ok(
                    &mut s,
                    p[0],
                    id,
                    C::Voice {
                        person: x,
                        on: true,
                    },
                );
            }
            (s, p, id)
        }
    }
    impl Drop for Dir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn roles_editorial_and_private_discussion() {
        let dir = Dir::new("editor");
        let (mut s, p, c) = dir.setup();
        s.run_until(T(19 * 60 + 10)).unwrap();
        // Any member may comment; only an editor can propose a draft.
        let owner = p[0];
        let editor = p[1];
        ok(
            &mut s,
            owner,
            c,
            C::Moderator {
                person: editor,
                on: true,
            },
        );
        let q = submit(
            &mut s,
            editor,
            c,
            C::Draft {
                text: "Открытый эфир".into(),
            },
        );
        assert_eq!(q.cost_minutes, 15, "{q:?}");
        let draft = q.event_refs[0];
        let when = T(19 * 60 + 35);
        assert!(
            !serde_json::to_string(&board(&s, p[2]))
                .unwrap()
                .contains("Открытый эфир")
        );
        denied(
            &mut s,
            editor,
            c,
            C::Queue {
                draft,
                release: when,
            },
        );
        ok(
            &mut s,
            owner,
            c,
            C::Queue {
                draft,
                release: when,
            },
        );
        drop(s);
        let mut s = reopen(&dir.db());
        s.run_until(when.plus_minutes(-1)).unwrap();
        assert!(
            board(&s, p[2]).clubs[&c]["channel"]["posts"]
                .as_array()
                .unwrap()
                .is_empty()
        );
        s.run_until(when).unwrap();
        let posts = &board(&s, p[2]).clubs[&c]["channel"]["posts"];
        assert_eq!(posts[0]["created_minute"], when.0);
        assert_eq!(posts[0]["text"], "Открытый эфир");
        let reply = ok(
            &mut s,
            p[2],
            c,
            C::Comment {
                post: draft,
                text: "Только свои".into(),
            },
        );
        assert!(
            serde_json::to_string(&board(&s, owner))
                .unwrap()
                .contains("Только свои")
        );
        assert!(
            !serde_json::to_string(&s.community_board(None).unwrap())
                .unwrap()
                .contains("Только свои")
        );
        denied(&mut s, p[3], c, C::Hide { comment: reply });
        ok(&mut s, editor, c, C::Hide { comment: reply });
        assert!(
            !serde_json::to_string(&board(&s, p[2]))
                .unwrap()
                .contains("Только свои")
        );
        let other = ok(
            &mut s,
            editor,
            c,
            C::Draft {
                text: "Старая очередь".into(),
            },
        );
        ok(
            &mut s,
            owner,
            c,
            C::Queue {
                draft: other,
                release: T(1200),
            },
        );
        ok(&mut s, owner, c, C::Transfer { person: p[3] });
        denied(
            &mut s,
            owner,
            c,
            C::Queue {
                draft: other,
                release: T(1201),
            },
        );
        s.run_until(T(1200)).unwrap();
        assert_eq!(
            board(&s, p[3]).clubs[&c]["channel"]["posts"]
                .as_array()
                .unwrap()
                .len(),
            1
        );
        ok(
            &mut s,
            p[3],
            c,
            C::Moderator {
                person: editor,
                on: false,
            },
        );
        denied(
            &mut s,
            p[3],
            c,
            C::Queue {
                draft: other,
                release: T(1201),
            },
        );
    }
    #[test]
    fn stale_retries_fork_and_disabled() {
        let dir = Dir::new("retry");
        let (mut s, p, c) = dir.setup();
        let a = p[0];
        let req = intent(&s, a, c, C::Subscribe { on: true });
        assert!(!s.community_change(p[3], req.clone()).unwrap().accepted);
        let mut other = req.clone();
        other.action = C::Moderator {
            person: p[3],
            on: true,
        };
        let v = s.community_change(a, req.clone()).unwrap();
        assert!(v.accepted);
        assert_eq!(
            s.community_change(a, other).unwrap().reason,
            "request_conflict"
        );
        let dest = dir.0.join("copy.db");
        s.fork(&dest, None).unwrap();
        let mut fork = reopen(&dest);
        let mut cross = req.clone();
        cross.expected_revision = board(&fork, a).revision;
        assert!(!fork.community_change(a, cross).unwrap().accepted);
        drop(s);
        let mut s = reopen(&dir.db());
        assert_eq!(v, s.community_change(a, req).unwrap());
        let stale = intent(&s, a, c, C::Subscribe { on: false });
        s.run_until(T(1)).unwrap();
        assert_eq!(s.community_change(a, stale).unwrap().reason, "refresh");
        let id = event(&mut s, a, c, T(1200));
        ok(
            &mut s,
            a,
            c,
            C::Ask {
                meeting: id,
                person: p[1],
            },
        );
        answer(&mut s, p[1], c, id, Answer::Yes);
        s.enable_communities(false).unwrap();
        assert!(!s.world.community_busy(p[1], T(1200), 1));
        drop(s);
        let mut s = reopen(&dir.db());
        assert!(s.community_board(None).unwrap().is_none());
        s.run_until(T(1202)).unwrap();
        s.enable_communities(true).unwrap();
        assert_eq!(check(&s, a, c, id)["status"], "cancelled");
    }
    #[test]
    fn desktop_read_only_duplicate_is_a_separate_scope() {
        use aiworld_core::store::Store;
        let dir = Dir::new("desktop-fork");
        let (mut s, p, club) = dir.setup();
        let actor = p[0];
        let source = board(&s, actor);
        let cmd = intent(&s, actor, club, C::Subscribe { on: true });
        let copy = dir.0.join("copy.db");
        let db = Connection::open_with_flags(&dir.db(), rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)
            .unwrap();
        Store::fork_snapshot(&db, &copy).unwrap();
        assert!(Store::fork_snapshot(&db, &copy).is_err());
        assert_eq!(board(&s, actor), source);
        let mut sibling = reopen(&copy);
        let other = board(&sibling, actor);
        assert_eq!(source.clubs, other.clubs);
        assert_ne!(source.world_id, other.world_id);
        assert_eq!(s.world.digest(), sibling.world.digest());
        let mut crossed = cmd.clone();
        crossed.expected_revision = other.revision;
        assert!(!sibling.community_change(actor, crossed).unwrap().accepted);
        assert!(s.community_change(actor, cmd).unwrap().accepted);
        assert_eq!(board(&sibling, actor), other);
    }

    #[test]
    fn a_reserved_guest_cannot_be_pulled_into_another_conversation() {
        let dir = Dir::new("incoming");
        let (mut s, p, club) = dir.setup();
        let (caller, guest) = (p[0], p[1]);
        let town = &s.world.residents[&guest];
        let move_to = GodOp::MoveCity {
            city: town.city.clone(),
            district: town.district.clone(),
        };
        s.god(vec![caller], vec![move_to], "Один район для проверки").unwrap();
        let t = T(1200);
        let meeting = event(&mut s, caller, club, t);
        ok(&mut s, caller, club, C::Ask { meeting, person: guest });
        answer(&mut s, guest, club, meeting, Answer::Yes);
        assert!(s.world.residents[&caller].can_talk_here(&s.world.residents[&guest], t));
        let cash = money(&s);
        for action in [
            Primitive::Meet { who: guest, place: "Кафе".into() },
            Primitive::Say { to: guest, text: "Добрый вечер".into() },
        ] {
            let result = s.act_now(caller, "Второй разговор", vec![action], t).unwrap();
            assert_eq!(result[0].note, "Время уже занято");
            assert!(!result[0].ok && result[0].effects.is_empty());
            assert_eq!(result[0].minutes, 0);
            assert_eq!(money(&s), cash);
        }
        assert!(reopen(&dir.db()).world.community_busy(guest, t, 1));
    }

    #[test]
    fn physical_booking_and_work_window() {
        let dir = Dir::new("busy");
        let (mut s, p, c) = dir.setup();
        let target = p[1];
        let t = T(1200);
        let id = event(&mut s, p[0], c, t);
        ok(
            &mut s,
            p[0],
            c,
            C::Ask {
                meeting: id,
                person: target,
            },
        );
        let b = aiworld_core::life::Booking {
            host: target,
            guest: p[2],
            when: T(1160),
            place: "Тест занятости".into(),
        };
        // Deliberate calendar fixture only for this unit-level guard.
        s.world.paths.entry(target).or_default().booking = Some(b);
        denied(
            &mut s,
            target,
            c,
            C::Respond {
                meeting: id,
                answer: Answer::Yes,
            },
        );
        s.world.paths.get_mut(&target).unwrap().booking = None;
        answer(&mut s, target, c, id, Answer::Yes);
        let night = event(&mut s, p[0], c, T(30));
        ok(
            &mut s,
            p[0],
            c,
            C::Ask {
                meeting: night,
                person: target,
            },
        );
        denied(
            &mut s,
            target,
            c,
            C::Respond {
                meeting: night,
                answer: Answer::Yes,
            },
        );
    }
    #[test]
    fn local_membership_revoked_and_restored() {
        let dir = Dir::new("local");
        let (mut s, p, _) = dir.setup();
        let owner = p[0];
        let city = s.world.residents[&owner].city.clone();
        let guest = *p
            .iter()
            .skip(1)
            .find(|x| s.world.residents[x].city == city)
            .unwrap();
        let c = ok(
            &mut s,
            owner,
            0,
            C::Found {
                channel: "Районная мастерская".into(),
                local: true,
            },
        );
        ok(&mut s, owner, c, C::Invite { person: guest });
        ok(&mut s, guest, c, C::Join { accept: false });
        denied(&mut s, guest, c, C::Join { accept: true });
        ok(&mut s, owner, c, C::Invite { person: guest });
        ok(&mut s, guest, c, C::Join { accept: true });
        s.god(
            vec![guest],
            vec![GodOp::MoveCity {
                city: if city == "london" { "kyiv" } else { "london" }.into(),
                district: "other".into(),
            }],
            "Проверка города",
        )
        .unwrap();
        assert!(board(&s, guest).clubs[&c].get("discussion").is_none());
        denied(&mut s, owner, c, C::Invite { person: guest });
        ok(&mut s, owner, c, C::Remove { person: guest });
        drop(s);
        assert!(
            board(&reopen(&dir.db()), guest).clubs[&c]
                .get("discussion")
                .is_none()
        );
    }
    #[test]
    fn append_failure_does_not_spend_or_mutate() {
        let dir = Dir::new("io");
        let (mut s, p, c) = dir.setup();
        let prior = board(&s, p[0]);
        let req = intent(&s, p[0], c, C::Subscribe { on: true });
        let db = Connection::open(dir.db()).unwrap();
        db.execute_batch("CREATE TRIGGER no_append BEFORE INSERT ON events BEGIN SELECT raise(ABORT,'test-only interruption'); END;").unwrap();
        assert!(s.community_change(p[0], req.clone()).is_err());
        assert_eq!(prior, board(&s, p[0]));
        db.execute_batch("DROP TRIGGER no_append").unwrap();
        assert!(s.community_change(p[0], req).unwrap().accepted);
        assert_eq!(board(&s, p[0]), board(&reopen(&dir.db()), p[0]));
    }
    #[test]
    fn forged_attendance_rejected() {
        let dir = Dir::new("tamper");
        let db = dir.db();
        let row = run(&db, 118001, "restart");
        let conn = Connection::open(&db).unwrap();
        let seq = row["source_seq"].as_i64().unwrap();
        let mut data: Value = serde_json::from_str(
            &conn
                .query_row("SELECT payload FROM events WHERE seq=?1", [seq], |r| {
                    r.get::<_, String>(0)
                })
                .unwrap(),
        )
        .unwrap();
        data["record"]["change"]["Trigger"]["effect"]["Attended"] = json!([99999]);
        assert_eq!(
            conn.execute(
                "UPDATE events SET payload=?1 WHERE seq=?2",
                rusqlite::params![data.to_string(), seq]
            )
            .unwrap(),
            1
        );
        assert!(Sim::open_saved(&db, pack(), brain()).is_err());
        assert!(Sim::open(&db, pack(), brain()).is_err());
    }

    #[test]
    fn queue_is_by_actual_release_not_draft_id() {
        let dir = Dir::new("order");
        let (mut s, p, c) = dir.setup();
        s.run_until(T(1145)).unwrap();
        let first = ok(
            &mut s,
            p[0],
            c,
            C::Draft {
                text: "Сначала подготовлен".into(),
            },
        );
        ok(
            &mut s,
            p[0],
            c,
            C::Queue {
                draft: first,
                release: T(1215),
            },
        );
        // Creating another post before the current work ends isn't free.
        denied(
            &mut s,
            p[0],
            c,
            C::Draft {
                text: "Пересечение".into(),
            },
        );
        s.run_until(T(1161)).unwrap();
        let second = ok(
            &mut s,
            p[0],
            c,
            C::Draft {
                text: "Сначала опубликован".into(),
            },
        );
        ok(
            &mut s,
            p[0],
            c,
            C::Queue {
                draft: second,
                release: T(1180),
            },
        );
        drop(s);
        let mut s = reopen(&dir.db());
        s.run_until(T(1180)).unwrap();
        assert_eq!(
            board(&s, p[1]).clubs[&c]["channel"]["posts"][0]["id"],
            second
        );
        s.run_until(T(1215)).unwrap();
        let latest = board(&s, p[1]);
        let posts = &latest.clubs[&c]["channel"]["posts"];
        assert_eq!(posts[0]["id"], first);
        assert_eq!(posts[1]["id"], second);
    }

    #[test]
    fn withdrawing_room_destroys_the_old_invitation() {
        let dir = Dir::new("regrant");
        let (mut s, p, c) = dir.setup();
        let guest = p[3];
        let t = T(1215);
        let m = event(&mut s, p[0], c, t);
        ok(
            &mut s,
            p[0],
            c,
            C::Ask {
                meeting: m,
                person: guest,
            },
        );
        s.run_until(T(50)).unwrap();
        for on in [false, true] {
            ok(&mut s, p[0], c, C::Voice { person: guest, on });
        }
        assert!(check(&s, guest, c, m).is_null());
        denied(
            &mut s,
            guest,
            c,
            C::Respond {
                meeting: m,
                answer: Answer::Yes,
            },
        );
        ok(
            &mut s,
            p[0],
            c,
            C::Ask {
                meeting: m,
                person: guest,
            },
        );
        s.run_until(T(60)).unwrap();
        assert!(check(&s, guest, c, m)["answer"].is_null());
        drop(s);
        let mut s = reopen(&dir.db());
        s.run_until(T(110)).unwrap();
        assert!(check(&s, guest, c, m)["answer"].is_string());
    }

    #[test]
    fn count_roles_do_not_follow_each_other_or_names() {
        let dir = Dir::new("roles");
        let (mut s, p, c) = dir.setup();
        let before = s.world.digest();
        let x = p[2];
        let y = p[6];
        ok(&mut s, y, c, C::Subscribe { on: true });
        assert_ne!(before, s.world.digest());
        let name = s.world.residents[&x].name.clone();
        s.god(vec![y], vec![GodOp::Rename { name }], "Тёзка на канале")
            .unwrap();
        assert!(board(&s, y).clubs[&c].get("discussion").is_none());
        let old = board(&s, x);
        assert_eq!(old.clubs[&c]["discussion"]["members"], 5);
        assert_eq!(old.clubs[&c]["channel"]["following"], false);
        ok(&mut s, p[0], c, C::Remove { person: x });
        let now = board(&s, p[0]);
        assert_eq!(now.clubs[&c]["discussion"]["members"], 4);
        assert_eq!(now.clubs[&c]["channel"]["subscribers"], 1);
        assert!(board(&s, x).clubs[&c].get("room").is_none());
        let dest = dir.0.join("copy.db");
        s.fork(&dest, None).unwrap();
        assert_eq!(s.world.digest(), reopen(&dest).world.digest());
    }
}
