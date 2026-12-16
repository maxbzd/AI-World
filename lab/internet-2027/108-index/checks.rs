use super::*;
#[path = "fixture.rs"]
mod fixture;
use fixture::{Corpus, Fault};
const VIEWER: Viewer = Viewer::Resident(2);
fn setup() -> (Corpus, Index, Key) {
    let c = Corpus::new(108001, 6);
    let mut idx = Index::enabled(&c.world);
    let key = c.keys()[0];
    assert_eq!(idx.sync(&c).unwrap().retokenized, 6);
    (c, idx, key)
}
fn n(idx: &Index, c: &Corpus, q: &str) -> usize {
    idx.page(c, VIEWER, Some(q), None, 512).unwrap().len()
}
#[test]
fn private_children_have_no_entry_or_token_even_if_the_member_can_open() {
    let (mut c, mut idx, k) = setup();
    let target = c.docs[&k].meta.target.clone();
    c.bump();
    c.docs.get_mut(&k).unwrap().meta.public_context = false;
    assert!(idx.resolve(&c, VIEWER, &target).is_none());
    assert!(idx.page(&c, VIEWER, None, None, 1).is_err());
    c.reads.set(0);
    assert_eq!(idx.sync(&c).unwrap().removed, 1);
    assert_eq!(c.reads.get(), 0);
    assert!(!idx.rows.contains_key(&k));
    assert!(!idx.terms.contains_key(&format!("запис{}", k.id)));
    assert!(idx.terms.contains_key("клуб"));
    c.bump();
    c.docs.get_mut(&k).unwrap().meta.public_context = true;
    assert_eq!(idx.sync(&c).unwrap().retokenized, 1);
    assert!(idx.resolve(&c, VIEWER, &target).is_some());
}
#[test]
fn unlisted_is_not_private_search_and_blocked_viewer_never_gets_fallback() {
    let (mut c, mut idx, k) = setup();
    let target = c.docs[&k].meta.target.clone();
    c.blocked = Some(2);
    assert_eq!(n(&idx, &c, "клуб"), 0);
    assert!(idx.resolve(&c, VIEWER, &target).is_none());
    assert!(idx.resolve(&c, Viewer::Observer, &target).is_some());
    c.blocked = None;
    c.docs.get_mut(&k).unwrap().meta.listed = false;
    assert!(idx.resolve(&c, VIEWER, &target).is_none());
    idx.sync(&c).unwrap();
    assert_eq!(n(&idx, &c, "клуб"), 5);
}
#[test]
fn repeated_title_is_not_identity_and_edits_are_pinned() {
    let (mut c, mut idx, k) = setup();
    let old = c.docs[&k].meta.target.clone();
    let mut other = c.docs[&k].clone();
    let d = c.docs.get_mut(&k).unwrap();
    d.meta.target.version += 1;
    d.body = "Нове СЛОВО".into();
    d.meta.language = Some("uk".into());
    other.meta.target.id = 9;
    other.meta.source_seq = c.bump();
    c.docs.insert(other.meta.target.key(), other);
    idx.sync(&c).unwrap();
    assert_eq!(n(&idx, &c, &format!("КЛУБ {}", k.id)), 2);
    assert_eq!(n(&idx, &c, "нове слово"), 1);
    assert!(idx.resolve(&c, VIEWER, &old).is_none());
    let hit = idx.resolve(&c, VIEWER, &c.docs[&k].meta.target).unwrap();
    assert_eq!(hit.language.as_deref(), Some("uk"));
    c.docs.remove(&k);
    c.bump();
    idx.sync(&c).unwrap();
    assert_eq!(n(&idx, &c, "слово"), 0);
    assert!(!idx.terms.contains_key("слово"));
}
#[test]
fn exact_minute_and_future_sequence_without_a_clock_tick() {
    let (mut c, mut idx, k) = setup();
    let ready = c.revision.get() + 1;
    let m = &mut c.docs.get_mut(&k).unwrap().meta;
    m.source_seq = ready;
    m.published_minute = c.now + 1;
    m.expires_minute = Some(c.now + 2);
    idx.sync(&c).unwrap();
    assert_eq!(idx.rows.len(), 5);
    c.now += 1;
    idx.sync(&c).unwrap();
    assert_eq!(idx.rows.len(), 5);
    c.bump();
    idx.sync(&c).unwrap();
    assert_eq!(idx.rows.len(), 6);
    c.now += 1;
    assert!(idx.page(&c, VIEWER, None, None, 1).is_err());
    idx.sync(&c).unwrap();
    assert_eq!(idx.rows.len(), 5);
}
#[test]
fn same_numeric_post_in_two_apps_is_not_the_same_edition() {
    let (mut c, mut idx, _) = setup();
    let k = c.keys().into_iter().find(|k| k.kind == Kind::Post).unwrap();
    let mut clone = c.docs[&k].clone();
    clone.meta.target.app_id = Some(99);
    clone.body = "Чужой текст".into();
    clone.meta.source_seq = c.bump();
    c.docs.insert(clone.meta.target.key(), clone);
    idx.sync(&c).unwrap();
    assert_eq!(idx.rows.len(), 7);
    let hit = idx
        .page(&c, VIEWER, Some("чужой"), None, 30)
        .unwrap()
        .pop()
        .unwrap();
    assert_eq!(hit.target.id, k.id);
    assert_eq!(hit.target.app_id, Some(99));
    assert!(
        idx.resolve(
            &c,
            VIEWER,
            &Target {
                app_id: None,
                ..hit.target
            }
        )
        .is_none()
    );
}
#[test]
fn failure_is_not_partial_success_and_retry_is_exact() {
    for fault in [
        Fault::Interrupted,
        Fault::Stale,
        Fault::Duplicate,
        Fault::Swapped,
    ] {
        let (mut c, mut idx, k) = setup();
        c.docs.get_mut(&k).unwrap().meta.target.version += 1;
        c.bump();
        c.fault = fault;
        assert!(idx.sync(&c).is_err());
        assert!(idx.rows.is_empty() && idx.terms.is_empty());
        assert!(idx.page(&c, VIEWER, None, None, 1).is_err());
        c.fault = Fault::None;
        assert_eq!(idx.sync(&c).unwrap().retokenized, 6);
        assert_eq!(idx.sync(&c).unwrap(), Work::default());
        let mut fresh = Index::enabled(&c.world);
        fresh.sync(&c).unwrap();
        assert!(idx == fresh);
    }
}
#[test]
fn changed_during_query_or_swapped_at_open_returns_nothing() {
    let (mut c, idx, k) = setup();
    c.fault = Fault::Swapped;
    assert_eq!(n(&idx, &c, "Клуб"), 0);
    assert!(idx.resolve(&c, VIEWER, &c.docs[&k].meta.target).is_none());
    c.fault = Fault::Stale;
    assert!(idx.page(&c, VIEWER, None, None, 512).is_err());
}
#[test]
fn wrong_world_invalid_ids_and_off_are_closed() {
    let (mut c, mut idx, k) = setup();
    let mut target = c.docs[&k].meta.target.clone();
    target.world_id = "copy".into();
    assert!(idx.resolve(&c, VIEWER, &target).is_none());
    c.docs.get_mut(&k).unwrap().meta.target = target;
    idx.sync(&c).unwrap();
    assert_eq!(idx.rows.len(), 5);
    c.docs.get_mut(&k).unwrap().meta.target.world_id = c.world.clone();
    c.docs.get_mut(&k).unwrap().meta.target.version = MAX + 1;
    idx.sync(&c).unwrap();
    assert_eq!(idx.rows.len(), 5);
    c.world = "copy".into();
    assert!(idx.sync(&c).is_err());
    assert!(idx.rows.is_empty());
    let c = Corpus::new(108001, 6);
    idx.sync(&c).unwrap();
    idx.disable();
    assert!(idx.sync(&c).is_err() && idx.rows.is_empty());
    assert!(Index::default().sync(&c).is_err());
}
#[test]
fn query_limits_empty_inputs_and_pagination() {
    let (c, idx, _) = setup();
    assert_eq!(n(&idx, &c, "   ... "), 0);
    for limit in [0, 513] {
        assert!(idx.page(&c, VIEWER, None, None, limit).is_err());
    }
    assert!(
        idx.page(&c, VIEWER, Some(&"а".repeat(257)), None, 1)
            .is_err()
    );
    let all = idx.page(&c, VIEWER, None, None, 20).unwrap();
    let a = idx.page(&c, VIEWER, None, None, 2).unwrap();
    let b = idx
        .page(&c, VIEWER, None, Some(a.last().unwrap().target.key()), 8)
        .unwrap();
    assert_eq!(a.into_iter().chain(b).collect::<Vec<_>>(), all);
}
#[test]
fn every_posting_matches_independent_oracle() {
    let mut c = Corpus::new(108001, 10000);
    let mut idx = Index::enabled(&c.world);
    for pass in 0..4 {
        match pass {
            1 => c.edit(108001),
            2 => c.now += 1,
            3 => {
                for d in c.docs.values_mut() {
                    d.meta.public_context = false;
                }
                c.bump();
            }
            _ => (),
        }
        idx.sync(&c).unwrap();
        let mut expected: BTreeMap<String, BTreeSet<Key>> = BTreeMap::new();
        for (&k, d) in &c.docs {
            let visible = d.visible(c.now, c.revision.get());
            assert_eq!(idx.rows.contains_key(&k), visible);
            if visible {
                let tokens = d.tokens();
                assert!(idx.rows[&k].terms == tokens);
                for t in tokens {
                    expected.entry(t).or_default().insert(k);
                }
            }
        }
        assert!(expected == idx.terms);
    }
}

