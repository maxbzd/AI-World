//! Assertions against the committed event stream and replayed world, not a
//! second implementation of Scenario::events or string matches on a success log.
use super::*;
use aiworld_core::{sim::Sim, time::SimTime};
use convert::{Edge, Firm};
use preview::Preview;
use serde_json::{Value, json};

fn packet() -> Value {
    serde_json::from_slice(KYIV).unwrap()
}

fn preview(s: &Session, v: &Value) -> Result<Preview> {
    s.request()?.preview(s, &serde_json::to_vec(v)?)
}

fn snapshot(s: &Session) -> Result<Vec<u8>> {
    let reopened = s.reopen()?;
    Ok(serde_json::to_vec(&(
        s.sim.world.digest(),
        reopened.world.digest(),
        s.sim.store.load_events()?,
        reopened.store.meta_get("studio")?,
        reopened.store.meta_get("now")?,
        &s.draft,
    ))?)
}

fn rejected(s: &Session, data: &[u8], expected: &str) -> Result<()> {
    let before = snapshot(s)?;
    let error = s
        .request()?
        .preview(s, data)
        .err()
        .expect("accepted a corrupted response");
    assert!(
        format!("{error:#}").contains(expected),
        "Expected {expected:?}, got {error:#}"
    );
    assert_eq!(before, snapshot(s)?);
    Ok(())
}

fn reject(s: &Session, v: &Value, expected: &str) -> Result<()> {
    rejected(s, &serde_json::to_vec(v)?, expected)
}

fn accept(s: &mut Session, v: &Value) -> Result<Sim> {
    let before = snapshot(s)?;
    let p = preview(s, v)?;
    assert_eq!(before, snapshot(s)?);
    p.approve(s, p.code().unwrap())?;
    let loaded = s.reopen()?;
    p.verify_started(&loaded)?;
    Ok(loaded)
}

fn people_only() -> Value {
    let mut v = packet();
    v["links"] = json!([]);
    v["firms"] = json!([]);
    v
}

fn relation(from: &str, to: &str, kind: &str) -> Value {
    json!({"from":from,"to":to,"kind":kind,"story":"История из учебного набора."})
}

#[test]
fn kyiv_persists_family_and_money_and_runs_a_calendar_month() -> Result<()> {
    let mut s = Session::new(false)?;
    let mut sim = accept(&mut s, &packet())?;
    let w = &sim.world;
    assert_eq!(w.residents.len(), 5);
    assert_eq!(w.businesses.len(), 2);
    // Expected numeric IDs are pinned independently of the resolver.
    assert_eq!(w.residents[&5].mother, Some(4));
    assert_eq!(w.residents[&4].children, [5]);
    assert_eq!(w.residents[&4].mother, None);
    assert!(w.residents[&2].relations[&3] > 0. && w.residents[&3].relations[&2] > 0.);
    assert!(w.residents[&4].relations[&2] < 0.);
    for (firm, owner) in [(1, 2), (2, 4)] {
        assert_eq!(w.businesses[&firm].owner, owner);
        assert_eq!(w.businesses[&firm].cash_minor, 5_000_000);
        assert_eq!(w.residents[&owner].cash_minor, 3_000_000);
    }
    assert_eq!(w.residents[&1].cash_minor, 8_000_000);
    let until = SimTime::from_ymd(2019, 2, 1);
    let stats = sim.run_until(until)?;
    assert!(stats.reflections > 0);
    let saved = s.reopen()?;
    assert_eq!(saved.world.now, until);
    assert_eq!(saved.world.digest(), sim.world.digest());
    Ok(())
}

