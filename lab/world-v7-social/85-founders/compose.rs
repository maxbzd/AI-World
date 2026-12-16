/// The rules, including the set of capabilities, are supplied by the caller.
/// The only fixture is the group of volunteers, not their success.
fn compose(db: &Path, seed: u64, input: &str) -> Result<()> {
    let spec: Spec = serde_json::from_str(&std::fs::read_to_string(input)?)?;
    let mut s = Sim::create(db, pack()?, seed, 0, mind())?;
    for n in 1..=3 {
        s.add_person(PersonSpec {
            name: format!("Группа {n}"),
            age: 32,
            sex: Sex::Female,
            district: None,
            profession: None,
            cash_uah: Some(2_000_000.),
            traits: None,
            real: false,
            about: "Вымышленный герой".into(),
            brief: CastBrief::Realistic,
        })?;
    }
    s.configure_founders(Some((WORLD, Policy::Manual)))?;
    let id = s.world.founders.next_id();
    act(&mut s, 1, id, Found(spec.clone()))?;
    act(
        &mut s,
        1,
        id,
        Invite {
            resident: 2,
            team: false,
        },
    )?;
    act(&mut s, 2, id, Join)?;
    s.run_until(s.world.now.plus_days(1))?;
    for _ in 0..2 * spec.rules.capabilities.len() {
        act(&mut s, 1, id, Contribute)?;
    }
    s.run_until(s.world.now.plus_days(185))?;
    denied(&mut s, 1, id, Release)?;
    for (i, f) in spec.rules.capabilities.iter().enumerate() {
        let use_feature = match f {
            Feature::ShortText => Write {
                text: "Кто хочет на мастер-класс?".into(),
                parent_id: None,
            },
            Feature::Booking => Offer {
                at_minute: s.world.now.0 + 1440,
            },
            Feature::Budget => Reserve {
                reserve_minor: 20000,
            },
        };
        act(&mut s, 2, id, use_feature)?;
        if i + 1 < spec.rules.capabilities.len() {
            denied(&mut s, 1, id, Release)?;
        }
    }
    act(&mut s, 1, id, Release)?;
    let view = s.checked_product(WORLD, Some(2), id)?;
    drop(s);
    let s = restart(db)?;
    assert_eq!(view, s.checked_product(WORLD, Some(2), id)?);
    let card = view.unwrap().card;
    assert_eq!(card.rules, spec.rules);
    assert_eq!(card.status, Status::Live);
    println!("{}", serde_json::to_string(&card)?);
    Ok(())
}
