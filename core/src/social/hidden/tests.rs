use super::*;
fn world() -> World {
    let mut world = World::default();
    for id in 1..=5 {
        let mut r = crate::social::tests::person(0, 48.0);
        r.id = id;
        r.name = format!("Житель {id}");
        r.real = false;
        r.alive = true;
        world.residents.insert(id, r);
    }
    world
}
fn act(w: &mut World, actor: u32, action: Move) -> Result<()> {
    let r = Record {
        actor,
        step: w.hidden.step(actor) + 1,
        action,
    };
    replay(w, w.now, &r)
}
#[test]
fn pass_is_not_an_excerpt_and_link_is_not_an_index_entry() {
    let mut w = world();
    act(&mut w, 1, Move::Story).unwrap();
    let d = view(&w, Some(1), Some(3), "");
    assert_eq!(d["invites"].as_array().unwrap().len(), 2);
    assert!(d["open"].is_null());
    assert_eq!(d["search"].as_array().unwrap().len(), 1);
    assert_eq!(view(&w, None, Some(1), "")["open"]["room"], 1);
    assert_eq!(
        view(&w, None, Some(3), "")["open"],
        view(&w, None, Some(225), "")["open"]
    );
}
#[test]
fn pass_expires_at_boundary_and_does_not_turn_into_an_inbox_excerpt() {
    let mut w = world();
    act(&mut w, 2, Move::Story).unwrap();
    w.now.0 += 1439;
    assert_eq!(
        view(&w, Some(2), None, "")["invites"]
            .as_array()
            .unwrap()
            .len(),
        2
    );
    w.now.0 += 1;
    assert_eq!(view(&w, Some(2), None, "")["invites"], json!([]));
    assert!(act(&mut w, 2, Move::Accept { room: 3 }).is_err());
}
#[test]
fn alias_never_becomes_a_real_name_on_reentry() {
    let mut w = world();
    act(&mut w, 2, Move::Story).unwrap();
    act(&mut w, 2, Move::Accept { room: 3 }).unwrap();
    act(
        &mut w,
        2,
        Move::Discuss {
            room: 3,
            text: "Репетиция".into(),
        },
    )
    .unwrap();
    act(&mut w, 1, Move::Revoke { room: 3, to: 2 }).unwrap();
    assert!(view(&w, Some(2), Some(3), "")["open"].is_null());
    act(&mut w, 1, Move::Invite { room: 3, to: 2 }).unwrap();
    act(&mut w, 2, Move::Accept { room: 3 }).unwrap();
    act(
        &mut w,
        2,
        Move::Discuss {
            room: 3,
            text: "Новая смена".into(),
        },
    )
    .unwrap();
    let lines = view(&w, Some(2), Some(3), "")["open"]["lines"].clone();
    assert_eq!(lines[0]["by"], "Голос 2");
    assert_eq!(lines[1]["by"], "Голос 3");
    assert!(!lines.to_string().contains("Житель"));
}
#[test]
fn invalid_input_and_observation_leave_state_unchanged() {
    let mut w = world();
    act(&mut w, 2, Move::Story).unwrap();
    act(&mut w, 2, Move::Accept { room: 2 }).unwrap();
    let before = view(&w, Some(2), Some(2), "");
    for text in [" ", " в начале", "перенос\nстроки", &"д".repeat(241)] {
        assert!(
            act(
                &mut w,
                2,
                Move::Discuss {
                    room: 2,
                    text: text.to_owned()
                }
            )
            .is_err()
        );
    }
    assert!(act(&mut w, 2, Move::Close { room: 2 }).is_err());
    assert!(act(&mut w, 2, Move::Invite { room: 2, to: 3 }).is_err());
    assert_eq!(view(&w, Some(2), Some(2), ""), before);
    w.residents.get_mut(&2).unwrap().alive = false;
    assert!(view(&w, Some(2), Some(2), "")["open"].is_null());
}

#[test]
fn a_single_eligible_resident_sees_the_same_denial_as_the_engine() {
    let mut w = world();
    w.residents.retain(|id, _| *id == 2);
    let d = view(&w, Some(2), None, "");
    assert_eq!(d["story"], false);
    assert!(d["story_blocked"].is_string());
    assert!(act(&mut w, 2, Move::Story).is_err());
}
