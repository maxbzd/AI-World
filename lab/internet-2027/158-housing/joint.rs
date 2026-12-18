//! Compiled only in the disposable integration worktree created by joint.py.
#[path = "fixture.rs"]
mod fixture;
use aiworld_core::{
    forms as f, housing as h, maps as m, model::Primitive, payments as p, sim::Sim,
};
use fixture::*;

fn form(sim: &mut Sim, world: &str, actor: u32, intent: f::Intent) -> f::Outcome {
    let access = f::Access::Standalone {
        world_id: world,
        actor: Some(actor),
    };
    let cmd = f::Command {
        world_id: world.into(),
        request_id: format!("form-{}", sim.world.journal_revision),
        expected_revision: sim.world.journal_revision,
        expected_minute: sim.world.now.0,
        actor,
        intent,
    };
    sim.forms_command(access, cmd).unwrap()
}

fn payment(sim: &mut Sim, c: p::Command) -> p::Reply {
    let auth = p::Admission {
        active_world: &c.world_id,
        actor: c.actor,
        terms: &c.terms,
        operation: c.kind,
        allowed: true,
        available: true,
    };
    sim.confirm_payment(&auth, c.clone()).unwrap()
}

#[test]
fn pinned_maps_viewing_payment_cancellation_and_real_stay() {
    let seed = std::env::var("HOUSING_SEED")
        .unwrap_or("158001".into())
        .parse::<u64>()
        .unwrap();
    check_joint(seed, false);
}

#[test]
fn pinned_away_resident_cannot_convert_a_viewing_into_a_stay() {
    check_joint(158014, true);
}

