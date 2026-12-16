//! Only compiled in the disposable #92+#96+#105 checkout.
include!("../../lab/internet-2027/105-library/helpers.rs");
use aiworld_core::{policy as acl, registry as reg};

// A pinned article in a registered site. No HTML, credentials, media or cached
// permissions in the article; #102 is not a dependency of this test.
struct Article<'a> {
    sim: &'a Sim,
    viewer: u32,
    site: reg::ObjectRef,
    pointer: Target,
}
impl acl::Source for Article<'_> {
    fn head(&self) -> Option<acl::Head<'_>> {
        self.sim
            .read_library(access(self.viewer), |v| acl::Head {
                world_id: WORLD,
                revision: v.revision() as u64,
                at_minute: v.minute(),
            })
            .ok()
    }
    fn resolve(&self, query: acl::Lookup<'_>) -> Option<acl::Entry> {
        if query.viewer != acl::Viewer::Resident(self.viewer) {
            return None;
        }
        let open = self
            .sim
            .read_registry(
                reg::Access::Enabled {
                    world_id: WORLD,
                    actor: Some(self.viewer),
                },
                |d| d.resolve(&self.site),
            )
            .ok()?;
        let reg::Resolution::Open { card: site } = open else {
            return None;
        };
        if site.owner.is_none() {
            return None;
        }
        let pointer: acl::Target =
            serde_json::from_value(serde_json::to_value(&self.pointer).ok()?).ok()?;
        if &pointer != query.target {
            return None;
        }
        let card = self
            .sim
            .read_library(access(self.viewer), |v| v.open(&self.pointer))
            .ok()??;
        let reuse = card.permit == Permit::Reuse;
        Some(acl::Entry {
            target: pointer,
            created_minute: card.created_minute,
            expires_minute: None,
            rights: acl::Rights {
                readable: reuse,
                indexed: reuse,
                public_reference: reuse,
                protected_pointer: false,
                edit: false,
                publish: false,
            },
            text: card.title,
            count: None,
            origin: None,
        })
    }
}
fn register(
    s: &mut Sim,
    actor: u32,
    target: Option<reg::ObjectRef>,
    action: reg::Action,
) -> reg::ObjectRef {
    let rev = s.world.journal_revision;
    let out = s
        .registry_command(
            reg::Access::Enabled {
                world_id: WORLD,
                actor: Some(actor),
            },
            reg::Request {
                world_id: WORLD.into(),
                actor,
                expected_revision: rev,
                expected_minute: s.world.now.0,
                request_id: format!("site-{rev}"),
                target,
                action,
            },
        )
        .unwrap();
    assert!(out.accepted);
    assert_eq!(out.revision, rev + 1);
    out.result.unwrap()
}
fn verify(sim: &Sim, who: u32, site: &reg::ObjectRef, t: &Target, visible: bool) {
    let source = Article {
        sim,
        viewer: who,
        site: site.clone(),
        pointer: t.clone(),
    };
    let policy = acl::Policy::new(Some(&source), acl::Viewer::Resident(who));
    let key: acl::Target = serde_json::from_value(serde_json::to_value(t).unwrap()).unwrap();
    assert_eq!(
        policy.open(&key).map(|x| x.text),
        visible.then(|| "River".to_string())
    );
    assert_eq!(
        policy.search(std::slice::from_ref(&key), "River").len(),
        usize::from(visible)
    );
    assert_eq!(policy.decide(acl::Action::Reference, &key).allowed, visible);
    assert!(
        !acl::Policy::new(Some(&source), acl::Viewer::Observer)
            .decide(acl::Action::Reference, &key)
            .allowed
    );
    let mut foreign = key.clone();
    foreign.world_id = "different".into();
    assert!(policy.open(&foreign).is_none());
    if visible {
        assert_eq!(
            sim.read_library(access(who), |v| v.media(t).unwrap().bytes.len())
                .unwrap(),
            342
        );
    }
}
#[test]
fn registry_policy_pinned_version_replay_and_close() {
    for seed in [10530, 10531, 10532] {
        let (path, mut s, a, b) = create(seed);
        let site = register(
            &mut s,
            a,
            None,
            reg::Action::CreateSite {
                name: "Blog".into(),
                app: None,
                business_id: None,
                visibility: reg::Visibility::PublicWithOwner,
            },
        );
        let t = call(
            &mut s,
            a,
            save("River", Permit::Reuse, None),
            Reason::Applied,
        )
        .result
        .unwrap();
        let next = call(
            &mut s,
            a,
            save("Bridge", Permit::Reuse, Some(t.clone())),
            Reason::Applied,
        )
        .result
        .unwrap();
        verify(&s, b, &site, &t, true);
        let mut s = re(&path);
        verify(&s, b, &site, &t, true);
        let old = re(&path);
        call(
            &mut s,
            a,
            Action::Withdraw { target: next },
            Reason::Applied,
        );
        verify(&s, b, &site, &t, false);
        verify(&old, b, &site, &t, false);
        let mut s = re(&path);
        verify(&s, b, &site, &t, false);
        call(
            &mut s,
            a,
            Action::Access {
                target: t.clone(),
                permit: Permit::View,
            },
            Reason::Applied,
        );
        assert_eq!(get(&s, b, &t).unwrap(), "River");
        verify(&s, b, &site, &t, false);
        call(
            &mut s,
            a,
            Action::Access {
                target: t.clone(),
                permit: Permit::Reuse,
            },
            Reason::Applied,
        );
        verify(&s, b, &site, &t, true);
        let closed = register(&mut s, a, Some(site.clone()), reg::Action::Close);
        let s = re(&path);
        verify(&s, b, &site, &t, false);
        assert_eq!(get(&s, b, &t).unwrap(), "River");
        println!(
            "seed={seed} site={} document={}:{} closed_version={:?} revision={}",
            site.id, t.id, t.version, closed.version, s.world.journal_revision
        );
    }
}
