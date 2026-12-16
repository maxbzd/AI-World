//! Controlled simulation replies with a real SQLite event log and broadcast bus.
use super::*;
use rusqlite::Connection;
use std::sync::mpsc::{Receiver, TryRecvError};
use tokio::time::{Duration, timeout};

const LIMIT: Duration = Duration::from_secs(10);

struct Rig {
    s: AppState,
    rx: Receiver<Cmd>,
    ws: broadcast::Receiver<Arc<String>>,
    _dir: tempfile::TempDir,
}

fn spec() -> RunSpec {
    RunSpec {
        days: Some(1),
        months: None,
        until: None,
    }
}

impl Rig {
    fn new() -> Self {
        let dir = tempfile::tempdir().unwrap();
        let db = dir.path().join("world.db");
        Connection::open(&db)
            .unwrap()
            .execute_batch("CREATE TABLE events(seq INTEGER PRIMARY KEY,t INTEGER,kind TEXT,subject INTEGER,payload TEXT)")
            .unwrap();
        let (tx, rx) = std::sync::mpsc::channel();
        let (bus, ws) = broadcast::channel(64);
        let s = AppState {
            world_id: None,
            paths: Paths {
                db,
                pack: PathBuf::new(),
            },
            tx,
            running: Arc::new(AtomicBool::new(false)),
            bus,
        };
        Self {
            s,
            rx,
            ws,
            _dir: dir,
        }
    }

    fn submit(&self) -> tokio::task::JoinHandle<Result<Value, ApiError>> {
        let s = self.s.clone();
        tokio::spawn(async move { s.do_run(spec()).await })
    }

    fn commit(&self, count: usize) {
        let mut db = Connection::open(&self.s.paths.db).unwrap();
        let tx = db.transaction().unwrap();
        for _ in 0..count {
            tx.execute(
                "INSERT INTO events(t,kind,payload) VALUES(0,'fixture','{}')",
                [],
            )
            .unwrap();
        }
        tx.commit().unwrap();
    }

    async fn cmd(&self) -> Cmd {
        timeout(LIMIT, async {
            loop {
                match self.rx.try_recv() {
                    Ok(cmd) => return cmd,
                    Err(TryRecvError::Empty) => tokio::task::yield_now().await,
                    Err(TryRecvError::Disconnected) => panic!("command channel closed"),
                }
            }
        })
        .await
        .expect("simulation did not receive command")
    }

    async fn message(&mut self, kind: &str) -> Value {
        let text = timeout(LIMIT, self.ws.recv()).await.unwrap().unwrap();
        let msg: Value = serde_json::from_str(&text).unwrap();
        assert_eq!(msg["type"], kind);
        msg
    }

    async fn events(&mut self, first: i64, last: i64) {
        let msg = self.message("events").await;
        assert_eq!(msg["last_seq"], last);
        let rows = msg["events"].as_array().unwrap();
        assert_eq!(rows.len() as i64, last - first + 1);
        for (i, row) in rows.iter().enumerate() {
            assert_eq!(row["seq"], first + i as i64);
        }
    }

    fn idle(&mut self) {
        assert!(!self.s.is_running());
        assert!(self.ws.is_empty());
        assert!(matches!(self.rx.try_recv(), Err(TryRecvError::Empty)));
    }
}

#[tokio::test]
async fn dropped_waiter_retains_guard_until_last_message_and_no_orphan_poller() {
    let mut rig = Rig::new();
    rig.commit(2); // The previous run's tail must not be rebroadcast.
    let caller = rig.submit();
    let Cmd::Run(_, reply) = rig.cmd().await else {
        panic!()
    };
    rig.message("run_started").await;
    caller.abort();
    assert!(matches!(caller.await, Err(e) if e.is_cancelled()));
    assert!(rig.s.is_running());
    assert!(matches!(
        rig.s.do_run(spec()).await,
        Err(ApiError(StatusCode::CONFLICT, _))
    ));
    rig.commit(1);
    assert!(
        reply
            .send(Ok(adapter::RunOutcome {
                from: "a".into(),
                to: "b".into(),
                stats: json!({"events":1}),
            }))
            .is_ok()
    );
    rig.events(3, 3).await;
    let Cmd::Snapshot(snapshot) = rig.cmd().await else {
        panic!()
    };
    assert!(rig.s.is_running());
    snapshot.send(json!({"now":1})).unwrap();
    assert_eq!(rig.message("state").await["world"]["now"], 1);
    assert_eq!(rig.message("run_finished").await["stats"]["events"], 1);
    rig.idle();
    assert_eq!(Arc::strong_count(&rig.s.running), 1);
}

#[tokio::test]
async fn periodic_page_then_failed_run_drains_all_commits_once() {
    let mut rig = Rig::new();
    let caller = rig.submit();
    let Cmd::Run(_, reply) = rig.cmd().await else {
        panic!()
    };
    rig.message("run_started").await;
    rig.commit(1);
    rig.events(1, 1).await; // Progress must arrive before the reply.
    rig.commit(1002);
    assert!(
        reply
            .send(Err(RunError::Failed("interrupted".into())))
            .is_ok()
    );
    rig.events(2, 501).await;
    rig.events(502, 1001).await;
    rig.events(1002, 1003).await;
    assert_eq!(rig.message("run_failed").await["error"], "interrupted");
    assert!(matches!(
        caller.await.unwrap(),
        Err(ApiError(StatusCode::INTERNAL_SERVER_ERROR, _))
    ));
    rig.idle();
}

#[tokio::test]
async fn closed_reply_or_snapshot_terminates_run_and_unlocks() {
    let mut rig = Rig::new();
    for snapshot in [false, true] {
        let caller = rig.submit();
        let Cmd::Run(_, reply) = rig.cmd().await else {
            panic!()
        };
        rig.message("run_started").await;
        if snapshot {
            assert!(
                reply
                    .send(Ok(adapter::RunOutcome {
                        from: "a".into(),
                        to: "b".into(),
                        stats: json!({}),
                    }))
                    .is_ok()
            );
            let Cmd::Snapshot(s) = rig.cmd().await else {
                panic!()
            };
            drop(s);
        } else {
            drop(reply);
        }
        assert_eq!(
            rig.message("run_failed").await["error"],
            "simulation thread is gone"
        );
        assert!(matches!(
            caller.await.unwrap(),
            Err(ApiError(StatusCode::INTERNAL_SERVER_ERROR, _))
        ));
        rig.idle();
    }
}

#[tokio::test]
async fn failed_enqueue_does_not_start_or_leak() {
    let rig = Rig::new();
    drop(rig.rx);
    assert!(matches!(
        rig.s.do_run(spec()).await,
        Err(ApiError(StatusCode::INTERNAL_SERVER_ERROR, _))
    ));
    assert!(!rig.s.is_running());
    assert!(rig.ws.is_empty());
    assert_eq!(Arc::strong_count(&rig.s.running), 1);
}
