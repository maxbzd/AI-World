mod fixture;
use aiworld_core::social::accounts::*;
use fixture::*;
use serde_json::json;
fn main() {
    let expect = match std::env::args().nth(1).as_deref() {
        Some("before") => true,
        Some("after") => false,
        _ => panic!("before | after"),
    };
    for seed in 94001..=94003 {
        let db = Scratch::new();
        let mut s = db.create(seed, 8);
        s.configure_social(Some(SAVE)).unwrap();
        let setup = start(&mut s);
        let id = s.world.next_social_account_id().unwrap();
        let created = issue(&mut s, 1, None, id, business());
        let grant = issue(&mut s, 1, Some(id), 2, Command::GrantEditor {});
        let published = issue(&mut s, 2, Some(id), 1, post());
        let minutes = quit(&mut s);
        let exit = rev(&s);
        drop(s);
        let mut s = db.open(SAVE);
        let editor = s.social_role(SAVE, 2, 6, id).unwrap();
        let before = s.world.post_count;
        let q = req(&s, Some(id), 2, post());
        let preflight = s.world.validate_social(2, &q).is_ok();
        let r = s.social_change(2, q).unwrap();
        assert_eq!(before, 1);
        assert_eq!(preflight, expect);
        assert_eq!(editor.is_some(), expect);
        assert_eq!(r.accepted, expect);
        assert_eq!(s.world.post_count - before, u32::from(expect));
        assert_eq!(rev(&s) - exit, u64::from(expect));
        s.world.audit_social().unwrap();
        println!(
            "{}",
            json!({"seed":seed,"setup":setup,"create":created.revision,"grant":grant.revision,"publish":published.revision,"quit":exit,"quit_minutes":minutes,
            "role_after_restart":editor,"publish_after_quit":r,"post_count":[before,s.world.post_count]})
        );
    }
}