fn check_joint(seed: u64, expect_away: bool) {
    let dir = std::env::temp_dir().join(format!("joint158-{}-{seed}-{expect_away}", std::process::id()));
    std::fs::create_dir(&dir).unwrap();
    let db = dir.join("r6.db");
    let mut s = Sim::create(&db, pack(), seed, 16, brain()).unwrap();
    s.run_until(s.world.start.plus_days(7)).unwrap();
    let a = prepare(&mut s);
    let filter = visit(a.now);
    let service = s.world.next_business_id();
    let action = Primitive::StartBusiness {
        name: "Подбор жилья".into(),
        archetype: "consulting".into(),
        pitch: "Вымышленное бюро".into(),
        capital_uah: 20000.,
    };
    let r = s.act_now(a.rival, "Бюро", vec![action], a.now).unwrap();
    assert!(r[0].ok, "{}", r[0].note);

    let catalog = h::search(&db, shared(), &filter).unwrap();
    let world = &catalog.world_id;
    let map_cmd = m::Request {
        world_id: world.clone(),
        request_id: "desk".into(),
        expected_revision: catalog.revision,
        expected_minute: a.now.0,
        business: service,
        version: 0,
        actor: a.rival,
        action: m::Action::Publish {
            listing: m::Listing {
                district: a.to.clone(),
                hours: Some(m::Hours {
                    start: 480,
                    end: 1140,
                }),
            },
        },
    };
    let pin = m::execute(&mut s, world, map_cmd).unwrap();
    assert_eq!(pin["accepted"], true);
    let map = m::snapshot(&s, world, "kyiv").unwrap();
    let desk = map["points"]
        .as_array()
        .unwrap()
        .iter()
        .find(|pt| pt["business"] == service)
        .unwrap();
    assert_eq!(desk["district"], a.to);
    assert!(desk.get("owner").is_none());
    drop(s);
    let c = h::search(&db, shared(), &filter).unwrap();
    assert_eq!(c.revision, pin["revision"].as_i64().unwrap());
    let list = cmd(
        &c,
        a.owner,
        "list",
        h::Action::List {
            property: a.property,
            terms: terms(h::Service::Airbnb, h::Stay::Visit),
        },
    );
    let listed = h::submit(&db, shared(), Some(a.owner), list, true).unwrap();
    let c = h::search(&db, shared(), &filter).unwrap();
    let quote = c.quotes.first().unwrap().clone();
    assert_eq!(quote.listing, listed.revision);
    assert_eq!(quote.district, desk["district"].as_str().unwrap());
    let mut s = open(&db);
    let price = quote.total_minor;
    let before = s.world.residents[&a.guest].cash_minor;
    let publish = |duration_minutes| f::Intent::Publish {
        previous: None,
        terms: f::Terms {
            title: format!("Просмотр · объявление {}", quote.listing),
            source: None,
            unit_minor: price,
            service: f::Service::Booking {
                start_minute: a.now.0 + 600,
                duration_minutes,
            },
        },
    };
    let multi = form(&mut s, world, a.owner, publish(2880));
    assert!(!multi.accepted);
    let published = form(&mut s, world, a.owner, publish(45));
    assert!(published.accepted);
    let target = s
        .forms_view(
            f::Access::Standalone {
                world_id: world,
                actor: None,
            },
            f::Filter::default(),
        )
        .unwrap()
        .pages
        .into_iter()
        .find(|p| p.page.target.published_seq == published.revision)
        .unwrap()
        .page
        .target;
    let answer = || f::Intent::Submit {
        target: target.clone(),
        answer: f::Answer::Booking {},
        total_minor: price,
    };
    let viewing = form(&mut s, world, a.guest, answer());
    assert!(viewing.accepted);
    assert_eq!(
        (
            viewing.reserved_minutes,
            viewing.quoted_minor,
            viewing.amount_minor
        ),
        (45, Some(price), 0)
    );
    assert!(!form(&mut s, world, a.rival, answer()).accepted);
    assert_eq!(s.world.residents[&a.guest].cash_minor, before);
    // A real #142 preauthorisation in a SEPARATE branch of this history,
    // never stacked on top of the #158 reservation.
    let alt = dir.join("payment.db");
    s.fork(&alt, None).unwrap();
    drop(s);
    let mut wallet = open(&alt);
    let alt_catalog = h::search(&alt, shared(), &filter).unwrap();
    assert_ne!(&alt_catalog.world_id, world);
    assert_eq!(alt_catalog.quotes, [quote.clone()]);
    let hold = p::Command {
        world_id: alt_catalog.world_id.clone(),
        actor: a.guest,
        request_id: "hold".into(),
        kind: p::Operation::Hold,
        expected_minute: a.now.0,
        expected_revision: wallet.world.journal_revision,
        terms: p::Terms {
            basis_ref: p::Basis {
                world_id: alt_catalog.world_id.clone(),
                kind: "housing".into(),
                id: viewing.revision,
                version: quote.listing,
            },
            payer: p::Account::Resident(a.guest),
            recipient: p::Account::Resident(a.owner),
            amount_minor: price,
            service,
            currency: "UAH".into(),
            fee_minor: 0,
        },
    };
    let paid = payment(&mut wallet, hold.clone());
    assert!(paid.accepted, "{:?}", paid.reason);
    drop(wallet);
    let mut wallet = open(&alt);
    assert_eq!(
        payment(&mut wallet, hold.clone()).event_refs,
        paid.event_refs
    );
    assert_eq!(wallet.world.residents[&a.guest].cash_minor, before - price);
    let cancel = p::Command {
        request_id: "release".into(),
        expected_revision: wallet.world.journal_revision,
        kind: p::Operation::Cancel {
            transaction_id: paid.transaction_id.unwrap(),
        },
        ..hold
    };
    assert!(payment(&mut wallet, cancel).accepted);
    assert_eq!(open(&alt).world.residents[&a.guest].cash_minor, before);
    drop(wallet);

    let latest = h::search(&db, shared(), &filter).unwrap();
    assert_eq!(latest.revision, viewing.revision);
    let reserve = cmd(&latest, a.guest, "accept", h::Action::Reserve { quote });
    if expect_away {
        let snapshot = open(&db);
        assert_eq!(seed, 158014);
        assert_eq!(a.guest, 6);
        assert_eq!(snapshot.world.residents[&a.guest].away_now(a.now), Some("warsaw"));
        let digest = snapshot.world.digest();
        drop(snapshot);
        for confirm in [false, true, true] {
            let e = h::submit(&db, shared(), Some(a.guest), reserve.clone(), confirm).unwrap_err();
            assert!(e.to_string().contains("наниматель"), "{e}");
            let reopened = open(&db);
            assert_eq!(reopened.world.journal_revision, latest.revision);
            assert_eq!(reopened.world.digest(), digest);
            assert_eq!(reopened.world.residents[&a.guest].cash_minor, before);
        }
        assert_eq!(h::search(&db, shared(), &filter).unwrap().quotes, latest.quotes);
        println!("negative seed={seed} guest={} trip=warsaw form={} alternative_hold={} housing_rev={} delta=0 refusals=3", a.guest, viewing.revision, paid.revision, latest.revision);
        std::fs::remove_dir_all(dir).unwrap();
        return;
    }
    let confirmed = h::submit(&db, shared(), Some(a.guest), reserve.clone(), true).unwrap();
    assert_eq!(confirmed.actor_change_minor, -price);
    assert_eq!(
        h::submit(&db, shared(), Some(a.guest), reserve, true)
            .unwrap()
            .event_refs,
        confirmed.event_refs
    );
    let mut s = open(&db);
    assert_eq!(s.world.residents[&a.guest].cash_minor, before - price);
    s.run_until(filter.dates.start).unwrap();
    assert_eq!(open(&db).world.residents[&a.guest].district, a.to);
    s.run_until(filter.dates.end).unwrap();
    let end = open(&db);
    assert_eq!(end.world.residents[&a.guest].district, a.from);
    println!(
        "seed={seed} desk={} ad={} form={} viewing={} alternative_hold={} cost={} reserved={} final={}",
        pin["revision"],
        listed.revision,
        published.revision,
        viewing.revision,
        paid.revision,
        price,
        confirmed.revision,
        end.world.journal_revision
    );
    drop(s);
    drop(end);
    std::fs::remove_dir_all(dir).unwrap();
}
