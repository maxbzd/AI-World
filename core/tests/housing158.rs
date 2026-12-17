//! Exercise the committed R6 clock, wallets and ownership, not a fake exchange.
#[path = "../../lab/internet-2027/158-housing/fixture.rs"]
mod fixture;
use aiworld_core::{
    housing::*,
    model::{GodOp, Primitive},
    sim::Sim,
    time::SimTime,
};
use fixture::*;
use rusqlite::Connection;
use std::{
    path::PathBuf,
    sync::{
        Arc, Barrier,
        atomic::{AtomicU32, Ordering},
    },
};

struct Db {
    dir: PathBuf,
    db: PathBuf,
    a: Actors,
}
impl Drop for Db {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.dir);
    }
}
impl Db {
    fn setup() -> Self {
        static NEXT: AtomicU32 = AtomicU32::new(0);
        let dir = std::env::temp_dir().join(format!(
            "housing158-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir(&dir).unwrap();
        let db = dir.join("world.db");
        let seed = std::env::var("HOUSING_SEED")
            .unwrap_or("158001".to_string())
            .parse()
            .unwrap();
        let mut s = Sim::create(&db, pack(), seed, 16, brain()).unwrap();
        s.run_until(s.world.start.plus_days(7)).unwrap();
        let a = prepare(&mut s);
        Self { dir, db, a }
    }
    fn query(&self, f: &Filter) -> Catalog {
        search(&self.db, shared(), f).unwrap()
    }
    fn fresh(&self) -> Catalog {
        self.query(&visit(open(&self.db).world.now))
    }
    fn post(&self, r: Request) -> Outcome {
        let out = submit(&self.db, shared(), Some(r.actor), r, true).unwrap();
        assert!(out.accepted);
        out
    }
    fn reject(&self, r: Request) {
        let before = self.rows();
        assert!(submit(&self.db, shared(), Some(r.actor), r, true).is_err());
        assert_eq!(before, self.rows());
    }
    fn rows(&self) -> i64 {
        Connection::open(&self.db)
            .unwrap()
            .query_row("SELECT COUNT(*) FROM events", [], |r| r.get(0))
            .unwrap()
    }
    fn list(&self, service: Service, stay: Stay) -> i64 {
        let c = self.query(&visit(self.a.now));
        self.post(cmd(
            &c,
            self.a.owner,
            &format!("list-{}", c.revision),
            Action::List {
                property: self.a.property,
                terms: terms(service, stay),
            },
        ))
        .revision
    }
    fn reserve(&self, f: &Filter) -> Request {
        let c = self.query(f);
        cmd(
            &c,
            self.a.guest,
            "reserve",
            Action::Reserve {
                quote: c.quotes[0].clone(),
            },
        )
    }
    fn sql(&self, sql: &str) {
        Connection::open(&self.db)
            .unwrap()
            .execute_batch(sql)
            .unwrap()
    }
    fn reach(&self, at: SimTime) -> Sim {
        let mut s = open(&self.db);
        s.run_until(at).unwrap();
        let digest = s.world.digest();
        drop(s);
        let reopened = open(&self.db);
        assert_eq!(reopened.world.digest(), digest);
        reopened
    }
}

#[test]
fn one_inventory_two_rates_one_charge_one_refund() {
    let d = Db::setup();
    let a = &d.a;
    let mut f = visit(a.now);
    let airbnb = d.list(Service::Airbnb, Stay::Visit);
    d.list(Service::Booking, Stay::Visit);
    let c = d.query(&f);
    assert_eq!(
        c.quotes.iter().map(|q| q.total_minor).collect::<Vec<_>>(),
        [12345, 15200]
    );
    assert_eq!(c.quotes[0].listing, airbnb);
    f.max_total_minor = Some(13000);
    assert_eq!(d.query(&f).quotes.len(), 1);
    f.service = Some(Service::Booking);
    assert!(d.query(&f).quotes.is_empty());
    f.max_total_minor = None;
    f.district = Some("elsewhere".into());
    assert!(d.query(&f).quotes.is_empty());
    let before = open(&d.db).world.residents[&a.guest].cash_minor;
    let first = cmd(
        &c,
        a.guest,
        "r1",
        Action::Reserve {
            quote: c.quotes[0].clone(),
        },
    );
    let stale = cmd(
        &c,
        a.rival,
        "r2",
        Action::Reserve {
            quote: c.quotes[1].clone(),
        },
    );
    let held = d.post(first.clone());
    assert_eq!(held.actor_change_minor, -12345);
    d.reject(stale.clone());
    let current = d.query(&visit(a.now));
    assert!(current.quotes.is_empty());
    d.reject(Request {
        expected_revision: current.revision,
        ..stale
    });
    assert_eq!(d.post(first.clone()).event_refs, held.event_refs);
    assert_eq!(
        open(&d.db).world.residents[&a.guest].cash_minor,
        before - 12345
    );
    let cancel = Action::Cancel {
        booking: held.revision,
    };
    d.reject(cmd(&current, a.owner, "force", cancel.clone()));
    d.reject(cmd(&current, a.rival, "steal", cancel.clone()));
    let undo = cmd(&current, a.guest, "undo", cancel);
    assert_eq!(d.post(undo.clone()).actor_change_minor, 12345);
    assert_eq!(d.post(undo).reason, "replayed");
    assert_eq!(d.post(first).reason, "replayed");
    assert_eq!(open(&d.db).world.residents[&a.guest].cash_minor, before);
    assert_eq!(d.query(&visit(a.now)).quotes.len(), 2);
}

#[test]
fn concurrency_and_adjacent_dates_have_different_results() {
    let d = Db::setup();
    let a = &d.a;
    let f = visit(a.now);
    d.list(Service::Airbnb, Stay::Visit);
    d.list(Service::Booking, Stay::Visit);
    let c = d.query(&f);
    let bar = Arc::new(Barrier::new(2));
    let mut racers = vec![];
    for (i, actor) in [a.guest, a.rival].into_iter().enumerate() {
        let r = cmd(
            &c,
            actor,
            &format!("race-{actor}"),
            Action::Reserve {
                quote: c.quotes[i].clone(),
            },
        );
        let b = bar.clone();
        let db = d.db.clone();
        racers.push(std::thread::spawn(move || {
            b.wait();
            submit(&db, shared(), Some(actor), r, true)
        }));
    }
    let results: Vec<_> = racers.into_iter().map(|j| j.join().unwrap()).collect();
    assert_eq!(results.iter().filter(|r| r.is_ok()).count(), 1);
    assert!(
        results
            .iter()
            .filter_map(|r| r.as_ref().err())
            .next()
            .unwrap()
            .to_string()
            .contains("изменился")
    );
    assert_eq!(d.rows(), c.revision + 1);
    let mut overlap = f.clone();
    overlap.dates.start = f.dates.start.plus_days(1);
    overlap.dates.end = f.dates.end.plus_days(1);
    assert!(d.query(&overlap).quotes.is_empty());
    overlap.dates.start = f.dates.end;
    assert_eq!(d.query(&overlap).quotes.len(), 2);
    d.post(d.reserve(&overlap));
    d.reach(overlap.dates.end);
}

#[test]
fn catalog_is_public_not_the_rental_contract() {
    let d = Db::setup();
    let f = visit(d.a.now);
    d.list(Service::Classifieds, Stay::Visit);
    let v = serde_json::to_string(&d.query(&f)).unwrap();
    for private in [
        "guest",
        "owner",
        "actor",
        "property",
        "request_id",
        "cash_minor",
        "booking_id",
        "list-",
    ] {
        assert!(!v.contains(private));
    }
    let r = d.reserve(&f);
    let rows = d.rows();
    for actor in [None, Some(d.a.rival)] {
        assert!(submit(&d.db, shared(), actor, r.clone(), true).is_err());
    }
    let p = submit(&d.db, shared(), Some(r.actor), r.clone(), false).unwrap();
    assert!(!p.accepted && p.event_refs.is_empty());
    let other = d.dir.join("fork.db");
    open(&d.db).fork(&other, None).unwrap();
    assert!(submit(&other, shared(), Some(r.actor), r, true).is_err());
    assert_eq!(d.rows(), rows);
}

#[test]
fn interrupted_transaction_and_lost_ack_survive_reopen() {
    let d = Db::setup();
    let f = visit(d.a.now);
    d.list(Service::Booking, Stay::Visit);
    let r = d.reserve(&f);
    let before = open(&d.db).world.digest();
    d.sql("CREATE TRIGGER stop AFTER INSERT ON events BEGIN SELECT RAISE(ABORT,'simulated crash'); END");
    d.reject(r.clone());
    assert_eq!(open(&d.db).world.digest(), before);
    d.sql("DROP TRIGGER stop");
    let first = d.post(r.clone());
    let replay = d.post(r.clone());
    assert_eq!(first.event_refs, replay.event_refs);
    assert_eq!(d.rows(), first.revision);
    d.reject(Request {
        actor: d.a.rival,
        ..r
    });
}

#[test]
fn real_stay_changes_location_not_title_and_survives_withdrawal() {
    let d = Db::setup();
    let a = &d.a;
    let f = visit(a.now);
    let listing = d.list(Service::Airbnb, Stay::Visit);
    let held = d.post(d.reserve(&f));
    d.post(cmd(
        &d.fresh(),
        a.owner,
        "delist",
        Action::Withdraw { listing },
    ));
    {
        let mut s = open(&d.db);
        let p = a.property;
        for op in [
            Primitive::SellProperty { id: p },
            Primitive::RentOut { id: p },
            Primitive::MoveInto { id: p },
        ] {
            let result = s
                .act_now(a.owner, "Проверка прав", vec![op], s.world.now)
                .unwrap();
            assert!(!result[0].ok && result[0].note.contains("бронь"));
        }
    }
    let before = open(&d.db);
    let old = &before.world.residents[&a.owner];
    let s = d.reach(f.dates.start);
    let owner = &s.world.residents[&a.owner];
    assert!(owner.owns_home && owner.district == old.district);
    assert!(owner.properties.iter().any(|p| p.id == a.property));
    assert_eq!(s.world.residents[&a.guest].district, a.to);
    assert!(!s.world.residents[&a.guest].owns_home);
    d.reject(cmd(
        &d.fresh(),
        a.guest,
        "late",
        Action::Cancel {
            booking: held.revision,
        },
    ));
    let final_state = d.reach(f.dates.end);
    assert_eq!(final_state.world.residents[&a.guest].district, a.from);
    let c = Connection::open(&d.db).unwrap();
    let mut q=c.prepare("SELECT json_extract(payload,'$.record.step'),json_extract(payload,'$.record.paid_minor') FROM events WHERE kind='housing_v1' AND json_extract(payload,'$.record.op')='boundary' ORDER BY seq").unwrap();
    let rows: Vec<(String, i64)> = q
        .query_map([], |r| Ok((r.get(0)?, r.get(1)?)))
        .unwrap()
        .map(Result::unwrap)
        .collect();
    assert_eq!(
        rows,
        [("arrive".to_string(), 12000), ("depart".to_string(), 345)]
    );
}

#[test]
fn move_replaces_one_rent_not_utilities_then_regular_rent_resumes() {
    let d = Db::setup();
    let a = &d.a;
    let f = lease(a.now);
    d.list(Service::Classifieds, Stay::Move);
    d.post(d.reserve(&f));
    let mut s = d.reach(f.dates.start);
    let guest = a.guest;
    assert_eq!(s.world.residents[&guest].district, a.to);
    assert!(!s.world.residents[&guest].owns_home);
    let cost = s.living_costs(guest, s.world.now).0;
    assert!(cost > 0);
    s.world.residents.get_mut(&guest).unwrap().owns_home = true;
    assert_eq!(
        cost,
        s.living_costs(guest, s.world.now).0,
        "must not charge standard rent on top"
    );
    drop(s);
    let mut s = d.reach(f.dates.end);
    assert_eq!(s.world.residents[&guest].district, a.to);
    assert!(!s.world.residents[&guest].owns_home);
    let cost = s.living_costs(guest, s.world.now).0;
    s.world.residents.get_mut(&guest).unwrap().owns_home = true;
    assert!(cost > s.living_costs(guest, s.world.now).0);
}

#[test]
fn becoming_an_owner_cancels_arrival_instead_of_evicting() {
    let d = Db::setup();
    let a = &d.a;
    let f = visit(a.now);
    d.list(Service::Airbnb, Stay::Visit);
    d.post(d.reserve(&f));
    open(&d.db)
        .god(
            vec![a.guest],
            vec![GodOp::SetOwnsHome { value: true }],
            "Новое право",
        )
        .unwrap();
    let s = d.reach(f.dates.end);
    let guest = &s.world.residents[&a.guest];
    assert!(guest.owns_home && guest.district == a.from);
    let n:i64=Connection::open(&d.db).unwrap().query_row("SELECT COUNT(*) FROM events WHERE json_extract(payload,'$.record.step')='failed_arrival' AND json_extract(payload,'$.record.paid_minor')=12345",[],|r|r.get(0)).unwrap();
    assert_eq!(n, 1);
}

#[test]
fn no_titles_from_names_and_no_stale_price_or_credit() {
    let d = Db::setup();
    let a = &d.a;
    let f = visit(a.now);
    for actor in [a.owner, a.rival] {
        d.reject(cmd(
            &d.query(&f),
            actor,
            "ghost",
            Action::List {
                property: 999,
                terms: terms(Service::Booking, Stay::Visit),
            },
        ));
    }
    let listing = d.list(Service::Airbnb, Stay::Visit);
    let old = d.reserve(&f);
    d.reject(Request {
        actor: a.owner,
        ..old.clone()
    });
    let mut fake = old.clone();
    if let Action::Reserve { quote } = &mut fake.action {
        quote.total_minor -= 1;
    }
    d.reject(fake);
    d.post(cmd(
        &d.query(&f),
        a.owner,
        "take-down",
        Action::Withdraw { listing },
    ));
    d.list(Service::Airbnb, Stay::Visit);
    d.reject(Request {
        expected_revision: d.rows(),
        ..old
    });
    open(&d.db)
        .god(
            vec![a.guest],
            vec![GodOp::SetCash { uah: 123.44 }],
            "На копейку меньше",
        )
        .unwrap();
    d.reject(d.reserve(&f));
}

#[test]
fn replay_rejects_counterfeit_and_incomplete_settlement() {
    let d = Db::setup();
    let f = visit(d.a.now);
    d.list(Service::Airbnb, Stay::Visit);
    d.post(d.reserve(&f));
    d.reach(f.dates.end);
    for field in ["paid_minor", "recipient", "booking", "step"] {
        let db = Connection::open(&d.db).unwrap();
        let old: String = db
            .query_row(
                "SELECT payload FROM events WHERE json_extract(payload,'$.record.step')='arrive'",
                [],
                |r| r.get(0),
            )
            .unwrap();
        db.execute(&format!("UPDATE events SET payload=json_set(payload,'$.record.{field}',99999) WHERE payload=?1"),[&old]).unwrap();
        assert!(Sim::open_saved(&d.db, pack(), brain()).is_err(), "{field}");
        db.execute("UPDATE events SET payload=?1 WHERE json_extract(payload,'$.record.step')='arrive' OR json_extract(payload,'$.record.step')=99999",[old]).unwrap();
    }
    d.sql("UPDATE events SET payload=json_set(payload,'$.record.actor_change_minor',123) WHERE json_extract(payload,'$.record.request.request_id')='reserve'");
    assert!(Sim::open_saved(&d.db, pack(), brain()).is_err());
    assert!(Sim::open(&d.db, pack(), brain()).is_err());
}

#[test]
fn invalid_windows_and_extreme_inputs_are_errors_not_panics() {
    let d = Db::setup();
    let mut f = visit(d.a.now);
    for dates in [
        Dates {
            start: SimTime(i64::MIN),
            end: SimTime(i64::MAX),
        },
        Dates {
            start: f.dates.end,
            end: f.dates.end,
        },
        Dates {
            start: d.a.now,
            end: f.dates.end,
        },
        Dates {
            start: f.dates.start.plus_minutes(1),
            end: f.dates.end,
        },
    ] {
        f.dates = dates;
        assert!(search(&d.db, shared(), &f).is_err());
    }
    let f = visit(d.a.now);
    d.reject(cmd(
        &d.query(&f),
        d.a.owner,
        "integer",
        Action::List {
            property: d.a.property,
            terms: Terms {
                nightly_minor: i64::MAX,
                ..terms(Service::Booking, Stay::Visit)
            },
        },
    ));
}

#[test]
fn stale_engine_cannot_sell_after_an_external_booking() {
    let d = Db::setup();
    let mut old = open(&d.db);
    d.list(Service::Airbnb, Stay::Visit);
    d.post(d.reserve(&visit(d.a.now)));
    let before = d.rows();
    assert!(
        old.act_now(
            d.a.owner,
            "Старая копия",
            vec![Primitive::SellProperty { id: d.a.property }],
            d.a.now
        )
        .is_err()
    );
    assert!(old.run_until(d.a.now.plus_days(2)).is_err());
    assert_eq!(d.rows(), before);
    assert!(
        open(&d.db).world.residents[&d.a.owner]
            .properties
            .iter()
            .any(|p| p.id == d.a.property)
    );
}

#[test]
fn pending_charge_released_before_the_estate() {
    for guest_died in [false, true] {
        let d = Db::setup();
        let before = open(&d.db).world.residents[&d.a.guest].cash_minor;
        d.list(Service::Airbnb, Stay::Visit);
        d.post(d.reserve(&visit(d.a.now)));
        let died = if guest_died { d.a.guest } else { d.a.owner };
        open(&d.db)
            .god(vec![died], vec![GodOp::Kill], "Закрытие прав до заезда")
            .unwrap();
        assert_eq!(open(&d.db).world.residents[&d.a.guest].cash_minor, before);
        d.reach(d.a.now.plus_days(3));
        assert_eq!(Connection::open(&d.db).unwrap().query_row("SELECT count(1) FROM events WHERE json_extract(payload,'$.record.op')='boundary'",[],|r|r.get::<_,i64>(0)).unwrap(),0)
    }
}

#[test]
fn stale_listing_after_market_rental_or_sale_never_revives() {
    let d = Db::setup();
    d.list(Service::Booking, Stay::Visit);
    let p = d.a.property;
    let mut s = open(&d.db);
    let a = s
        .act_now(
            d.a.owner,
            "Рыночная аренда",
            vec![Primitive::RentOut { id: p }],
            d.a.now,
        )
        .unwrap();
    assert!(a[0].ok, "{}", a[0].note);
    assert!(d.query(&visit(d.a.now)).quotes.is_empty());
    let offer = Action::List {
        property: p,
        terms: terms(Service::Classifieds, Stay::Move),
    };
    d.reject(cmd(&d.fresh(), d.a.owner, "relist", offer));
}

#[test]
fn valid_looking_edit_and_mislabelled_index_are_rejected() {
    let d = Db::setup();
    let id = d.list(Service::Airbnb, Stay::Visit);
    let c = Connection::open(&d.db).unwrap();
    c.execute("UPDATE events SET kind='news',subject=4 WHERE seq=?1", [id])
        .unwrap();
    assert!(Sim::open_saved(&d.db, pack(), brain()).is_err());
    c.execute(
        "UPDATE events SET kind='housing_v1',subject=NULL WHERE seq=?1",
        [id],
    )
    .unwrap();
    assert!(Sim::open_saved(&d.db, pack(), brain()).is_ok());
    c.execute("UPDATE events SET payload=json_set(payload,'$.record.request.action.terms.nightly_minor',6001) WHERE seq=?1",[id]).unwrap();
    assert!(Sim::open_saved(&d.db, pack(), brain()).is_err());
    assert!(search(&d.db, shared(), &visit(d.a.now)).is_err());
}

#[test]
fn active_booking_follows_real_asset_id_change_not_the_former_owner() {
    let d = Db::setup();
    let a = &d.a;
    let f = visit(a.now);
    d.list(Service::Airbnb, Stay::Visit);
    d.post(d.reserve(&f));
    {
        let mut s = d.reach(f.dates.start);
        s.god(vec![a.owner], vec![GodOp::Kill], "Проверка преемства")
            .unwrap();
        // Supply the same typed estate record as the monthly R6 succession;
        // GodOp::Kill alone does not choose an heir.
        let ev = aiworld_core::events::Event::Bequest {
            from: a.owner,
            to: a.rival,
            properties: vec![a.property],
            vehicles: vec![],
            home: false,
        };
        s.store.append(s.world.now, &ev).unwrap();
    }
    let heir = open(&d.db);
    let p = heir.world.residents[&a.rival].properties.last().unwrap().id;
    let mut s = open(&d.db);
    let sale = s
        .act_now(
            a.rival,
            "Проверка наследства",
            vec![Primitive::SellProperty { id: p }],
            s.world.now,
        )
        .unwrap();
    assert!(!sale[0].ok && sale[0].note.contains("бронь"));
    let after = d.reach(f.dates.end);
    assert_eq!(after.world.residents[&a.guest].district, a.from);
    assert!(
        after.world.residents[&a.rival]
            .properties
            .iter()
            .any(|item| item.id == p)
    );
}

#[test]
fn one_guest_cannot_hold_two_properties_on_overlapping_dates() {
    let d = Db::setup();
    let a = &d.a;
    let f = visit(a.now);
    d.list(Service::Airbnb, Stay::Visit);
    let another = {
        let mut s = open(&d.db);
        let p = Primitive::BuyProperty {
            what: "flat".into(),
            district: a.to.clone(),
        };
        let rows = s
            .act_now(a.owner, "Соседняя квартира", vec![p], s.world.now)
            .unwrap();
        assert!(rows[0].ok);
        s.world.residents[&a.owner].properties.last().unwrap().id
    };
    assert_ne!(another, a.property);
    d.post(cmd(
        &d.query(&f),
        a.owner,
        "second",
        Action::List {
            property: another,
            terms: terms(Service::Airbnb, Stay::Visit),
        },
    ));
    assert_eq!(d.query(&f).quotes.len(), 2);
    d.post(d.reserve(&f));
    let other = d.query(&f);
    assert_eq!(other.quotes.len(), 1);
    let action = Action::Reserve {
        quote: other.quotes[0].clone(),
    };
    d.reject(cmd(&other, a.guest, "second-guest", action.clone()));
    d.post(cmd(&other, a.rival, "yes", action));
    assert!(d.query(&f).quotes.is_empty());
}

#[test]
fn sealed_history_rejects_a_dropped_last_booking_even_if_watermark_follows() {
    let d = Db::setup();
    d.list(Service::Booking, Stay::Visit);
    d.post(d.reserve(&visit(d.a.now)));
    d.sql("DELETE FROM events WHERE seq=(SELECT MAX(seq) FROM events); UPDATE sqlite_sequence SET seq=(SELECT MAX(seq) FROM events) WHERE name='events';");
    assert!(Sim::open_saved(&d.db, pack(), brain()).is_err());
    assert!(Sim::open(&d.db, pack(), brain()).is_err());
    assert!(search(&d.db, shared(), &visit(d.a.now)).is_err());
}