#[test]
fn update_preserves_unmentioned_people_existing_scene_and_kopecks() -> Result<()> {
    let mut s = Session::new(true)?;
    s.draft.scene.links.push(Edge {
        from: 1,
        to: 2,
        kind: "Соседи".into(),
        story: "Один двор.".into(),
        scores: [50; 6],
    });
    s.draft.scene.firms.push(Firm {
        owner: 1,
        name: "Час".into(),
        kind: "consulting".into(),
        capital: 7000,
    });
    let old = s.draft.people[1].clone();
    let v: Value = serde_json::from_slice(STUDIO)?;
    let text = preview(&s, &v)?.render();
    assert!(text.contains("64500.25 ₴ − 7000.00 ₴ = 57500.25 ₴"));
    assert!(text.contains("57500.25 ₴ − 20000.00 ₴ = 37500.25 ₴"));
    assert!(text.contains("Марта доглядає сімейний архів."));
    let sim = accept(&mut s, &v)?;
    let w = &sim.world;
    assert_eq!(w.residents.len(), 3);
    assert_eq!(w.businesses.len(), 2);
    assert_eq!(w.businesses[&1].name, "Час");
    assert_eq!(w.residents[&1].cash_minor, 3_750_025);
    assert_eq!(w.residents[&3].mother, Some(1));
    assert_eq!(
        w.residents[&1].portrait.as_ref().unwrap().biography,
        v["edit"][0]["biography"]
    );
    assert_eq!(
        aiworld_core::studio::Founder::from_resident(&w.residents[&2], w.now),
        old
    );
    assert!(w.residents[&1].relations.contains_key(&2));
    Ok(())
}

#[test]
fn repeated_names_and_reordered_creation_do_not_change_identity() -> Result<()> {
    let mut v = packet();
    v["add"][3]["name"] = v["add"][0]["name"].clone();
    let mut a = Session::new(false)?;
    let mut b = Session::new(false)?;
    assert!(preview(&a, &v)?.render().contains("Одинаковые имена"));
    let first = accept(&mut a, &v)?;
    v["add"].as_array_mut().unwrap().reverse();
    let second = accept(&mut b, &v)?;
    assert_eq!(first.world.digest(), second.world.digest());
    assert_ne!(
        first.world.businesses[&1].owner,
        first.world.businesses[&2].owner
    );
    v["firms"][1]["owner"] = json!("Лада Прут");
    reject(&Session::new(false)?, &v, "Неоднозначная ссылка")
}

#[test]
fn solo_biography_does_not_found_a_firm() -> Result<()> {
    let mut v = people_only();
    v["add"].as_array_mut().unwrap().truncate(1);
    v["add"][0]["biography"] = json!("Владеет крупнейшей сетью ремонтных мастерских.");
    let mut s = Session::new(false)?;
    let world = accept(&mut s, &v)?.world;
    assert_eq!(world.residents.len(), 1);
    assert!(world.businesses.is_empty() && world.residents[&1].relations.is_empty());
    Ok(())
}

#[test]
fn circle_of_friends_is_not_a_kinship_cycle() -> Result<()> {
    let mut v = people_only();
    v["add"].as_array_mut().unwrap().truncate(3);
    v["links"] = json!([
        relation("@ira", "@lada", "friends"),
        relation("@lada", "@mark", "friends"),
        relation("@mark", "@ira", "friends")
    ]);
    let mut s = Session::new(false)?;
    let sim = accept(&mut s, &v)?;
    for r in sim.world.residents.values() {
        assert_eq!(r.relations.len(), 2);
        assert_eq!(r.portrait.as_ref().unwrap().memories.len(), 2);
        assert!(r.mother.is_none() && r.father.is_none());
    }
    Ok(())
}

#[test]
fn parent_gap_boundary_and_swapped_direction() -> Result<()> {
    let mut s = Session::new(false)?;
    let mut v = packet();
    v["add"][3]["age"] = json!(42); // 27 + 15
    reject(&s, &v, "Родитель должен быть старше")?;
    v["add"][3]["age"] = json!(43);
    let mut wrong = v.clone();
    wrong["links"][3] = relation("@olha", "@son", "child_of");
    reject(&s, &wrong, "Родитель должен быть старше")?;
    let sim = accept(&mut s, &v)?;
    assert_eq!(sim.world.residents[&5].mother, Some(4));
    Ok(())
}

