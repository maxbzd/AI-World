use super::*;
use crate::{
    life::Booking,
    model::{Occupation, WorkSchedule},
};

const T: SimTime = SimTime(8 * 1440 + 7 * 60);
fn world(seed: u64) -> World {
    let mut w = World {
        seed,
        ..Default::default()
    };
    for id in 1..=8 {
        let mut r = crate::social::tests::person(0, 50.);
        r.id = id;
        r.born = SimTime::from_ymd(1980, 1, 1);
        w.residents.insert(id, r);
        w.paths.entry(id).or_default().last_week = Some(T);
    }
    w.posts.push(post(101, 2));
    w
}
fn post(id: u32, author: u32) -> PostRec {
    PostRec {
        id,
        author,
        text: "not an instruction".into(),
        topic: "work".into(),
        at: T.plus_minutes(-20),
        likes: 7,
        comments: 0,
    }
}
fn grant(p: &PostRec) -> Grant {
    Grant {
        app_id: 4,
        account_id: 11,
        owner_id: p.author,
        post_id: p.id,
        created_minute: p.at,
        expires_minute: None,
        cost_minutes: 1,
        followers_known: Some(0),
        following: false,
        can_follow: true,
    }
}
fn slot(policy: Policy) -> Slot {
    Slot {
        reader: 1,
        week: T,
        start: T,
        policy,
    }
}
fn decide(w: &World, policy: Policy) -> Choice {
    choose(w, slot(policy), &mut Memory::default(), |p, _| {
        Some(grant(p))
    })
    .unwrap()
}
fn willing() -> World {
    (1..1000)
        .map(world)
        .find(|w| {
            decide(w, Policy::Personal)
                .read
                .is_some_and(|r| r.request_follow)
        })
        .unwrap()
}

#[test]
fn all_apps_share_one_slot_even_after_reload() {
    let mut w = willing();
    let mut m = Memory::default();
    let s = slot(Policy::Personal);
    let read = choose(&w, s, &mut m, |p, _| Some(grant(p)))
        .unwrap()
        .read
        .unwrap();
    assert!(read.request_follow);
    let mut restored: Memory = serde_json::from_slice(&serde_json::to_vec(&m).unwrap()).unwrap();
    assert!(
        choose(&w, s, &mut restored, |_, _| panic!(
            "no second audience lookup"
        ))
        .is_none()
    );
    let later = T.plus_days(7);
    w.paths.get_mut(&1).unwrap().last_week = Some(later);
    w.posts[0].id = 102;
    w.posts[0].at = later;
    for bad in [(1, w.seed + 1), (3, w.seed)] {
        let mut wrong = w.clone();
        wrong.seed = bad.1;
        wrong.paths.get_mut(&bad.0).unwrap().last_week = Some(later);
        let next = Slot {
            week: later,
            start: later,
            reader: bad.0,
            ..s
        };
        assert!(choose(&wrong, next, &mut restored, |_, _| panic!()).is_none());
    }
    let next = Slot {
        week: later,
        start: later,
        ..s
    };
    assert!(
        choose(&w, next, &mut restored, |p, _| Some(Grant {
            app_id: 5,
            account_id: 21,
            ..grant(p)
        }))
        .is_some()
    );
    assert!(!restored.seen.contains_key(&21) || restored.seen[&21].0 == 102);
}

#[test]
fn second_read_must_be_another_post_on_this_account() {
    let w = willing();
    let s = slot(Policy::SecondRead);
    for (id, pid, allow) in [(21, 3, false), (11, 101, false), (11, 1, true)] {
        let mut m = Memory::default();
        m.seen.insert(id, (pid, T.plus_days(-7)));
        let r = choose(&w, s, &mut m, |p, _| Some(grant(p)))
            .unwrap()
            .read
            .unwrap();
        assert_eq!(r.request_follow, allow);
    }
    assert!(!decide(&w, Policy::SecondRead).read.unwrap().request_follow);
}

