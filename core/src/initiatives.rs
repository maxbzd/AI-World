//! Open-ended proposals. Only the judge can emit a recorded transition.
//! Text describes the attempt; it never specifies rewards or success.
use crate::{
    life,
    mind::{ReflectResponse, ResidentView},
    model::{Delta, Primitive, ResidentId, ResolvedAction, Stat},
    rng::Rng,
    time::{MIN_PER_DAY, SimTime},
    world::World,
};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Track {
    Venture,
    Research,
    Civic,
    Art,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Propose {
        title: String,
        need: String,
        method: String,
        field: String,
        track: Track,
        parent: Option<u32>,
        invite: Option<ResidentId>,
    },
    Reply {
        id: u32,
        accept: bool,
    },
    Work {
        id: u32,
        note: String,
    },
    Publish {
        id: u32,
        fee_uah: u16,
    },
    Adopt {
        id: u32,
    },
    Stop {
        id: u32,
    },
}

#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Stage {
    Draft,
    Prototype,
    Testing,
    Ready,
    Published,
    Stopped,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Step {
    pub at: SimTime,
    pub who: ResidentId,
    pub note: String,
    pub passed: bool,
    pub cost_minor: i64,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Card {
    pub id: u32,
    pub owner: ResidentId,
    pub partner: Option<ResidentId>,
    pub invite: Option<ResidentId>,
    pub title: String,
    pub need: String,
    pub method: String,
    pub field: String,
    pub track: Track,
    pub parent: Option<u32>,
    pub stage: Stage,
    pub created: SimTime,
    pub updated: SimTime,
    pub attempts: u8,
    pub fee_uah: u16,
    pub users: u32,
    pub owner_work: bool,
    pub partner_work: bool,
}

impl Card {
    fn team(&self, who: ResidentId) -> bool {
        self.owner == who || self.partner == Some(who)
    }
    fn active(&self) -> bool {
        !matches!(self.stage, Stage::Published | Stage::Stopped)
    }
    fn owes_work(&self, who: ResidentId) -> bool {
        if who == self.owner {
            !self.owner_work
        } else {
            !self.partner_work
        }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Idea {
    pub card: Card,
    pub steps: Vec<Step>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum Record {
    Save { card: Card, step: Option<Step> },
    Use { id: u32 },
}

#[derive(Clone, Debug, Default, Serialize)]
pub struct Registry {
    pub items: BTreeMap<u32, Idea>,
    own: BTreeMap<ResidentId, BTreeSet<u32>>,
    public: Vec<u32>,
    adopted: BTreeMap<ResidentId, BTreeMap<u32, SimTime>>,
    last: BTreeMap<ResidentId, SimTime>,
}

impl Registry {
    pub fn apply(&mut self, who: ResidentId, t: SimTime, record: &Record) {
        self.last.insert(who, t);
        match record {
            Record::Save { card, step } => {
                let id = card.id;
                if !self.items.contains_key(&id) {
                    self.own.entry(card.owner).or_default().insert(id);
                    if let Some(peer) = card.invite {
                        self.own.entry(peer).or_default().insert(id);
                    }
                }
                if card.stage == Stage::Published {
                    self.public.push(id);
                }
                let idea = self.items.entry(id).or_insert_with(|| Idea {
                    card: card.clone(),
                    steps: vec![],
                });
                idea.card = card.clone();
                if let Some(s) = step {
                    idea.steps.push(s.clone());
                }
            }
            Record::Use { id } => {
                if self
                    .adopted
                    .entry(who)
                    .or_default()
                    .insert(*id, t)
                    .is_none()
                {
                    if let Some(item) = self.items.get_mut(id) {
                        item.card.users += 1;
                    }
                }
            }
        }
    }

    pub fn close_for(&mut self, who: ResidentId, at: SimTime) {
        for id in self.own.get(&who).into_iter().flatten() {
            let Some(item) = self.items.get_mut(id) else {
                continue;
            };
            let c = &mut item.card;
            if c.active() && c.team(who) {
                c.stage = Stage::Stopped;
                c.invite = None;
                c.updated = at;
            } else if c.invite == Some(who) {
                c.invite = None;
            }
        }
    }

    pub fn personal(&self, who: ResidentId) -> impl Iterator<Item = &Idea> {
        self.own
            .get(&who)
            .into_iter()
            .flatten()
            .rev()
            .filter_map(|i| self.items.get(i))
            .filter(move |x| x.card.team(who) || x.card.invite == Some(who))
    }

    pub fn used(&self, who: ResidentId, id: u32) -> bool {
        self.adopted
            .get(&who)
            .is_some_and(|ids| ids.contains_key(&id))
    }

    pub fn source_ids(&self, who: ResidentId, t: SimTime) -> Vec<u32> {
        let mut sources: Vec<_> = self
            .adopted
            .get(&who)
            .into_iter()
            .flatten()
            .filter_map(|(&id, &at)| (at <= t).then_some((at, id)))
            .collect();
        sources.sort_unstable_by(|a, b| b.cmp(a));
        sources.into_iter().take(12).map(|(_, id)| id).collect()
    }

    pub fn view(&self, who: ResidentId, t: SimTime) -> Vec<Card> {
        let mut visible: Vec<_> = self
            .personal(who)
            .filter(|i| i.card.active() && i.card.updated <= t)
            .map(|i| i.card.clone())
            .collect();
        // A small public shelf plus one recently used source for follow-up ideas.
        let last = self.source_ids(who, t).first().copied();
        if let Some(id) = last {
            let c = &self.items[&id].card;
            if c.updated <= t {
                visible.push(c.clone());
            }
        }
        visible.extend(
            self.public
                .iter()
                .rev()
                .take(20)
                .map(|id| &self.items[id].card)
                .filter(|c| c.updated <= t && !c.team(who) && !self.used(who, c.id))
                .take(3)
                .cloned(),
        );
        visible
    }

    fn slots(&self, who: ResidentId) -> usize {
        self.personal(who).filter(|i| i.card.active()).count()
    }
}

fn clean(text: &str, limit: usize) -> bool {
    !text.trim().is_empty() && text.chars().count() <= limit && !text.chars().any(char::is_control)
}

fn norm(s: &str) -> String {
    s.chars()
        .filter(|c| c.is_alphanumeric())
        .flat_map(char::to_lowercase)
        .collect()
}

fn stage_name(stage: Stage) -> &'static str {
    match stage {
        Stage::Draft => "замысел",
        Stage::Prototype => "прототип",
        Stage::Testing => "проверка",
        Stage::Ready => "готово к публикации",
        Stage::Published => "опубликовано",
        Stage::Stopped => "работа прекращена",
    }
}

pub fn resolve(
    w: &World,
    who: ResidentId,
    t: SimTime,
    cash: i64,
    action: &Action,
) -> Result<ResolvedAction, &'static str> {
    let book = &w.initiatives;
    let r = w.residents.get(&who).ok_or("Нет участника")?;
    if !life::available(r, t) || r.age(t) < 18 {
        return Err("Инициативы доступны взрослым жителям");
    }
    if book
        .last
        .get(&who)
        .is_some_and(|last| t.0 - last.0 < MIN_PER_DAY)
    {
        return Err("Следующий шаг возможен через сутки");
    }
    let get = |id: &u32| {
        book.items
            .get(id)
            .filter(|i| i.card.updated <= t)
            .ok_or("Нет доступной инициативы")
    };
    let mut a = ResolvedAction::new(Primitive::Initiative {
        action: action.clone(),
    });
    let mut price = 0i64;
    let mut step = None;
    let mut skill = None;
    let mut text = String::new();
    let mut c = match action {
        Action::Propose {
            title,
            need,
            method,
            field,
            track,
            parent,
            invite,
        } => {
            if !clean(title, 64)
                || norm(title).len() < 2
                || !clean(need, 180)
                || !clean(method, 240)
                || norm(need).is_empty()
                || norm(method).is_empty()
                || !life::SUBJECTS.iter().any(|s| s.0 == field.as_str())
            {
                return Err("Укажите название, проблему, способ и существующий навык");
            }
            if book.slots(who) >= 2 {
                return Err("Сначала завершите текущую работу");
            }
            if book.personal(who).any(|i| {
                i.card.owner == who
                    && (norm(&i.card.title) == norm(title)
                        || (norm(&i.card.need) == norm(need)
                            && norm(&i.card.method) == norm(method)))
            }) {
                return Err("Уже записано. Измените замысел");
            }
            if let Some(id) = parent {
                let src = &get(id)?.card;
                if src.stage != Stage::Published
                    || !(book.used(who, *id) || src.team(who))
                    || norm(method) == norm(&src.method)
                {
                    return Err("Для продолжения нужен освоенный источник и новый способ");
                }
            }
            if let Some(peer) = invite {
                if *peer == who
                    || !w
                        .residents
                        .get(peer)
                        .is_some_and(|p| p.alive && p.age(t) >= 18)
                    || !(r.relations.contains_key(peer) || r.threads.contains_key(peer))
                    || book.slots(*peer) >= 2
                {
                    return Err("Нужен свободный взрослый знакомый");
                }
            }
            let id = book
                .items
                .keys()
                .next_back()
                .copied()
                .unwrap_or(0)
                .checked_add(1)
                .ok_or("Лимит инициатив")?;
            a.minutes = 30;
            Card {
                id,
                owner: who,
                title: title.trim().into(),
                need: need.trim().into(),
                method: method.trim().into(),
                field: field.clone(),
                track: *track,
                parent: *parent,
                invite: *invite,
                partner: None,
                stage: Stage::Draft,
                created: t,
                updated: t,
                attempts: 0,
                fee_uah: 0,
                users: 0,
                owner_work: false,
                partner_work: false,
            }
        }
        Action::Reply { id, accept } => {
            let mut c = get(id)?.card.clone();
            if c.invite != Some(who) || !c.active() {
                return Err("Нет приглашения");
            }
            c.invite = None;
            if *accept {
                c.partner = Some(who);
            }
            text = if *accept {
                " · Приглашение принято"
            } else {
                " · Отказ от участия"
            }
            .into();
            a.minutes = 10;
            c
        }
        Action::Work { id, note } => {
            let idea = get(id)?;
            let mut c = idea.card.clone();
            if !c.team(who) || !c.active() || c.stage == Stage::Ready || c.invite.is_some() {
                return Err("Этап работы недоступен");
            }
            if t.0 - c.updated.0 < MIN_PER_DAY {
                return Err("Предыдущий шаг слишком недавний");
            }
            if !clean(note, 220)
                || norm(note).is_empty()
                || idea.steps.iter().any(|s| norm(&s.note) == norm(note))
            {
                return Err("Нужно новое описание работы");
            }
            if c.partner.is_some() && c.owner_work != c.partner_work && !c.owes_work(who) {
                return Err("Теперь нужна часть работы второго автора");
            }
            let (minutes, fee) = match c.track {
                Track::Research => (120, 120),
                Track::Venture => (90, 80),
                Track::Art => (75, 20),
                Track::Civic => (60, 0),
            };
            a.minutes = minutes;
            price = (fee as f64 * 100. * w.price_level.max(1.)).round() as i64;
            c.attempts += 1;
            if who == c.owner {
                c.owner_work = true;
            } else {
                c.partner_work = true;
            }
            let mut rng = Rng::keyed(
                w.seed,
                &[0x1deaf, *id as u64, c.attempts as u64, who as u64],
            );
            let level = life::effective(w, r, &c.field, t);
            let chance = 0.25
                + 0.004 * level
                + 0.18 * r.traits.conscientiousness
                + 0.001 * r.body.energy
                + if c.parent.is_some() { 0.06 } else { 0. }
                - if c.track == Track::Research { 0.12 } else { 0. };
            let passed = rng.chance(chance.clamp(0.12, 0.93) as f64);
            if passed {
                c.stage = match c.stage {
                    Stage::Draft => Stage::Prototype,
                    Stage::Prototype => Stage::Testing,
                    Stage::Testing => Stage::Ready,
                    other => other,
                };
            } else {
                text = " · Попытка не удалась".into();
            }
            if c.attempts >= 9 && c.stage != Stage::Ready {
                c.stage = Stage::Stopped;
            }
            step = Some(Step {
                at: t,
                who,
                note: note.trim().into(),
                passed,
                cost_minor: price,
            });
            skill = Some(c.field.clone());
            c
        }
        Action::Publish { id, fee_uah } => {
            let mut c = get(id)?.card.clone();
            if c.owner != who
                || c.stage != Stage::Ready
                || !c.owner_work
                || (c.partner.is_some() && !c.partner_work)
            {
                return Err("Результат ещё не готов");
            }
            if *fee_uah > 500 || (*fee_uah > 0 && c.track != Track::Venture) {
                return Err("Только для коммерческого продукта: до 500 грн");
            }
            c.stage = Stage::Published;
            c.fee_uah = *fee_uah;
            a.minutes = 30;
            c
        }
        Action::Adopt { id } => {
            let c = get(id)?.card.clone();
            if c.stage != Stage::Published || c.team(who) || book.used(who, *id) {
                return Err("Нет нового доступного результата");
            }
            a.minutes = 60;
            price = i64::from(c.fee_uah) * 100;
            if price > 0 {
                let mut authors = vec![c.owner];
                if let Some(id) = c.partner {
                    authors.push(id);
                }
                let share = price / authors.len() as i64;
                for id in authors {
                    if !w
                        .residents
                        .get(&id)
                        .is_some_and(|p| p.alive && p.cash_minor.checked_add(share).is_some())
                    {
                        return Err("Получатель недоступен");
                    }
                    a.effects.push((id, Delta::Cash { amount: share }));
                }
            }
            text = " · Первое применение".into();
            skill = Some(c.field.clone());
            c
        }
        Action::Stop { id } => {
            let mut c = get(id)?.card.clone();
            if !c.active() || !c.team(who) {
                return Err("Нет открытой работы");
            }
            c.stage = Stage::Stopped;
            c.invite = None;
            a.minutes = 10;
            c
        }
    };
    if price > cash.max(0) {
        return Err("Не хватает средств");
    }
    let energy = a.minutes as f32 / 10.;
    if r.body.energy < energy + 10. {
        return Err("Недостаточно сил");
    }
    if price > 0 {
        a.effects.push((who, Delta::Cash { amount: -price }));
    }
    a.effects.push((
        who,
        Delta::Stat {
            stat: Stat::Energy,
            d: -energy,
        },
    ));
    if let Some(key) = skill {
        a.effects.push((
            who,
            life::experience(w, r, t, &key, "experience", a.minutes),
        ));
    }
    a.note = format!("«{}» №{} · {}{}", c.title, c.id, stage_name(c.stage), text);
    let record = if matches!(action, Action::Adopt { .. }) {
        Record::Use { id: c.id }
    } else {
        c.updated = t;
        Record::Save { card: c, step }
    };
    a.effects.push((
        who,
        Delta::Initiative {
            record: Box::new(record),
        },
    ));
    a.ok = true;
    Ok(a)
}

/// Procedural composition for offline play. LLMs may supply entirely different text.
pub fn concept(v: &ResidentView, rng: &mut Rng) -> Action {
    let track = match rng.weighted(&[
        if v.my_business.is_some() { 3. } else { 1. },
        0.3 + 1.6 * v.traits.openness as f64,
        0.3 + 1.4 * v.traits.agreeableness as f64,
        0.4 + v.traits.extraversion as f64,
    ]) {
        0 => Track::Venture,
        1 => Track::Research,
        2 => Track::Civic,
        _ => Track::Art,
    };
    let targets = [
        (
            "Ночная смена",
            "Люди со сменной работой пропускают дневные занятия",
        ),
        (
            "Новый адрес",
            "После переезда трудно найти собеседника по интересам",
        ),
        (
            "Первый заказ",
            "Начинающим мастерам не хватает первых заказов и отзывов",
        ),
        (
            "Звуки улиц",
            "Пожилые соседи хотят сохранить память об исчезающих местах",
        ),
        (
            "По пути",
            "Жители окраин тратят слишком много времени на дорогу",
        ),
        (
            "Общий двор",
            "Соседям негде обмениваться инструментами и опытом",
        ),
        (
            "Два языка",
            "Новым жителям трудно объясняться в местных магазинах",
        ),
        (
            "Первая сцена",
            "У начинающих артистов нет места для репетиций",
        ),
        (
            "Второй шанс",
            "Вещи выбрасывают, потому что трудно найти мастера",
        ),
        (
            "Тихий час",
            "Фрилансерам не хватает тихих мест рядом с домом",
        ),
    ];
    let profession = life::profession_field(v.job.as_deref().unwrap_or(""));
    let familiar = match profession {
        "medicine" | "hospitality" => 0,
        "teaching" => 1,
        "retail" | "marketing" | "sales" => 2,
        "journalism" => 3,
        "driving" => 4,
        "construction" => 5,
        "coding" | "design" => 9,
        "mechanics" | "engineering" => 8,
        _ if v.languages.len() > 1 => 6,
        _ if v.job.is_none() => 2,
        _ => 7,
    };
    let target = if rng.chance(0.62 - 0.32 * v.traits.openness as f64) {
        targets[familiar]
    } else {
        *rng.pick(&targets)
    };
    let medium = *rng.pick(&[
        ("карта", "карту мест с заметками жителей", "navigation"),
        (
            "обмен",
            "обмен свободными часами между соседями",
            "planning",
        ),
        (
            "маршрут",
            "звуковой маршрут с историями участников",
            "music",
        ),
        (
            "мастерская",
            "передвижную мастерскую с записью по районам",
            "craft",
        ),
        ("пары", "подбор пар по навыкам и расписанию", "coding"),
        (
            "архив",
            "архив коротких рассказов с поиском по теме",
            "writing",
        ),
        ("клуб", "клуб с меняющимися ведущими", "mentoring"),
        (
            "игра",
            "кооперативную игру с заданиями от участников",
            "design",
        ),
    ]);
    let method = match track {
        Track::Research => format!(
            "Проверить, меняет ли участие в проекте «{}» число повторных встреч. Сравнить с обычным расписанием.",
            medium.0
        ),
        Track::Venture => format!(
            "Предложить {} по подписке. Измерить, сколько людей захотят продлить доступ.",
            medium.1
        ),
        Track::Civic => format!(
            "Организовать {} с добровольцами. Собрать отзывы участников.",
            medium.1
        ),
        Track::Art => format!(
            "Превратить {} в совместный спектакль. Зрители выбирают продолжение.",
            medium.1
        ),
    };
    let field = if v.job.is_some() && rng.chance(0.45) {
        profession
    } else if track == Track::Research {
        "statistics"
    } else {
        medium.2
    };
    let parent = v.initiatives.iter().find(|c| {
        c.stage == Stage::Published
            && v.sources.contains(&c.id)
            && c.method != method
            && rng.chance(0.65)
    });
    let invite = if rng.chance(0.16 + 0.48 * v.traits.extraversion as f64) {
        v.people
            .iter()
            .filter(|p| {
                p.age >= 18
                    && p.closeness >= 0.
                    && (p.closeness >= 0.10 || v.threads.iter().any(|t| t.with_id == p.id))
            })
            .max_by_key(|p| {
                let related = p.job.as_deref().is_some_and(|j| life::profession_field(j) == field);
                (p.closeness * 100.) as i32 + if related { 30 } else { 0 }
            })
            .map(|p| p.id)
    } else {
        None
    };
    let (name, need) = parent.map_or((target.0, target.1), |c| {
        (c.title.as_str(), c.need.as_str())
    });
    Action::Propose {
        title: format!(
            "{} · {}",
            name.chars().take(42).collect::<String>(),
            medium.0
        ),
        need: need.to_string(),
        method,
        field: field.into(),
        track,
        parent: parent.map(|p| p.id),
        invite,
    }
}

pub fn offline(v: &ResidentView, rng: &mut Rng) -> Option<ReflectResponse> {
    if v.age < 18 || v.energy < 12. {
        return None;
    }
    let answer = |thought: String, action| {
        Some(ReflectResponse {
            lookup: None,
            thought: thought.clone(),
            intents: vec![thought],
            actions: vec![vec![Primitive::Initiative { action }]],
        })
    };
    if let Some(c) = v.initiatives.iter().find(|c| c.invite == Some(v.id)) {
        let accept = v.energy > 38. && v.cash_uah >= 0.
            && rng.chance(0.25 + 0.6 * v.traits.agreeableness as f64);
        return answer(
            format!("Отвечу на предложение «{}».", c.title),
            Action::Reply { id: c.id, accept },
        );
    }
    if v.energy < 25. || v.cash_uah < 0. {
        return None;
    }
    for c in &v.initiatives {
        let id = c.id;
        if !c.team(v.id) || !c.active() {
            continue;
        }
        if c.invite.is_some() {
            if v.id == c.owner
                && SimTime::parse(&v.date).is_some_and(|t| t >= c.created.plus_days(21))
            {
                return answer(
                    "Приглашение осталось без ответа. Закрою замысел.".into(),
                    Action::Stop { id },
                );
            }
            continue;
        }
        if c.stage == Stage::Ready {
            if c.owner != v.id {
                continue;
            }
            let fee_uah = if c.track == Track::Venture {
                rng.range(1, 11) as u16 * 10
            } else {
                0
            };
            return answer(
                format!("Покажу результат «{}».", c.title),
                Action::Publish { id, fee_uah },
            );
        }
        if c.partner.is_some() && c.owner_work != c.partner_work && !c.owes_work(v.id) {
            continue;
        }
        if !rng.chance(0.22 + 0.4 * v.traits.conscientiousness as f64) {
            continue;
        }
        if (c.attempts >= 4 && rng.chance(0.10)) || (c.track != Track::Civic && v.cash_uah < 150.) {
            return answer(
                format!("Прекращаю работу над «{}».", c.title),
                Action::Stop { id },
            );
        }
        let task = match c.stage {
            Stage::Draft => "Набросать две версии решения",
            Stage::Prototype => "Собрать пробную версию",
            _ => "Проверить результат по отзывам и издержкам",
        };
        let angles = [
            "Начну с самого простого случая.",
            "Сравню с тем, как это делают сейчас.",
            "Уберу самый дорогой этап.",
            "Проверю, справится ли новичок без подсказки.",
            "Разделю задачу на две независимые части.",
            "Учту ограничения по времени.",
            "Проверю идею для другой аудитории.",
            "Сравню две версии по затратам.",
            "Проверю, получится ли повторить результат.",
        ];
        let note = format!(
            "{}. {} {}",
            task,
            angles.get(c.attempts as usize)?,
            c.method.chars().take(90).collect::<String>()
        );
        return answer(
            format!("{} для «{}».", task, c.title),
            Action::Work { id, note },
        );
    }
    if rng.chance(0.12 + 0.12 * v.traits.openness as f64) {
        // Prefer useful and affordable publications, leaving room for curiosity.
        let field = life::profession_field(v.job.as_deref().unwrap_or(""));
        let items: Vec<_> = v.initiatives.iter().filter(|c| {
            c.stage == Stage::Published && !v.sources.contains(&c.id)
                && !c.team(v.id) && v.cash_uah >= c.fee_uah as f64 * 10.
        }).collect();
        if !items.is_empty() {
            let weights: Vec<_> = items.iter().map(|c| {
                let known = v.people.iter().any(|p| p.id == c.owner && p.closeness >= 0.1);
                let relevant = c.field == field;
                let interest = 0.1 + v.traits.openness as f64
                    + if relevant { 2. } else { 0. } + if known { 0.7 } else { 0. };
                interest / (1. + 20. * c.fee_uah as f64 / v.cash_uah.max(1.))
            }).collect();
            let c = items[rng.weighted(&weights)];
            return answer(
                format!("Попробую «{}».", c.title),
                Action::Adopt { id: c.id },
            );
        }
    }
    if !v.initiatives.iter().any(|c| c.team(v.id) && c.active())
        && rng.chance(0.015 + 0.07 * v.traits.openness as f64)
    {
        let idea = concept(v, rng);
        if let Action::Propose { need, .. } = &idea {
            return answer(format!("{need}. Попробую придумать решение."), idea);
        }
    }
    None
}
