use super::*;

#[test]
fn fixture_contract() {
    let mut l = Lab::default();
    let open = l.public(101);
    assert_eq!(l.book.followers.len(), 7);
    assert_eq!(
        l.book
            .followers
            .iter()
            .map(|(a, _)| a % 10)
            .collect::<BTreeSet<_>>()
            .len(),
        5
    );
    let mut q = l.req(13, Like, 101, "");
    let old = q.clone();
    assert_eq!(l.add(q.clone()), Ok(1));
    assert_eq!(l.idx.receipt_id(&q.request_id), Some(1));
    assert_eq!(l.add(old), Err("request_conflict"));
    q.request_id = "concurrent".into();
    assert_eq!(l.add(q), Err("stale_revision"));
    assert_eq!(l.add(l.req(13, Like, 101, "")), Err("already_active"));
    l.do_it(13, Unlike, 101, "");
    assert_eq!(l.public(101), open);
    l.do_it(13, Like, 101, "");
    let p = l.do_it(12, Comment, 101, "Привет");
    let a = l.do_it(14, Reply, p, "Ответ");
    assert_eq!(l.public(101).comments[1].parent_id, Some(p));
    assert_eq!(l.add(l.req(13, Delete, p, "")), Err("unavailable"));
    l.do_it(12, Delete, p, "");
    let x = l.public(101);
    assert_eq!(x.counts.comments, 1);
    assert_eq!(x.comments[0].event_id, a);
    assert!(x.comments[0].parent_missing);
    assert!(x.comments[0].parent_id.is_none());
    assert!(!serde_json::to_string(&x).unwrap().contains("Привет"));
    assert_eq!(
        l.add(l.req(14, Reply, p, "ответ удалённому")),
        Err("unavailable")
    );
    assert_eq!(l.replay().thread(&l.book, None, 101, NOW, 0, 17), Some(x));
}
#[test]
fn private_links_never_grant_access() {
    let mut l = Lab::default();
    let before = l.public(101);
    for p in [101, 102] {
        let mut q = l.req(12, Share, p, "");
        q.payload.recipient_account_id = Some(17);
        l.add(q).unwrap();
    }
    l.do_it(13, Save, 101, "");
    assert_eq!(l.public(101), before);
    assert!(l.idx.private(&l.book, 2, 17, NOW, 0, 10).is_none());
    let sent = l.idx.private(&l.book, 2, 12, NOW, 0, 10).unwrap();
    assert_eq!(sent.items.len(), 2);
    let get = |l: &Lab| l.idx.private(&l.book, 7, 17, NOW, 0, 10).unwrap().items;
    assert_eq!(get(&l).len(), 1);
    assert_eq!(get(&l)[0].target_id, 101);
    l.book.followers.insert((17, 11));
    assert_eq!(get(&l).len(), 2);
    l.book.followers.remove(&(17, 11));
    assert_eq!(get(&l).len(), 1);
    l.book.blocked.insert((11, 17));
    assert!(get(&l).is_empty());
    l.do_it(13, Unsave, 101, "");
    assert!(
        l.idx
            .private(&l.book, 3, 13, NOW, 0, 10)
            .unwrap()
            .items
            .is_empty()
    );
}
#[test]
fn share_recipient_telegram_and_discord_are_distinct() {
    let mut l = Lab::default();
    let mut q = l.req(62, Share, 104, "");
    assert_eq!(l.add(q.clone()), Err("bad_address"));
    q.payload.recipient_account_id = Some(73);
    assert_eq!(l.add(q.clone()), Err("bad_address"));
    q.payload.recipient_account_id = Some(63);
    l.add(q).unwrap();
    assert_eq!(l.public(104).counts, Counts::default());
    assert_eq!(
        l.idx
            .private(&l.book, 3, 63, NOW, 0, 10)
            .unwrap()
            .items
            .len(),
        1
    );
    let msg = l.do_it(72, Comment, 105, "Только участники");
    assert_eq!(
        l.add(l.req(75, Reply, msg, "после приглашения")),
        Err("unavailable")
    );
    assert!(l.idx.thread(&l.book, None, 105, NOW, 0, 10).is_none());
    assert_eq!(
        l.idx
            .thread(&l.book, Some(73), 105, NOW, 0, 10)
            .unwrap()
            .counts
            .comments,
        1
    );
    l.book.room.remove(&73);
    assert!(l.idx.thread(&l.book, Some(73), 105, NOW, 0, 10).is_none());
    assert_eq!(l.add(l.req(72, Repost, 105, "")), Err("not_public"));
}
#[test]
fn reposts_point_only_at_posts() {
    let mut l = Lab::default();
    let x = l.do_it(13, Repost, 101, "");
    let mut cycle = l.req(14, Repost, x, "");
    cycle.target_kind = Target::Reaction;
    assert_eq!(l.add(cycle), Err("wrong_target"));
    assert_eq!(l.add(l.req(14, Repost, x, "")), Err("unavailable"));
    assert_eq!(l.add(l.req(13, Repost, 101, "")), Err("already_active"));
    l.do_it(13, UndoRepost, 101, "");
    assert_eq!(l.public(101).counts.reposts, 0);
    l.do_it(13, Repost, 101, "");
    assert_eq!(l.public(101).counts.reposts, 1);
}
#[test]
fn quotes_are_not_copies() {
    let mut l = Lab::default();
    let q = l.do_it(13, Quote, 101, "Цитата");
    l.do_it(14, Comment, 111, "Ответ к цитате");
    let mut copied = l.req(23, Copy, 101, "Отдельная запись");
    copied.payload.source_account_id = Some(14);
    assert_eq!(l.add(copied.clone()), Err("forbidden"));
    copied.payload.source_account_id = Some(13);
    l.add(copied).unwrap();
    let parent = l.do_it(24, Comment, 112, "Первый ответ");
    l.do_it(23, Reply, parent, "Продолжение");
    assert_eq!(l.public(101).counts.comments, 0);
    assert_eq!(l.public(101).counts.copies, 1);
    assert_eq!(l.public(111).counts.comments, 1);
    assert_eq!(l.public(112).counts.comments, 2);
    assert_eq!(l.public(112).account.service_key, "threads");
    assert_eq!(l.public(111).account.service_key, "x");
    assert_eq!(
        l.add(l.req(23, Quote, 112, "ещё")),
        Err("unsupported_format")
    );
    l.do_it(13, Delete, q, "");
    assert!(l.idx.thread(&l.book, None, 111, NOW, 0, 10).is_none());
    assert_eq!(l.public(112).counts.comments, 2);
}
#[test]
fn bounded_origins_and_tamper() {
    let mut l = Lab::default();
    let mut p = 101;
    for i in 0..8 {
        l.do_it(13, Quote, p, "вложенная цитата");
        p = 111 + i;
    }
    assert_eq!(l.add(l.req(13, Quote, p, "лишняя")), Err("origin_limit"));
    let mut cycle = l.events[0].clone();
    cycle.new_post_id = Some(101);
    assert_eq!(
        Index::default().apply(&Book::default(), context(0, 3), &cycle),
        Err("invalid_event")
    );
    l.book.entries.get_mut(&101).unwrap().visibility = Visibility::Followers;
    assert!(l.idx.material(&l.book, Some(13), p as u32, NOW).is_none());
}
#[test]
fn blocked_author_and_parent() {
    let mut l = Lab::default();
    let parent = l.do_it(12, Comment, 101, "Невидимый");
    l.do_it(14, Reply, parent, "Видимый");
    l.do_it(12, Like, 101, "");
    l.book.blocked.insert((12, 13));
    let view = l.idx.thread(&l.book, Some(13), 101, NOW, 0, 10).unwrap();
    assert_eq!((view.counts.comments, view.counts.likes), (1, 0));
    assert!(view.comments[0].parent_missing);
    assert_eq!(l.add(l.req(13, Reply, parent, "ответ")), Err("unavailable"));
    l.book.blocked.insert((11, 13));
    assert!(l.idx.thread(&l.book, Some(13), 101, NOW, 0, 10).is_none());
    assert_eq!(l.add(l.req(13, Like, 101, "")), Err("unavailable"));
}
#[test]
fn revoke_blocks_republication_and_private_delivery() {
    let mut l = Lab::default();
    l.do_it(13, Quote, 101, "Ссылка");
    let mut cp = l.req(23, Copy, 101, "Своя публикация");
    cp.payload.source_account_id = Some(13);
    l.add(cp).unwrap();
    let mut f = l.req(13, Share, 101, "");
    f.payload.recipient_account_id = Some(14);
    l.add(f).unwrap();
    l.book.blocked.insert((11, 13));
    assert!(l.idx.thread(&l.book, None, 111, NOW, 0, 10).is_none());
    assert!(l.idx.thread(&l.book, None, 112, NOW, 0, 10).is_none());
    assert_eq!(l.public(101).counts.quotes, 0);
    assert!(
        l.idx
            .private(&l.book, 4, 14, NOW, 0, 10)
            .unwrap()
            .items
            .is_empty()
    );
}
#[test]
fn expired_and_future_posts_are_unavailable() {
    let mut l = Lab::default();
    l.do_it(33, Like, 107, "");
    assert_eq!(l.public(107).counts.likes, 1);
    assert!(l.idx.thread(&l.book, None, 107, NOW + 1, 0, 10).is_none());
    assert_eq!(
        l.idx
            .thread(&l.book, None, 107, NOW - 1, 0, 10)
            .unwrap()
            .counts
            .likes,
        0
    );
    assert!(l.idx.thread(&l.book, None, 107, 8099, 0, 10).is_none());
    assert_eq!(l.add(l.req(23, Like, 107, "")), Err("wrong_service"));
}
#[test]
fn named_totals_match_events_and_tabs() {
    let mut l = Lab::default();
    for i in 11..=17 {
        for kind in [Like, Comment, Repost, Quote, Save] {
            l.do_it(
                i,
                kind,
                101,
                if matches!(kind, Comment | Quote) {
                    "Текст"
                } else {
                    ""
                },
            );
        }
    }
    l.do_it(14, Unlike, 101, "");
    l.do_it(17, UndoRepost, 101, "");
    l.book.blocked.insert((13, 14));
    for who in [None, Some(13), Some(17)] {
        for (k, tab) in [
            (Like, Tab::Likes),
            (Comment, Tab::Comments),
            (Repost, Tab::Reposts),
            (Quote, Tab::Quotes),
        ] {
            let mut ids = vec![];
            let mut after = 0;
            loop {
                let (counts, page) = l.idx.page(&l.book, who, 101, NOW, tab, after, 2).unwrap();
                ids.extend(page.items.iter().map(|a| a.event_id));
                if let Some(cursor) = page.next {
                    after = cursor;
                    continue;
                }
                let n = match k {
                    Like => counts.likes,
                    Comment => counts.comments,
                    Repost => counts.reposts,
                    _ => counts.quotes,
                };
                assert_eq!(ids.len(), n);
                break;
            }
            let expected = l
                .events
                .iter()
                .filter(|e| {
                    e.request.kind == k
                        && l.book.profile(who, e.request.actor_account_id).is_some()
                        && !l.events.iter().any(|x| x.remove_id == Some(e.event_id))
                })
                .map(|e| e.event_id)
                .collect::<Vec<_>>();
            assert_eq!(ids, expected);
        }
    }
}
#[test]
fn depth_and_pagination() {
    let mut l = Lab::default();
    let mut p = l.do_it(12, Comment, 101, "Начало");
    for _ in 0..MAX_DEPTH {
        p = l.do_it(13, Reply, p, "Ответ")
    }
    assert_eq!(l.add(l.req(14, Reply, p, "Лишний")), Err("depth_limit"));
    let l = long(513);
    assert_eq!(
        l.idx
            .thread(&l.book, None, 110, NOW, 0, usize::MAX)
            .unwrap()
            .comments
            .len(),
        PAGE
    );
    assert_eq!(
        l.idx
            .thread(&l.book, None, 110, NOW, 0, 0)
            .unwrap()
            .comments
            .len(),
        1
    );
    let mut cursor = 0;
    let mut ids = vec![];
    loop {
        let t = l.idx.thread(&l.book, None, 110, NOW, cursor, 17).unwrap();
        ids.extend(t.comments.iter().map(|c| c.event_id));
        if let Some(i) = t.next {
            cursor = i
        } else {
            break;
        }
    }
    assert_eq!(ids, (1..=513).collect::<Vec<_>>());
}
#[test]
fn only_verified_commands() {
    let mut l = Lab::default();
    let mut q = l.req(12, Like, 101, "");
    q.world_id = "other".into();
    assert_eq!(l.add(q), Err("invalid_scope"));
    assert_eq!(l.add(l.req(12, Comment, 101, " ")), Err("bad_text"));
    assert_eq!(
        l.add(l.req(12, Comment, 101, &"я".repeat(1001))),
        Err("bad_text")
    );
    assert_eq!(l.add(l.req(12, Follow, 11, "")), Err("delegate_81"));
    assert_eq!(l.add(l.req(12, Like, MAX_ID + 1, "")), Err("forbidden"));
    assert_eq!(l.add(l.req(12, Like, 0, "")), Err("forbidden"));
    assert_eq!(l.add(l.req(12, Like, 101, "мусор")), Err("bad_text"));
    let x = l.public(106);
    assert_eq!(x.post.estimated_comments, Some(14));
    assert_eq!(x.counts, Counts::default());
    let r = l.req(12, Like, 101, "");
    let mut v = serde_json::to_value(r).unwrap();
    v["visible"] = json!(true);
    assert!(serde_json::from_value::<Request>(v).is_err());
}

#[test]
fn do_not_pass_personal_links_to_company_successor() {
    let mut l = Lab::default();
    l.book.organizations.insert(16);
    assert_eq!(l.add(l.req(16, Save, 101, "")), Err("personal_only"));
    let mut q = l.req(13, Share, 101, "");
    q.payload.recipient_account_id = Some(16);
    assert_eq!(l.add(q), Err("bad_address"));
    assert!(l.idx.private(&l.book, 6, 16, NOW, 0, 10).is_none());
}
#[test]
fn revision_cannot_go_back_or_reuse_event_position() {
    let mut l = Lab::default();
    l.do_it(13, Like, 101, "");
    let mut q = l.req(14, Like, 101, "");
    q.expected_revision = 0;
    assert_eq!(
        l.idx.prepare(&l.book, context(0, 4), &q),
        Err("stale_revision")
    );
    assert_eq!(l.public(101).counts.likes, 1);
}