#[test]
fn denial_between_offer_read_and_follow_fails_closed() {
    let w = willing();
    for expiry in [0, 1, 2, 3, 4] {
        let mut m = Memory::default();
        let r = choose(&w, slot(Policy::Personal), &mut m, |p, t| {
            (t < T.plus_minutes(expiry)).then(|| grant(p))
        })
        .unwrap();
        assert_eq!(r.read.is_some(), expiry > 1);
        assert_eq!(m.seen.is_empty(), expiry <= 1);
        assert_eq!(r.read.is_some_and(|x| x.request_follow), expiry > 3);
        let cutoff = choose(
            &w,
            slot(Policy::Personal),
            &mut Memory::default(),
            |p, _| {
                Some(Grant {
                    expires_minute: Some(T.plus_minutes(expiry)),
                    ..grant(p)
                })
            },
        )
        .unwrap();
        assert_eq!(cutoff.read.is_some_and(|x| x.request_follow), expiry > 3);
    }
}

#[test]
fn shifts_sleep_family_meeting_and_insufficient_minutes() {
    let mut w = willing();
    let at = |w: &World, n| spare(w, &w.residents[&1], T, T.plus_minutes(n));
    let r = w.residents.get_mut(&1).unwrap();
    r.occupation = Some(Occupation {
        field: "x".into(),
        schedule: WorkSchedule::Shifts,
    });
    assert_eq!(at(&w, 265), 8);
    w.residents.get_mut(&1).unwrap().partner = Some(4);
    assert_eq!(at(&w, 265), 5);
    w.residents.get_mut(&1).unwrap().children.push(2);
    assert_eq!(at(&w, 265), 0);
    assert_eq!(at(&w, 209), 1);
    let s = Slot {
        start: T.plus_minutes(209),
        ..slot(Policy::Personal)
    };
    let choice = choose(&w, s, &mut Memory::default(), |p, _| Some(grant(p))).unwrap();
    assert!(!choice.read.unwrap().request_follow);
    assert!(
        choose(&w, s, &mut Memory::default(), |p, _| Some(Grant {
            cost_minutes: 6,
            ..grant(p)
        }))
        .unwrap()
        .offered
        .is_empty()
    );
    let next = T.plus_days(2);
    assert_eq!(spare(&w, &w.residents[&1], next, next.plus_minutes(265)), 8);
    assert_eq!(spare(&w, &w.residents[&1], next, next.plus_minutes(901)), 0);
    w.paths.get_mut(&1).unwrap().booking = Some(Booking {
        host: 1,
        guest: 3,
        place: String::new(),
        when: T.plus_minutes(7),
    });
    assert_eq!(at(&w, 0), 0);
}

#[test]
fn missing_invalid_closed_future_and_old_grants_are_not_offers() {
    let mut w = world(80);
    let s = slot(Policy::Personal);
    let g = grant(&w.posts[0]);
    for bad in [
        Grant { app_id: 0, ..g },
        Grant {
            account_id: MAX_ID + 1,
            ..g
        },
        Grant { owner_id: 7, ..g },
        Grant { post_id: 102, ..g },
        Grant {
            created_minute: T,
            ..g
        },
        Grant {
            cost_minutes: 9,
            ..g
        },
        Grant {
            cost_minutes: 0,
            ..g
        },
    ] {
        let r = choose(&w, s, &mut Memory::default(), |_, _| Some(bad)).unwrap();
        assert!(r.offered.is_empty());
    }
    for at in [T.plus_minutes(1), T.plus_days(-7)] {
        w.posts[0].at = at;
        assert!(decide(&w, Policy::Personal).offered.is_empty());
    }
    w.posts[0].at = T;
    w.residents.get_mut(&2).unwrap().real = true;
    assert!(decide(&w, Policy::Personal).offered.is_empty());
    w.residents.get_mut(&1).unwrap().real = true;
    assert!(choose(&w, s, &mut Memory::default(), |_, _| panic!()).is_none());
}

