//! Appended only to the integration test file of a temporary combined tree.
#[test]
fn pinned_policy96_rejects_foreign_dossiers_and_invalidates_after_consultation() {
    use aiworld_core::policy::{
        Action, Kind, Policy, Reason, Source, Target, Viewer,
        r6::{Archive, HISTORY},
    };
    let mut checked = 0;
    for seed in 138301..=138304 {
        let f = Fixture::new(seed);
        let mut sim = f.sim();
        sim.run_until(sim.world.now.plus_days(21)).unwrap();
        drop(sim);
        let sim = f.sim();
        let (actor, q, card) = sim
            .world
            .residents
            .values()
            .find_map(|r| {
                let q = Question {
                    dossier: r.id,
                    ..f.q()
                };
                let card = assistant::preview(&f.db, &pack(), r.id, &q).ok()?;
                card.advice.cannot_read.is_none().then_some((r.id, q, card))
            })
            .unwrap();
        let id = card.snapshot.world_id.clone();
        let revision = card.snapshot.revision as u64;
        let archive = Archive {
            sim: &sim,
            world_id: &id,
            revision,
        };
        let policy = Policy::new(Some(&archive), Viewer::Resident(actor));
        assert_eq!(archive.head().unwrap().revision, revision);
        for foreign in [actor % 16 + 1, 999999] {
            let key = Target {
                world_id: id.clone(),
                kind: Kind::Resident,
                id: foreign.into(),
                version: None,
                app_id: None,
            };
            assert_eq!(
                policy.decide(Action::Open, &key).reason,
                Reason::Unavailable
            );
            assert!(
                assistant::preview(
                    &f.db,
                    &pack(),
                    actor,
                    &Question {
                        dossier: foreign,
                        ..q.clone()
                    }
                )
                .is_err()
            );
        }
        let public = sim
            .world
            .posts
            .iter()
            .filter(|p| p.at <= sim.world.now)
            .map(|p| Target::post(&id, HISTORY, p.id))
            .collect::<Vec<_>>();
        for key in &public {
            assert!(policy.open(key).is_some());
            checked += 1;
        }
        let c = Command {
            actor,
            expected: card.snapshot,
            request_id: 1,
            intent: Intent::Read { question: q },
        };
        let receipt = assistant::intervene(&f.db, &pack(), actor, &c).unwrap();
        assert!(archive.head().is_none());
        for key in &public {
            assert!(policy.open(key).is_none());
        }
        let reopened = f.sim();
        let fresh = Archive {
            sim: &reopened,
            world_id: &id,
            revision: receipt.revision as u64,
        };
        let policy = Policy::new(Some(&fresh), Viewer::Resident(actor));
        for key in &public {
            assert!(policy.open(key).is_some());
        }
        assert!(
            assistant::intervene(&f.db, &pack(), actor, &c)
                .unwrap()
                .replayed
        );
        assert!(fresh.head().is_some());
    }
    eprintln!("verified {checked} R6 public posts with #96 before/stale/after");
    assert!(checked > 0);
}
