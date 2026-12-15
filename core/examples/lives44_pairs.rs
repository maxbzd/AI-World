//! Reproducible 30-day comparisons, plus an explicitly separate demonstration cast.
//! No external API, no input saves. Refuse an existing output path.
use aiworld_core::{
    casting::CastBrief,
    events::Event,
    life::Change,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::{Delta, Occupation, WorkSchedule::*},
    pack::Pack,
    rng::fnv1a,
    sim::Sim,
    studio::Founder,
    vocation::*,
    world::World,
};
use anyhow::{Result, ensure};
use serde_json::{Value, json};
use std::{fs, path::Path, time::Instant};

fn pack() -> Result<Pack> {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

// Deliberately hand-authored demonstration, never sampled in the comparisons.
// Headline, first-person motive, near plan, long plan, hobby. Founders keep their
// separately drawn personality, family and city; no earnings or successes authored.
const STORIES: [(&str, &str, &str, &str, &str); 18] = [
    (
        "Сначала второй замер",
        "Пока соседняя смена спорит о цифрах, я сверяю образцы.",
        "сравнить две партии на линии",
        "сократить число повторных проверок",
        "настольный теннис",
    ),
    (
        "Свет у окна",
        "У меня нет студии. Пробные кадры снимаем на лестнице у большого окна.",
        "обновить три кадра для кастинга",
        "работать на съёмках в своём городе",
        "походы за город",
    ),
    (
        "Дневник двора",
        "Меня интересует, почему люди помнят старые названия улиц.",
        "собрать рассказы соседей",
        "сохранить истории своего района",
        "история транспорта",
    ),
    (
        "Тихая репетиция",
        "Вечером играю в наушниках, чтобы не будить соседей.",
        "разобрать трудный переход",
        "выступать в небольших залах",
        "воскресные велопоездки",
    ),
    (
        "Разворот без спешки",
        "На пробах я тороплюсь. Хочу научиться держать свой темп.",
        "записать проход на видео",
        "совмещать показы с учёбой",
        "рисование с натуры",
    ),
    (
        "Эфир после ужина",
        "Чат просит выпуск чаще, а я не хочу занимать эфиром каждый вечер.",
        "проверить громкость двух микрофонов",
        "содержать себя заказами без ночных смен",
        "коллекция винила",
    ),
    (
        "Пауза в диалоге",
        "Иногда полезнее выслушать партнёра, чем громко сказать свою реплику.",
        "найти партнёра для читки",
        "играть в постоянной труппе",
        "шахматы",
    ),
    (
        "Второй голос",
        "Я слышу, где тяжело солисту, и люблю подхватывать мелодию.",
        "подготовить новую гармонию",
        "петь в камерном ансамбле",
        "сад на балконе",
    ),
    (
        "За кулисами",
        "Зрителям не обязательно знать, кто вовремя переключил свет.",
        "проверить переход между сценами",
        "остаться в технической команде театра",
        "плёночная фотография",
    ),
    (
        "Шум станка",
        "У знакомой линии свой звук. Хочу, чтобы новичкам было проще его различать.",
        "записать признаки остановки",
        "наставлять стажёров на предприятии",
        "походы с палаткой",
    ),
    (
        "Три одинаковых вопроса",
        "Повторное обращение чаще говорит о непонятной инструкции, чем о человеке.",
        "сгруппировать похожие обращения",
        "вести обучение в службе поддержки",
        "сбор пазлов",
    ),
    (
        "Архив туманов",
        "В старых газетах замечаю прогнозы и ищу подтверждение по снимкам улиц.",
        "проверить прогноз по городской хронике",
        "собрать открытый архив наблюдений",
        "поиск старых открыток",
    ),
    (
        "После закрытия кассы",
        "У кассы слышу маленькие истории. Пишу о районе, а не о покупателях.",
        "подготовить заметку о районе",
        "сохранить надёжную смену и собственный канал",
        "личный канал о городе",
    ),
    (
        "Время для двора",
        "Теперь утром можно не спешить на работу и спокойно встретиться с друзьями.",
        "позвать соседей на прогулку",
        "каждое лето ездить к родным",
        "выращивание цветов",
    ),
    (
        "До первой пары",
        "В библиотеке с утра тише всего, поэтому готовлюсь к семинарам там.",
        "закрыть зачёт без ночной зубрёжки",
        "получить диплом",
        "любительский волейбол",
    ),
    (
        "Между двумя работами",
        "Я выбираю подходящий график, а пока внимательно считаю расходы.",
        "сравнить доступные вакансии",
        "найти постоянную работу рядом с домом",
        "починка велосипедов",
    ),
    (
        "Станок останется до завтра",
        "Мне нравится работать на заводе. После смены я закрываю шкафчик и иду на рыбалку.",
        "сохранить привычный ритм",
        "остаться на заводе без сверхурочных",
        "рыбалка",
    ),
    (
        "Воскресный стол",
        "На заводе я знаю свою работу. Дома у нас ждут, когда все соберутся за большим столом.",
        "устроить воскресный обед",
        "оставлять выходные семье",
        "домашняя выпечка",
    ),
];

fn setup(path: &Path, seed: u64, arm: usize, demo: bool) -> Result<Sim> {
    ensure!(!path.try_exists()?, "Only new output paths accepted");
    let n = if demo { 18 } else { 12 };
    let mut s = Sim::create_studio(path, pack()?, seed, n, brain())?;
    s.store.meta_set("studio", "pending")?;
    s.cast_batch(CastBrief::Realistic, None, true, |_, _, _| {})?;
    let mut roster: Vec<_> = s
        .world
        .residents
        .values()
        .map(|r| Founder::from_resident(r, s.world.start))
        .collect();
    let profiles = [
        ("Контролёр линии", "testing", Shifts),
        ("Фотомодель", "photo", FullTime),
        ("Автор канала", "writing", FullTime),
        ("Музыкант", "music", FullTime),
        ("Подиумная модель", "dance", PartTime),
        ("Стример", "video", Freelance),
        ("Актёр", "acting", Shifts),
        ("Певец", "singing", PartTime),
        ("Художник по свету", "electronics", Shifts),
        ("Оператор линии", "mechanics", Shifts),
        ("Аналитик службы поддержки", "data", FullTime),
        ("Архивист туманных прогнозов", "evidence", PartTime),
        ("cashier", "", FullTime),
        ("pensioner", "", FullTime),
        ("student", "", FullTime),
        ("unemployed", "", FullTime),
        ("factory_worker", "", FullTime),
        ("factory_worker", "", FullTime),
    ];
    for (i, f) in roster
        .iter_mut()
        .enumerate()
        .take(if demo { profiles.len() } else { 1 })
    {
        let (title, field, schedule) = profiles[if demo { i } else { arm }];
        f.age = match title {
            "student" => 21,
            "pensioner" => 72,
            _ => 29 + i as u32,
        };
        f.occupation = (!field.is_empty()).then(|| Occupation {
            field: field.into(),
            schedule,
        });
        f.profession = Some(title.into());
        f.cash = 42_000.;
        f.wage = match title {
            "student" => 1500.,
            "pensioner" => 3500.,
            "unemployed" => 0.,
            _ if schedule == Freelance => 0.,
            _ if schedule == PartTime => 7000.,
            _ => 14_000.,
        };
        let p = &mut f.portrait;
        // Neutralize text referring to the original pack draw; all personality and
        // preferences, family facts, city and body are identical between pair members.
        p.biography =
            "Знает окрестности с детства. Часто ходит пешком и запоминает необычные вывески."
                .into();
        p.headline = "Всё начинается с прогулки".into();
        p.history.career = "Предпочитает пробовать новое на практике".into();
        p.essence = "Мне нравится замечать перемены на знакомых улицах.".into();
        if demo {
            let (headline, motive, near, far, hobby) = STORIES[i];
            p.headline = headline.into();
            p.essence = motive.into();
            p.biography = format!(
                "{}. {motive} На ближайшее время в планах — {near}.",
                p.history.childhood
            );
            p.history.career = format!("Личная цель — {far}.");
            p.history.education_path = match i {
                14 => "Учится и готовится к сессии",
                13 => "Вспоминает практику и опыт до выхода на пенсию",
                _ => "Любит осваивать новое на конкретных примерах",
            }
            .into();
            p.history.turning_points = vec![format!("На досуге появилось увлечение: {hobby}.")];
            p.daily_life.hobbies = vec![hobby.into()];
            p.daily_life.habits = vec![
                match i {
                    13..=15 => "планирует неделю заранее",
                    16 => "не берёт работу на дом",
                    17 => "оставляет вечера для близких",
                    _ => "после дела разбирает ошибки",
                }
                .into(),
            ];
            p.goals.short_term = vec![near.into()];
            p.goals.long_term = vec![far.into()];
            p.personality.dreams = p.goals.long_term.clone();
        }
        f.validate(&s)?;
    }
    let rev = format!("{:016x}", s.world.digest());
    s.start_cast(roster, &rev)?;
    Ok(s)
}

fn signature(s: &Sim) -> Result<(u64, u64)> {
    Ok((
        s.world.digest(),
        fnv1a(&serde_json::to_vec(&s.store.load_events()?)?),
    ))
}

fn one(path: &Path, seed: u64, arm: usize) -> Result<(u64, Value)> {
    let mut s = setup(path, seed, arm, false)?;
    let t = s.world.start;
    let mut controls = Vec::new();
    for r in s.world.residents.values() {
        let mut f = Founder::from_resident(r, t);
        if f.id == 1 {
            f.profession = None;
            f.occupation = None
        }
        controls.push(f)
    }
    let key = fnv1a(&serde_json::to_vec(&controls)?);
    let initial = s.world.residents[&1].profession.clone();
    let now = Instant::now();
    s.run_until(t.plus_days(15))?;
    let half = signature(&s)?;
    drop(s);
    let mut s = Sim::open_saved(path, pack()?, brain())?;
    ensure!(signature(&s)? == half, "day 15 failed {seed}/{arm}");
    s.run_until(t.plus_days(30))?;
    let split_ms = now.elapsed().as_millis();
    let saved = signature(&s)?;
    drop(s);
    let s = Sim::open_saved(path, pack()?, brain())?;
    ensure!(signature(&s)? == saved, "day 30 failed {seed}/{arm}");
    let now = Instant::now();
    let mut uninterrupted = setup(Path::new(":memory:"), seed, arm, false)?;
    uninterrupted.run_until(t.plus_days(30))?;
    let run_ms = now.elapsed().as_millis();
    ensure!(
        signature(&uninterrupted)? == saved,
        "resume differed from continuous {seed}/{arm}"
    );
    let mut minutes = 0;
    let mut optional = 0;
    let mut decisions = Vec::new();
    let mut history = vec![];
    let mut refused = vec![];
    let mut records = 0;
    let mut attempts = [0u32; 3];
    let mut work = 0;
    let mut calendar = 0;
    let mut replay = World::default();
    for (at, e) in s.store.load_events()? {
        while calendar < 30 && t.plus_days(calendar) < at {
            if let Some(r) = replay.residents.get(&1).filter(|r| r.alive) {
                work += work_minutes(r, t.plus_days(calendar));
            }
            calendar += 1;
        }
        replay.apply(at, &e);
        records += 1;
        if let Event::ActionResolved {
            id: 1,
            actions,
            intent,
        } = e
        {
            decisions.push(intent);
            for a in actions {
                minutes += a.minutes;
                if !a.ok {
                    refused.push(a.note.clone());
                }
                for (_, d) in a.effects {
                    if let Delta::Life { record } = d
                        && let Change::Session { entry, .. } = *record
                    {
                        let j = match entry.activity.as_str() {
                            PREPARE | HOBBY_PREPARE => 0,
                            RESULT | HOBBY_RESULT => 1,
                            REFUSAL | HOBBY_REFUSAL => 2,
                            _ => continue,
                        };
                        attempts[j] += 1;
                        optional += entry.minutes;
                        history.push(format!("{}: {}", at.date_string(), entry.note));
                    }
                }
            }
        }
    }
    while calendar < 30 {
        if let Some(r) = replay.residents.get(&1).filter(|r| r.alive) {
            work += work_minutes(r, t.plus_days(calendar));
        }
        calendar += 1;
    }
    let r = &s.world.residents[&1];
    ensure!(
        r.life.earned_wages <= 1_400_000,
        "unexpected primary payment"
    );
    let out = json!({"seed":seed,"arm":arm,"initial":initial,"last":r.profession,"history":history,"attempts":attempts,"decisions":decisions,"refused_commands":refused.len(),"reasons":refused,"shift_minutes":work,"action_minutes":minutes,"vocation_minutes":optional,"primary_net_uah":r.life.earned_wages as f64/100.,"creator_uah":r.life.earned_creator as f64/100.,"final_cash_uah":r.cash_minor as f64/100.,"events":records,"continuous_ms":run_ms,"with_reload_ms":split_ms,"state":format!("{:016x}",saved.0),"events_hash":format!("{:016x}",saved.1)});
    drop(s);
    fs::remove_file(path)?;
    Ok((key, out))
}

/// No edits to founders or their goals. Screen for observed difficulties, not transfers.
fn observe() -> Result<()> {
    for seed in 44001..=44008 {
        let mut s = Sim::create_studio(":memory:".as_ref(), pack()?, seed, 24, brain())?;
        s.store.meta_set("studio", "pending")?;
        s.cast_batch(CastBrief::Realistic, None, true, |_, _, _| {})?;
        let roster = s
            .world
            .residents
            .values()
            .map(|r| Founder::from_resident(r, s.world.start))
            .collect();
        let rev = format!("{:016x}", s.world.digest());
        s.start_cast(roster, &rev)?;
        let original = s.world.clone();
        s.run_until(s.world.start.plus_days(60))?;
        for (id, r) in &s.world.residents {
            if r.profession != original.residents[id].profession || !r.alive {
                continue;
            }
            if let Some(path) = s.world.paths.get(id) {
                let evidence:Vec<_>=path.history.iter()
                    .filter(|e|matches!(e.activity.as_str(),REFUSAL|RESULT|PREPARE))
                    .map(|e|json!({"date":e.at.date_string(),"state":e.activity,"field":e.subject,"note":e.note}))
                    .collect();
                if !evidence.is_empty() {
                    println!(
                        "{}",
                        json!({"seed":seed,"id":id,"profession":r.profession,"evidence":evidence})
                    );
                }
            }
        }
    }
    Ok(())
}

fn main() -> Result<()> {
    let arg = std::env::args().nth(1);
    if arg.as_deref() == Some("--observe") {
        return observe();
    }
    if arg.as_deref() == Some("--demo") {
        let file = std::env::args().nth(2).expect("new demo path");
        let db = Path::new(&file);
        let s = setup(db, 44001, 0, true)?;
        let before = signature(&s)?;
        drop(s);
        let s = Sim::open_saved(db, pack()?, brain())?;
        ensure!(signature(&s)? == before);
        println!(
            "demo: {} residents; {:016x}",
            s.world.residents.len(),
            before.0
        );
        return Ok(());
    }
    let (begin, n) = if arg.as_deref() == Some("--dev") {
        (44001, 8)
    } else {
        (44401 + arg.as_deref().unwrap_or("0").parse::<u64>()?, 12)
    };
    let dir = std::env::temp_dir().join(format!("lives44-pairs-{}", std::process::id()));
    fs::create_dir(&dir)?;
    for seed in begin..begin + n {
        let path = dir.join(format!("{seed}.db"));
        let (a, first) = one(&path, seed, 0)?;
        let (b, second) = one(&path, seed, 1 + ((seed - begin) % 3) as usize)?;
        ensure!(a == b, "another variable changed in pair {seed}");
        println!(
            "{}",
            json!({"matched":format!("{a:016x}"),"a":first,"b":second})
        );
    }
    fs::remove_dir(dir)?;
    Ok(())
}
