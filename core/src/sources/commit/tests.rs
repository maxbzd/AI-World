use super::*;
use crate::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
};
use std::{
    path::{Path, PathBuf},
    sync::atomic::{AtomicU32, Ordering},
};

const WORLD: &str = "lab-112";
const TEXT: &str = "Игра: мастерская делится списком свободных мест.";
static NEXT: AtomicU32 = AtomicU32::new(0);

struct Dir(PathBuf);
impl Drop for Dir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn create() -> (Dir, Sim) {
    let path = std::env::temp_dir().join(format!(
        "sources112-{}-{}",
        std::process::id(),
        NEXT.fetch_add(1, Ordering::Relaxed)
    ));
    std::fs::create_dir(&path).unwrap();
    let sim = Sim::create(&path.join("w.db"), pack(), 112001, 32, brain()).unwrap();
    (Dir(path), sim)
}

fn host(actor: u32) -> Admission<'static> {
    Admission {
        viewer: Access {
            active_world: WORLD,
            actor,
            public: &|_| true,
        },
        approves: &|_| true,
        free_minutes: 30,
    }
}

fn publish(s: &mut Sim, actor: u32, text: &str) -> Reference {
    let a = s
        .act_now(
            actor,
            "Публичная заметка",
            vec![Primitive::Post {
                text: text.into(),
                topic: "кружок".into(),
            }],
            s.world.now,
        )
        .unwrap();
    assert!(a[0].ok, "{:?}", a[0].note);
    s.own_publication(WORLD, actor, s.world.post_count).unwrap()
}

fn command(s: &Sim, actor: u32, target: &Reference, payload: Operation) -> Command {
    let rev = s.world.sources.revision();
    Command {
        world_id: WORLD.into(),
        request_id: format!("q:{rev}"),
        expected_revision: rev,
        expected_minute: s.world.now.0,
        actor,
        target: target.clone(),
        payload,
    }
}
fn send(s: &mut Sim, actor: u32, target: &Reference, payload: Operation) -> ResultInfo {
    let c = command(s, actor, target, payload);
    let result = s.confirm_source(&host(actor), c.clone()).unwrap();
    assert_eq!(s.confirm_source(&host(actor), c).unwrap(), result);
    result
}
fn release(s: &mut Sim, actor: u32, text: &str, origin: Origin) -> Reference {
    let p = publish(s, actor, text);
    assert!(send(s, actor, &p, Operation::Attribute { origin }).accepted);
    p
}
fn primary(s: &mut Sim) -> Reference {
    release(
        s,
        1,
        TEXT,
        Origin::Primary {
            subject: 20,
            supports: true,
        },
    )
}
fn read(s: &mut Sim, actor: u32, p: &Reference) {
    let result = send(s, actor, p, Operation::Read);
    assert!(result.accepted, "{result:?}");
    assert_eq!(result.cost_minutes, 2);
    s.run_until(s.world.now.plus_minutes(2)).unwrap();
}

#[test]
fn one_chain_one_vote_no_implicit_read() {
    let (_d, mut s) = create();
    let root = primary(&mut s);
    let mut p = root.clone();
    let before = s.world.digest();
    for _ in 0..8 {
        assert_eq!(s.source_path(&host(14).viewer, &root).unwrap().len(), 1);
    }
    assert_eq!(s.world.digest(), before);
    for actor in 2..=11 {
        read(&mut s, actor, &p);
        let origin = if actor % 2 == 0 {
            Origin::Quote { parent: p }
        } else {
            Origin::Retelling { parent: p }
        };
        p = release(&mut s, actor, TEXT, origin);
        read(&mut s, 14, &p);
        let op = s.source_opinion(&host(14).viewer, &root).unwrap();
        assert_eq!((op.for_count, op.index), (1, Some(66)));
    }
    assert_eq!(s.source_path(&host(14).viewer, &p).unwrap().len(), 11);
    assert_eq!(
        s.source_opinion(&host(15).viewer, &root).unwrap().index,
        None
    );
    assert_eq!(
        send(&mut s, 15, &root, Operation::Decide).reason,
        Reason::Unavailable
    );
}

