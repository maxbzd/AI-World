//! An original, non-catalogue answer from a local fixture in real model format.
use super::*;
use aiworld_core::llm::parse_reflect;

// No catalogue lookup: accept one arbitrary Propose through the same parser
// and judge as the simulation, never a caller-supplied transition or effect.
pub fn try_reply(input: &str, note: String) -> Result<Value> {
    ensure!(input.len() <= 65536, "ответ длиннее 64 КиБ");
    let r = parse_reflect(input)?;
    ensure!(
        r.intents.len() == 1
            && r.actions.len() == 1
            && matches!(
                r.actions[0].as_slice(),
                [Primitive::Initiative {
                    action: Action::Propose { .. }
                }]
            ),
        "нужно ровно одно предложение"
    );
    let mut sim = Sim::create(
        Path::new(":memory:"),
        pack()?,
        183000,
        24,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    let at = sim.world.start;
    let proposal = &sim.act_now(1, &r.intents[0], r.actions[0].clone(), at)?[0];
    ensure!(proposal.ok, "{}", proposal.note);
    let step = Primitive::Initiative {
        action: Action::Work { id: 1, note },
    };
    let attempt = &sim.act_now(1, "Малая проба", vec![step], at.plus_days(1))?[0];
    ensure!(attempt.ok, "{}", attempt.note);
    Ok(json!(sim.world.initiatives.items[&1]))
}

fn response(proposal: Value) -> Result<Primitive> {
    let r = parse_reflect(
        &json!({
            "thought":"На встрече у нас одинаковые чашки. Можно подсказать на ощупь.",
            "intents":[{"wish":"Проверю собственный замысел.","actions":[
                {"kind":"initiative","action":proposal}
            ]}]
        })
        .to_string(),
    )?;
    Ok(r.actions
        .into_iter()
        .flatten()
        .next()
        .unwrap_or(Primitive::Noop))
}

fn free() -> Value {
    json!({"op":"propose","title":"Гости клуба · тактильные чашки",
      "need":"После перерыва трудно узнать свою чашку на ощупь.",
      "method":"Раздать кольца из шнура с разными узлами на ручки пустых чашек. Только добровольцы, без горячих напитков. Две перестановки с меткой и без. Стоп: не меньше ошибок узнавания.",
      "field":"design","track":"research"})
}

pub fn play() -> Result<Value> {
    let mut sim = Sim::create(
        Path::new(":memory:"),
        pack()?,
        183000,
        24,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    let start = sim.world.start;
    let id = *sim
        .world
        .residents
        .iter()
        .find(|(_, r)| {
            r.age(start) >= 18 && r.cash_minor >= 100000 && r.body.energy > 55. && !r.real
        })
        .ok_or_else(|| anyhow::anyhow!("no eligible volunteer"))?
        .0;
    let p = response(free())?;
    ensure!(matches!(
        p,
        Primitive::Initiative {
            action: Action::Propose { .. }
        }
    ));
    ensure!(sim.act_now(id, "Проверю способ", vec![p], start)?[0].ok);
    let draft = &sim.world.initiatives.items[&1].card;
    ensure!(
        draft.owner == id
            && draft.stage == Stage::Draft
            && draft.users == 0
            && draft.method == free()["method"]
    );
    for (n, note) in [
        "Сравнить узлы на пустых чашках одинаковой формы.",
        "Увеличить расстояние между узлами и повторить перестановку.",
        "Контроль: убрать цвет; сверить долю неверных выборов.",
        "Повторить контроль с новыми добровольцами и слепой записью ответа.",
    ]
    .iter()
    .enumerate()
    {
        let step = Primitive::Initiative {
            action: Action::Work {
                id: 1,
                note: note.to_string(),
            },
        };
        let at = start.plus_days((n + 1) as i64);
        if sim.world.initiatives.items[&1].card.stage == Stage::Ready {
            break;
        }
        let a = &sim.act_now(id, "Проверка", vec![step], at)?[0];
        ensure!(
            a.ok && a.minutes == 120 && a.cash_delta_for(id) < 0,
            "{}",
            a.note
        );
    }
    let item = &sim.world.initiatives.items[&1];
    ensure!(item.card.stage == Stage::Ready && item.card.users == 0);
    let other = *sim
        .world
        .residents
        .iter()
        .find(|(who, r)| **who != id && r.age(start) >= 18 && !r.real && r.body.energy > 45.)
        .ok_or_else(|| anyhow::anyhow!("no eligible reader"))?
        .0;
    let mut revised = free();
    revised["parent"] = json!(1);
    revised["title"] = json!("Для гостей клуба · рельефный зажим");
    revised["method"] = json!(
        "Вместо узлов закрепить на ручках пустых чашек съёмные зажимы разных форм. Без острых кромок. Сравнить две перестановки в перчатках с узлами и зажимами. Стоп: ошибок не меньше."
    );
    let next = response(revised)?;
    let act = |sim: &mut Sim, who, day, action| -> Result<bool> {
        Ok(sim.act_now(who, "Проба", vec![action], start.plus_days(day))?[0].ok)
    };
    let op = |action| Primitive::Initiative { action };
    ensure!(act(
        &mut sim,
        id,
        5,
        op(Action::Publish { id: 1, fee_uah: 0 })
    )?);
    // A publication on the shelf alone is not a licence to claim a continuation.
    ensure!(!act(&mut sim, other, 6, next.clone())?);
    ensure!(act(&mut sim, other, 7, op(Action::Adopt { id: 1 }))?);
    ensure!(!act(&mut sim, other, 8, op(Action::Adopt { id: 1 }))?);
    ensure!(act(&mut sim, other, 9, next)?);
    for (n, note) in [
        "Закруглить кромки и проверить зажим на пустой чашке.",
        "Изменить высоту выступа и повторить пробу в перчатках.",
        "После промаха заменить гладкие выступы рифлёными и сверить ошибки.",
    ]
    .iter()
    .enumerate()
    {
        ensure!(act(
            &mut sim,
            other,
            10 + n as i64,
            op(Action::Work {
                id: 2,
                note: note.to_string()
            })
        )?);
    }
    let steps = &sim.world.initiatives.items[&2].steps;
    ensure!(steps.len() == 3 && !steps[1].passed && steps[2].note != steps[1].note);
    ensure!(act(&mut sim, other, 13, op(Action::Stop { id: 2 }))?);
    ensure!(!act(
        &mut sim,
        other,
        14,
        op(Action::Publish { id: 2, fee_uah: 0 })
    )?);
    let original = &sim.world.initiatives.items[&1];
    let child = &sim.world.initiatives.items[&2];
    ensure!(
        original.card.owner == id
            && original.card.users == 1
            && original.card.stage == Stage::Published
    );
    ensure!(
        child.card.owner == other
            && child.card.parent == Some(1)
            && child.card.stage == Stage::Stopped
    );
    let mut replay = World::default();
    for (at, e) in sim.store.load_events()? {
        replay.apply(at, &e);
    }
    ensure!(replay.initiatives.items == sim.world.initiatives.items);
    Ok(json!({"original":original,"continuation":child}))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn custom_input_is_not_constrained_to_the_library() {
        let fixture = include_str!("reply.json");
        let mut r: Value = serde_json::from_str(fixture).unwrap();
        let method = "Выдать каждому светлый и тёмный жетон для бесшумного ответа. Сравнить число ошибок в двух группах.";
        r["intents"][0]["actions"][0]["action"]["method"] = json!(method);
        let item = try_reply(&r.to_string(), "Слепая сверка жетонов".into()).unwrap();
        assert_eq!(item["card"]["method"], method);
        assert_eq!(item["card"]["attempts"], 1);
        assert!(try_reply("", "Проба".into()).is_err());
        assert!(try_reply(&"я".repeat(40000), "Проба".into()).is_err());
        assert!(try_reply(fixture, "".into()).is_err());
        r["intents"][0]["actions"][0]["action"]["method"] = json!("я".repeat(241));
        assert!(try_reply(&r.to_string(), "Проба".into()).is_err());
    }

    #[test]
    fn original_answer_goes_through_the_real_judge() {
        play().unwrap();
    }
    #[test]
    fn save_reopen_and_continue_in_a_disposable_world() -> Result<()> {
        let folder = std::env::temp_dir().join(format!(
            "invention-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)?
                .as_nanos()
        ));
        std::fs::create_dir(&folder)?;
        let db = folder.join("world.db");
        let brain = || Brain::new(Box::new(MockMind), CacheMode::Record);
        let mut sim = Sim::create(Path::new(":memory:"), pack()?, 183000, 24, brain())?;
        let start = sim.world.start;
        ensure!(sim.act_now(1, "Проба", vec![response(free())?], start)?[0].ok);
        sim.fork(&db, None)?;
        let mut restored = Sim::open(&db, pack()?, brain())?;
        ensure!(restored.world.initiatives.items == sim.world.initiatives.items);
        let work = Primitive::Initiative {
            action: Action::Work {
                id: 1,
                note: "Узлы без цвета".into(),
            },
        };
        let a = sim.act_now(1, "Проба", vec![work.clone()], start.plus_days(1))?;
        let b = restored.act_now(1, "Проба", vec![work], start.plus_days(1))?;
        ensure!(
            a == b && b[0].ok && restored.world.initiatives.items == sim.world.initiatives.items
        );
        drop(restored);
        std::fs::remove_file(db)?;
        std::fs::remove_dir(folder)?;
        Ok(())
    }

    #[test]
    fn nine_city_reachability_after_explicit_moves_not_a_population_estimate() -> Result<()> {
        use aiworld_core::{initiatives::offline, model::GodOp, rng::Rng};
        let cases = [
            "kyiv", "berlin", "london", "new_york", "warsaw", "lviv", "prague", "istanbul",
            "tbilisi",
        ];
        let data = [
            include_str!("../../data/initiative-needs/needs.jsonl"),
            include_str!("../../data/initiative-needs-atlas/needs.jsonl"),
        ];
        let all: Vec<Value> = data
            .iter()
            .flat_map(|s| s.lines())
            .map(serde_json::from_str)
            .collect::<Result<_, _>>()?;
        for (i, city) in cases.iter().enumerate() {
            let mut sim = Sim::create(
                Path::new(":memory:"),
                pack()?,
                183000,
                24,
                Brain::new(Box::new(MockMind), CacheMode::Record),
            )?;
            let district = sim
                .pack
                .city(city)
                .unwrap()
                .districts
                .first()
                .cloned()
                .unwrap_or_default();
            sim.god(
                vec![1],
                vec![GodOp::MoveCity {
                    city: city.to_string(),
                    district,
                }],
                "Переезд в тестовом мире",
            )?;
            let at = sim.world.start;
            let view = sim.world.view(1, at);
            ensure!(view.city == *city);
            // Examine a bounded grid of random choices in the same state.
            let mut draws = Rng::keyed(183000, &[18]);
            let found = (0..2048)
                .filter_map(|_| offline(&view, &mut draws))
                .find_map(|r| {
                    let p = r.actions.into_iter().flatten().next()?;
                    let Primitive::Initiative {
                        action:
                            Action::Propose {
                                need,
                                method,
                                invite: None,
                                ..
                            },
                    } = &p
                    else {
                        return None;
                    };
                    let n = all.iter().find(|n| n["problem"] == *need)?;
                    assert_eq!(n["city"], *city);
                    assert!(n["available_year"].as_i64().unwrap() <= 2019);
                    assert!(method.ends_with(n["game"]["constraints"].as_str().unwrap()));
                    assert_eq!(method.contains(" Стоп: "), workshop::enabled());
                    Some(p)
                });
            ensure!(found.is_some() == (i < 5 || workshop::enabled()), "{city}");
            if let Some(p) = found {
                ensure!(sim.act_now(1, "На новом месте", vec![p], at)?[0].ok);
                ensure!(sim.world.initiatives.items[&1].card.stage == Stage::Draft);
            }
        }
        Ok(())
    }
    #[test]
    fn model_cannot_supply_outcomes() {
        for key in ["stage", "users", "reward", "passed", "owner", "partner"] {
            let mut fake = free();
            fake[key] = json!(1);
            assert_eq!(response(fake).unwrap(), Primitive::Noop);
        }
    }
}
