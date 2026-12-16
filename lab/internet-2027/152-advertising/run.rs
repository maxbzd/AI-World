//! Synthetic host on the real combined R6 core. Not an autonomous company,
//! account service, or identity system. Never use actual game saves.
use aiworld_core::{
    advertising::{
        self as ad, Brief, Contract, Offer, Rank,
        live::{Action, Admission, Command, Observation, Reply, observe},
    },
    events::Event,
    life,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{GodOp, Primitive},
    pack::Pack,
    rng::{Rng, mix},
    sim::Sim,
    social::{
        self,
        reading::attention::{self, Memory, Policy, Slot},
    },
    time::{MIN_PER_DAY, MIN_PER_WEEK, SimTime},
};
use rusqlite::{Connection, OpenFlags, params};
use serde_json::json;
use std::{collections::BTreeMap, path::Path, time::Instant};

#[path = "ad152/fault.rs"]
mod fault;
// This CLI runs exactly one synthetic host/session. Replay of the same arm
// gets its same deterministic fixture scope(). Do not derive production IDs from seeds.
static SESSION: std::sync::OnceLock<String> = std::sync::OnceLock::new();
fn scope() -> &'static str {
    SESSION.get().expect("one world per synthetic process")
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn open(p: &Path) -> Sim {
    Sim::open_saved(p, pack(), brain()).unwrap()
}
fn reload(s: &mut Sim, path: &Path) {
    let digest = s.world.digest();
    let seq = s.world.journal_revision;
    let next = open(path);
    assert_eq!(next.world.journal_revision, seq);
    assert_eq!(next.world.digest(), digest);
    *s = next;
}
fn grant(o: &Offer) -> ad::Grant<'_> {
    ad::Grant {
        offer: o,
        public_likes: 0,
        public: true,
        live: true,
        allowed: true,
        creator_consents: true,
    }
}
fn command(s: &Sim, actor: u32, key: &str, action: Action) -> Command {
    Command {
        actor,
        world_id: scope().into(),
        request_id: key.into(),
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        action,
    }
}
fn host<'a>(cmd: &'a Command, o: &'a Offer, read: Option<&'a Observation>) -> Admission<'a> {
    Admission {
        active_world: scope(),
        actor: cmd.actor,
        confirmed: cmd,
        available: true,
        allowed: true,
        grant: Some(grant(o)),
        observation: read,
    }
}
fn submit(s: &mut Sim, cmd: &Command, o: &Offer, read: Option<&Observation>) -> Reply {
    let h = host(cmd, o, read);
    let answer = s.sponsor(&h, cmd).unwrap();
    assert!(answer.accepted, "{cmd:?}: {answer:?}");
    assert_eq!(s.sponsor(&h, cmd).unwrap(), answer);
    assert_eq!(s.world.journal_revision, answer.revision);
    answer
}
fn setup(s: &mut Sim) -> (u32, u32, Vec<Offer>) {
    let ids: Vec<_> = s
        .world
        .residents
        .values()
        .filter(|r| {
            !r.real
                && life::available(r, s.world.now)
                && r.age(s.world.now) >= 18
                && !s.world.businesses.values().any(|b| b.owner == r.id)
                && r.posts_today(s.world.now) < s.pack.social.max_posts_per_day
        })
        .take(4)
        .map(|r| r.id)
        .collect();
    assert_eq!(ids.len(), 4);
    s.god(
        ids[..2].to_vec(),
        vec![GodOp::SetCash { uah: 100_000. }],
        "Синтетические владельцы",
    )
    .unwrap();
    let mut firms = Vec::new();
    for (i, name) in ["Прикладной кружок", "Расчёт"].iter().enumerate() {
        firms.push(s.world.next_business_id());
        let action = Primitive::StartBusiness {
            name: name.to_string(),
            archetype: "consulting".into(),
            pitch: "Вымышленный сервис".into(),
            capital_uah: 50_000.,
        };
        assert!(
            s.act_now(ids[i], "Открытие", vec![action], s.world.now)
                .unwrap()[0]
                .ok
        );
    }
    // Exercise actual legacy payouts in every arm, including the unsponsored one.
    s.god(
        ids[2..].to_vec(),
        vec![GodOp::SetFollowers { n: 800 }],
        "Только сравнительный стенд",
    )
    .unwrap();
    let mut offers = vec![];
    for (i, &author) in ids[2..].iter().enumerate() {
        let app = i as i64 + 1; // fictional X (Twitter) and Threads profiles
        let action = Primitive::Post {
            topic: "work".into(),
            text: format!("Заметка мастерской №{}", i + 1),
        };
        let pid = s.world.next_post_id();
        assert!(
            s.act_now(author, "Публичный материал", vec![action], s.world.now)
                .unwrap()[0]
                .ok
        );
        offers.push(Offer {
            world_id: scope().into(),
            app_id: app,
            account_id: 8 * i64::from(author) + app,
            version: 1,
            service: firms[1],
            author,
            post_id: pid,
            created: s.world.now,
            expires: s.world.now.plus_days(7),
            topic: "work".into(),
            rate_minor: 100 * app,
        });
    }
    (ids[0], firms[0], offers)
}