#[test]
fn guard_personalized_body_is_never_public() {
    let (mut c, idx, k) = setup();
    c.fault = Fault::Personal;
    assert!(idx.resolve(&c, VIEWER, &c.docs[&k].meta.target).is_none());
    assert_eq!(n(&idx, &c, "клуб"), 0);
    assert_eq!(
        idx.page(&c, Viewer::Observer, None, None, 10)
            .unwrap()
            .len(),
        6
    );
}

#[test]
fn guard_public_open_revoked_while_member_can_open() {
    let (mut c, idx, k) = setup();
    c.fault = Fault::Revoked;
    assert!(idx.resolve(&c, VIEWER, &c.docs[&k].meta.target).is_none());
    assert_eq!(n(&idx, &c, "клуб"), 0);
}

#[test]
fn guard_disabled_cannot_even_poll_source() {
    let (mut c, mut idx, _) = setup();
    idx.disable();
    c.fault = Fault::Disabled;
    assert!(idx.sync(&c).is_err());
    assert!(idx.page(&c, VIEWER, None, None, 10).is_err());
}

#[test]
fn guard_ambiguous_inventory_does_not_open_first_copy() {
    let mut c = Corpus::new(108001, 6);
    c.fault = Fault::Duplicate;
    let mut idx = Index::enabled(&c.world);
    assert!(idx.sync(&c).is_err());
    assert_eq!(c.reads.get(), 0);
}

