use super::*;
#[test]
fn role_action_matrix() {
    assert_eq!(matrix(), 222);
}
#[test]
fn thousand_redelivery_and_quiet_hours() {
    storm();
}

fn init() -> (State, Fixture) {
    let mut s = State::default();
    let mut g = Fixture::default();
    for a in [11, 12, 17, 31, 32, 62, 71, 72, 73, 74, 75] {
        send(
            &mut s,
            &mut g,
            a,
            Account,
            a,
            Notifications { enabled: true },
        )
        .unwrap();
    }
    (s, g)
}
#[test]
fn no_delayed_leak_when_an_originally_denied_mention_becomes_visible() {
    let (mut s, mut g) = init();
    // Same acknowledgement to the sender whether or not a recipient can read.
    send(&mut s, &mut g, 11, Post, 102, Mention { account_id: 17 }).unwrap();
    assert!(s.notices(&g, 17, None).is_empty());
    g.readers.insert(17);
    assert!(s.open(&g, Some(17), &link(1, 102)).is_some());
    assert!(
        s.notices(&g, 17, None).is_empty(),
        "late delivery of denied mention"
    );
}
#[test]
fn revoke_prevents_search_notification_and_old_link_without_mutation() {
    let (mut s, mut g) = init();
    send(&mut s, &mut g, 11, Post, 102, Mention { account_id: 12 }).unwrap();
    let notice = s.notices(&g, 12, None);
    assert_eq!(notice.len(), 1);
    assert!(!serde_json::to_string(&notice).unwrap().contains("Материал"));
    assert!(!serde_json::to_string(&notice).unwrap().contains("actor"));
    let ticket = notice[0].ticket;
    assert!(send(&mut s, &mut g, 17, Notice, ticket, Dismiss {}).is_err());
    g.readers.remove(&12);
    assert!(s.notices(&g, 12, None).is_empty());
    assert!(s.search(&g, Some(12), 1, &[102], "материал").is_empty());
    assert!(s.open(&g, Some(12), &link(1, 102)).is_none());
    assert!(send(&mut s, &mut g, 12, Notice, ticket, Dismiss {}).is_err());
}
#[test]
fn exact_story_boundary_and_early_deletion() {
    let (mut s, mut g) = init();
    send(&mut s, &mut g, 31, Post, 104, Mention { account_id: 32 }).unwrap();
    g.minute = 1459;
    assert_eq!(s.notices(&g, 32, None).len(), 1);
    let mut late = g.clone();
    late.minute = 1460;
    assert!(s.notices(&late, 32, None).is_empty());
    assert!(s.open(&late, None, &link(3, 104)).is_none());
    assert!(send(&mut s, &mut g, 32, Post, 104, Delete {}).is_err());
    send(&mut s, &mut g, 31, Post, 104, Delete {}).unwrap();
    assert!(s.notices(&g, 32, None).is_empty() && s.open(&g, None, &link(3, 104)).is_none());
}
#[test]
fn reject_foreign_scopes_even_with_matching_numeric_ids() {
    let (mut s, mut g) = init();
    let foreign = Link {
        world_id: "neighbour".into(),
        ..link(6, 106)
    };
    assert!(s.open(&g, Some(61), &foreign).is_none());
    send(&mut s, &mut g, 61, Group, 6, CreateGroup {}).unwrap();
    for origin in [foreign, link(1, 101), link(7, 106), link(6, 111)] {
        assert!(
            send(
                &mut s,
                &mut g,
                61,
                Post,
                111,
                PublishGroup {
                    group_id: 6,
                    room_id: None,
                    text: None,
                    origin: Some(origin)
                }
            )
            .is_err()
        );
    }
    assert!(send(&mut s, &mut g, 61, Group, 6, Invite { account_id: 71 }).is_err());
    assert!(send(&mut s, &mut g, 61, Group, 6, CreateRoom { room_id: 1 }).is_err());
    assert!(
        send(
            &mut s,
            &mut g,
            61,
            Post,
            111,
            PublishGroup {
                group_id: 6,
                room_id: None,
                text: Some("copy".into()),
                origin: Some(link(6, 106))
            }
        )
        .is_err()
    );
}
#[test]
fn group_link_rechecks_source_for_each_recipient_and_sender() {
    let (mut s, mut g) = init();
    send(&mut s, &mut g, 61, Group, 9, CreateGroup {}).unwrap();
    for guest in [62, 63] {
        send(&mut s, &mut g, 61, Group, 9, Invite { account_id: guest }).unwrap();
        send(&mut s, &mut g, guest, Group, 9, Accept {}).unwrap();
    }
    g.readers.insert(62);
    send(
        &mut s,
        &mut g,
        62,
        Post,
        111,
        PublishGroup {
            group_id: 9,
            room_id: None,
            text: None,
            origin: Some(link(6, 105)),
        },
    )
    .unwrap();
    let p = s.open(&g, Some(61), &link(6, 111)).unwrap();
    assert!(p.text.is_empty());
    assert_eq!(p.origin_post_id, Some(105));
    assert!(s.open(&g, Some(63), &link(6, 111)).is_none());
    g.readers.remove(&62);
    assert!(s.open(&g, Some(61), &link(6, 111)).is_none());
}
#[test]
fn invalidated_invites_cannot_be_replayed_on_repromotion() {
    let (mut s, mut g) = init();
    send(&mut s, &mut g, 71, Group, 8, CreateGroup {}).unwrap();
    send(&mut s, &mut g, 71, Group, 8, Invite { account_id: 72 }).unwrap();
    send(&mut s, &mut g, 72, Group, 8, Accept {}).unwrap();
    send(&mut s, &mut g, 71, Group, 8, GrantAdmin { account_id: 72 }).unwrap();
    send(&mut s, &mut g, 72, Group, 8, Invite { account_id: 73 }).unwrap();
    assert_eq!(s.notices(&g, 73, None).len(), 1);
    send(&mut s, &mut g, 71, Group, 8, RevokeAdmin { account_id: 72 }).unwrap();
    send(&mut s, &mut g, 71, Group, 8, GrantAdmin { account_id: 72 }).unwrap();
    assert!(s.notices(&g, 73, None).is_empty());
    assert!(send(&mut s, &mut g, 73, Group, 8, Accept {}).is_err());
    send(&mut s, &mut g, 72, Group, 8, Invite { account_id: 73 }).unwrap();
    send(&mut s, &mut g, 73, Group, 8, Decline {}).unwrap();
    assert!(s.notices(&g, 73, None).is_empty());
    send(&mut s, &mut g, 72, Group, 8, Invite { account_id: 73 }).unwrap();
    s.block(72, 73);
    assert!(send(&mut s, &mut g, 73, Group, 8, Accept {}).is_err());
    send(&mut s, &mut g, 71, Group, 8, Invite { account_id: 74 }).unwrap();
    send(&mut s, &mut g, 71, Group, 8, Transfer { account_id: 72 }).unwrap();
    assert!(s.notices(&g, 74, None).is_empty());
    assert!(send(&mut s, &mut g, 74, Group, 8, Accept {}).is_err());
    assert!(send(&mut s, &mut g, 71, Group, 8, Invite { account_id: 75 }).is_err());
    send(&mut s, &mut g, 72, Group, 8, Dissolve {}).unwrap();
    assert!(send(&mut s, &mut g, 72, Group, 8, CreateGroup {}).is_err());
}
#[test]
fn confirmed_event_validates_intent_revision_and_derived_fields() {
    let (mut s, g) = init();
    let r = Request {
        request_id: "case".into(),
        world_id: "rehearsal".into(),
        expected_revision: g.seq,
        actor_account_id: 71,
        target_kind: Group,
        target_id: 1,
        command: CreateGroup {},
    };
    let q = s.prepare(&g, 71, &r).unwrap();
    for field in 0..11 {
        let mut e = q.clone();
        match field {
            0 => e.app_id = 1,
            1 => e.at_minute -= 1,
            2 => e.event_id += 1,
            3 => e.principal = 72,
            4 => e.request.world_id = "other".into(),
            5 => e.request.target_id = 0,
            6 => e.request.target_id = 1 << 53,
            7 => e.request.expected_revision += 1,
            8 => e.request.target_kind = Post,
            9 => e.request.actor_account_id = 72,
            _ => e.request.request_id = "".into(),
        }
        assert!(s.apply(&g, &e).is_err());
        assert_eq!(s.prepare(&g, 71, &r), Ok(q.clone()));
    }
    s.apply(&g, &q).unwrap();
    assert!(s.apply(&g, &q).is_err());
}
#[test]
fn mute_retract_and_duplicate_after_reenable() {
    let (mut s, mut g) = init();
    let p = Pulse {
        event_id: g.seq + 1,
        at_minute: g.minute,
        actor_account_id: 12,
        target_account_id: 11,
        post_id: 101,
        kind: NoticeKind::Like,
    };
    s.notify(p);
    g.seq += 1;
    s.notify(p);
    assert_eq!(s.notices(&g, 11, None)[0].count, 1);
    s.retract(p.event_id);
    s.notify(p);
    assert!(s.notices(&g, 11, None).is_empty());
    send(
        &mut s,
        &mut g,
        11,
        Account,
        11,
        Notifications { enabled: false },
    )
    .unwrap();
    let e = Pulse {
        event_id: g.seq + 1,
        ..p
    };
    s.notify(e);
    g.seq += 1;
    send(
        &mut s,
        &mut g,
        11,
        Account,
        11,
        Notifications { enabled: true },
    )
    .unwrap();
    s.notify(e);
    assert!(s.notices(&g, 11, None).is_empty());
}

