use super::*;
use Language::{Pl, Ru, Uk};

#[test]
fn preserves_negative_and_opaque_fields_in_mixed_text() {
    let text = "Київ · Севріна: Мастерская не открыта. Ціна: 12,45 ₴";
    let r = analyze(text);
    assert_eq!(r.languages(), &[Ru, Uk]);
    assert_eq!(r.region(), Some(Region::Kyiv));
    assert_eq!(
        r.translate(Pl, true),
        Translation::Translated {
            target: Pl,
            text: "Київ · Севріна: Pracownia nie jest otwarta. Cena: 12,45 ₴".into(),
            provider: "r6-phrasebook-v1"
        }
    );
    assert_eq!(r.translate(Uk, false), Translation::Unavailable);
    let skills = BTreeMap::from([("ru".into(), 0.9), ("uk".into(), 0.1)]);
    assert_eq!(r.risk(&skills), Risk::Higher);
    assert_eq!(r.risk(&BTreeMap::new()), Risk::Unknown);
    assert_eq!(
        r.risk(&BTreeMap::from([("ru".into(), 0.6), ("uk".into(), 0.8)])),
        Risk::Lower
    );
}

#[test]
fn no_translated_line_on_ambiguity_or_unknown_content() {
    for price in ["120", "1,200 zł", "15 000 ₴", "1.2.3 UAH"] {
        let text = format!("Warszawa · Rana: Pracownia jest otwarta. Cena: {price}");
        let r = analyze(&text);
        assert_eq!(r.translate(Uk, true), Translation::AmbiguousPrice);
        assert_eq!(r.region(), Some(Region::Warsaw));
    }
    for text in [
        "",
        "Киев! Не Варшава",
        "Майстерня",
        "not kyiv пешком. Какой маршрут вы показали бы гостям в первую очередь?",
        "Warszawa · Mira: Pracownia jest otwarta. Cena: 2 zł. To nieprawda.",
    ] {
        let r = analyze(text);
        assert!(r.languages().is_empty());
        assert_eq!(r.region(), None);
        assert_eq!(r.translate(Pl, true), Translation::Unsupported);
    }
}

#[test]
fn phrase_place_and_reader_are_independent() {
    let r = analyze("warsaw пешком. Какой маршрут вы показали бы гостям в первую очередь?");
    assert_eq!(r.region(), Some(Region::Warsaw));
    assert_eq!(r.languages(), &[Ru]);
    assert_eq!(r.translate(Ru, true), Translation::AlreadyInLanguage);
    let Translation::Translated { text, .. } = r.translate(Uk, true) else {
        panic!()
    };
    assert!(text.starts_with("warsaw пішки."));
    assert_eq!(analyze(&text).languages(), &[Uk]);
    assert_eq!(
        r.risk(&BTreeMap::from([("ru".into(), f32::NAN)])),
        Risk::Unknown
    );
    assert_eq!(
        analyze("Расписание на выходные почти готово. Осталось уговорить себя его соблюдать.")
            .region(),
        None
    );
}
