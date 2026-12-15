//! Casting: giving each resident a full character. A strong model writes the portrait; this
//! module holds the request, the rules that keep the cast in the brief, a lenient reader for the
//! model's JSON, and a rule-based writer for runs without a model.

use crate::model::*;
use crate::rng::{Rng, fnv1a};
use anyhow::{Result, anyhow};
use serde::{Deserialize, Serialize};
use serde_json::Value;

/// What kind of people the world is populated with.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CastBrief {
    /// Strikingly beautiful and unusually intelligent people, each with a vivid character.
    Exceptional,
    /// Ordinary people with the full range of looks and minds.
    Realistic,
}

impl CastBrief {
    pub fn parse(s: &str) -> Option<CastBrief> {
        match s {
            "exceptional" | "ideal" => Some(CastBrief::Exceptional),
            "realistic" | "ordinary" => Some(CastBrief::Realistic),
            _ => None,
        }
    }

    /// Lower bounds the code enforces whatever the model wrote.
    pub fn floors(self) -> (f32, f32) {
        match self {
            CastBrief::Exceptional => (78.0, 80.0),
            CastBrief::Realistic => (5.0, 20.0),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct CharacterRequest {
    pub id: ResidentId,
    pub name: String,
    pub sex: Sex,
    pub age: u32,
    pub city: String,
    pub district: String,
    /// The district as a person would say it ("Подільський" etc.), for the model.
    #[serde(default)]
    pub district_name: String,
    pub profession: Option<String>,
    pub wage_uah: f64,
    pub cash_uah: f64,
    pub owns_home: bool,
    pub traits: Traits,
    pub languages: Vec<(String, f32)>,
    pub date: String,
    pub brief: CastBrief,
    /// What the user wrote about a real person; to be taken as true.
    #[serde(default)]
    pub about: String,
}

/// Keeps the cast inside the brief and the numbers inside their ranges.
pub fn normalize(mut p: Portrait, brief: CastBrief) -> Portrait {
    let (attr_floor, iq_floor) = brief.floors();
    p.appearance.attractiveness = p.appearance.attractiveness.clamp(attr_floor, 99.0);
    p.mind.intelligence = p.mind.intelligence.clamp(iq_floor, 99.0);
    if !(140.0..=215.0).contains(&p.appearance.height_cm) {
        p.appearance.height_cm = if p.appearance.height_cm == 0.0 { 172.0 } else { p.appearance.height_cm.clamp(140.0, 215.0) };
    }
    p
}

fn text(v: &Value, key: &str) -> String {
    match v.get(key) {
        Some(Value::String(s)) => s.trim().to_string(),
        Some(Value::Array(a)) => a.iter().filter_map(|x| x.as_str()).collect::<Vec<_>>().join("; "),
        Some(x) if !x.is_null() && !x.is_object() => x.to_string().trim_matches('"').to_string(),
        _ => String::new(),
    }
}

fn list(v: &Value, key: &str) -> Vec<String> {
    match v.get(key) {
        Some(Value::Array(a)) => a
            .iter()
            .map(|x| match x {
                Value::String(s) => s.trim().to_string(),
                o => o.to_string(),
            })
            .filter(|s| !s.is_empty())
            .collect(),
        Some(Value::String(s)) => s.split([';', '\n']).map(|x| x.trim().to_string()).filter(|x| !x.is_empty()).collect(),
        _ => vec![],
    }
}

fn num(v: &Value, key: &str) -> f32 {
    match v.get(key) {
        Some(Value::Number(n)) => n.as_f64().unwrap_or(0.0) as f32,
        Some(Value::String(s)) => s.trim().trim_end_matches(" см").parse::<f32>().unwrap_or(0.0),
        _ => 0.0,
    }
}

fn obj<'a>(v: &'a Value, key: &str) -> &'a Value {
    v.get(key).filter(|x| x.is_object()).unwrap_or(&Value::Null)
}

/// Reads the model's JSON, tolerating missing parts and lists written as text. A portrait with no
/// essence or biography is not usable: asking again is better than a hollow person.
pub fn portrait_from_json(v: &Value) -> Result<Portrait> {
    let (a, m, pe, h, d, r, g) = (obj(v, "appearance"), obj(v, "mind"), obj(v, "personality"), obj(v, "history"), obj(v, "daily_life"), obj(v, "relationships"), obj(v, "goals"));
    let p = Portrait {
            memories: vec![],
        headline: text(v, "headline"),
        essence: text(v, "essence"),
        biography: text(v, "biography"),
        appearance: Appearance {
            height_cm: num(a, "height_cm"),
            build: text(a, "build"),
            hair: text(a, "hair"),
            eyes: text(a, "eyes"),
            skin: text(a, "skin"),
            face: text(a, "face"),
            style: text(a, "style"),
            voice: text(a, "voice"),
            distinguishing: text(a, "distinguishing"),
            attractiveness: num(a, "attractiveness"),
        },
        mind: MindProfile {
            intelligence: num(m, "intelligence"),
            talents: list(m, "talents"),
            education: text(m, "education"),
            learning_style: text(m, "learning_style"),
            way_of_thinking: text(m, "way_of_thinking"),
        },
        personality: PersonalityProfile {
            summary: text(pe, "summary"),
            temperament: text(pe, "temperament"),
            values: list(pe, "values"),
            fears: list(pe, "fears"),
            dreams: list(pe, "dreams"),
            flaws: list(pe, "flaws"),
            quirks: list(pe, "quirks"),
            humor: text(pe, "humor"),
            speech_style: text(pe, "speech_style"),
        },
        history: History {
            childhood: text(h, "childhood"),
            family: text(h, "family"),
            education_path: text(h, "education_path"),
            career: text(h, "career"),
            turning_points: list(h, "turning_points"),
        },
        daily_life: DailyLife { home: text(d, "home"), habits: list(d, "habits"), hobbies: list(d, "hobbies"), tastes: text(d, "tastes"), wardrobe: text(d, "wardrobe") },
        relationships: RelationshipsProfile { love_life: text(r, "love_life"), friends: text(r, "friends"), family_members: list(r, "family_members") },
        secrets: list(v, "secrets"),
        goals: Goals { short_term: list(g, "short_term"), long_term: list(g, "long_term") },
    };
    if p.essence.len() < 40 {
        return Err(anyhow!("the portrait has no usable 'essence'"));
    }
    if p.biography.len() < 120 {
        return Err(anyhow!("the portrait has no usable 'biography'"));
    }
    Ok(p)
}

/// The instructions and the person's facts for the casting model.
pub fn character_prompts(req: &CharacterRequest) -> (String, String) {
    let brief = match req.brief {
        CastBrief::Exceptional => "The people of this world are exceptional: strikingly beautiful or handsome, with a face and presence that people remember, and unusually intelligent, quick, witty and capable. Whatever the person's age or job, they must be visibly, memorably beautiful or handsome and visibly brilliant: describe concretely what makes people turn their heads (face, eyes, proportions, how they move, their presence), and show the intelligence through specifics (a remarkable achievement, a way of thinking, a mind that people consult). Never write them as plain, tired, mediocre or 'ordinary-looking'. Make this one a vivid individual, not a type: beauty and brilliance with their own texture, costs and contradictions (an extraordinary person still has a past, a wound, a flaw, a blind spot). Attractiveness 80-99, intelligence 82-99.",
        CastBrief::Realistic => "This is an ordinary person with the full range of looks and minds. Be true to life: attractiveness and intelligence anywhere between 15 and 90.",
    };
    let system = format!(
        r#"You are a master novelist and character designer casting the residents of a hyper-realistic life simulation set in the specified city at the start of 2019. You write one person at a time, in extraordinary concrete detail: nothing generic, nothing a hundred people could share. Use the real local geography, streets, schools, universities, foods, habits and culture of the supplied city in 2019. {brief} Respect the facts you are given (name, sex, age, district, profession, income, personality scores): your portrait must fit them and deepen them. Reply with ONE JSON object and nothing else. EVERY text value, including "essence", every appearance, mind, personality and daily-life field and every list item, must be written in RUSSIAN (never English); "essence" goes first after the headline. Schema: {{"headline": one striking line, "essence": 90-130 words in first person, in Russian, written as the person would describe themself to a stranger they trust: who they are, how they look and carry themself, how they talk, what drives and scares them, what they want this year (this is what the person's own mind will read every day), "biography": 3 rich paragraphs (700-1000 characters in total at least), "appearance": {{"height_cm": number, "build", "hair", "eyes", "skin", "face", "style", "voice", "distinguishing", "attractiveness": 0-100}}, "mind": {{"intelligence": 0-100, "talents": [3-5 items], "education", "learning_style", "way_of_thinking"}}, "personality": {{"summary", "temperament", "values": [3-5], "fears": [2-3], "dreams": [2-3], "flaws": [2-4], "quirks": [3-4], "humor", "speech_style"}}, "history": {{"childhood", "family", "education_path", "career", "turning_points": [3-5 dated events]}}, "daily_life": {{"home", "habits": [4-6], "hobbies": [3-5], "tastes", "wardrobe"}}, "relationships": {{"love_life", "friends", "family_members": [named relatives with one line each]}}, "secrets": [1-3], "goals": {{"short_term": [2-3], "long_term": [2-3]}}}}. Give every named relative and friend a name appropriate to their family and city. Every section is a direct key of the one top-level object; never wrap sections in extra braces or arrays. The JSON must be strictly valid. Do not mention that this is a simulation."#
    );
    let t = &req.traits;
    let about = if req.about.trim().is_empty() { String::new() } else { format!("\nA REAL PERSON, described by someone who knows them. Treat every fact below as true, keep the portrait faithful to it, invent only what it leaves open, and be kind and respectful (no humiliating details, no scandal, nothing sexual, no illness or crime):\n{}\n", req.about.trim()) };
    let lvl = |x: f32| if x < 0.35 { "low" } else if x < 0.65 { "medium" } else { "high" };
    let user = format!(
        "Write the portrait of this person.
Name: {}
Sex: {}
Age: {} (the date is {})
Lives in: {}, district {}
Work: {}; monthly pay about {:.0} UAH; savings about {:.0} UAH; {}
Personality scores: openness {}, conscientiousness {}, extraversion {}, agreeableness {}, neuroticism {}
Languages: {}
Person number: {} (make them unlike anyone else you might write).{}",
        req.name,
        if req.sex == Sex::Male { "male" } else { "female" },
        req.age,
        req.date,
        req.city,
        if req.district_name.is_empty() { &req.district } else { &req.district_name },
        req.profession.clone().unwrap_or_else(|| "no regular job".into()),
        req.wage_uah,
        req.cash_uah,
        if req.owns_home { "owns their flat" } else { "rents" },
        lvl(t.openness),
        lvl(t.conscientiousness),
        lvl(t.extraversion),
        lvl(t.agreeableness),
        lvl(t.neuroticism),
        req.languages.iter().map(|(l, v)| format!("{l} {:.0}%", v * 100.0)).collect::<Vec<_>>().join(", "),
        req.id,
        about
    );
    (system, user)
}

/// Reads the model's reply as JSON. Long answers from fast models often have one typical slip:
/// a section opened with a stray brace (`...},{"personality":{...}`). That is repaired by
/// dropping the stray brace and the closing brace that matched it.
pub fn parse_lenient(content: &str) -> Result<Value> {
    let c = content.trim();
    let start = c.find('{').ok_or_else(|| anyhow!("no JSON object in the reply"))?;
    let end = c.rfind('}').ok_or_else(|| anyhow!("unterminated JSON object"))?;
    if end < start {
        return Err(anyhow!("malformed JSON object"));
    }
    let mut s: Vec<char> = c[start..=end].chars().collect();
    for _ in 0..8 {
        let text: String = s.iter().collect();
        match serde_json::from_str::<Value>(&text) {
            Ok(v) => return Ok(v),
            Err(e) => {
                // Position of the error as a character index.
                let byte = line_col_to_byte(&text, e.line(), e.column());
                let idx = text[..byte.min(text.len())].chars().count().saturating_sub(1);
                let msg = e.to_string();
                if msg.contains("key must be a string") || msg.contains("expected value") || msg.contains("property name") {
                    // Look for a stray `{"` just before or at the error.
                    if let Some(open) = (idx.saturating_sub(3)..(idx + 3).min(s.len())).find(|&i| s[i] == '{' && s.get(i + 1) == Some(&'"') && i > 0 && s[..i].iter().rev().find(|c| !c.is_whitespace()) == Some(&',')) {
                        s.remove(open);
                        // The brace that matched it closes the document too early: drop that closer.
                        drop_premature_close(&mut s);
                        continue;
                    }
                }
                if msg.contains("trailing characters") {
                    drop_premature_close(&mut s);
                    continue;
                }
                return Err(anyhow!("reply is not valid JSON: {msg}"));
            }
        }
    }
    Err(anyhow!("reply is not valid JSON and could not be repaired"))
}

/// Removes the first `}` that closes the top-level object while more text follows; with none
/// such, removes the last `}`.
fn drop_premature_close(s: &mut Vec<char>) {
    let (mut depth, mut in_str, mut esc) = (0i32, false, false);
    let last = s.iter().rposition(|c| !c.is_whitespace()).unwrap_or(0);
    for i in 0..s.len() {
        let c = s[i];
        if in_str {
            if esc { esc = false } else if c == '\\' { esc = true } else if c == '"' { in_str = false }
            continue;
        }
        match c {
            '"' => in_str = true,
            '{' => depth += 1,
            '}' => {
                depth -= 1;
                if depth == 0 && i < last {
                    s.remove(i);
                    return;
                }
            }
            _ => {}
        }
    }
    if let Some(close) = s.iter().rposition(|c| *c == '}') {
        s.remove(close);
    }
}

fn line_col_to_byte(text: &str, line: usize, col: usize) -> usize {
    let mut b = 0;
    for (i, l) in text.split_inclusive('\n').enumerate() {
        if i + 1 == line {
            // serde_json counts columns in bytes.
            return (b + col.saturating_sub(1)).min(text.len());
        }
        b += l.len();
    }
    text.len()
}

fn pick<'a>(rng: &mut Rng, xs: &[&'a str]) -> &'a str {
    xs[rng.range(0, xs.len() as i64) as usize]
}

