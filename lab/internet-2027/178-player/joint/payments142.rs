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
fn ordinary_purchase_and_statement_agree_without_a_second_payment() {
    use aiworld_core::{
        model::Tier,
        payments::{Account, Viewer},
    };
    let tmp = std::env::temp_dir().join(format!("join142-178-{}.db", std::process::id()));
    let mut s = setup(17942, &tmp);
    let id = submit(&mut s, "enroll-join-142", PlayerAction::Enroll)["actor"]
        .as_u64()
        .unwrap() as u32;
    let viewer = Viewer {
        active_world: "joint178",
        actor: id,
        allowed: true,
    };
    let account = Account::Resident(id);
    let before = s
        .payment_statement(&viewer, account, None, 10)
        .unwrap()
        .unwrap();
    let op = PlayerAction::Order {
        category: "books_purchase".into(),
        tier: Tier::Standard,
    };
    let r = submit(&mut s, "order-join-142", op.clone());
    assert_eq!(r["accepted"], true);
    let repeated = submit(&mut s, "order-join-142", op);
    assert_eq!(repeated, r);
    let after = s
        .payment_statement(&viewer, account, None, 10)
        .unwrap()
        .unwrap();
    assert_eq!(
        after.spendable_minor - before.spendable_minor,
        r["delta_minor"].as_i64().unwrap()
    );
    assert_eq!(after.revision, before.revision + 1);
    assert_eq!(after.entries.len(), before.entries.len());
    let stranger = Viewer {
        active_world: "joint178",
        actor: 1,
        allowed: true,
    };
    assert!(
        s.payment_statement(&stranger, account, None, 10)
            .unwrap()
            .is_none()
    );
    drop(s);
    let _ = std::fs::remove_file(tmp);
}
