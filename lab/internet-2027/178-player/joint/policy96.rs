use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::{Sim, player::Action as PlayerAction},
};
use std::path::Path;
fn setup(seed: u64, path: &Path) -> Sim {
    let p =
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap();
    Sim::create(
        path,
        p,
        seed,
        12,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
    .unwrap()
}
fn submit(s: &mut Sim, id: &str, a: PlayerAction) -> serde_json::Value {
    let v = s.player_view(true).unwrap();
    s.player_apply(
        id,
        v["revision"].as_i64().unwrap(),
        v["minute"].as_i64().unwrap(),
        a,
    )
    .unwrap()
}
#[test]
fn post_is_a_real_readable_r6_object_not_a_grant_to_publish() {
    use aiworld_core::policy::{
        Action, Policy, Target, Viewer,
        r6::{Archive, HISTORY},
    };
    let tmp = std::env::temp_dir().join(format!("join96-178-{}.db", std::process::id()));
    let mut s = setup(17896, &tmp);
    let hero = submit(&mut s, "enroll-join-96", PlayerAction::Enroll)["actor"]
        .as_u64()
        .unwrap() as u32;
    let msg = "Открытая мастерская в контрольном мире";
    let r = submit(
        &mut s,
        "publish-join-96",
        PlayerAction::PublishSite { text: msg.into() },
    );
    assert_eq!(r["accepted"], true);
    let pid = s.world.posts.last().unwrap().id;
    let revision = s.player_view(false).unwrap()["revision"].as_u64().unwrap();
    let a = Archive {
        sim: &s,
        world_id: "joint178",
        revision,
    };
    let p = Policy::new(Some(&a), Viewer::Resident(hero));
    let target = Target::post("joint178", HISTORY, pid);
    assert_eq!(p.open(&target).unwrap().text, msg);
    assert!(!p.decide(Action::Publish, &target).allowed);
    assert!(p.open(&Target::post("other", HISTORY, pid)).is_none());
    assert_eq!(s.player_site(pid).unwrap().unwrap()["event_ref"], revision);
    drop(s);
    let _ = std::fs::remove_file(tmp);
}