#[test]
fn core_rejects_impossible_family_graphs() -> Result<()> {
    let s = Session::new(false)?;
    let mut v = people_only();
    v["links"] = json!([relation("@son", "@son", "friends")]);
    reject(&s, &v, "Укажите разных участников")?;
    v["links"] = json!([
        relation("@son", "@olha", "child_of"),
        relation("@ira", "@olha", "child_of"),
        relation("@son", "@ira", "married")
    ]);
    reject(&s, &v, "Проверьте родство пары")?;
    v["links"] = json!([
        relation("@mark", "@lada", "married"),
        relation("@mark", "@ira", "partners")
    ]);
    reject(&s, &v, "Уже есть партнёр")?;
    v["add"][0]["age"] = json!(49);
    v["links"] = json!([
        relation("@son", "@olha", "child_of"),
        relation("@son", "@lada", "child_of")
    ]);
    reject(&s, &v, "Родитель уже указан")
}

#[test]
fn second_firm_exhausts_owner_not_other_people() -> Result<()> {
    let s = Session::new(false)?;
    let mut v = packet();
    v["firms"][1]["owner"] = json!("@lada");
    reject(&s, &v, "Пакет отклонён ядром: Семейное радио")?;
    reject(&s, &v, "30000.00 ₴ − 50000.00 ₴ = -20000.00 ₴")?;
    v["firms"][1]["kind"] = json!("unknown");
    reject(&s, &v, "сфера бизнеса")
}

#[test]
fn cannot_edit_via_alias_guess_numeric_id_or_replace_roster() -> Result<()> {
    let s = Session::new(false)?;
    for bad in ["@ira", "#1", "#01", "Ира"] {
        let mut v = packet();
        v["edit"] = json!([{"id":bad,"biography":"Подмена."}]);
        reject(&s, &v, "Правка требует")?;
    }
    for bad in ["#1", "@missing"] {
        let mut v = packet();
        v["firms"][1]["owner"] = json!(bad);
        reject(&s, &v, "Неизвестный ID")?;
    }
    let mut v = packet();
    v["add"][1]["id"] = json!("@ira");
    reject(&s, &v, "Повтор временного ID")?;
    v["add"][1]["id"] = json!("#2");
    reject(&s, &v, "временный ID")?;
    v["people"] = json!([]);
    reject(&s, &v, "unknown field")
}

#[test]
fn invalid_final_link_or_owner_does_not_commit_prior_edits() -> Result<()> {
    let mut s = Session::new(true)?;
    let mut v: Value = serde_json::from_slice(STUDIO)?;
    v["links"]
        .as_array_mut()
        .unwrap()
        .push(relation("#2", "@lost", "friends"));
    reject(&s, &v, "Неизвестный ID")?;
    v["links"].as_array_mut().unwrap().pop();
    v["firms"][0]["kind"] = json!("manufacturing");
    reject(&s, &v, "достаточным капиталом")?;
    s.draft.locked_bios.insert(1);
    reject(&s, &v, "защищена")
}

#[test]
fn cannot_silently_replace_existing_relationship() -> Result<()> {
    let mut s = Session::new(true)?;
    s.draft.scene.links.push(Edge {
        from: 2,
        to: 1,
        kind: "Соседи".into(),
        story: "Общий двор.".into(),
        scores: [50; 6],
    });
    let mut v: Value = serde_json::from_slice(STUDIO)?;
    v["links"] = json!([relation("#1", "#2", "friends")]);
    reject(&s, &v, "замена запрещена")
}

#[test]
fn stale_response_or_deletion_after_preview_is_rejected() -> Result<()> {
    let mut s = Session::new(true)?;
    let request = s.request()?;
    let p = s.request()?.preview(&s, STUDIO)?;
    s.draft.people.remove(0);
    let before = snapshot(&s)?;
    assert!(request.preview(&s, STUDIO).is_err());
    assert!(p.approve(&mut s, p.code().unwrap()).is_err());
    assert_eq!(before, snapshot(&s)?);
    reject(&s, &packet(), "Персонаж удалён")
}