#[test]
fn old_copy_after_correction_is_not_a_new_revision() {
    let (_d, mut s) = create();
    let root = primary(&mut s);
    let corr = release(
        &mut s,
        1,
        "Поправка: мест нет.",
        Origin::Correction {
            parent: root.clone(),
            supports: false,
        },
    );
    read(&mut s, 2, &root);
    let copy = release(
        &mut s,
        2,
        TEXT,
        Origin::Retelling {
            parent: root.clone(),
        },
    );
    read(&mut s, 14, &root);
    read(&mut s, 15, &corr);
    read(&mut s, 15, &copy);
    let before = s.world.residents[&20].followers;
    assert_eq!(
        s.source_opinion(&host(14).viewer, &root).unwrap().choice,
        Choice::Follow
    );
    assert_eq!(
        s.source_opinion(&host(15).viewer, &root).unwrap().choice,
        Choice::Decline
    );
    assert_eq!(
        send(&mut s, 14, &root, Operation::Decide).followed,
        Some(20)
    );
    assert_eq!(send(&mut s, 15, &root, Operation::Decide).followed, None);
    assert_eq!(s.world.residents[&20].followers, before + 1);
    assert_eq!(
        send(&mut s, 14, &root, Operation::Decide).reason,
        Reason::NoChange
    );
    assert_eq!(s.world.residents[&20].followers, before + 1);
}

#[test]
fn witnesses_can_disagree_and_the_same_text_is_not_identity() {
    let (_d, mut s) = create();
    let root = primary(&mut s);
    let oppose = release(
        &mut s,
        2,
        "У меня другие сведения",
        Origin::Witness {
            claim: root.clone(),
            supports: false,
        },
    );
    let support = release(
        &mut s,
        3,
        TEXT,
        Origin::Witness {
            claim: root.clone(),
            supports: true,
        },
    );
    read(&mut s, 14, &root);
    read(&mut s, 14, &oppose);
    let op = s.source_opinion(&host(14).viewer, &root).unwrap();
    assert_eq!((op.index, op.choice), (Some(50), Choice::Verify));
    read(&mut s, 14, &support);
    let op = s.source_opinion(&host(14).viewer, &root).unwrap();
    assert_eq!((op.for_count, op.against_count, op.index), (2, 1, Some(60)));
    let repeat = publish(&mut s, 2, TEXT);
    assert!(
        !send(
            &mut s,
            2,
            &repeat,
            Operation::Attribute {
                origin: Origin::Witness {
                    claim: root,
                    supports: true
                }
            }
        )
        .accepted
    );
}

#[test]
fn private_ancestor_blocks_public_descendant_and_pending_choice() {
    let (_d, mut s) = create();
    let root = primary(&mut s);
    read(&mut s, 2, &root);
    let q = release(
        &mut s,
        2,
        TEXT,
        Origin::Quote {
            parent: root.clone(),
        },
    );
    read(&mut s, 3, &q);
    let p = release(
        &mut s,
        3,
        "Пересказ",
        Origin::Retelling { parent: q.clone() },
    );
    read(&mut s, 14, &p);
    let mut denied = host(14);
    let closed = |r: &Reference| r.id != q.id;
    denied.viewer.public = &closed;
    let before = s.world.digest();
    assert_eq!(s.source_path(&denied.viewer, &p), Err(Reason::Denied));
    assert_eq!(s.source_opinion(&denied.viewer, &root), Err(Reason::Denied));
    for (target, op) in [(&q, Operation::Read), (&root, Operation::Decide)] {
        let c = command(&s, 14, target, op);
        assert_eq!(s.confirm_source(&denied, c).unwrap().reason, Reason::Denied);
    }
    assert_eq!(s.world.digest(), before);
    assert!(
        !serde_json::to_string(&s.source_path(&host(14).viewer, &p).unwrap())
            .unwrap()
            .contains(TEXT)
    );
}

#[test]
fn wrong_world_actor_revision_time_and_version_refused() {
    let (_d, mut s) = create();
    let root = primary(&mut s);
    let ok = command(&s, 14, &root, Operation::Read);
    let before = s.world.digest();
    for i in 0..10 {
        let mut c = ok.clone();
        match i {
            0 => c.actor = 1,
            1 => c.target.id += 1,
            2 => c.target.author += 1,
            3 => c.target.version += 1,
            4 => c.expected_revision -= 1,
            5 => c.expected_minute += 1,
            6 => c.target.at_minute += 1,
            7 => c.target.world_id = "foreign".into(),
            8 => c.world_id = "foreign".into(),
            _ => c.target.source_seq -= 1,
        }
        assert!(!s.confirm_source(&host(14), c).unwrap().accepted);
    }
    assert_eq!(s.world.digest(), before);
}

#[test]
fn no_quotation_without_matching_body_or_correction_by_stranger() {
    let (_d, mut s) = create();
    let root = primary(&mut s);
    read(&mut s, 2, &root);
    let p = publish(&mut s, 2, "Не то содержание");
    for origin in [
        Origin::Quote {
            parent: root.clone(),
        },
        Origin::Correction {
            parent: root,
            supports: false,
        },
    ] {
        assert_eq!(
            send(&mut s, 2, &p, Operation::Attribute { origin }).reason,
            Reason::Invalid
        )
    }
}

