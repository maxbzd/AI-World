//! Held-out slots and an independent semantic oracle. These finite grammar
//! tests are not a blinded evaluation of fluency in unrestricted prose.
use super::*;
use Language::{Pl, Ru, Uk};

#[test]
fn notice_matrix() {
    let clauses = [
        (Ru, "Мастерская не открыта", false),
        (Ru, "Мастерская открыта", true),
        (Uk, "Майстерня не відкрита", false),
        (Uk, "Майстерня відкрита", true),
        (Pl, "Pracownia nie jest otwarta", false),
        (Pl, "Pracownia jest otwarta", true),
    ];
    let mut translated = 0;
    let mut negative = 0;
    let mut same = 0;
    let mut mixed = 0;
    for (place, region) in [("Kijów", Region::Kyiv), ("Варшава", Region::Warsaw)] {
        for name in ["Міра O’Вель", "Łęna-Їв"] {
            for (source, statement, open) in clauses {
                for (label_lang, label) in [(Pl, "Cena"), (Uk, "Ціна"), (Ru, "Цена")] {
                    for price in ["003.50 zł", "120,03 ₴"] {
                        let line = format!("{place} · {name}: {statement}. {label}: {price}");
                        let r = analyze(&line);
                        assert_eq!(r.region(), Some(region));
                        assert!(
                            r.languages().contains(&source) && r.languages().contains(&label_lang)
                        );
                        assert_eq!(
                            r.languages().len(),
                            if source == label_lang { 1 } else { 2 }
                        );
                        for target in [Uk, Ru, Pl] {
                            assert_eq!(r.translate(target, false), Translation::Unavailable);
                            if source == label_lang && source == target {
                                assert_eq!(
                                    r.translate(target, true),
                                    Translation::AlreadyInLanguage
                                );
                                same += 1;
                                continue;
                            }
                            let Translation::Translated {
                                text,
                                target: actual,
                                ..
                            } = r.translate(target, true)
                            else {
                                panic!("unexpected refusal: {line}")
                            };
                            assert_eq!(target, actual);
                            let middle = text
                                .strip_prefix(&format!("{place} · {name}: "))
                                .unwrap()
                                .strip_suffix(&format!(": {price}"))
                                .unwrap();
                            let (meaning, unit) = middle.split_once(". ").unwrap();
                            assert_eq!(
                                unit,
                                match target {
                                    Ru => "Цена",
                                    Uk => "Ціна",
                                    Pl => "Cena",
                                }
                            );
                            assert!(clauses.contains(&(target, meaning, open)));
                            assert_eq!(
                                meaning
                                    .split_whitespace()
                                    .any(|w| matches!(w, "не" | "nie")),
                                !open
                            );
                            translated += 1;
                            if !open {
                                negative += 1
                            }
                            if source != label_lang {
                                mixed += 1
                            }
                        }
                    }
                }
            }
        }
    }
    assert_eq!((translated, negative, same, mixed), (384, 192, 48, 288));
}

#[test]
fn no_partial_or_guessed_prices() {
    let mut rejected = 0;
    for city in ["Київ", "Warsaw"] {
        for label in ["Ціна", "Цена", "Cena"] {
            for price in [
                "1,234",
                "1.234 zł",
                "1,000 PLN",
                "120",
                "2 000",
                "-19 ₴",
                "9₴ / 15 zł",
                "16 грн",
                "1,20 PLN або 4 UAH",
                "2 zł. Не точно",
                "00.590 UAH",
                "1000.00 $",
            ] {
                let line = format!("{city} · Й’Ора: Pracownia nie jest otwarta. {label}: {price}");
                for target in [Uk, Ru, Pl] {
                    assert!(matches!(
                        analyze(&line).translate(target, true),
                        Translation::Unsupported | Translation::AmbiguousPrice
                    ));
                    rejected += 1;
                }
            }
        }
    }
    assert_eq!(rejected, 216);
}

#[test]
fn refusal_is_not_a_correct_translation_of_prose() {
    for input in [
        "Варшава: майстерню не відкрили, хоча Міра вже тут.",
        "Киев, не буду в мастерской до среды. Вход от 20 ₴.",
        "Warszawa: Łęna jednak nie otworzyła dziś pracowni.",
        "Київ, dziś odwołano зустріч о 18:00.",
        "Warszawa, кто пойдёт с нами, если билет стоит не 11, а 9 zł?",
        "Не київська, а варшавська майстерня відкрита до 20:00.",
        "Zamknięte. Ні, зачекайте: майстерня відкрита!",
        "Тезка Й’Оры сказал, что открыто. Так ли это?",
    ] {
        assert_eq!(analyze(input).translate(Uk, true), Translation::Unsupported);
    }
}

#[test]
fn rejects_spoofed_body() {
    let line = "Warsaw · Żywa: Мастерская открыта. Ціна: 14 ₴";
    for text in [
        line.replace("Warsaw", "Warsawskie"),
        line.replace("Żywa", "Żywa\u{202e}a"),
        line.replace("Żywa", "<img src=x>"),
        line.replace("Żywa", "Не правда что"),
        line.replace("Żywa", "Ні"),
        line.replace("Żywa", "Czy To Prawda"),
        line.replace("Żywa", "Nie"),
        line.replace("открыта", "не не открыта"),
        line.replace("Мастерская", "Не уверен: Мастерская"),
        format!("{line} но нам закрыли вход"),
        format!("{line}\n"),
        format!("{line}\0"),
        format!("{line}{}", "x".repeat(10000)),
    ] {
        assert_eq!(analyze(&text).translate(Pl, true), Translation::Unsupported);
    }
}