#[test]
fn independent_world_revision_is_checked_at_both_stages() -> Result<()> {
    let mut s = Session::new(false)?;
    let p = s.request()?.preview(&s, KYIV)?;
    let second = s.request()?;
    let mut other = Session::new(false)?;
    assert!(p.approve(&mut other, p.code().unwrap()).is_err());
    s.sim.world.seed += 1;
    assert!(second.preview(&s, KYIV).is_err());
    assert!(p.approve(&mut s, p.code().unwrap()).is_err());
    assert!(s.sim.studio_open());
    Ok(())
}

#[test]
fn unresolved_question_wrong_preview_and_second_confirmation_are_blocked() -> Result<()> {
    let mut s = Session::new(false)?;
    let question = s.request()?.preview(&s, CLARIFY)?;
    let p = s.request()?.preview(&s, KYIV)?;
    let before = snapshot(&s)?;
    assert!(!question.render().contains("--approve"));
    assert!(question.code().is_none());
    assert!(question.approve(&mut s, "yes").is_err());
    assert!(p.approve(&mut s, "other").is_err());
    assert_eq!(before, snapshot(&s)?);
    p.approve(&mut s, p.code().unwrap())?;
    let committed = snapshot(&s)?;
    assert!(p.approve(&mut s, p.code().unwrap()).is_err());
    assert_eq!(committed, snapshot(&s)?);
    Ok(())
}

#[test]
fn sqlite_failure_inside_replace_draft_rolls_back() -> Result<()> {
    let mut s = Session::new(true)?;
    let p = s.request()?.preview(&s, STUDIO)?;
    let before = snapshot(&s)?;
    // Abort during the actual rewrite, *after* deletion and several inserts.
    let conn = rusqlite::Connection::open(s.test_db())?;
    conn.execute_batch(
        "CREATE TRIGGER stop_rewrite BEFORE INSERT ON events
        WHEN (SELECT COUNT(*) FROM events)=3
        BEGIN SELECT RAISE(ABORT,'simulated write failure'); END;",
    )?;
    let err = p.approve(&mut s, p.code().unwrap()).unwrap_err();
    assert!(
        format!("{err:#}").contains("simulated write failure"),
        "{err:#}"
    );
    assert_eq!(before, snapshot(&s)?);
    Ok(())
}

#[test]
fn malformed_json_duplicate_keys_and_array_shorthand_are_rejected() -> Result<()> {
    let s = Session::new(false)?;
    let twice = String::from_utf8_lossy(KYIV).replacen("\"edit\":", "\"edit\":[],\"edit\":", 1);
    rejected(&s, twice.as_bytes(), "duplicate field")?;
    rejected(&s, &vec![b' '; convert::MAX_BYTES + 1], "64 КиБ")?;
    let mut v = packet();
    v["firms"][0] = json!(["Подмена", "consulting", "@lada"]);
    reject(&s, &v, "именованные поля")?;
    let mut v = packet();
    v["add"][0]["cash"] = json!(1_000_000_000);
    reject(&s, &v, "unknown field")?;
    let mut v = packet();
    v["add"][2]["age"] = json!(17);
    reject(&s, &v, "взрослые")?;
    let mut v = packet();
    v["links"][1]["story"] = json!("Поддельная\nстрока");
    reject(&s, &v, "управляющих символов")?;
    let mut v = packet();
    v["add"][0]["district"] = json!("not-kyiv");
    reject(&s, &v, "Проверьте возраст, район и профессию")
}

#[test]
fn marriage_is_mutual_and_not_counted_as_two_couples() -> Result<()> {
    let mut s = Session::new(false)?;
    let mut v = people_only();
    v["links"] = json!([relation("@mark", "@lada", "married")]);
    assert_eq!(preview(&s, &v)?.render().matches("(брак)").count(), 1);
    let sim = accept(&mut s, &v)?;
    for (a, b) in [(2, 3), (3, 2)] {
        let r = &sim.world.residents[&a];
        assert_eq!(r.partner, Some(b));
        assert_eq!(r.life.marriages, 1);
        assert_eq!(r.portrait.as_ref().unwrap().memories.len(), 1);
    }
    Ok(())
}