#[test]
fn renaming_request_and_host_together_cannot_relabel_the_inbox() {
    let (mut s, mut g) = init();
    send(&mut s, &mut g, 11, Post, 102, Mention { account_id: 12 }).unwrap();
    assert_eq!(s.notices(&g, 12, None).len(), 1);
    g.world = "unrelated";
    assert!(s.notices(&g, 12, None).is_empty());
    let l = Link {
        world_id: g.world.into(),
        ..link(1, 102)
    };
    assert!(s.open(&g, Some(12), &l).is_none());
    assert!(send(&mut s, &mut g, 12, Post, 102, Hide {}).is_err());
}

#[test]
fn dismissed_ticket_cannot_ack_a_newer_arrival() {
    let (mut s, mut g) = init();
    let p = Pulse {
        event_id: g.seq + 1,
        actor_account_id: 13,
        target_account_id: 11,
        post_id: 101,
        kind: NoticeKind::Comment,
        at_minute: g.minute,
    };
    s.notify(p);
    g.seq += 1;
    let t = s.notices(&g, 11, None)[0].ticket;
    s.notify(Pulse {
        event_id: g.seq + 1,
        actor_account_id: 14,
        ..p
    });
    g.seq += 1;
    assert!(send(&mut s, &mut g, 11, Notice, t, Dismiss {}).is_err());
    assert_eq!(s.notices(&g, 11, None)[0].count, 2);
    g.blocked.insert((11, 14));
    assert_eq!(s.notices(&g, 11, None)[0].count, 1);
    assert_eq!(s.notices(&g, 11, None)[0].ticket, t);
}
