// This probe is copied into a disposable checkout at the specified #105 SHA.
include!("../../lab/internet-2027/105-library/helpers.rs");
use aiworld_core::teamwork;
use serde_json::{Value, json};
fn tw(p: &Tmp, r: Value) -> Value {
    teamwork::call(&p.0, serde_json::from_value(r).unwrap()).unwrap()
}
fn edit(p: &Tmp, a: u32, key: &str, op: Value) -> Value {
    let v = tw(p, json!({"method":"view","actor":a}));
    tw(
        p,
        json!({"method":"act","scope":v["scope"],"world_rev":v["world_rev"],"rev":v["rev"],"key":key,"actor":a,"op":op}),
    )
}
#[test]
fn real_library_and_teamwork_keep_disjoint_rights() {
    let (p, mut s, a, b) = create(135105);
    let hidden = call(
        &mut s,
        a,
        save("Private-105", Permit::Private, None),
        Reason::Applied,
    )
    .result
    .unwrap();
    let public = call(
        &mut s,
        a,
        save("Open-105", Permit::View, None),
        Reason::Applied,
    )
    .result
    .unwrap();
    edit(&p, 0, "enable", json!({"type":"enable"}));
    let space = edit(&p, a, "space", json!({"type":"create","title":"Room-135"}))["seq"].clone();
    edit(
        &p,
        a,
        "doc",
        json!({"type":"document","space":space,"title":"Private-135","text":"version one"}),
    );
    assert!(
        !tw(&p, json!({"method":"view","actor":b}))
            .to_string()
            .contains("Private")
    );
    let mut reopened = re(&p);
    assert_eq!(get(&reopened, b, &public).as_deref(), Some("Open-105"));
    assert!(get(&reopened, b, &hidden).is_none());
    call(
        &mut reopened,
        a,
        Action::Withdraw {
            target: public.clone(),
        },
        Reason::Applied,
    );
    assert!(get(&reopened, b, &public).is_none());
    let member = tw(&p, json!({"method":"view","actor":a})).to_string();
    assert!(member.contains("Private-135"));
    assert!(!member.contains("Private-105"));
}