#[test]
fn two_startups_can_use_the_last_kopeck_without_overdraft() -> Result<()> {
    let mut s = Session::new(false)?;
    let mut v = packet();
    v["firms"][1] = json!({"name":"Сервис","kind":"local_service","owner":"@lada"});
    let text = preview(&s, &v)?.render();
    assert!(text.contains("30000.00 ₴ − 30000.00 ₴ = 0.00 ₴"));
    let sim = accept(&mut s, &v)?;
    let w = &sim.world;
    assert_eq!(w.residents[&2].cash_minor, 0);
    assert_eq!(w.residents[&4].cash_minor, 8_000_000);
    assert_eq!(
        w.businesses[&1].cash_minor + w.businesses[&2].cash_minor,
        8_000_000
    );
    Ok(())
}

#[test]
fn external_writer_cannot_be_overwritten_by_an_old_preview() -> Result<()> {
    let mut s = Session::new(true)?;
    let p = s.request()?.preview(&s, STUDIO)?;
    let other = s.reopen()?;
    other.store.append(
        other.world.now,
        &aiworld_core::events::Event::Reseeded { seed: 1402 },
    )?;
    let before = snapshot(&s)?;
    let error = p.approve(&mut s, p.code().unwrap()).unwrap_err();
    assert!(error.to_string().contains("Сохранённый мир изменился"));
    assert_eq!(before, snapshot(&s)?);
    assert_eq!(s.reopen()?.world.seed, 1402);
    Ok(())
}

#[test]
fn clarification_only_is_not_reported_as_a_verified_draft() -> Result<()> {
    // No inhabitants: a scenario start would fail even on a copy. The
    // question is still returned to the player as a non-applyable result.
    let mut s = Session::new(false)?;
    let before = snapshot(&s)?;
    let question = s.request()?.preview(&s, QUESTIONS)?;
    let text = question.render();
    assert!(text.starts_with("Уточнение · ревизия"));
    assert!(text.contains("На кого оформити студію"));
    assert!(text.contains("Нет сценария для пробного запуска"));
    assert!(!text.contains("Проверено на копии"));
    assert!(question.code().is_none());
    assert!(question.approve(&mut s, "yes").is_err());
    assert_eq!(before, snapshot(&s)?);

    let mut v: Value = serde_json::from_slice(QUESTIONS)?;
    v["questions"] = json!([]);
    reject(&s, &v, "Нет ни изменений, ни вопросов")
}

#[test]
fn answering_about_namesakes_requires_a_new_preview_of_the_full_plan() -> Result<()> {
    let mut s = Session::new(false)?;
    let original = s.request()?.preview(&s, CLARIFY)?;
    let mut resolved: Value = serde_json::from_slice(CLARIFY)?;
    resolved["questions"] = json!([]);
    resolved["firms"] = json!([{
        "name": "Хвилина", "kind": "repair_workshop", "owner": "@repair"
    }]);
    let before = snapshot(&s)?;
    let next = preview(&s, &resolved)?;
    let text = next.render();
    assert!(text.contains("@repair → #2 Леся Сад"));
    assert!(text.contains("«Хвилина» (repair_workshop) · #2"));
    let code = next.code().unwrap();
    assert!(original.approve(&mut s, code).is_err());
    assert_eq!(before, snapshot(&s)?);
    next.approve(&mut s, code)?;
    let loaded = s.reopen()?;
    next.verify_started(&loaded)?;
    assert_eq!(loaded.world.residents.len(), 2);
    assert_eq!(loaded.world.businesses.len(), 1);
    assert_eq!(loaded.world.businesses[&1].owner, 2);
    Ok(())
}