fn level3(x: f32) -> usize {
    if x < 0.35 { 0 } else if x < 0.65 { 1 } else { 2 }
}

/// A complete portrait made by rules, from tables of Russian descriptions. Deterministic, and
/// good enough to test the whole pipeline; a model writes far better.
pub fn rule_based(req: &CharacterRequest) -> Portrait {
    for_occupation(req, None)
}

pub(crate) fn for_occupation(req: &CharacterRequest, occupation: Option<&Occupation>) -> Portrait {
    let mut rng = Rng::keyed(fnv1a(req.name.as_bytes()), &[
        0xC457, req.id as u64, u64::from(req.age),
        fnv1a(req.city.as_bytes()), fnv1a(req.district.as_bytes()),
        fnv1a(req.profession.as_deref().unwrap_or("").as_bytes()),
    ]);
    let he = req.sex == Sex::Male;
    let exceptional = req.brief == CastBrief::Exceptional;
    let (af, iqf) = req.brief.floors();
    let attractiveness = (af + (99.0 - af) * rng.f64() as f32 * if exceptional { 0.9 } else { 1.0 }).min(99.0);
    let intelligence = (iqf + (99.0 - iqf) * rng.f64() as f32).min(99.0);
    let t = &req.traits;

    let (height, build) = if he {
        (rng.range(174, 195) as f32, pick(&mut rng, &["сложение средней плотности", "тонкие запястья и сутулые плечи", "широкоплечий, сильный", "мягкое телосложение", "поджарый, как бегун", "обычная фигура, плечи расслаблены"]))
    } else {
        (rng.range(162, 183) as f32, pick(&mut rng, &["сложение средней плотности", "спортивная фигура", "плотное сложение, устойчивая походка", "гибкая, как танцовщица", "мягкое телосложение", "тонкие запястья и сутулые плечи"]))
    };
    let hair = pick(&mut rng, &["густые каштановые волосы", "тёмные волосы с лёгкой волной", "светло-русые, почти золотые волосы", "чёрные блестящие волосы", "медно-рыжие волосы", "пепельный блонд"]);
    let eyes = pick(&mut rng, &["серо-зелёные глаза", "тёмно-карие, почти чёрные глаза", "ярко-голубые глаза", "янтарные глаза", "серые, очень внимательные глаза"]);
    let skin = pick(&mut rng, &["чистая светлая кожа", "ровный тёплый загар", "фарфоровая кожа с редкими веснушками", "матовая оливковая кожа"]);
    let face = pick(&mut rng, &["высокие скулы и чёткая линия подбородка", "правильные, гармоничные черты", "выразительные брови и тонкий нос", "мягкие черты и открытая улыбка"]);
    let style = pick(&mut rng, &["сдержанная элегантность, ничего лишнего", "минимализм, дорогие простые вещи", "небрежный шик: джинсы и идеально сидящий пиджак", "яркие акценты на спокойной базе", "классика с одной смелой деталью"]);
    let voice = pick(&mut rng, &["низкий, спокойный голос", "тёплый, чуть хрипловатый голос", "звонкий и быстрый голос", "негромкий голос, которого хочется слушать"]);
    let mark = pick(&mut rng, &["маленький шрам над бровью", "ямочка на одной щеке", "родинка у уголка губ", "привычка чуть склонять голову, когда слушает", "очень красивые руки", "заметная седая прядь"]);

    let thinking = pick(&mut rng, &["быстро видит закономерности и связи между далёкими вещами", "раскладывает проблему на части и находит слабое звено", "мыслит образами и аналогиями", "считает в уме и редко ошибается", "схватывает суть с полуслова"]);
    let talent = pick(&mut rng, &["математика и логика", "языки", "музыкальный слух", "переговоры и убеждение", "рисование", "память на лица и детали", "техническое чутьё", "умение писать"]);
    let hobby = pick(&mut rng, &["шахматы", "бег по утрам", "чтение допоздна", "походы в Карпаты", "игра на гитаре", "кино и разбор фильмов", "кулинария", "велосипед по набережной", "йога", "фотография города"]);
    let hobby2 = pick(&mut rng, &["теннис", "танцы", "садовые эксперименты на балконе", "старые винилы", "программирование для души", "настольные игры с друзьями"]);
    let fear = pick(&mut rng, &["остаться незамеченным(ой) и прожить не свою жизнь", "потерять близких", "зависимость от чужих решений", "бедность", "публичный провал", "одиночество"]);
    let dream = pick(&mut rng, &["построить дело, которое переживёт его автора", "объехать полмира и пожить в разных городах", "создать семью и дом, куда хочется возвращаться", "стать лучшим в своём деле", "сделать что-то по-настоящему полезное людям", "написать книгу"]);
    let flaw = pick(&mut rng, &["нетерпелив(а) к медленным людям", "слишком много на себя берёт", "упрям(а) в споре", "скрывает слабость за шуткой", "трудно просит о помощи", "перфекционист(ка) до изнеможения"]);
    let quirk = pick(&mut rng, &["всегда носит с собой блокнот", "пьёт чай, а не кофе, и спорит об этом", "заводит будильник на пять минут раньше и ждёт", "разговаривает с собой, когда думает", "помнит дни рождения всех знакомых"]);
    let hum = pick(&mut rng, &["сухой, почти незаметный юмор", "самоирония", "тёплые шутки без злости", "острый, но добрый сарказм"]);
    let speech = match level3(t.extraversion) { 0 => "говорит мало и точно, подбирает слова", 1 => "говорит ровно и по делу, с паузами", _ => "говорит живо, легко заводит разговор, жестикулирует" };
    let temper = match level3(t.neuroticism) { 0 => "очень спокойный человек", 1 => "в целом ровный, с редкими вспышками тревоги", _ => "чувствительный, сильно переживает, но не показывает" };
    let city = match req.city.as_str() {
        "kyiv" => "Киеве", "berlin" => "Берлине", "warsaw" => "Варшаве", "london" => "Лондоне",
        "new_york" => "Нью-Йорке", "tokyo" => "Токио", "lisbon" => "Лиссабоне", "san_francisco" => "Сан-Франциско",
        "lviv" => "Львове", "prague" => "Праге", "tbilisi" => "Тбилиси", "istanbul" => "Стамбуле",
        other => other,
    };
    let prof = req.profession.as_deref().map(crate::vocation::title).unwrap_or("Без постоянной работы");

    let childhood = pick(&mut rng, &[
        "В семейном альбоме много снимков двора, где соседи менялись вещами и собирались за общим столом",
        "Первые самостоятельные поездки были к родным. Было важно добраться без подсказок",
        "В доме жили сразу несколько поколений. Свободное место за столом доставалось тому, кто приходил первым",
        "Старые отделения почты и киоски запомнились по прогулкам с близкими",
        "Годы прошли между несколькими адресами. От каждого осталось по одному любимому занятию",
        "По пятницам собирались на кухне и обсуждали, что не получилось за неделю",
        "Взрослые часто работали допоздна; соседская библиотека была местом, где можно было дождаться их возвращения",
        "Менять местами полки и придумывать домашние каталоги всегда было увлекательнее уборки",
    ]);
    let childhood = if req.age < 7 { "Привычные дорожки, звуки и голоса близких задают ощущение дома" } else { childhood };
    let study = match req.age {
        0..=6 => "Пока учится дома через игру, наблюдения и вопросы",
        7..=17 => "Школа, пробует разные занятия, многое ещё выбирает",
        _ => pick(&mut rng, &[
            "Профессиональное училище и практика у наставника",
            "Вуз, но навыки из работы оказались полезнее диплома",
            "Учёба после перерыва; многое освоено самостоятельно",
            "Школа и обучение на рабочем месте",
            "Несколько прикладных курсов без полного высшего",
            "Высшее образование и короткие вечерние курсы",
        ]),
    };
    // Independent of attractiveness, sex and income. This never changes a supplied portrait.
    let track = req.profession.as_deref();
    let employed = !matches!(track, None | Some("unemployed" | "student" | "pensioner"));
    let hobby = if req.age >= 18 && rng.chance(0.075) {
        crate::vocation::CHANNEL
    } else { hobby };
    let rhythm = match req.age {
        0..=17 => "по выходным выбирает новое место для прогулки",
        _ => pick(&mut rng, &[
            crate::vocation::FAMILY, crate::vocation::CRAFT,
            if employed { crate::vocation::QUIET } else { "бережёт время для себя" },
            "в выходные обходит район пешком", "дежурит на семейной кухне",
            "расписывает покупки и время на неделю", "оставляет утро для тишины",
            "договаривается с друзьями о совместном ужине",
        ]),
    };
    let field = occupation.map(|job| job.field.as_str())
        .unwrap_or_else(|| crate::life::profession_field(track.unwrap_or_default()));
    let personal: &[&str] = match field {
        "photo" => &["обновить подборку пробных кадров", "сравнить два варианта света на съёмке"],
        "dance" => &["отработать повороты без спешки", "выделить время на новую связку движений"],
        "music" | "singing" => &["разобрать сложный фрагмент на репетиции", "записать две версии одной мелодии"],
        "acting" => &["выбрать сцену для следующей пробы", "найти партнёра для разбора диалога"],
        "writing" | "journalism" => &["набросать вопросы для разговора о районе", "проверить факты для короткой заметки"],
        "video" => &["подготовить звук к следующему эфиру", "научиться быстрее монтировать короткие видео"],
        "electronics" | "testing" | "mechanics" => &["убрать лишний этап при проверке образца", "научиться замечать брак с первого раза"],
        "retail" => &["разобрать причины расхождений в конце смены", "придумать, как объяснять правила возврата проще"],
        _ => &[],
    };
    let near_goal = match req.age {
        0..=6 => "научиться самостоятельно собирать любимую игру",
        7..=17 => pick(&mut rng, &["выбрать занятие после уроков", "вместе с другом сделать вещь для школьной выставки", "съездить в библиотеку и выбрать книгу самостоятельно"]),
        _ if track == Some("student") => pick(&mut rng, &["найти напарника для подготовки к зачёту", "записаться на практику", "составить расписание занятий без ночной зубрёжки", "предложить тему для учебного проекта"]),
        _ if track == Some("pensioner") => pick(&mut rng, &["позвонить старому знакомому", "найти удобный способ добираться на встречи", "разобрать коробку памятных вещей и подписать фотографии", "вернуться к любимому ремеслу"]),
        _ if !employed => pick(&mut rng, &["посчитать, на сколько хватит запаса", "собрать первые примеры своей работы для заказчика", "попросить человека из знакомых рассказать о своей работе"]),
        _ if rhythm == crate::vocation::QUIET => pick(&mut rng, &["оставить выходной свободным", "договориться с коллегами об обмене сменами", "заканчивать работу вовремя и не пропускать ужин"]),
        _ if rhythm == crate::vocation::FAMILY => pick(&mut rng, &["разделить домашние дела с близкими", "ввести в привычку воскресные прогулки всей семьёй", "записать рецепт из семейной тетради"]),
        _ if hobby == crate::vocation::CHANNEL && rng.chance(0.65) => "собрать короткий выпуск личного канала о районе",
        _ if !personal.is_empty() && rng.chance(0.58) => pick(&mut rng, personal),
        _ if rhythm == crate::vocation::CRAFT => pick(&mut rng, &["попросить коллегу разобрать трудный случай", "спокойно освоить один новый приём", "проверить, сколько времени отнимают переделки"]),
        _ => pick(&mut rng, &[
            "закрыть одну рабочую задачу без сверхурочных", "договориться о предсказуемом графике",
            "отложить деньги на независимый проект", "дойти до конца начатого курса",
            "вернуться к близкому человеку, с которым давно не виделись",
            "проверить одну необычную идею на практике", "перестроить быт так, чтобы оставался свободный вечер",
            "сравнить расходы и выбрать более спокойный район",
        ]),
    };
    let dream = match req.age {
        0..=6 => "узнать, как устроен город за знакомым двором",
        7..=17 => "найти людей и занятия, с которыми хочется остаться надолго",
        _ if rhythm == crate::vocation::QUIET => "годами заниматься знакомым делом и иметь время на себя",
        _ if rhythm == crate::vocation::FAMILY => "обустроить дом, где хватает места для всей семьи",
        _ if !exceptional && rng.chance(0.54) => pick(&mut rng, &[
            "всегда иметь небольшой запас денег", "вернуться к любимому занятию детства",
            "жить рядом с друзьями", "ухаживать за собственным садом",
            "знать свой район до последнего переулка", "сделать семейный альбом с историями",
        ]),
        _ => dream,
    };
    let family = pick(&mut rng, &["мать — врач, отец — инженер; есть младший брат", "родители в разводе, живёт ближе к маме; бабушка за городом", "большая семья, воскресные обеды, три двоюродные сестры в одном городе", "отец — преподаватель, мать — бухгалтер; единственный ребёнок"]);
    // A prose portrait is not evidence of a partner or other events in the simulation.
    let love = if req.age < 18 { "Пока важнее семья и дружба" } else { pick(&mut rng, &[
        "Пока нет готового ответа, сколько места в жизни отводить отношениям",
        "Ищет близости, но дорожит временем наедине с собой",
        "Предпочитает узнавать людей постепенно, не по первому впечатлению",
        "Доверяет тем, с кем можно говорить и не торопиться",
        "Старается не строить жизнь по чужому сценарию",
        "Может быть счастливым человеком и без пары",
    ]) };

    let biography = format!(
        "{name}, {age} лет. Живёт в {city} ({district}). Занятие: {job}. Рост {height:.0} см, {build}, {hair}, {eyes}. {Childhood}. {Family}. Человек {temper}; {speech}. {Hum}. Мечтает {dream}. Боится: {fear}. Недостаток: {flaw}. Любит {hobby} и {hobby2}. {Quirk}. {Love}.",
        name = req.name,
        age = req.age,
        job = prof,
        city = city,
        district = req.district,
        height = height,
        build = build,
        hair = hair,
        eyes = eyes,
        Childhood = capitalize(childhood),
        Family = capitalize(family),
        temper = temper,
        speech = speech,
        Hum = capitalize(hum),
        dream = dream,
        fear = fear,
        flaw = flaw,
        hobby = hobby,
        hobby2 = hobby2,
        Quirk = capitalize(quirk),
        Love = capitalize(love),
    );
    let opening = match level3(t.extraversion) {
        0 => "Сначала я присматриваюсь к людям. Мне легче сказать одну точную вещь, чем поддерживать разговор ради приличия.",
        1 => "Люблю, когда есть время выслушать и спокойно ответить. Не со всеми надо соглашаться, чтобы работать вместе.",
        _ => "Мне проще взяться за дело с кем-нибудь вместе. Бывает, я от разговора увлекаюсь сильнее, чем от самого задания.",
    };
    let counter = match level3(t.conscientiousness) {
        0 => "Планы у меня меняются; иногда именно из этого выходит что-то хорошее.",
        1 => "Не хочу расписать каждую минуту наперёд, но важное записываю.",
        _ => "Если обещание дано сгоряча, всё равно считаю его делом, а не словами.",
    };
    let essence = format!("Я {name}, живу в {city}. {opening} {counter} Хочу {near_goal}. Если получится, смогу {dream}.", name = req.name);
    let biography = format!("{biography}\n\nОбычно {rhythm}. Сейчас важнее всего {near_goal}. Образование: {study}.");


    let biography = if req.about.trim().is_empty() { biography } else { format!("{} {}", req.about.trim(), biography) };
    let mut portrait = normalize(
        Portrait {
            memories: vec![],
            headline: match rng.range(0, 6) {
                0 if req.age >= 18 && employed => format!("От работы к увлечению: {prof} и {hobby}"),
                1 => format!("Главное на ближайшее время — {near_goal}"),
                2 => format!("Из {district}: {hobby2} и разговоры об этом", district = req.district_name),
                3 => format!("Привычка, по которой узнают: {quirk}"),
                4 => format!("Мечта вместо готового плана: {dream}"),
                _ => format!("{}, {} лет, увлечение — {hobby}", req.name, req.age),
            },
            essence,
            biography,
            appearance: Appearance { height_cm: height, build: build.into(), hair: hair.into(), eyes: eyes.into(), skin: skin.into(), face: face.into(), style: style.into(), voice: voice.into(), distinguishing: mark.into(), attractiveness },
            mind: MindProfile {
                intelligence,
                talents: vec![talent.into()],
                education: study.into(),
                learning_style: pick(&mut rng, &["учится на практике", "читает первоисточники", "учится у людей лучше себя", "любит разбирать систему целиком"]).into(),
                way_of_thinking: thinking.into(),
            },
            personality: PersonalityProfile {
                summary: format!("{}; {}", temper, speech),
                temperament: temper.into(),
                values: vec![pick(&mut rng, &["честность", "свобода", "семья", "мастерство", "справедливость", "независимость"]).into(), pick(&mut rng, &["верность слову", "любопытство", "доброта", "результат"]).into()],
                fears: vec![fear.into()],
                dreams: vec![dream.into()],
                flaws: vec![flaw.into()],
                quirks: vec![quirk.into()],
                humor: hum.into(),
                speech_style: speech.into(),
            },
            history: History {
                childhood: childhood.into(),
                family: family.into(),
                education_path: if req.age < 7 { study.into() } else { format!("{study}. Любимая область — {talent}.") },
                career: if req.age < 14 { "Ещё нет профессии".into() } else { format!("Сейчас: {prof}. Следующий шаг — {near_goal}.") },
                turning_points: vec![
                    pick(&mut rng, &[
                        "Переезд в другой район оборвал школьную дружбу. С тех пор особенно дорожит редкими встречами.",
                        "После первой неудачи на конкурсе пришлось заново учиться принимать критику.",
                        "Долгая болезнь близкого человека изменила отношение к деньгам и работе.",
                        "В летнем лагере впервые получилось собрать собственную команду и довести общее дело до конца.",
                    ]).into(),
                    format!("Новый круг друзей появился благодаря общему интересу — {hobby2}."),
                ],
            },
            daily_life: DailyLife {
                home: if req.owns_home { "своя квартира".into() } else { "съёмное жильё".into() },
                habits: vec![quirk.into(), rhythm.into()],
                hobbies: vec![hobby.into(), hobby2.into()],
                tastes: pick(&mut rng, &["любит украинскую кухню и хороший кофе", "ценит простую еду и дорогой чай", "гурман: ходит на дегустации", "равнодушен к еде, но обожает сладкое"]).into(),
                wardrobe: style.into(),
            },
            relationships: RelationshipsProfile { love_life: love.into(), friends: "небольшой круг близких и много приятелей".into(), family_members: vec![family.into()] },
            secrets: vec![pick(&mut rng, &["тайно пишет стихи", "скрывает, насколько ему(ей) одиноко по вечерам", "когда-то отказался(ась) от большой возможности и жалеет", "помогает деньгами человеку, о котором никто не знает"]).into()],
            goals: Goals { short_term: vec![near_goal.into()], long_term: vec![dream.into()] },
        },
        req.brief,
    );
    if req.age < 16 {
        portrait.appearance.height_cm = (60. + req.age as f32 * 6.8 + rng.range(-4, 5) as f32).clamp(48., 172.);
        portrait.appearance.build = "Растёт, телосложение меняется с возрастом".into();
        // Do not describe adulthood or school milestones for preschool children.
        if req.age < 7 {
            portrait.history.turning_points = vec!["Первое любимое место для игр рядом с домом".into()];
            portrait.secrets.clear();
        }
    }
    portrait
}