#[test]
fn explicit_admission_and_slot_required_even_on_parallel_handles() {
    let (d, mut s) = create();
    let root = primary(&mut s);
    let c = command(&s, 14, &root, Operation::Read);
    let mut other = Sim::open_saved(&d.0.join("w.db"), pack(), brain()).unwrap();
    assert_eq!(
        s.confirm_source(
            &Admission {
                approves: &|_| false,
                ..host(14)
            },
            c.clone()
        )
        .unwrap()
        .reason,
        Reason::Denied
    );
    assert_eq!(
        s.confirm_source(
            &Admission {
                free_minutes: 1,
                ..host(14)
            },
            c.clone()
        )
        .unwrap()
        .reason,
        Reason::Busy
    );
    let result = s.confirm_source(&host(14), c.clone()).unwrap();
    assert!(result.accepted);
    assert_eq!(
        other.confirm_source(&host(14), c.clone()).unwrap().reason,
        Reason::Stale
    );
    assert_eq!(
        other.source_path(&host(14).viewer, &root),
        Err(Reason::Stale)
    );
    assert_eq!(
        send(&mut s, 14, &root, Operation::Decide).reason,
        Reason::Busy
    );
    assert_eq!(
        s.confirm_source(
            &host(14),
            Command {
                payload: Operation::Decide,
                ..c
            }
        )
        .unwrap()
        .reason,
        Reason::Conflict
    );
}

#[test]
fn rollback_before_commit_then_retry_after_lost_response_and_restart() {
    let (d, mut s) = create();
    let root = primary(&mut s);
    read(&mut s, 14, &root);
    let c = command(&s, 14, &root, Operation::Decide);
    let before = s.world.digest();
    assert!(
        s.confirm_source_at(&host(14), c.clone(), |_| anyhow::bail!("interruption"))
            .is_err()
    );
    assert_eq!(before, s.world.digest());
    assert_eq!(
        before,
        Sim::open_saved(&d.0.join("w.db"), pack(), brain())
            .unwrap()
            .world
            .digest()
    );
    let reply = s.confirm_source(&host(14), c.clone()).unwrap();
    let after = s.world.digest();
    drop(s);
    let mut resumed = Sim::open_saved(&d.0.join("w.db"), pack(), brain()).unwrap();
    assert_eq!(resumed.confirm_source(&host(14), c).unwrap(), reply);
    assert_eq!(reply.followed, Some(20));
    assert_eq!(resumed.world.digest(), after);
    assert!(resumed.world.residents[&14].following.contains(&20));
}

#[test]
fn future_post_and_unattributed_publication_do_not_leak() {
    let (_d, mut s) = create();
    let future = s.world.now.plus_minutes(30);
    s.act_now(
        1,
        "В будущем",
        vec![Primitive::Post {
            text: TEXT.into(),
            topic: "сад".into(),
        }],
        future,
    )
    .unwrap();
    let id = s.world.post_count;
    assert_eq!(s.own_publication(WORLD, 1, id), Err(Reason::Unavailable));
    s.run_until(future).unwrap();
    let target = s.own_publication(WORLD, 1, id).unwrap();
    assert_eq!(
        send(&mut s, 14, &target, Operation::Read).reason,
        Reason::Denied
    );
}

#[test]
fn substituted_recipient_rejected_by_saved_replay() {
    let (d, mut s) = create();
    let root = primary(&mut s);
    read(&mut s, 14, &root);
    assert_eq!(
        send(&mut s, 14, &root, Operation::Decide).followed,
        Some(20)
    );
    let db = s.store.sources_db();
    db.execute("UPDATE events SET payload=json_set(payload,'$.actions[0].effects[0][1].target',21) WHERE seq=(SELECT MAX(seq) FROM events)",[]).unwrap();
    drop(s);
    assert!(Sim::open_saved(&d.0.join("w.db"), pack(), brain()).is_err());
}

#[test]
fn late_delivery_cannot_authorize_a_previous_quote_or_an_independent_witness() {
    let (_d, mut s) = create();
    let root = primary(&mut s);
    let old = publish(&mut s, 2, TEXT);
    let quote = Operation::Attribute {
        origin: Origin::Quote {
            parent: root.clone(),
        },
    };
    assert_eq!(send(&mut s, 2, &old, quote.clone()).reason, Reason::Invalid);
    read(&mut s, 2, &root);
    assert_eq!(send(&mut s, 2, &old, quote.clone()).reason, Reason::Invalid);
    let literal = publish(&mut s, 2, TEXT);
    let witness = Operation::Attribute {
        origin: Origin::Witness {
            claim: root,
            supports: true,
        },
    };
    assert_eq!(send(&mut s, 2, &literal, witness).reason, Reason::Invalid);
    assert!(send(&mut s, 2, &literal, quote).accepted);
}