#[test]
fn effective_status_visibility_and_language_refresh_without_a_rename() {
    let (mut c, mut idx, key) = setup();
    let pin = c.docs[&key].meta.target.clone();
    for visibility in [
        Visibility::Followers,
        Visibility::Group,
        Visibility::Private,
    ] {
        c.docs.get_mut(&key).unwrap().meta.visibility = visibility;
        c.bump();
        idx.sync(&c).unwrap();
        assert!(!idx.rows.contains_key(&key));
        assert!(idx.resolve(&c, VIEWER, &pin).is_none());
    }
    c.docs.get_mut(&key).unwrap().meta.visibility = Visibility::Public;
    for status in [
        Status::Draft,
        Status::Paused,
        Status::Closed,
        Status::Deleted,
    ] {
        c.docs.get_mut(&key).unwrap().meta.status = status;
        c.bump();
        idx.sync(&c).unwrap();
        assert!(idx.resolve(&c, VIEWER, &pin).is_none());
    }
    c.docs.get_mut(&key).unwrap().meta.status = Status::Live;
    for language in [None, Some("uk".to_owned()), Some("ru".to_owned())] {
        c.docs.get_mut(&key).unwrap().meta.language = language.clone();
        c.bump();
        assert_eq!(idx.sync(&c).unwrap().retokenized, 1);
        assert_eq!(idx.resolve(&c, VIEWER, &pin).unwrap().language, language);
    }
}

#[test]
fn missing_application_zero_sequence_and_mismatched_key_do_not_open() {
    let (mut c, mut idx, _) = setup();
    let k = c
        .keys()
        .into_iter()
        .find(|k| k.kind == Kind::Comment)
        .unwrap();
    let mut doc = c.docs.remove(&k).unwrap();
    doc.meta.target.app_id = None;
    c.docs.insert(doc.meta.target.key(), doc);
    c.bump();
    c.reads.set(0);
    idx.sync(&c).unwrap();
    assert_eq!(c.reads.get(), 0);
    assert_eq!(idx.rows.len(), 5);
    for d in c.docs.values_mut() {
        d.meta.source_seq = 0;
    }
    idx.sync(&c).unwrap();
    assert_eq!(c.reads.get(), 0);
    assert!(idx.rows.is_empty() && idx.terms.is_empty());
}