fn capitalize(s: &str) -> String {
    let mut c = s.chars();
    match c.next() {
        Some(f) => f.to_uppercase().collect::<String>() + c.as_str(),
        None => String::new(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn req(id: u32, brief: CastBrief) -> CharacterRequest {
        CharacterRequest {
            id, name: "Олена Мороз".into(), sex: Sex::Female, age: 31, city: "kyiv".into(), district: "podilskyi".into(), district_name: "Podilskyi".into(),
            profession: Some("teacher".into()), wage_uah: 12000.0, cash_uah: 30000.0, owns_home: false,
            traits: Traits { openness: 0.7, conscientiousness: 0.4, extraversion: 0.3, agreeableness: 0.6, neuroticism: 0.7 },
            languages: vec![("uk".into(), 1.0)], date: "2019-01-01".into(), brief, about: String::new(),
        }
    }

    #[test]
    fn rule_based_portraits_are_complete_and_in_the_brief() {
        for id in 1..40 {
            let p = rule_based(&req(id, CastBrief::Exceptional));
            assert!(p.appearance.attractiveness >= 78.0 && p.mind.intelligence >= 80.0, "{p:?}");
            assert!(p.biography.len() > 300 && p.essence.len() > 80 && !p.personality.values.is_empty());
        }
        assert_eq!(rule_based(&req(5, CastBrief::Realistic)), rule_based(&req(5, CastBrief::Realistic)));
        assert_ne!(rule_based(&req(5, CastBrief::Realistic)), rule_based(&req(6, CastBrief::Realistic)));
    }

    #[test]
    fn the_stray_brace_slip_of_fast_models_is_repaired() {
        let bad = r#"```json
{"essence":"Я — Юлия","mind":{"intelligence":90,"talents":["a"]},{"personality":{"summary":"s — ёмкий текст","values":["v"]},"history":{"family":"f"},"goals":{"short_term":["g"]}}}
```"#;
        let v = parse_lenient(bad).unwrap();
        assert_eq!(v["personality"]["summary"], "s — ёмкий текст");
        assert_eq!(v["goals"]["short_term"][0], "g");
        assert_eq!(v["mind"]["intelligence"], 90);
        assert!(parse_lenient("not json at all").is_err());
        assert!(parse_lenient(r#"{"a": }"#).is_err());
    }

    #[test]
    fn lenient_reading_accepts_lists_as_text_and_rejects_hollow_replies() {
        let v: Value = serde_json::from_str(r#"{"essence":"I am a tall quiet engineer who loves chess and hates small talk and noise.","biography":"Длинная биография человека, который вырос в Киеве, учился в политехе, работал в стартапе и мечтает о собственной лаборатории. Он тих, внимателен и очень остроумен в узком кругу, любит бег по утрам и разбирать сложные системы.","appearance":{"height_cm":"187 см","attractiveness":"91","hair":["тёмные","короткие"]},"mind":{"intelligence":96,"talents":"математика; шахматы"},"secrets":"пишет стихи"}"#).unwrap();
        let p = portrait_from_json(&v).unwrap();
        assert_eq!(p.appearance.height_cm, 187.0);
        assert_eq!(p.appearance.hair, "тёмные; короткие");
        assert_eq!(p.mind.talents.len(), 2);
        assert_eq!(p.secrets, vec!["пишет стихи"]);
        let n = normalize(p, CastBrief::Exceptional);
        assert!(n.appearance.attractiveness >= 91.0);
        assert!(portrait_from_json(&serde_json::json!({"essence":"short"})).is_err());
    }
}

#[cfg(test)]
mod real_replies {
    use super::*;

    /// Replies a real model produced that a strict JSON parser rejects (kept outside the repo
    /// because of size; the test runs when the file is there).
    #[test]
    fn recorded_bad_replies_are_all_repaired() {
        let Ok(text) = std::fs::read_to_string("/tmp/claude-0/s/521126245532/scratchpad/bad-replies.json") else { return };
        let replies: Vec<String> = serde_json::from_str(&text).unwrap();
        for r in &replies {
            let v = parse_lenient(r).unwrap_or_else(|e| panic!("{e:#}"));
            portrait_from_json(&v).unwrap();
        }
    }
}
