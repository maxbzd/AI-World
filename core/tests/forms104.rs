//! Real SQLite worlds and Sim commands, no mocked write or scheduler.
use aiworld_core::{
    forms::*,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    time::SimTime,
};
use std::{
    path::{Path, PathBuf},
    sync::{
        Arc, Barrier,
        atomic::{AtomicU64, Ordering},
    },
};

static N: AtomicU64 = AtomicU64::new(1);
fn next() -> u64 {
    N.fetch_add(1, Ordering::Relaxed)
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn seed() -> u64 {
    std::env::var("FORMS_SEED")
        .map(|s| s.parse().unwrap())
        .unwrap_or(104001)
}
struct Db(PathBuf);
impl Db {
    fn path(&self) -> PathBuf {
        self.0.join("world.db")
    }
    fn open(&self) -> Sim {
        Sim::open_saved(&self.path(), pack(), brain()).unwrap()
    }
    fn sql(&self, s: &str) {
        rusqlite::Connection::open(self.path())
            .unwrap()
            .execute_batch(s)
            .unwrap();
    }
}
impl Drop for Db {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
fn setup() -> (Db, Sim, [u32; 3]) {
    let path = std::env::temp_dir().join(format!("forms104-{}-{}", std::process::id(), next()));
    std::fs::create_dir(&path).unwrap();
    let db = Db(path);
    let sim = Sim::create(&db.path(), pack(), seed(), 16, brain()).unwrap();
    let ids = sim
        .world
        .residents
        .values()
        .filter(|r| r.alive && !r.real && r.age(sim.world.now) >= 18 && r.cash_minor >= 13000)
        .map(|r| r.id)
        .take(3)
        .collect::<Vec<_>>()
        .try_into()
        .unwrap();
    (db, sim, ids)
}
const WORLD: &str = "w104-local";
fn auth(actor: Option<u32>) -> Access<'static> {
    Access::Session {
        world_id: WORLD,
        actor,
    }
}
fn desk(sim: &Sim, actor: Option<u32>) -> View {
    sim.forms_view(auth(actor), Filter::default()).unwrap()
}
fn cmd(sim: &Sim, actor: u32, intent: Intent) -> Command {
    Command {
        request_id: format!("test:{}", next()),
        world_id: WORLD.into(),
        actor,
        expected_revision: sim.world.journal_revision,
        expected_minute: sim.world.now.0,
        intent,
    }
}
fn run(sim: &mut Sim, c: Command, reason: Reason) -> Outcome {
    let old = sim.world.digest();
    let out = sim.forms_command(auth(Some(c.actor)), c).unwrap();
    assert_eq!(out.reason, reason);
    assert_eq!(
        out.accepted,
        matches!(reason, Reason::Applied | Reason::Replayed)
    );
    assert_eq!((out.amount_minor, out.cost_minutes), (0, 0));
    if reason != Reason::Applied {
        assert_eq!(old, sim.world.digest());
    }
    out
}
fn apply(sim: &mut Sim, actor: u32, intent: Intent, reason: Reason) -> Outcome {
    let c = cmd(sim, actor, intent);
    run(sim, c, reason)
}
fn publish(sim: &mut Sim, owner: u32, previous: Option<Target>, terms: Terms) -> Target {
    let out = apply(
        sim,
        owner,
        Intent::Publish { previous, terms },
        Reason::Applied,
    );
    desk(sim, None)
        .pages
        .into_iter()
        .find(|p| p.page.target.published_seq == out.revision)
        .unwrap()
        .page
        .target
}
fn terms(service: Service, unit_minor: i64) -> Terms {
    Terms {
        title: "Творческая студия".into(),
        service,
        unit_minor,
        source: None,
    }
}
fn booking(minute: i64, price: i64) -> Terms {
    terms(
        Service::Booking {
            start_minute: minute,
            duration_minutes: 45,
        },
        price,
    )
}
fn submit(t: &Target, answer: Answer, total_minor: i64) -> Intent {
    Intent::Submit {
        target: t.clone(),
        answer,
        total_minor,
    }
}
fn ticket(t: &Target, total: i64) -> Intent {
    submit(t, Answer::Booking {}, total)
}
fn cancel(t: &Target, id: i64) -> Intent {
    Intent::Cancel {
        target: t.clone(),
        submission_id: id,
    }
}

#[test]
fn two_sqlite_connections_one_seat_even_after_changed_terms() {
    let (db, mut sim, [owner, a, b]) = setup();
    let old = publish(&mut sim, owner, None, booking(2000, 12345));
    let opened = cmd(&sim, a, ticket(&old, 12345));
    let new = publish(&mut sim, owner, Some(old.clone()), booking(2000, 12346));
    run(&mut sim, opened, Reason::Stale);
    apply(&mut sim, a, ticket(&old, 12345), Reason::Stale);
    apply(&mut sim, a, ticket(&new, 12345), Reason::Price);
    let gate = Arc::new(Barrier::new(2));
    let tasks = [a, b].map(|id| {
        let gate = gate.clone();
        let path = db.path();
        let c = cmd(&sim, id, ticket(&new, 12346));
        std::thread::spawn(move || {
            let mut s = Sim::open_saved(&path, pack(), brain()).unwrap();
            gate.wait();
            (c.clone(), s.forms_command(auth(Some(id)), c).unwrap())
        })
    });
    let mut results = tasks.map(|t| t.join().unwrap());
    results.sort_by_key(|(_, o)| !o.accepted);
    let [(c, out), (lost, other)] = results;
    assert_eq!((out.reason, other.reason), (Reason::Applied, Reason::Stale));
    assert_eq!((out.quoted_minor, out.reserved_minutes), (Some(12346), 45));
    assert!(sim.forms_view(auth(None), Filter::default()).is_err());
    let mut fresh = db.open();
    assert_eq!(desk(&fresh, Some(owner)).entries.len(), 1);
    for i in [owner, a, b] {
        assert_eq!(
            sim.world.residents[&i].cash_minor,
            fresh.world.residents[&i].cash_minor
        );
    }
    apply(&mut fresh, lost.actor, ticket(&new, 12346), Reason::Busy);
    let newer = publish(&mut fresh, owner, Some(new.clone()), booking(2000, 12347));
    apply(&mut fresh, lost.actor, ticket(&newer, 12347), Reason::Busy);
    for _ in 0..10 {
        assert_eq!(
            run(&mut fresh, c.clone(), Reason::Replayed).event_refs,
            out.event_refs
        );
    }
    let mut tampered = c;
    tampered.intent = ticket(&newer, 12347);
    run(&mut fresh, tampered, Reason::Conflict);
    assert_eq!(fresh.world.digest(), db.open().world.digest());
}

#[test]
fn withdraw_after_replacement_or_closure_never_resurrects_old_entry() {
    let (db, mut s, [owner, a, b]) = setup();
    let old = publish(&mut s, owner, None, booking(2000, 0));
    let original = cmd(&s, a, ticket(&old, 0));
    let id = run(&mut s, original.clone(), Reason::Applied).revision;
    let new = publish(&mut s, owner, Some(old.clone()), booking(2000, 5));
    apply(&mut s, b, cancel(&old, id), Reason::Unavailable);
    apply(&mut s, a, cancel(&new, id), Reason::Unavailable);
    let stop = cmd(&s, a, cancel(&old, id));
    run(&mut s, stop.clone(), Reason::Applied);
    let other = apply(&mut s, b, ticket(&new, 5), Reason::Applied).revision;
    let mut s = db.open();
    run(&mut s, stop, Reason::Replayed);
    run(&mut s, original, Reason::Replayed);
    assert_eq!(desk(&s, Some(owner)).entries[0].submission_id, other);
    apply(
        &mut s,
        owner,
        Intent::Close {
            target: new.clone(),
        },
        Reason::Applied,
    );
    assert!(desk(&s, None).pages.is_empty());
    apply(&mut s, a, ticket(&new, 5), Reason::Unavailable);
    apply(&mut s, b, cancel(&new, other), Reason::Applied);
    assert!(desk(&db.open(), Some(owner)).entries.is_empty());
}
#[test]
fn scopes_and_private_answers() {
    let (db, mut s, [owner, a, b]) = setup();
    let t = publish(&mut s, owner, None, terms(Service::Survey {}, 0));
    let intent = submit(
        &t,
        Answer::Survey {
            interest: Interest::City,
            experienced: true,
        },
        0,
    );
    let c = cmd(&s, a, intent.clone());
    for (access, reason) in [
        (Access::Off, Reason::Disabled),
        (auth(None), Reason::Unavailable),
        (auth(Some(b)), Reason::Unavailable),
        (
            Access::Session {
                world_id: "copy",
                actor: Some(a),
            },
            Reason::Unavailable,
        ),
    ] {
        assert_eq!(s.forms_command(access, c.clone()).unwrap().reason, reason);
    }
    run(&mut s, c, Reason::Applied);
    apply(&mut s, a, intent, Reason::Duplicate);
    assert_eq!(desk(&s, Some(owner)).entries.len(), 1);
    assert!(desk(&s, None).entries.is_empty() && desk(&s, Some(b)).entries.is_empty());
    let fork = db.0.join("copy.db");
    s.fork(&fork, None).unwrap();
    let other = Sim::open_saved(&fork, pack(), brain()).unwrap();
    let x = other
        .forms_view(
            Access::Session {
                world_id: "copy",
                actor: Some(owner),
            },
            Filter::default(),
        )
        .unwrap();
    assert!(x.entries.is_empty() && x.pages.is_empty());
    assert!(s.forms_view(Access::Off, Filter::default()).is_err());
}
#[test]
fn validation_and_exact_order_quote() {
    let (_db, mut s, [owner, a, b]) = setup();
    let t = publish(&mut s, owner, None, terms(Service::Order {}, 1200));
    apply(
        &mut s,
        a,
        submit(&t, Answer::Order { quantity: 0 }, 0),
        Reason::Invalid,
    );
    apply(
        &mut s,
        a,
        submit(&t, Answer::Order { quantity: 10 }, 12000),
        Reason::Invalid,
    );
    apply(
        &mut s,
        a,
        submit(&t, Answer::Order { quantity: 3 }, 1200),
        Reason::Price,
    );
    apply(
        &mut s,
        a,
        submit(&t, Answer::Order { quantity: 3 }, 3600),
        Reason::Applied,
    );
    apply(&mut s, b, ticket(&t, 1200), Reason::Invalid);
    let expensive = publish(&mut s, owner, None, terms(Service::Order {}, 9_999_999_999));
    apply(
        &mut s,
        b,
        submit(&expensive, Answer::Order { quantity: 1 }, 9_999_999_999),
        Reason::Funds,
    );
    let mut external = terms(Service::Application {}, 0);
    external.source = Some(t.clone());
    apply(
        &mut s,
        a,
        Intent::Publish {
            previous: None,
            terms: external,
        },
        Reason::Unavailable,
    );
    for invalid in [
        terms(Service::Survey {}, 1),
        terms(Service::Order {}, -1),
        booking(0, 0),
        booking(i64::MAX, 0),
        booking(1430, 0),
        terms(
            Service::Vote {
                left: "Город".into(),
                right: "город".into(),
            },
            0,
        ),
    ] {
        apply(
            &mut s,
            a,
            Intent::Publish {
                previous: None,
                terms: invalid,
            },
            Reason::Invalid,
        );
    }
}
#[test]
fn vote_shows_aggregate_not_ballots() {
    let (db, mut s, [owner, a, b]) = setup();
    let t = publish(
        &mut s,
        owner,
        None,
        terms(
            Service::Vote {
                left: "Кино".into(),
                right: "Спорт".into(),
            },
            0,
        ),
    );
    apply(
        &mut s,
        a,
        submit(&t, Answer::Vote { option: 2 }, 0),
        Reason::Invalid,
    );
    let first = apply(
        &mut s,
        a,
        submit(&t, Answer::Vote { option: 0 }, 0),
        Reason::Applied,
    );
    apply(
        &mut s,
        a,
        submit(&t, Answer::Vote { option: 1 }, 0),
        Reason::Duplicate,
    );
    apply(
        &mut s,
        b,
        submit(&t, Answer::Vote { option: 1 }, 0),
        Reason::Applied,
    );
    assert_eq!(desk(&s, None).pages[0].votes, Some([1, 1]));
    assert!(desk(&s, Some(owner)).entries.is_empty());
    apply(&mut s, a, cancel(&t, first.revision), Reason::Applied);
    assert_eq!(desk(&db.open(), None).pages[0].votes, Some([0, 1]));
}
#[test]
fn concurrent_reservations_for_different_hosts_and_deadline() {
    let (db, mut s, [owner, a, b]) = setup();
    let t = publish(&mut s, owner, None, booking(100, 0));
    let overlap = publish(&mut s, b, None, booking(144, 0));
    let boundary = publish(&mut s, b, None, booking(145, 0));
    let first = apply(&mut s, a, ticket(&t, 0), Reason::Applied);
    apply(&mut s, a, ticket(&overlap, 0), Reason::Busy);
    apply(&mut s, a, ticket(&boundary, 0), Reason::Applied);
    let late = cmd(&s, b, cancel(&t, first.revision));
    s.run_until(SimTime(100)).unwrap();
    run(&mut s, late, Reason::Stale);
    apply(&mut s, a, cancel(&t, first.revision), Reason::Expired);
    apply(&mut s, b, ticket(&t, 0), Reason::Expired);
    assert_eq!(db.open().world.digest(), s.world.digest());
}
#[test]
fn rejected_insert_and_tamper_fail_closed() {
    let (db, mut s, [owner, a, _]) = setup();
    let t = publish(&mut s, owner, None, terms(Service::Application {}, 0));
    let c = cmd(
        &s,
        a,
        submit(
            &t,
            Answer::Application {
                role: Role::Volunteer,
            },
            0,
        ),
    );
    db.sql("CREATE TRIGGER reject BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT,'test failure'); END;");
    assert!(s.forms_command(auth(Some(a)), c.clone()).is_err());
    assert!(desk(&db.open(), Some(owner)).entries.is_empty());
    db.sql("DROP TRIGGER reject;");
    run(&mut s, c, Reason::Applied);
    assert_eq!(db.open().world.digest(), s.world.digest());
    db.sql("UPDATE events SET payload=json_set(payload,'$.record.command.intent.target.version',2) WHERE seq=(SELECT MAX(seq) FROM events)");
    assert!(Sim::open_saved(&db.path(), pack(), brain()).is_err());
    assert!(Sim::open(&db.path(), pack(), brain()).is_err());
}

#[test]
fn links_and_inner_payload_are_not_authority() {
    let (_db, mut s, [owner, a, _]) = setup();
    let mut t = publish(&mut s, owner, None, booking(180, 0));
    t.world_id = "shadow".into();
    apply(&mut s, a, ticket(&t, 0), Reason::Stale);
    let extra = serde_json::json!({"kind":"booking","script":"unused"});
    assert!(serde_json::from_value::<Answer>(extra).is_err());
    assert!(
        serde_json::from_value::<Service>(serde_json::json!({"kind":"application","secret":1}))
            .is_err()
    );
}

#[path = "../../lab/internet-2027/104-forms/measure.rs"]
mod measure;

#[test]
fn linked_pin_never_substitutes_an_unrelated_native_form() {
    let (_db, mut sim, [owner, visitor, _]) = setup();
    let target = publish(&mut sim, owner, None, booking(2800, 1250));
    apply(&mut sim, visitor, ticket(&target, 1250), Reason::Applied);

    let q = || Filter {
        page_id: Some(target.page_id),
        version: Some(target.version),
        source_seq: Some(target.published_seq),
        ..Filter::default()
    };
    let seen = sim.forms_view(auth(Some(visitor)), q()).unwrap();
    assert!(seen.pages.is_empty() && seen.entries.is_empty());
    let standalone = Access::Standalone {
        world_id: WORLD,
        actor: Some(visitor),
    };
    assert!(sim.forms_view(standalone, q()).is_err());
    let seen = sim.forms_view(standalone, Filter::default()).unwrap();
    assert_eq!(seen.pages.len(), 1);
    assert_eq!(seen.entries.len(), 1);
    let pin = EditionPin {
        world_id: WORLD,
        site_id: target.site_id,
        page_id: target.page_id,
        version: target.version,
        published_seq: target.published_seq,
    };
    assert!(sim.forms_linked_to(&pin).unwrap().is_empty());
    assert!(
        sim.forms_linked_to(&EditionPin {
            published_seq: 0,
            ..pin
        })
        .is_err()
    );
}

#[test]
fn attach_has_no_client_terms_and_needs_real_edition_authority() {
    let (db, mut sim, [owner, _, rejected]) = setup();
    let native = publish(&mut sim, owner, None, booking(2800, 12345));
    let mut source = native.clone();
    source.site_id += 7;
    source.page_id += 9;
    let intent = Intent::Attach {
        target: native.clone(),
        source: source.clone(),
    };
    let encoded = serde_json::to_value(&intent).unwrap();
    assert_eq!(encoded["kind"], "attach");
    let mut disallowed = encoded.clone();
    disallowed["terms"] = serde_json::json!({"unit_minor":1});
    assert!(serde_json::from_value::<Intent>(disallowed).is_err());

    let digest = sim.world.digest();
    let c = cmd(&sim, owner, intent.clone());
    let off = sim
        .forms_command(
            Access::Standalone {
                world_id: WORLD,
                actor: Some(owner),
            },
            c.clone(),
        )
        .unwrap();
    assert_eq!(off.reason, Reason::Unavailable);
    assert_eq!(
        sim.forms_command(auth(Some(rejected)), c.clone())
            .unwrap()
            .reason,
        Reason::Unavailable
    );
    run(&mut sim, c, Reason::Unavailable);
    let choices = sim
        .forms_attachment_options(auth(Some(owner)), source)
        .unwrap();
    assert_eq!(
        serde_json::to_value(choices).unwrap()["options"],
        serde_json::json!([])
    );
    assert_eq!(digest, sim.world.digest());
    assert_eq!(digest, db.open().world.digest());
    assert_eq!(desk(&sim, Some(owner)).pages[0].page.target, native);
}
