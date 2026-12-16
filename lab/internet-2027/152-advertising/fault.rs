//! Fault injections on an isolated generated copy, never installed in normal R6.
use super::*;
use aiworld_core::payments;
fn denied(s: &mut Sim, cmd: &Command, h: &Admission<'_>, why: &str) {
    let before = (s.world.digest(), s.world.journal_revision);
    let result = s.sponsor(h, cmd).unwrap();
    assert!(!result.accepted && result.event_refs.is_empty());
    assert_eq!(result.reason, why);
    assert_eq!(before, (s.world.digest(), s.world.journal_revision));
}

pub fn before(s: &mut Sim, path: &Path, cmd: &Command, d: &Contract) {
    let o = &d.offer;
    let h = || host(cmd, o, None);
    denied(
        s,
        cmd,
        &Admission {
            active_world: "another",
            ..h()
        },
        "denied",
    );
    denied(
        s,
        cmd,
        &Admission {
            allowed: false,
            ..h()
        },
        "denied",
    );
    denied(
        s,
        cmd,
        &Admission {
            available: false,
            ..h()
        },
        "busy",
    );
    denied(s, cmd, &Admission { grant: None, ..h() }, "private");
    denied(
        s,
        cmd,
        &Admission {
            grant: Some(ad::Grant {
                public: false,
                ..grant(o)
            }),
            ..h()
        },
        "revoked",
    );
    let stale = Command {
        expected_revision: cmd.expected_revision - 1,
        ..cmd.clone()
    };
    denied(s, &stale, &host(&stale, o, None), "stale");
    let bad = Command {
        actor: o.author,
        ..cmd.clone()
    };
    denied(s, &bad, &host(&bad, o, None), "ineligible");
    let rate = s.world.businesses[&d.company].cash_minor + 1;
    let costly = Offer {
        rate_minor: rate,
        ..o.clone()
    };
    let c = Contract {
        offer: costly.clone(),
        budget_minor: rate,
        ..d.clone()
    };
    let too_much = Command {
        action: Action::Book(c),
        ..cmd.clone()
    };
    denied(s, &too_much, &host(&too_much, &costly, None), "funds");
    // Force a storage fault *after* one Hold, before the next.
    let db = Connection::open(path).unwrap();
    db.execute_batch(
        "CREATE TRIGGER stop152 BEFORE INSERT ON events
        WHEN NEW.kind='payment' AND EXISTS(SELECT 1 FROM events WHERE kind='payment')
        BEGIN SELECT RAISE(ABORT,'slot-2'); END;",
    )
    .unwrap();
    let before = (s.world.digest(), s.world.journal_revision);
    assert!(
        s.sponsor(&h(), cmd)
            .unwrap_err()
            .to_string()
            .contains("slot-2")
    );
    db.execute_batch("DROP TRIGGER stop152").unwrap();
    reload(s, path);
    assert_eq!(before, (s.world.digest(), s.world.journal_revision));
}
pub fn booked(s: &mut Sim, mut old: Sim, cmd: &Command, o: &Offer, answer: &Reply) {
    let campaign = answer.event_refs[0];
    denied(&mut old, cmd, &host(cmd, o, None), "stale");
    for _ in 0..10 {
        assert_eq!(s.sponsor(&host(cmd, o, None), cmd).unwrap(), *answer)
    }
    let duplicate = command(s, cmd.actor, "book-twice", cmd.action.clone());
    denied(s, &duplicate, &host(&duplicate, o, None), "already_booked");
    let conflict = command(s, cmd.actor, &cmd.request_id, Action::Close { campaign });
    denied(s, &conflict, &host(&conflict, o, None), "conflict");
    let wrong_owner = command(s, o.author, "close-foreign", Action::Close { campaign });
    denied(s, &wrong_owner, &host(&wrong_owner, o, None), "denied");
    assert!(
        s.world
            .advertising
            .summary(&s.world, "another", cmd.actor, campaign)
            .is_none()
    );
    assert!(
        s.world
            .advertising
            .summary(&s.world, scope(), o.author, campaign)
            .is_none()
    );
    assert!(
        s.world
            .advertising
            .summary(&old.world, scope(), cmd.actor, campaign)
            .is_none()
    );
    // Direct #142 must not be a side door to capture or cancel these slots.
    let bill = s
        .store
        .load_events()
        .unwrap()
        .into_iter()
        .find_map(|(_, e)| {
            if let Event::Payment { record } = e {
                Some(record.command)
            } else {
                None
            }
        })
        .unwrap();
    let try_pay = payments::Command {
        expected_revision: s.world.journal_revision,
        request_id: "other-key".into(),
        kind: payments::Operation::Capture {
            transaction_id: campaign + 1,
        },
        ..bill
    };
    let a = payments::Admission {
        active_world: scope(),
        actor: try_pay.actor,
        terms: &try_pay.terms,
        operation: try_pay.kind,
        available: true,
        allowed: true,
    };
    let result = s.confirm_payment(&a, try_pay.clone()).unwrap();
    assert!(!result.accepted);
    assert_eq!(result.reason, payments::Reason::Denied);
}
pub fn first(s: &mut Sim, cmd: &Command, o: &Offer, seen: &Observation, campaign: i64) {
    let h = || host(cmd, o, Some(seen));
    let private = ad::Grant {
        allowed: false,
        ..grant(o)
    };
    assert!(
        s.world
            .advertising
            .card(&s.world, scope(), campaign, cmd.actor, &private)
            .is_none()
    );
    denied(
        s,
        cmd,
        &Admission {
            grant: Some(private),
            ..h()
        },
        "revoked",
    );
    denied(s, cmd, &host(cmd, o, None), "no_read");
    let fake = Command {
        actor: o.author,
        ..cmd.clone()
    };
    denied(s, &fake, &host(&fake, o, Some(seen)), "wrong_read");
    let lead = command(
        s,
        cmd.actor,
        "early",
        Action::Apply {
            campaign,
            impression: 1,
        },
    );
    denied(s, &lead, &host(&lead, o, None), "no_read");
}
pub fn second(s: &mut Sim, cmd: &Command, o: &Offer, seen: &Observation, campaign: i64) {
    let duplicate = command(s, cmd.actor, "read-again", cmd.action.clone());
    denied(s, &duplicate, &host(&duplicate, o, Some(seen)), "exhausted");
    let mismatched = command(
        s,
        cmd.actor,
        "tamper",
        Action::Apply {
            campaign,
            impression: campaign,
        },
    );
    denied(s, &mismatched, &host(&mismatched, o, None), "wrong_source");
    let skip = command(
        s,
        cmd.actor,
        "no-order",
        Action::Buy {
            campaign,
            application: campaign,
            price_minor: 12345,
        },
    );
    denied(s, &skip, &host(&skip, o, None), "wrong_order");
}
pub fn purchase(s: &mut Sim, cmd: &Command, o: &Offer, campaign: i64, application: i64) {
    let under = command(
        s,
        cmd.actor,
        "discount",
        Action::Buy {
            campaign,
            application,
            price_minor: 1,
        },
    );
    denied(s, &under, &host(&under, o, None), "wrong_order");
}
pub fn paid(s: &mut Sim, cmd: &Command, o: &Offer, campaign: i64) {
    let duplicate = command(s, cmd.actor, "twice", cmd.action.clone());
    denied(s, &duplicate, &host(&duplicate, o, None), "wrong_order");
    assert!(
        s.world
            .advertising
            .pass_receipt("another", cmd.actor, campaign)
            .is_none()
    );
    assert!(
        s.world
            .advertising
            .pass_receipt(scope(), o.author, campaign)
            .is_none()
    );
}
pub fn closed(s: &mut Sim, owner: u32, o: &Offer, campaign: i64) {
    let duplicate = command(s, owner, "close-again", Action::Close { campaign });
    denied(
        s,
        &duplicate,
        &host(&duplicate, o, None),
        "closed_or_foreign",
    );
}
