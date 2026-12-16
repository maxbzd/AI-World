use aiworld_core::{
    events::Event,
    games::{Access, Board, Command, Command::*, Request},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive},
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use serde_json::{Value, json};
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
};

fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn as_player(actor: u32) -> Access<'static> {
    Access::Player {
        world_id: "copy-A",
        actor,
    }
}
fn release() -> Command {
    Publish {
        price_minor: 12345,
        tutorial: Board([3, 3, 0]),
        puzzle: Board([3, 2, 2]),
        jammed: Some(2),
    }
}
fn buy() -> Command {
    Buy {
        quoted_minor: 12345,
    }
}
fn play() -> Command {
    Play {
        moves: vec![0, 1, 2],
    }
}
fn demo() -> Command {
    Trial { moves: vec![0] }
}

struct Sandbox(PathBuf);
impl Drop for Sandbox {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
struct Case {
    sim: Sim,
    dir: Sandbox,
}
impl Case {
    fn new() -> Self {
        static N: AtomicU64 = AtomicU64::new(0);
        let dir = Sandbox(std::env::temp_dir().join(format!(
            "games128-{}-{}",
            std::process::id(),
            N.fetch_add(1, Ordering::Relaxed)
        )));
        std::fs::create_dir(&dir.0).unwrap();
        let mut s = Sim::create(&dir.0.join("a.db"), pack(), 12801, 8, brain()).unwrap();
        // Unit fixture only: accelerate the 9 ordinary monthly records.
        // The standalone owner example and held-out run use real months.
        let t = s.world.now;
        for id in [1, 2] {
            let aa = s
                .act_now(
                    id,
                    "игра",
                    vec![Primitive::CreateWork {
                        work: "game".into(),
                        title: "Три огня".into(),
                    }],
                    t,
                )
                .unwrap();
            assert!(aa[0].ok);
            for m in 1..=9 {
                let e = Event::WorkMonthly {
                    id,
                    work: 1,
                    income_minor: 0,
                    finished_quality: (m == 9).then_some(50.),
                };
                s.store.append(t, &e).unwrap();
                s.world.apply(t, &e);
            }
        }
        s.god(
            vec![1, 2, 3, 4],
            vec![
                GodOp::SetCash { uah: 5000. },
                GodOp::SetStat {
                    stat: "energy".into(),
                    value: 99.,
                },
            ],
            "контроль",
        )
        .unwrap();
        let mut c = Self { sim: s, dir };
        c.advance(1200);
        c
    }
    fn db(&self) -> PathBuf {
        self.dir.0.join("a.db")
    }
    fn advance(&mut self, n: i64) {
        self.sim
            .run_until(self.sim.world.now.plus_minutes(n))
            .unwrap();
    }
    fn request(&self, actor: u32, command: Command) -> Request {
        let w = &self.sim.world;
        let v = self.view(actor)["page"]["version"].as_u64().unwrap_or(0);
        Request {
            world_id: "copy-A".into(),
            request_id: format!("e{}", w.journal_revision + 1),
            expected_revision: w.journal_revision,
            expected_minute: w.now.0,
            actor,
            author: 1,
            work: 1,
            version: v as u32,
            command,
        }
    }
    fn view(&self, actor: u32) -> Value {
        self.sim.game_page(as_player(actor), 1, 1).unwrap()
    }
    fn apply(&mut self, actor: u32, cmd: Command) -> Value {
        let q = self.request(actor, cmd);
        let r = self.sim.game_command(as_player(actor), q).unwrap();
        assert_eq!(r["accepted"], true, "{r}");
        r
    }
    fn deny(&mut self, actor: u32, cmd: Command) {
        let q = self.request(actor, cmd);
        let d = self.sim.world.digest();
        let seq = self.sim.world.journal_revision;
        let r = self.sim.game_command(as_player(actor), q).unwrap();
        assert_eq!(r["accepted"], false, "{r}");
        assert_eq!(r["amount_minor"], 0);
        assert_eq!(self.sim.world.digest(), d);
        assert_eq!(self.sim.world.journal_revision, seq);
    }
    fn restart(&mut self) {
        let digest = self.sim.world.digest();
        let old = self.view(3);
        self.sim = Sim::open_saved(&self.db(), pack(), brain()).unwrap();
        assert_eq!(self.sim.world.digest(), digest);
        assert_eq!(self.view(3), old);
    }
    fn wait(&mut self, id: u32) {
        for _ in 0..14 {
            if self.view(id)["page"]["me"]["can_play"] == true {
                return;
            }
            self.advance(1440)
        }
        panic!("No free window");
    }
}

#[test]
fn no_title_only_content_and_no_alias_by_title() {
    let mut c = Case::new();
    c.deny(2, release());
    c.deny(
        1,
        Publish {
            price_minor: 1,
            tutorial: Board([3, 3, 0]),
            puzzle: Board([0; 3]),
            jammed: None,
        },
    );
    c.deny(
        1,
        Publish {
            price_minor: 1,
            tutorial: Board([3, 3, 0]),
            puzzle: Board([0, 1, 2]),
            jammed: Some(0),
        },
    );
    c.apply(1, release());
    c.deny(1, buy());
    c.deny(1, release());
    assert!(c.sim.game_page(as_player(2), 2, 1).unwrap()["page"].is_null());
    let mut q = c.request(2, release());
    q.author = 2;
    q.version = 0;
    assert_eq!(
        c.sim.game_command(as_player(2), q).unwrap()["accepted"],
        true
    );
    c.apply(3, buy());
    assert_eq!(
        c.sim.game_page(as_player(3), 2, 1).unwrap()["page"]["me"]["owns"],
        false
    );
    c.restart();
}
#[test]
fn privacy_cancel_wrong_world_and_replayed_receipt() {
    let mut c = Case::new();
    c.apply(1, release());
    let q = c.request(3, Wish { enabled: true });
    for a in [
        Access::Disabled,
        Access::Observe("copy-A"),
        as_player(4),
        Access::Player {
            world_id: "copy-B",
            actor: 3,
        },
    ] {
        assert_eq!(c.sim.game_command(a, q.clone()).unwrap()["accepted"], false);
    }
    c.apply(3, Wish { enabled: true });
    assert_eq!(c.view(3)["page"]["me"]["wished"], true);
    assert_eq!(c.view(4)["page"]["me"]["wished"], false);
    let public = c.sim.game_page(Access::Observe("copy-A"), 1, 1).unwrap();
    assert!(public["page"].get("me").is_none());
    assert!(public["page"].to_string().find("wish").is_none());
    c.apply(3, Wish { enabled: false });
    c.deny(3, Wish { enabled: false });
    c.deny(
        3,
        Buy {
            quoted_minor: 12344,
        },
    );
    let q = c.request(3, buy());
    let (a, b) = (
        c.sim.world.residents[&1].cash_minor,
        c.sim.world.residents[&3].cash_minor,
    );
    c.apply(3, buy());
    c.restart();
    let r = c.sim.game_command(as_player(3), q.clone()).unwrap();
    assert_eq!(r["reason"], "replayed");
    assert_eq!(r["amount_minor"], 0);
    assert_eq!(c.sim.world.residents[&1].cash_minor, a + 12345);
    assert_eq!(c.sim.world.residents[&3].cash_minor, b - 12345);
    let mut conflict = q;
    conflict.command = play();
    assert_eq!(
        c.sim.game_command(as_player(3), conflict).unwrap()["reason"],
        "request_conflict"
    );
    c.deny(3, buy());
    c.deny(3, Review { recommend: true });
}
#[test]
fn no_double_spend_when_write_interrupted_or_session_stale() {
    let mut c = Case::new();
    c.apply(1, release());
    let q = c.request(3, buy());
    let mut stale = Sim::open_saved(&c.db(), pack(), brain()).unwrap();
    let conn = rusqlite::Connection::open(c.db()).unwrap();
    conn.execute_batch(
        "CREATE TRIGGER fail BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT,'stop'); END;",
    )
    .unwrap();
    let before = c.sim.world.digest();
    assert!(c.sim.game_command(as_player(3), q.clone()).is_err());
    assert_eq!(before, c.sim.world.digest());
    conn.execute_batch("DROP TRIGGER fail").unwrap();
    c.restart();
    c.apply(3, buy());
    assert!(stale.game_command(as_player(3), q).is_err());
    assert!(stale.game_page(as_player(3), 1, 1).is_err());
    c.restart();
    c.deny(3, buy());
}
#[test]
fn money_version_and_private_controls() {
    let mut c = Case::new();
    c.apply(1, release());
    let q = c.request(3, buy());
    c.sim
        .god(vec![3], vec![GodOp::SetCash { uah: 0. }], "контроль")
        .unwrap();
    assert_eq!(
        c.sim.game_command(as_player(3), q).unwrap()["accepted"],
        false
    );
    c.deny(3, buy());
    c.deny(3, play());
    c.deny(3, Trial { moves: vec![3] });
    c.deny(3, Trial { moves: vec![1; 10] });
    c.deny(3, Withdraw);
    c.apply(1, Withdraw);
    assert_eq!(c.view(3)["page"], Value::Null);
    c.deny(3, demo());
    c.deny(3, buy());
    c.restart();
}

#[test]
fn active_is_not_buyer_and_patch_is_not_a_rating() {
    use aiworld_core::games::Topic::*;
    let mut c = Case::new();
    c.apply(1, release());
    c.apply(4, buy());
    c.apply(3, demo());
    c.deny(3, play());
    c.apply(3, buy());
    c.deny(3, play());
    assert_eq!(c.view(3)["page"]["store"]["buyers"], 2);
    assert_eq!(c.view(3)["page"]["store"]["active_7d"], 0);
    assert_eq!(c.view(3)["page"]["trial"]["active_7d"], 1);
    c.wait(3);
    let r = c.apply(3, play());
    assert_eq!(r["verdict"], "jammed");
    assert_eq!(r["cost_minutes"], 30);
    c.deny(3, Review { recommend: false });
    c.advance(30);
    c.apply(3, Review { recommend: false });
    c.deny(3, Review { recommend: false });
    c.deny(
        4,
        Discuss {
            message: Jam,
            parent: None,
        },
    );
    let report = c.apply(
        3,
        Discuss {
            message: Jam,
            parent: None,
        },
    )["revision"]
        .as_i64()
        .unwrap();
    c.apply(
        1,
        Discuss {
            message: Investigating,
            parent: Some(report),
        },
    );
    c.deny(1, Repair { report: report + 1 });
    c.deny(3, Repair { report });
    c.apply(1, Repair { report });
    c.restart();
    c.deny(3, Review { recommend: true });
    assert_eq!(
        c.view(3)["page"]["reviews"],
        json!({"count":1,"positive":0})
    );
    assert_eq!(c.view(3)["page"]["current_reviews"]["count"], 0);
    c.wait(3);
    assert_eq!(c.apply(3, play())["verdict"], "dawn");
    c.advance(30);
    c.apply(3, Review { recommend: true });
    assert_eq!(
        c.view(3)["page"]["current_reviews"],
        json!({"count":1,"positive":1})
    );
    assert_eq!(c.view(3)["page"]["store"]["active_7d"], 1);
    c.advance(7 * 1440);
    assert_eq!(c.view(3)["page"]["store"]["active_7d"], 0);
    c.restart();
}

#[test]
fn reject_tampered_price_and_duplicate_world_record() {
    let mut c = Case::new();
    c.apply(1, release());
    c.apply(3, buy());
    let db = rusqlite::Connection::open(c.db()).unwrap();
    let body: String = db
        .query_row(
            "SELECT payload FROM events ORDER BY seq DESC LIMIT 1",
            [],
            |r| r.get(0),
        )
        .unwrap();
    let mut e: Value = serde_json::from_str(&body).unwrap();
    e["record"]["result"]["amount_minor"] = json!(12344);
    db.execute(
        "UPDATE events SET payload=?1 WHERE seq=(SELECT MAX(seq) FROM events)",
        [e.to_string()],
    )
    .unwrap();
    assert!(Sim::open_saved(&c.db(), pack(), brain()).is_err());
    assert!(Sim::open(&c.db(), pack(), brain()).is_err());
    db.execute(
        "UPDATE events SET payload=?1 WHERE seq=(SELECT MAX(seq) FROM events)",
        [body],
    )
    .unwrap();
    db.execute_batch("INSERT INTO events(t,kind,subject,payload) SELECT t,kind,subject,payload FROM events ORDER BY seq DESC LIMIT 1").unwrap();
    assert!(Sim::open_saved(&c.db(), pack(), brain()).is_err());
}

#[test]
fn slot_rejects_night_and_pending_meeting() {
    let mut c = Case::new();
    c.apply(1, release());
    c.apply(3, buy());
    c.advance(4 * 60);
    assert_eq!(c.sim.world.now, SimTime(1440));
    c.deny(3, play());
    c.advance(20 * 60);
    let path = c.sim.world.paths.entry(3).or_default();
    path.booking = Some(aiworld_core::life::Booking {
        host: 3,
        guest: 4,
        when: c.sim.world.now.plus_minutes(29),
        place: "парк".into(),
    });
    c.deny(3, play());
}

#[test]
fn monthly_estimate_cannot_reappear_after_switch_to_receipts() {
    let mut c = Case::new();
    c.apply(1, release());
    c.apply(3, buy());
    c.advance(35 * 1440);
    c.restart();
    assert_eq!(c.sim.world.residents[&1].works[0].income_minor, 12345);
    let e = Event::WorkMonthly {
        id: 1,
        work: 1,
        income_minor: 10,
        finished_quality: None,
    };
    c.sim.store.append(c.sim.world.now, &e).unwrap();
    assert!(Sim::open_saved(&c.db(), pack(), brain()).is_err());
    assert!(Sim::open(&c.db(), pack(), brain()).is_err());
}