#[test]
fn distinct_accounts_shared_handle_public_and_revoked_post() {
    let mut w = world(87);
    w.posts[0].author = 8;
    w.posts.push(post(102, 8));
    let mut links = BTreeMap::from([
        (11, BTreeSet::from([2, 3, 4])),
        (21, BTreeSet::from([3, 4, 5, 6])),
    ]);
    assert_eq!(links.values().map(|s| s.len()).sum::<usize>(), 7);
    assert_eq!(links.values().flatten().collect::<BTreeSet<_>>().len(), 5);
    // Viewer 7 has a link, not a grant. No subscription crosses apps, even
    // though the legacy stock resident has a global person-level relation.
    for id in [1, 3, 7] {
        w.residents.get_mut(&id).unwrap().following.insert(8);
    }
    let offers = |id: u32, scope: &BTreeMap<u64, BTreeSet<u32>>| {
        let s = Slot {
            reader: id,
            ..slot(Policy::Popular)
        };
        choose(&w, s, &mut Memory::default(), |p, _| {
            let following = scope[&11].contains(&id);
            (p.id == 101 || following).then(|| Grant {
                following,
                ..grant(p)
            })
        })
        .unwrap()
        .offered
    };
    assert_eq!(offers(7, &links), [101]);
    assert_eq!(offers(3, &links), [102]);
    links.get_mut(&11).unwrap().remove(&3);
    assert!(links[&21].contains(&3));
    assert_eq!(offers(3, &links), [101]);
}

#[test]
fn exploration_does_not_equate_hidden_count_to_zero() {
    let mut cases = 0;
    for seed in 1..=200 {
        let mut w = world(seed);
        w.posts.push(post(102, 3));
        if !Rng::keyed(seed, &[0xE808, 1, T.0 as u64]).chance(0.125) {
            continue;
        }
        let chosen = choose(
            &w,
            slot(Policy::FirstAudience),
            &mut Memory::default(),
            |p, _| {
                Some(Grant {
                    account_id: u64::from(p.author),
                    followers_known: (p.id == 101).then_some(0),
                    ..grant(p)
                })
            },
        )
        .unwrap();
        assert_eq!(chosen.recommendation, Some(101));
        cases += 1;
    }
    assert!(cases > 3);
}

#[test]
fn posting_spam_has_no_extra_lottery_tickets() {
    let mut w = world(87);
    w.posts.push(post(102, 3));
    let winner = decide(&w, Policy::Rotate).recommendation.unwrap() == 102;
    for id in 103..220 {
        w.posts.push(post(id, 2));
    }
    assert_eq!(
        winner,
        decide(&w, Policy::Rotate).recommendation.unwrap() == 102
    );
    w.posts.push(post(102, 2));
    assert!(
        choose(&w, slot(Policy::Popular), &mut Memory::default(), |p, _| {
            Some(grant(p))
        })
        .is_none()
    );
}

// 87002 F, resident 25, week 51331: ordinary plans occupied 1680 minutes.
// This is a valid slot with no time, not a duplicate or a second day to spend.
#[test]
fn long_plans_can_overrun_the_day_but_never_grant_tomorrows_budget() {
    let w = willing();
    let mut memory = Memory::default();
    for elapsed in [1440, 1680, 2900] {
        let s = Slot {
            start: T.plus_minutes(elapsed),
            ..slot(Policy::Personal)
        };
        let mut fresh = Memory::default();
        let r = choose(&w, s, &mut fresh, |_, _| {
            panic!("no lookup outside the day")
        })
        .unwrap();
        assert_eq!(r.budget, 0);
        assert!(r.read.is_none() && r.offered.is_empty());
        memory = fresh;
    }
    assert!(choose(&w, slot(Policy::Personal), &mut memory, |_, _| panic!()).is_none());
}