enum Task {
    Plans(u32),
    Decide(Slot),
    Finish(Slot, Observation),
}

fn main() {
    let args: Vec<_> = std::env::args().collect();
    if args.len() == 3 && args[1] == "check" {
        let w = open(Path::new(&args[2])).world;
        println!(
            "{}",
            json!({"events":w.journal_revision,"digest37":format!("{:016x}",w.digest())})
        );
        return;
    }
    assert!(
        (5..=6).contains(&args.len()),
        "NEW_DB SEED control|cheap|likes|success|fail|cancel|fault full|restart [OLD_SYNTHETIC_DAY7_DB]"
    );
    let path = Path::new(&args[1]);
    let seed = args[2].parse().unwrap();
    let mode = &args[3][..];
    SESSION.set(format!("lab152-{seed}-{mode}")).unwrap();
    let restart = args[4] == "restart";
    assert!(
        matches!(
            mode,
            "control" | "cheap" | "likes" | "success" | "fail" | "cancel" | "fault"
        ) && (restart || args[4] == "full")
    );
    assert!(!path.exists());
    if let Some(old) = args.get(5) {
        open(Path::new(old)).fork(path, None).unwrap()
    } else {
        let mut s = Sim::create(path, pack(), seed, 60, brain()).unwrap();
        s.run_until(s.world.start.plus_days(7)).unwrap();
    }
    let mut s = open(path);
    assert_eq!(s.world.seed, seed);
    assert_eq!(s.world.now, s.world.start.plus_days(7));
    let digest7 = format!("{:016x}", s.world.digest());
    let (owner, company, offers) = setup(&mut s);
    let sponsor_before = s.world.businesses[&company].cash_minor;
    let inventory: Vec<_> = offers
        .iter()
        .map(|o| ad::Grant {
            public_likes: s
                .world
                .posts
                .iter()
                .find(|p| p.id == o.post_id)
                .unwrap()
                .likes,
            ..grant(o)
        })
        .collect();
    let brief = Brief {
        world_id: scope(),
        topic: "work",
        app_id: None,
        author: None,
        budget_minor: 600,
    };
    let rank = if mode == "likes" {
        Rank::PublicLikes
    } else {
        Rank::LowestPrice
    };
    let o = ad::choose(&brief, s.world.now, &inventory, rank).unwrap();
    let d = Contract {
        company,
        offer: o.clone(),
        budget_minor: brief.budget_minor,
        pass_minor: 12345,
    };
    let quote = d.quote(scope(), s.world.now).unwrap();
    let book = command(&s, owner, "book", Action::Book(d.clone()));
    let on = mode != "control";
    let elapsed = Instant::now();
    let mut ad_us = 0;
    let mut campaign = 0;
    let stale = if mode == "fault" {
        fault::before(&mut s, path, &book, &d);
        Some(open(path))
    } else {
        None
    };
    if on {
        let start = Instant::now();
        let answer = submit(&mut s, &book, o, None);
        ad_us += start.elapsed().as_micros();
        campaign = answer.event_refs[0];
        if let Some(old) = stale {
            fault::booked(&mut s, old, &book, o, &answer);
        }
        assert_eq!(
            s.world.businesses[&company].cash_minor,
            sponsor_before - quote.hold_minor
        );
        if restart {
            reload(&mut s, path);
            assert_eq!(submit(&mut s, &book, o, None), answer);
        }
    }
    let mut trial = BTreeMap::<SimTime, Vec<Task>>::new();
    let day7 = s.world.now;
    for id in 1..=60 {
        let day = (mix(0xFEED, id as u64) % 7) as i64;
        let minute = (mix(0xBEEF, id as u64) % (14 * 60)) as i64;
        let t = day7.next_periodic(day * MIN_PER_DAY + 7 * 60 + minute, MIN_PER_WEEK);
        trial.entry(t).or_default().push(Task::Plans(id));
    }
    let mut memories = BTreeMap::<u32, Memory>::new();
    let mut reads = [0_u32, 0];
    let mut attempts = 0;
    let mut read_minutes = 0;
    let mut sponsored_minutes = 0;
    let mut n = 0;
    let mut leads = 0;
    let mut purchases = 0;
    let mut first_card = None;
    let mut first_seq = None;
    let db = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
    while let Some((at, tasks)) = trial.pop_first() {
        if mode == "cancel" || (mode == "fail" && n >= 1) {
            break;
        }
        if at >= o.expires {
            break;
        }
        s.run_until(at).unwrap();
        for task in tasks {
            match task {
                Task::Plans(reader) => {
                    if s.world.paths.get(&reader).and_then(|p| p.last_week) != Some(at) {
                        continue;
                    }
                    // For this synthetic roster only, after the actual weekly
                    // plan. Read duration, never text, profile, mailbox or intent.
                    let used: i64 = db
                        .query_row(
                            "SELECT COALESCE(SUM(json_extract(j.value,'$.minutes')),0)
                         FROM events e, json_each(e.payload,'$.actions') j
                         WHERE e.kind='action_resolved' AND e.subject=?1 AND e.t>=?2",
                            params![reader, at.0],
                            |r| r.get(0),
                        )
                        .unwrap();
                    let start = at.plus_minutes(used);
                    trial.entry(start).or_default().push(Task::Decide(Slot {
                        reader,
                        week: at,
                        start,
                        policy: Policy::Rotate,
                    }));
                }
                Task::Decide(slot) => {
                    let reader = slot.reader;
                    let who = &s.world.residents[&reader];
                    if who.age(at) < 18
                        || [owner, offers[0].author, offers[1].author].contains(&reader)
                    {
                        continue;
                    }
                    // Same two opt-in work posts even without a sponsor. No hidden targeting:
                    // the ad is attached to a post, it does not pick the reader.
                    let marked =
                        s.world
                            .advertising
                            .card(&s.world, scope(), campaign, reader, &grant(o));
                    if let Some(ref card) = marked {
                        assert_eq!(card.label, ad::NOTICE);
                        if first_card.is_none() {
                            first_card = Some(serde_json::to_value(card).unwrap())
                        }
                    }
                    attempts += 1;
                    let mem = memories.entry(reader).or_default();
                    let seen = observe(
                        &s.world,
                        scope(),
                        Some((campaign, &grant(o))),
                        slot,
                        mem,
                        |p, now| {
                            let a = offers.iter().find(|a| {
                                a.post_id == p.id && a.author == p.author && now < a.expires
                            })?;
                            Some(attention::Grant {
                                app_id: a.app_id as u64,
                                account_id: a.account_id as u64,
                                owner_id: p.author,
                                post_id: p.id,
                                created_minute: p.at,
                                expires_minute: Some(a.expires),
                                cost_minutes: if a.app_id == 1 { 2 } else { 3 },
                                followers_known: None,
                                following: false,
                                can_follow: false,
                            })
                        },
                    );
                    if let Some(seen) = seen
                        && let Some(ref r) = seen.choice().read
                    {
                        reads[r.app_id as usize - 1] += 1;
                        read_minutes += r.cost_minutes;
                        if marked.is_some() && r.post_id == o.post_id && mode != "cancel" {
                            trial
                                .entry(at.plus_minutes(r.cost_minutes))
                                .or_default()
                                .push(Task::Finish(slot, seen));
                        }
                    }
                }
                Task::Finish(slot, seen) => {
                    if n >= quote.slots {
                        continue;
                    }
                    let actor = slot.reader;
                    let minutes = seen.choice().read.as_ref().unwrap().cost_minutes;
                    let now = Instant::now();
                    let read = command(
                        &s,
                        actor,
                        &format!("view-{actor}"),
                        Action::Read {
                            campaign,
                            week: slot.week,
                            start: slot.start,
                            minutes,
                        },
                    );
                    if mode == "fault" && n == 0 {
                        fault::first(&mut s, &read, o, &seen, campaign)
                    }
                    let a = submit(&mut s, &read, o, Some(&seen));
                    if mode == "fault" && n == 0 {
                        fault::second(&mut s, &read, o, &seen, campaign)
                    }
                    let impression = a.event_refs[0];
                    n += 1;
                    sponsored_minutes += minutes;
                    if first_seq.is_none() {
                        first_seq = Some(a.event_refs.clone())
                    }
                    if restart && n == 1 {
                        reload(&mut s, path)
                    }
                    // Explicit *test* decision model, not a behaviour of R6 or #87.
                    let mut rng = Rng::keyed(seed, &[152, actor as u64]);
                    if mode == "success" || mode == "fault" || (mode != "fail" && rng.chance(0.5)) {
                        let apply = command(
                            &s,
                            actor,
                            &format!("lead-{actor}"),
                            Action::Apply {
                                campaign,
                                impression,
                            },
                        );
                        let application = submit(&mut s, &apply, o, None).event_refs[0];
                        leads += 1;
                        assert!(
                            s.world
                                .advertising
                                .pass_receipt(scope(), actor, campaign)
                                .is_none()
                        );
                        if mode == "success" || mode == "fault" || rng.chance(0.5) {
                            let buy = command(
                                &s,
                                actor,
                                &format!("pass-{actor}"),
                                Action::Buy {
                                    campaign,
                                    application,
                                    price_minor: d.pass_minor,
                                },
                            );
                            if mode == "fault" && n == 1 {
                                fault::purchase(&mut s, &buy, o, campaign, application)
                            }
                            let result = s.sponsor(&host(&buy, o, None), &buy).unwrap();
                            if result.accepted {
                                purchases += 1;
                                if mode == "fault" && purchases == 1 {
                                    fault::paid(&mut s, &buy, o, campaign)
                                }
                                assert_eq!(
                                    s.world.advertising.pass_receipt(scope(), actor, campaign),
                                    Some(result.revision)
                                );
                                if restart && purchases == 1 {
                                    reload(&mut s, path);
                                }
                                assert_eq!(s.sponsor(&host(&buy, o, None), &buy).unwrap(), result);
                            } else {
                                assert_eq!(result.reason, "payment:InsufficientFunds");
                            }
                        }
                    }
                    ad_us += now.elapsed().as_micros();
                }
            }
        }
    }
    let mut returned = 0;
    if on {
        let now = Instant::now();
        let close = command(&s, owner, "close", Action::Close { campaign });
        let a = if mode == "fault" {
            // Revocation of a public post must not strand unclaimed holds.
            let h = Admission {
                grant: None,
                ..host(&close, o, None)
            };
            let result = s.sponsor(&h, &close).unwrap();
            assert!(result.accepted);
            result
        } else {
            submit(&mut s, &close, o, None)
        };
        returned = a.sponsor_delta_minor;
        if mode == "fault" {
            fault::closed(&mut s, owner, o, campaign)
        }
        ad_us += now.elapsed().as_micros();
        let summary = s
            .world
            .advertising
            .summary(&s.world, scope(), owner, campaign)
            .unwrap();
        assert_eq!(
            (
                summary.impressions as i64,
                summary.applications,
                summary.purchases
            ),
            (n, leads, purchases)
        );
        assert_eq!(summary.returned_minor, returned);
        assert_eq!(summary.to_release_minor, 0);
        assert!(summary.closed);
        assert_eq!(summary.spent_minor + returned, quote.hold_minor);
        if restart {
            reload(&mut s, path);
            assert_eq!(s.sponsor(&host(&close, o, None), &close).unwrap(), a);
        }
    }
    drop(db);
    let spent = n * o.rate_minor;
    let due = s.world.now.next_monthly(1, 0);
    s.run_until(due).unwrap();
    let author = &s.world.residents[&o.author];
    let recent = s
        .world
        .posts
        .iter()
        .filter(|p| p.author == o.author && p.at >= due.plus_days(-30))
        .count() as u32;
    let estimate = social::creator_income_minor(
        &s.pack.social,
        author.followers,
        recent,
        s.pack.inflation_at(due),
    );
    let actual = s
        .store
        .load_events()
        .unwrap()
        .into_iter()
        .filter_map(|(t, e)| match e {
            Event::CreatorIncome {
                id, amount_minor, ..
            } if id == o.author && t == due => Some(amount_minor),
            _ => None,
        })
        .sum::<i64>();
    assert_eq!(
        actual + spent,
        estimate.max(spent),
        "monthly payout duplicated"
    );
    assert_eq!(author.life.earned_creator, estimate.max(spent));
    s.run_until(s.world.start.plus_days(37)).unwrap();
    let run_us = elapsed.elapsed().as_micros();
    let digest = format!("{:016x}", s.world.digest());
    reload(&mut s, path);
    if mode == "success" || mode == "fault" {
        assert!(purchases > 0)
    }
    if mode == "fail" {
        assert!(n > 0 && purchases == 0)
    }
    println!(
        "{}",
        json!({"seed":seed,"mode":mode,"digest7":digest7,"digest37":digest,
        "events":s.world.journal_revision,"campaign":campaign,"app":o.app_id,"post":o.post_id,"author":o.author,
        "rates":[100,200],"likes":inventory.iter().map(|g|g.public_likes).collect::<Vec<_>>(),
        "held":if on{quote.hold_minor}else{0},"returned":returned,"spent":spent,
        "slots":attempts,"reads":reads,"read_minutes":read_minutes,"sponsored_minutes":sponsored_minutes,
        "impressions":n,"applications":leads,"purchases":purchases,"gross":purchases as i64*d.pass_minor,
        "estimate":estimate,"legacy":actual,"first_card":first_card,"first_impression":first_seq,
        "run_us":run_us,"ad_us":ad_us})
    );
}