#[test]
fn distinct_mother_and_father_are_kept_in_the_right_direction() -> Result<()> {
    let mut s = Session::new(false)?;
    let mut v = people_only();
    let mark = v["add"]
        .as_array_mut()
        .unwrap()
        .iter_mut()
        .find(|p| p["id"] == "@mark")
        .unwrap();
    mark["age"] = json!(52);
    v["links"] = json!([
        relation("@son", "@olha", "child_of"),
        relation("@son", "@mark", "child_of")
    ]);
    let text = preview(&s, &v)?.render();
    assert!(text.contains("#5 Лев Клён → #4 Ольга Клён (мать)"));
    assert!(text.contains("#5 Лев Клён → #3 Марк Рута (отец)"));
    let sim = accept(&mut s, &v)?;
    let son = &sim.world.residents[&5];
    assert_eq!((son.mother, son.father), (Some(4), Some(3)));
    assert!(son.children.is_empty());
    for id in [3, 4] {
        let parent = &sim.world.residents[&id];
        assert_eq!(parent.children, [5]);
        assert!(parent.mother.is_none() && parent.father.is_none());
    }
    Ok(())
}

#[test]
fn age_is_an_integer_token_and_ids_cannot_have_a_line_suffix() -> Result<()> {
    let s = Session::new(false)?;
    let kyiv = std::str::from_utf8(KYIV)?;
    for age in ["34.0", "3.4e1", "\"34\""] {
        let invalid = kyiv.replace("\"age\":34", &format!("\"age\":{age}"));
        rejected(&s, invalid.as_bytes(), "invalid type")?;
    }
    let mut v = packet();
    v["add"][0]["id"] = json!("@lada\n");
    reject(&s, &v, "временный ID")?;
    v["add"][0]["id"] = json!("@lada");
    v["firms"][1]["owner"] = json!("@olha\n");
    reject(&s, &v, "Неизвестный ID")?;
    v["firms"][1]["owner"] = json!("@olha");
    v["firms"][1]["kind"] = json!("repair_workshop\n");
    reject(&s, &v, "Неизвестная сфера бизнеса")?;
    let studio = Session::new(true)?;
    let mut v: Value = serde_json::from_slice(STUDIO)?;
    v["edit"][0]["id"] = json!("#1\n");
    reject(&studio, &v, "Правка требует")?;
    Ok(())
}

#[test]
fn full_capacity_and_first_excess_follow_the_same_limits() -> Result<()> {
    let people: Vec<_> = (0..32)
        .map(|i| {
            json!({
                "id": format!("@p{i:02}"), "name": format!("Персонаж {i:02}"),
                "sex": "female", "age": 30, "city": "kyiv", "district": "podilskyi",
                "biography": "Ведёт учебное дело."
            })
        })
        .collect();
    let firms: Vec<_> = (0..32)
        .map(|i| json!({
            "name": format!("Контора {i:02}"), "kind": "consulting", "owner": format!("@p{i:02}")
        }))
        .collect();
    let mut links = Vec::new();
    'pairs: for a in 0..32 {
        for b in a + 1..32 {
            links.push(relation(
                &format!("@p{a:02}"),
                &format!("@p{b:02}"),
                "friends",
            ));
            if links.len() == 128 {
                break 'pairs;
            }
        }
    }
    let mut s = Session::new(false)?;
    let v = json!({
        "schema":"world-sketch/1", "add":people, "edit":[], "links":links, "firms":firms,
        "assumptions":[], "questions":[]
    });
    // Check the bounds before any expansion or use of duplicate entries.
    for field in ["add", "links", "firms"] {
        let mut excess = v.clone();
        let list = excess[field].as_array_mut().unwrap();
        list.push(list[0].clone());
        reject(&s, &excess, "Слишком большой пакет")?;
    }
    let text = preview(&s, &v)?.render();
    assert_eq!(text.matches("(Друзья)").count(), 128);
    let w = accept(&mut s, &v)?.world;
    assert_eq!((w.residents.len(), w.businesses.len()), (32, 32));
    assert_eq!(
        w.residents
            .values()
            .map(|r| r.relations.len())
            .sum::<usize>(),
        256
    );
    assert!(w.residents.values().all(|r| r.cash_minor == 7_500_000));
    assert!(w.businesses.values().all(|b| b.cash_minor == 500_000));
    Ok(())
}