#[test]
fn fresh_id_does_not_charge_for_declining_the_same_delivery_again() {
    let (_d, mut s) = create();
    let p = release(
        &mut s,
        1,
        TEXT,
        Origin::Primary {
            subject: 20,
            supports: false,
        },
    );
    read(&mut s, 3, &p);
    let first = send(&mut s, 3, &p, Operation::Decide);
    assert!(first.accepted);
    s.run_until(s.world.now.plus_minutes(2)).unwrap();
    let before = s.world.digest();
    let again = send(&mut s, 3, &p, Operation::Decide);
    assert_eq!((again.reason, again.cost_minutes), (Reason::NoChange, 0));
    assert_eq!(before, s.world.digest());
}

#[test]
fn an_ordinary_intent_equal_to_the_display_label_is_not_a_receipt() {
    let (d, mut s) = create();
    let next = s.world.sources.revision() + 1;
    s.act_now(
        1,
        LABEL,
        vec![Primitive::Post {
            text: TEXT.into(),
            topic: "кружок".into(),
        }],
        s.world.now,
    )
    .unwrap();
    assert_eq!(s.world.sources.revision(), next);
    assert_eq!(s.world.sources.count(), 0);
    assert_eq!(
        s.world.digest(),
        Sim::open_saved(&d.0.join("w.db"), pack(), brain())
            .unwrap()
            .world
            .digest()
    );
}

#[test]
fn altered_receipt_does_not_report_a_phantom_follow_on_retry() {
    let (d, mut s) = create();
    let p = primary(&mut s);
    let c = command(&s, 3, &p, Operation::Read);
    let result = s.confirm_source(&host(3), c.clone()).unwrap();
    assert!(result.accepted && result.followed.is_none());
    s.store.sources_db().execute(
        "UPDATE events SET payload=json_set(payload,'$.effects[0][1].record.effect.followed',20) WHERE seq=?1",[result.revision]).unwrap();
    assert!(s.confirm_source(&host(3), c).is_err());
    assert!(Sim::open_saved(&d.0.join("w.db"), pack(), brain()).is_err());
}

#[test]
fn interrupted_read_does_not_inform_even_a_reopened_view_before_the_end() {
    let (d, mut s) = create();
    let p = primary(&mut s);
    let result = send(&mut s, 14, &p, Operation::Read);
    assert_eq!(result.cost_minutes, 2);
    s.run_until(s.world.now.plus_minutes(1)).unwrap();
    drop(s);
    let mut s = Sim::open_saved(&d.0.join("w.db"), pack(), brain()).unwrap();
    assert_eq!(
        s.source_opinion(&host(14).viewer, &p).unwrap().choice,
        Choice::Unread
    );
    assert_eq!(send(&mut s, 14, &p, Operation::Decide).reason, Reason::Busy);
    s.run_until(s.world.now.plus_minutes(1)).unwrap();
    assert_eq!(
        s.source_opinion(&host(14).viewer, &p).unwrap().choice,
        Choice::Follow
    );
}

#[test]
fn exact_publication_body_is_bound_even_if_id_actor_and_time_survive() {
    let (d, mut s) = create();
    let p = primary(&mut s);
    let db = s.store.sources_db();
    assert_eq!(
        db.execute(
            "UPDATE events SET payload=replace(payload,?1,'Подмена') WHERE seq=?2",
            rusqlite::params![TEXT, p.source_seq]
        )
        .unwrap(),
        1
    );
    drop(s);
    assert!(Sim::open_saved(&d.0.join("w.db"), pack(), brain()).is_err());
}

#[test]
fn a_correction_branch_cannot_fork_from_a_superseded_primary() {
    let (_d, mut s) = create();
    let p = primary(&mut s);
    let r = release(
        &mut s,
        1,
        "Первая поправка",
        Origin::Correction {
            parent: p.clone(),
            supports: false,
        },
    );
    let next = publish(&mut s, 1, "Вторая поправка");
    assert_eq!(
        send(
            &mut s,
            1,
            &next,
            Operation::Attribute {
                origin: Origin::Correction {
                    parent: p.clone(),
                    supports: false
                }
            }
        )
        .reason,
        Reason::Invalid
    );
    assert!(
        send(
            &mut s,
            1,
            &next,
            Operation::Attribute {
                origin: Origin::Correction {
                    parent: r.clone(),
                    supports: true
                }
            }
        )
        .accepted
    );
    read(&mut s, 15, &next);
    read(&mut s, 15, &r);
    assert_eq!(
        s.source_opinion(&host(15).viewer, &p).unwrap().choice,
        Choice::Follow
    );
}
