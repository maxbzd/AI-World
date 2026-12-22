//! A suggestion, never a resolver. Only a caller-supplied, committed result can
//! advance a step. In particular, finishing a work session is not passing a trial.
use crate::{
    agenda::Plan,
    initiatives::{Action, Card, Record, Stage, Track},
    life::SUBJECTS,
    mind::ResidentView,
    model::{Activity, Delta, Primitive, ResidentId, ResolvedAction, Stat},
    projects::Status,
    time::{MIN_PER_DAY, SimTime},
};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

/// The model may describe tasks, not effects, completion or prices.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Task {
    Check {
        question: String,
    },
    /// An existing outbound invitation. The condition is an answer, not consent.
    AwaitReply {
        project: u32,
        peer: ResidentId,
    },
    Propose {
        action: Action,
    },
    Trial {
        target: Stage,
        note: String,
    },
    Publish {
        fee_uah: u16,
    },
    CloseCheck {},
    Session {
        activity: Activity,
        minutes: u16,
    },
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Spec {
    pub id: u8,
    #[serde(default)]
    pub after: Vec<u8>,
    pub task: Task,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Blueprint {
    steps: Vec<Spec>,
}

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Default)]
pub struct Resources {
    pub minutes: u16,
    /// A lower bound, before inflation. Only the judge knows the final price.
    pub min_uah: u16,
    pub min_energy: f32,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Step {
    pub spec: Spec,
    pub resources: Resources,
    pub criterion: String,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Suggestion {
    pub step: u8,
    pub primitive: Primitive,
    pub resources: Resources,
    /// A temporary action to address a blocker; cannot complete the step.
    pub recovery: bool,
}

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "snake_case")]
pub enum State {
    Suggested,
    Waiting,
    Paused,
    /// Only the stated criteria were met, not necessarily the original wish.
    Finished,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Decision {
    pub state: State,
    pub suggestion: Option<Suggestion>,
    pub reason: String,
}

/// One fresh entry of the *trusted* action log, not a field of the model's JSON.
/// Use the same serial on replay; deliver relevant actions in increasing order.
pub struct Receipt<'a> {
    pub serial: u64,
    pub actor: ResidentId,
    pub action: &'a ResolvedAction,
}

/// Persist per (resident, intent). Deserialize only from the trusted game save.
/// For external JSON, including model output, always use `IntentPlan::new`.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct IntentPlan {
    owner: ResidentId,
    goal: String,
    scope: String,
    #[serde(deserialize_with = "restore_steps")]
    steps: Vec<Step>,
    // A coauthor can finish a stage while an independent prerequisite is pending.
    #[serde(default)]
    deferred_trials: BTreeSet<u8>,
    #[serde(default)]
    retry_trial: bool,
    done: BTreeSet<u8>,
    latest: Option<Decision>,
    last_serial: Option<u64>,
    card: Option<Card>,
    private_plan: Option<u32>,
    #[serde(default)]
    private_revision: u32,
    refused: BTreeSet<ResidentId>,
    refusals: u8,
    blocked_cash: Option<f64>,
    reviewed: BTreeSet<u8>,
    retry: Option<u8>,
}

fn norm(s: &str) -> String {
    s.chars()
        .filter(|c| c.is_alphanumeric())
        .flat_map(char::to_lowercase)
        .collect()
}

fn clip(s: &str, n: usize) -> String {
    s.chars().take(n).collect::<String>().trim().to_owned()
}

fn valid(s: &str, n: usize) -> bool {
    !norm(s).is_empty() && s.chars().count() <= n && !s.chars().any(char::is_control)
}

fn active(c: &Card) -> bool {
    !matches!(c.stage, Stage::Published | Stage::Stopped)
}

fn contact(v: &ResidentView, peer: ResidentId) -> bool {
    peer != v.id
        && v.people.iter().any(|p| {
            p.id == peer
                && p.age >= 18
                && p.closeness >= 0.0
                && (p.closeness >= 0.1 || v.threads.iter().any(|t| t.with_id == peer))
        })
        && !v.plans.iter().any(|p| p.to == Some(peer))
        && !v
            .projects
            .iter()
            .any(|p| p.team.contains(&peer) && (p.open() || p.status == Status::Declined))
        && !v.initiatives.iter().any(|c| {
            active(c)
                && ((c.owner == v.id && (c.invite == Some(peer) || c.partner == Some(peer)))
                    || (c.owner == peer && (c.invite == Some(v.id) || c.partner == Some(v.id))))
        })
}

fn check_proposal(v: Option<&ResidentView>, action: &Action) -> Result<(), &'static str> {
    let Action::Propose {
        title,
        need,
        method,
        field,
        invite,
        parent,
        ..
    } = action
    else {
        return Err("В замысле допустима только операция propose");
    };
    if !valid(title, 64)
        || norm(title).len() < 2
        || !valid(need, 180)
        || !valid(method, 240)
        || !SUBJECTS.iter().any(|s| s.0 == field)
    {
        return Err("Нужны название, потребность, способ и известный навык");
    }
    // A saved proposal can already be a real card. Recheck live references
    // when first ingesting a blueprint and immediately before proposing.
    let Some(v) = v else { return Ok(()) };
    if v.initiatives.iter().any(|c| {
        c.owner == v.id
            && (norm(&c.title) == norm(title)
                || (norm(&c.need) == norm(need) && norm(&c.method) == norm(method)))
    }) {
        return Err("Такой замысел уже есть; уточнить отличие");
    }
    if let Some(id) = parent
        && !v.initiatives.iter().any(|c| {
            c.id == *id
                && c.stage == Stage::Published
                && norm(method) != norm(&c.method)
                && (v.sources.contains(id) || c.owner == v.id || c.partner == Some(v.id))
        })
    {
        return Err("Нет видимого освоенного источника с другим способом");
    }
    if invite.is_some_and(|id| !contact(v, id)) {
        return Err(
            "Нельзя приглашать себя, незнакомого, несовершеннолетнего или занятого партнёра",
        );
    }
    Ok(())
}

// At most eight vertices. Keep the input order as the deterministic tie-breaker.
// Reachability matters: a trial being later in the array is not a dependency.
fn validate(specs: &[Spec], v: Option<&ResidentView>) -> Result<(), &'static str> {
    if !(1..=8).contains(&specs.len()) {
        return Err("Нужно от одного до восьми шагов");
    }
    let ids: BTreeSet<_> = specs.iter().map(|s| s.id).collect();
    if ids.len() != specs.len() || ids.contains(&0) {
        return Err("Номера шагов должны быть уникальными и положительными");
    }
    let mut choices = BTreeSet::new();
    let mut notes = BTreeSet::new();
    for s in specs {
        let mut seen = BTreeSet::new();
        for id in &s.after {
            if !ids.contains(id) {
                return Err("Ссылка на неизвестный шаг");
            }
            if !seen.insert(id) {
                return Err("Повтор зависимости");
            }
        }
        let key = match &s.task {
            Task::Check { question } => {
                if !valid(question, 150) {
                    return Err("Нужен короткий вопрос");
                }
                format!("check:{}", norm(question))
            }
            Task::AwaitReply { project, peer } => {
                if !s.after.is_empty()
                    || v.is_some_and(|v| {
                        *peer == v.id
                            || !v.projects.iter().any(|p| {
                                p.id == *project
                                    && p.team == [v.id, *peer]
                                    && p.status == Status::Invited
                            })
                    })
                {
                    return Err("Нет такого исходящего приглашения");
                }
                format!("reply:{project}")
            }
            Task::Propose { action } => {
                check_proposal(v, action)?;
                "draft".into()
            }
            Task::Trial { target, note } => {
                if !matches!(target, Stage::Prototype | Stage::Testing | Stage::Ready)
                    || !valid(note, 200)
                    || !notes.insert(norm(note))
                {
                    return Err("Нужны допустимая стадия и новый текст опыта");
                }
                format!("trial:{target:?}")
            }
            Task::Publish { fee_uah } => {
                if *fee_uah > 500 || (*fee_uah > 0 && track(specs) != Track::Venture) {
                    return Err("Плата возможна только для коммерческой инициативы до 500 грн");
                }
                "publish".into()
            }
            Task::CloseCheck {} => "close".into(),
            Task::Session { activity, minutes } => {
                if !matches!(
                    activity,
                    Activity::Sleep | Activity::Relax | Activity::Exercise
                ) || !(15..=720).contains(minutes)
                {
                    return Err("Неподдерживаемое занятие или длительность");
                }
                format!("session:{activity:?}:{minutes}")
            }
        };
        if !choices.insert(key) {
            return Err("Шаг повторяется");
        }
    }
    for s in specs {
        let mut ancestors: BTreeSet<u8> = s.after.iter().copied().collect();
        for _ in 0..specs.len() {
            for other in specs {
                if ancestors.contains(&other.id) {
                    ancestors.extend(&other.after);
                }
            }
        }
        if ancestors.contains(&s.id) {
            return Err("Цикл зависимостей");
        }
        let previous = || {
            specs
                .iter()
                .filter(|p| ancestors.contains(&p.id))
                .map(|p| &p.task)
        };
        let reached = |stage: Stage| {
            previous().any(|t| match t {
                Task::Propose { .. } => stage == Stage::Draft,
                Task::Trial { target, .. } => *target == stage,
                Task::Publish { .. } => stage == Stage::Published,
                _ => false,
            })
        };
        let linked = match s.task {
            Task::Trial {
                target: Stage::Prototype,
                ..
            } => reached(Stage::Draft),
            Task::Trial {
                target: Stage::Testing,
                ..
            } => reached(Stage::Prototype),
            Task::Trial {
                target: Stage::Ready,
                ..
            } => reached(Stage::Testing),
            Task::Publish { .. } => reached(Stage::Ready),
            Task::CloseCheck {} => {
                reached(Stage::Published)
                    && previous().any(|t| matches!(t, Task::Check { .. }))
                    && specs
                        .iter()
                        .filter(|p| matches!(p.task, Task::Check { .. }))
                        .all(|p| ancestors.contains(&p.id))
            }
            _ => true,
        };
        if !linked {
            return Err("Нет зависимости от обязательного предыдущего этапа");
        }
    }
    Ok(())
}

// Check the same structural invariants on restart as on the model path. A
// trusted save may be stale or truncated; this does not authenticate its origin.
fn restore_steps<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Vec<Step>, D::Error> {
    use serde::de::Error;
    let mut steps = Vec::<Step>::deserialize(d)?;
    let specs: Vec<_> = steps.iter().map(|s| s.spec.clone()).collect();
    validate(&specs, None).map_err(D::Error::custom)?;
    let track = track(&specs);
    for (step, spec) in steps.iter_mut().zip(specs) {
        let expected = Step::compile(spec, track);
        if step.resources != expected.resources {
            return Err(D::Error::custom("Неверные ресурсы шага"));
        }
        step.criterion = expected.criterion;
    }
    Ok(steps)
}

fn track(specs: &[Spec]) -> Track {
    specs
        .iter()
        .find_map(|s| match s.task {
            Task::Propose {
                action: Action::Propose { track, .. },
            } => Some(track),
            _ => None,
        })
        .unwrap_or(Track::Civic)
}

fn trial_cost(track: Track) -> (u16, u16) {
    match track {
        Track::Research => (120, 120),
        Track::Venture => (90, 80),
        Track::Art => (75, 20),
        Track::Civic => (60, 0),
    }
}

impl Step {
    fn compile(spec: Spec, track: Track) -> Self {
        let (minutes, min_uah, criterion) = match &spec.task {
            Task::Check { .. } => (5, 0, "Личный план содержит вопрос; ответ ещё не установлен"),
            Task::AwaitReply { .. } => (
                0,
                0,
                "Получен ответ приглашённого; отказ не означает согласие",
            ),
            Task::Propose { .. } => (30, 0, "Зафиксирована своя новая карточка Draft"),
            Task::Trial { target, .. } => {
                let (m, cost) = trial_cost(track);
                (
                    m,
                    cost,
                    match target {
                        Stage::Prototype => "Успешная проба и переход в Prototype",
                        Stage::Testing => "Успешная проба и переход в Testing",
                        _ => "Успешная проба и переход в Ready",
                    },
                )
            }
            Task::Publish { .. } => (30, 0, "Записана публикация этой карточки"),
            Task::CloseCheck {} => (5, 0, "Созданное здесь личное напоминание закрыто"),
            Task::Session { minutes, .. } => (
                *minutes,
                0,
                "Судья подтвердил выбранное занятие и затраченное время",
            ),
        };
        let min_energy = if matches!(
            spec.task,
            Task::Propose { .. } | Task::Trial { .. } | Task::Publish { .. }
        ) {
            10.0 + minutes as f32 / 10.0
        } else {
            0.0
        };
        Self {
            spec,
            resources: Resources {
                minutes,
                min_uah,
                min_energy,
            },
            criterion: criterion.into(),
        }
    }
}

const PILOT: &str = "Подтверждаются только этапы игровой инициативы. Публикация не создаёт организацию, имущество, права или доказательство открытия.";
const QUESTION: &str =
    "Прямой эффект не определён. Можно только записать, что уточнить; это не выполнение желания.";

fn chain(tasks: Vec<Task>) -> Vec<Spec> {
    tasks
        .into_iter()
        .enumerate()
        .map(|(i, task)| Spec {
            id: i as u8 + 1,
            after: if i == 0 { vec![] } else { vec![i as u8] },
            task,
        })
        .collect()
}

fn clarify() -> Vec<Spec> {
    let question = "Какой один наблюдаемый результат нужен, сколько есть времени и средств, чьё нужно согласие?";
    chain(vec![Task::Check {
        question: question.into(),
    }])
}

fn agenda<'a>(v: &'a ResidentView, goal: &str) -> Option<&'a Plan> {
    let key = clip(goal, 150).to_lowercase();
    v.plans.iter().find(|p| p.goal.trim().to_lowercase() == key)
}

fn offline(goal: &str) -> (Vec<Spec>, String) {
    let lower = goal.to_lowercase();
    let words: Vec<_> = lower.split(|c: char| !c.is_alphanumeric()).collect();
    let has = |stems: &[&str]| words.iter().any(|w| stems.iter().any(|p| w.starts_with(p)));
    if words.contains(&"не") || has(&["застав", "принуд", "навяз", "тайно"])
    {
        return (clarify(), QUESTION.into());
    }
    let session = match lower
        .trim_end_matches(['.', '!'])
        .trim_start_matches("хочу ")
    {
        "поспать" | "выспаться" => Some((Activity::Sleep, 480)),
        "сделать зарядку" | "размяться" => Some((Activity::Exercise, 15)),
        "отдохнуть" | "расслабиться" => Some((Activity::Relax, 30)),
        _ => None,
    };
    if let Some((activity, minutes)) = session {
        return (
            chain(vec![Task::Session { activity, minutes }]),
            "Только указанное занятие и его длительность.".into(),
        );
    }
    // Hints select a small experiment, never a closed list of permissible topics.
    let (track, field, question, method) = if has(&["школ", "урок", "кружок", "кружк", "обучен"])
        || words.contains(&"обучить")
    {
        (
            Track::Civic,
            "teaching",
            "Для кого первый урок и какое одно задание покажет, что материал понятен?",
            "Составить пробный урок и сравнить ответы на одно задание до и после него",
        )
    } else if has(&["аудио", "звуков", "подкаст", "музык"])
        || words
            .iter()
            .any(|w| matches!(*w, "звук" | "звуки" | "звука" | "звуками"))
    {
        (
            Track::Art,
            "music",
            "Что можно записать в одном месте без чужих голосов и без нарушения прав?",
            "Составить короткую звуковую карточку с местом, датой и проверкой разрешения на запись",
        )
    } else if has(&["инструмент", "мастерск", "прокат"])
        || (has(&["обмен"]) && has(&["вещ", "книг", "семен"]))
    {
        (
            Track::Venture,
            "logistics",
            "Как проверить возврат одной вещи без покупки запасов и чужого имущества?",
            "Смоделировать одну выдачу и возврат с журналом состояния и сроков",
        )
    } else if has(&["исслед", "гипотез", "эксперимент", "измер"]) {
        (
            Track::Research,
            "evidence",
            "Какое наблюдение опровергло бы гипотезу?",
            "Сопоставить два наблюдения с контрольным случаем по одному показателю",
        )
    } else if has(&["альбом", "выставк", "рассказ", "фото", "спектакл"])
    {
        (
            Track::Art,
            "editing",
            "Какой один авторский фрагмент можно показать без нарушения чужих прав?",
            "Сравнить две версии небольшого фрагмента по ясности замысла",
        )
    } else if has(&[
        "проект",
        "инициатив",
        "библиотек",
        "волонт",
        "клуб",
        "маршрут",
    ]) {
        (
            Track::Civic,
            "projects",
            "Кому нужен первый результат и по какому признаку сравнить его с текущим способом?",
            "Проверить на одном примере, изменится ли время решения задачи",
        )
    } else {
        return (clarify(), QUESTION.into());
    };
    let action = Action::Propose {
        title: clip(goal, 64),
        need: clip(goal, 180),
        method: method.into(),
        track,
        field: field.into(),
        invite: None,
        parent: None,
    };
    let tasks = vec![
        Task::Check {
            question: question.into(),
        },
        Task::Propose { action },
        Task::Trial {
            target: Stage::Prototype,
            note: method.into(),
        },
        Task::Trial {
            target: Stage::Testing,
            note: format!("Сравнить с исходным вариантом: {method}"),
        },
        Task::Trial {
            target: Stage::Ready,
            note: format!("Повторить в другом случае и отметить исключения: {method}"),
        },
        Task::Publish { fee_uah: 0 },
        Task::CloseCheck {},
    ];
    (chain(tasks), PILOT.into())
}

fn read_model(raw: &str) -> Result<Vec<Spec>, &'static str> {
    if raw.len() > 16384 {
        return Err("Слишком длинный JSON");
    }
    if !raw.trim_start().starts_with('{') {
        return Err("Ожидается объект плана");
    }
    let b: Blueprint = serde_json::from_str(raw)
        .map_err(|_| "Недопустимый формат плана или неподдерживаемая операция")?;
    Ok(b.steps)
}

impl IntentPlan {
    /// Invalid model output fails closed to a private question, not to a guessed effect.
    pub fn new(goal: &str, v: &ResidentView, model_json: Option<&str>) -> Self {
        let goal = goal.split_whitespace().collect::<Vec<_>>().join(" ");
        // An unsolicited model payload must not turn an empty goal into an invitation.
        let model_json = model_json.filter(|_| !goal.is_empty());
        let goal = if goal.is_empty() {
            "Уточнить цель".to_owned()
        } else {
            goal
        };
        let input = match model_json {
            Some(raw) => {
                read_model(raw).map(|s| (s, "Только подтверждённые критерии шагов.".into()))
            }
            None => Ok(offline(&goal)),
        };
        let (specs, mut scope) = input
            .and_then(|(s, scope)| {
                validate(&s, Some(v))?;
                Ok((s, scope))
            })
            .unwrap_or_else(|e| (clarify(), format!("{e}. {QUESTION}")));
        let kind = track(&specs);
        if model_json.is_some() && specs.iter().any(|s| matches!(s.task, Task::Propose { .. })) {
            scope = PILOT.into();
        }
        let mut plan = Self::build(v.id, goal, scope, specs, kind);
        plan.rebudget(v);
        plan
    }

    fn build(owner: ResidentId, goal: String, scope: String, specs: Vec<Spec>, kind: Track) -> Self {
        Self {
            owner,
            goal,
            scope,
            steps: specs.into_iter().map(|s| Step::compile(s, kind)).collect(),
            deferred_trials: BTreeSet::new(),
            retry_trial: false,
            done: BTreeSet::new(),
            latest: None,
            last_serial: None,
            card: None,
            private_plan: None,
            private_revision: 0,
            refused: BTreeSet::new(),
            refusals: 0,
            blocked_cash: None,
            reviewed: BTreeSet::new(),
            retry: None,
        }
    }

    /// Only replay checked Save records. Never issue a suggestion while folding the log.
    pub(crate) fn record(plans: &mut std::collections::BTreeMap<u32, Self>, actor: ResidentId, a: &ResolvedAction) {
        let Some((card, _)) = save(actor, a) else { return };
        if !a.ok { return; }
        if let Primitive::Initiative { action: action @ Action::Propose { method, .. } } = &a.primitive {
            let focus = clip(method, 125);
            let tasks = chain(vec![
                Task::Propose { action: action.clone() },
                Task::Trial { target: Stage::Prototype, note: format!("Собрать минимальный образец. {focus}") },
                Task::Trial { target: Stage::Testing, note: format!("Сравнить с исходным вариантом. {focus}") },
                Task::Trial { target: Stage::Ready, note: format!("Проверить повторяемость и записать ограничения. {focus}") },
                Task::Publish { fee_uah: 0 },
            ]);
            if validate(&tasks, None).is_err() { return; }
            let mut plan = Self::build(actor, card.title.clone(), PILOT.into(), tasks, card.track);
            if plan.observe_initiative(actor, a) {
                plan.done.insert(1);
                plans.entry(card.id).or_insert(plan);
            }
        } else if let Some(plan) = plans.get_mut(&card.id) {
            if plan.observe_initiative(actor, a) && card.stage == Stage::Published {
                plan.done.insert(5);
            }
            plan.unlock_trials();
        }
    }

    /// Choose the next work session only after the resident has decided to work.
    /// The owner's publish price and decisions to stop remain their own.
    pub(crate) fn work(&self, v: &ResidentView, now: SimTime) -> Option<Primitive> {
        let suggestion = self.decide(v, now).suggestion?;
        matches!(suggestion.primitive, Primitive::Initiative { action: Action::Work { .. } })
            .then_some(suggestion.primitive)
    }

    /// Start a new iteration of the same goal after clarification. Never discard
    /// refusals, replay protection or a registered work in progress via model JSON.
    pub fn revise(&self, v: &ResidentView, model_json: Option<&str>) -> Result<Self, &'static str> {
        if self.owner != v.id {
            return Err("План принадлежит другому жителю");
        }
        if self.refusals >= 2 {
            return Err("После двух отказов автоматический перезапуск запрещён");
        }
        if self.card.as_ref().is_some_and(active) {
            return Err("Сначала завершите или остановите действующую инициативу");
        }
        let mut revised = Self::new(&self.goal, v, model_json);
        revised.last_serial = self.last_serial;
        revised.refusals = self.refusals;
        revised.refused.clone_from(&self.refused);
        if self.owned_check(v).is_ok() {
            revised.private_plan = self.private_plan;
            revised.private_revision = self.private_revision;
        }
        for s in &mut revised.steps {
            if let Task::Propose {
                action: Action::Propose { invite, .. },
            } = &mut s.spec.task
                && invite.is_some_and(|id| self.refused(id))
            {
                *invite = None;
            }
        }
        Ok(revised)
    }

    pub fn steps(&self) -> &[Step] {
        &self.steps
    }
    pub fn latest(&self) -> Option<&Decision> {
        self.latest.as_ref()
    }
    pub fn goal(&self) -> &str {
        &self.goal
    }
    pub fn scope(&self) -> &str {
        &self.scope
    }
    pub fn completed(&self, id: u8) -> bool {
        self.done.contains(&id)
    }
    pub fn refused(&self, peer: ResidentId) -> bool {
        self.refused.contains(&peer)
    }

    // Only change the proposal *before* it is registered. Published prices and
    // existing tracks are not ours to change, and free pilots cannot charge.
    fn rebudget(&mut self, v: &ResidentView) {
        if self.card.is_some() {
            return;
        }
        let min: u32 = self
            .steps
            .iter()
            .map(|s| u32::from(s.resources.min_uah))
            .sum();
        if min == 0 || (v.cash_uah.is_finite() && v.cash_uah >= f64::from(min)) {
            return;
        }
        for step in &mut self.steps {
            match &mut step.spec.task {
                Task::Propose {
                    action: Action::Propose { track, method, .. },
                } => {
                    *track = Track::Civic;
                    *method = format!("Бесплатный макет без закупок: {}", clip(method, 200));
                }
                Task::Publish { fee_uah } => *fee_uah = 0,
                _ => {}
            }
            *step = Step::compile(step.spec.clone(), Track::Civic);
        }
        self.scope = format!(
            "Для исходных проб нужно от {min} грн. Вместо них предложен бесплатный общественный макет. {}",
            self.scope
        );
    }

    fn ready(&self, s: &Step) -> bool {
        !self.completed(s.spec.id) && s.spec.after.iter().all(|id| self.completed(*id))
    }

    fn decline(&mut self, peer: ResidentId) {
        if self.refused.insert(peer) {
            self.refusals += 1;
        }
    }

    fn observe(&mut self, v: &ResidentView, now: SimTime, r: Receipt<'_>) {
        if self.last_serial.is_some_and(|n| r.serial <= n) {
            return;
        }
        let a = r.action;
        // An out-of-time record must not advance the replay cursor. The same
        // serial can legitimately be delivered once the simulated clock catches up.
        if save(r.actor, a).is_some_and(|(card, _)| card.updated > now) {
            return;
        }
        self.last_serial = Some(r.serial);
        // A reply to a shared draft affects only the precise outstanding invitation.
        if let Primitive::ProjectReply { project, accept } = a.primitive
            && a.ok
            && a.effects.iter().any(|(id, d)| {
                *id == r.actor && matches!(d,Delta::Message{to,..} if *to==self.owner)
            })
            && let Some(s) = self.steps.iter().find(|s| {
                !self.completed(s.spec.id)
                    && s.spec.task
                        == Task::AwaitReply {
                            project,
                            peer: r.actor,
                        }
            })
        {
            self.done.insert(s.spec.id);
            if !accept {
                self.decline(r.actor);
            }
            return;
        }
        // A resident can explicitly stop this work outside the planner.
        if r.actor != self.owner
            || matches!(
                a.primitive,
                Primitive::Initiative {
                    action: Action::Stop { .. }
                }
            )
        {
            self.observe_initiative(r.actor, a);
            return;
        }
        let Some(p) = self
            .latest
            .as_ref()
            .and_then(|d| d.suggestion.as_ref())
            .filter(|p| p.primitive == a.primitive)
        else {
            return;
        };
        let step = p.step;
        let recovery = p.recovery;
        if !a.ok {
            self.refusals += 1;
            self.retry = Some(step);
            if a.note == "Не хватает средств" {
                self.blocked_cash = Some(v.cash_uah);
            }
            // The judge rejecting an invitation is not the other person's refusal.
            // But do not try to contact that person again through this proposal.
            if let Some(s) = self.steps.iter_mut().find(|s| s.spec.id == step)
                && let Task::Propose {
                    action: Action::Propose { invite, .. },
                } = &mut s.spec.task
            {
                *invite = None;
            }
            return;
        }
        let recorded = match &a.primitive {
            Primitive::Plan { .. } | Primitive::Review { .. } => self.record_check(v, &a.primitive),
            Primitive::SpendTime { minutes, .. } => {
                a.minutes == *minutes
                    && a.effects.iter().any(|(id, d)| {
                        *id == self.owner
                            && matches!(
                                d,
                                Delta::Stat {
                                    stat: Stat::Energy,
                                    ..
                                }
                            )
                    })
            }
            Primitive::Initiative { .. } => self.observe_initiative(r.actor, a),
            _ => false,
        };
        if !recorded {
            return;
        }
        if recovery {
            if matches!(
                a.primitive,
                Primitive::Plan { .. } | Primitive::Review { .. }
            ) {
                self.reviewed.insert(step);
            }
        } else {
            self.done.insert(step);
        }
        self.retry = None;
    }

    fn record_check(&mut self, v: &ResidentView, primitive: &Primitive) -> bool {
        match primitive {
            Primitive::Plan {
                goal,
                next,
                to: None,
                ..
            } => {
                let Some(p) =
                    agenda(v, goal).filter(|p| p.to.is_none() && p.steps == 0 && p.next == *next)
                else {
                    return false;
                };
                self.private_plan = Some(p.id);
                self.private_revision = p.steps;
                true
            }
            Primitive::Review {
                id,
                next: Some(next),
                ..
            } if self.private_plan == Some(*id) => {
                let Some(p) = v.plans.iter().find(|p| {
                    p.id == *id
                        && p.to.is_none()
                        && p.next == *next
                        && self.private_revision.checked_add(1) == Some(p.steps)
                }) else {
                    return false;
                };
                self.private_revision = p.steps;
                true
            }
            Primitive::Review { id, next: None, .. } => {
                self.private_plan == Some(*id) && !v.plans.iter().any(|p| p.id == *id)
            }
            _ => false,
        }
    }

    // Only a matching, unambiguous Save advances the tracked card. The caller
    // supplies committed actions; do not use text or the latest view as proof.
    fn observe_initiative(&mut self, actor: ResidentId, a: &ResolvedAction) -> bool {
        let Primitive::Initiative { action } = &a.primitive else {
            return false;
        };
        let Some((c, trial)) = save(actor, a) else {
            return false;
        };
        if !a.ok || c.owner != self.owner {
            return false;
        }
        if let Action::Propose {
            title,
            method,
            need,
            track,
            field,
            parent,
            invite,
        } = action
        {
            if actor != self.owner
                || self.card.is_some()
                || c.id == 0
                || c.stage != Stage::Draft
                || c.created != c.updated
                || c.attempts != 0
                || trial.is_some()
                || c.owner_work
                || c.partner_work
                || c.fee_uah != 0
                || c.users != 0
                || c.partner.is_some()
                || c.title != title.trim()
                || c.method != method.trim()
                || c.need != need.trim()
                || c.field != *field
                || c.track != *track
                || c.parent != *parent
                || c.invite != *invite
            {
                return false;
            }
            self.card = Some(c.clone());
            return true;
        }
        let Some(old) = self.card.as_ref() else {
            return false;
        };
        if c.id != old.id || c.updated < old.updated || !active(old) {
            return false;
        }
        let mut expected = old.clone();
        let mut declined = false;
        let mut attempt = None;
        expected.updated = c.updated;
        match action {
            Action::Reply { id, accept }
                if *id == old.id && old.invite == Some(actor) && trial.is_none() =>
            {
                expected.invite = None;
                expected.partner = accept.then_some(actor);
                declined = !*accept;
            }
            Action::Work { id, note }
                if *id == old.id
                    && old.invite.is_none()
                    && (actor == self.owner || old.partner == Some(actor)) =>
            {
                let (Some(t), Some(target)) = (trial, next_stage(old.stage)) else {
                    return false;
                };
                let (minutes, base) = trial_cost(old.track);
                let charges = a.effects.iter().filter_map(|(id, d)| match d {
                    Delta::Cash { amount } if *id == actor => Some(*amount),
                    _ => None,
                });
                if t.who != actor
                    || t.note != note.trim()
                    || t.at != c.updated
                    || t.at.0.saturating_sub(old.updated.0) < MIN_PER_DAY
                    || old.attempts >= 9
                    || a.minutes != i64::from(minutes)
                    || t.cost_minor < i64::from(base) * 100
                    || (base == 0 && t.cost_minor != 0)
                    || charges.ne((t.cost_minor > 0).then(|| -t.cost_minor))
                {
                    return false;
                }
                expected.attempts += 1;
                expected.owner_work |= actor == self.owner;
                expected.partner_work |= actor != self.owner;
                if t.passed {
                    expected.stage = target;
                }
                // The ninth trial may pass but still end in Stopped, not Ready.
                if expected.attempts == 9 && expected.stage != Stage::Ready {
                    expected.stage = Stage::Stopped;
                }
                attempt = Some(t.passed && c.stage == target);
            }
            Action::Publish { id, fee_uah }
                if actor == self.owner
                    && *id == old.id
                    && old.stage == Stage::Ready
                    && trial.is_none() =>
            {
                expected.stage = Stage::Published;
                expected.fee_uah = *fee_uah;
            }
            Action::Stop { id }
                if *id == old.id
                    && (actor == self.owner || old.partner == Some(actor))
                    && trial.is_none() =>
            {
                expected.invite = None;
                expected.stage = Stage::Stopped;
            }
            _ => return false,
        }
        if expected != *c {
            return false;
        }
        if declined {
            self.decline(actor);
        }
        if let Some(advanced) = attempt {
            if advanced
                && let Some(s) = self
                    .steps
                    .iter()
                    .find(|s| matches!(s.spec.task,Task::Trial{target,..} if target==c.stage))
            {
                self.deferred_trials.insert(s.spec.id);
            }
            self.retry_trial = !advanced;
            self.blocked_cash = None;
            self.retry = None;
        }
        self.card = Some(expected);
        // Work/Reply/Stop are observations, not automatic completion of our pending step.
        matches!(action, Action::Publish { .. })
    }

    fn unlock_trials(&mut self) {
        // A partner can supply proof before a separate branch (a question,
        // session, etc.) has finished. Never skip that branch or lose the proof.
        while let Some(step) = self.steps.iter().find(|s| {
            self.deferred_trials.contains(&s.spec.id)
                && matches!(s.spec.task, Task::Trial { .. })
                && self.ready(s)
        }) {
            self.deferred_trials.remove(&step.spec.id);
            self.done.insert(step.spec.id);
        }
    }

    /// Re-evaluate against a fresh view, optionally after one committed event.
    /// Calling this without a receipt never grants progress.
    pub fn next(
        &mut self,
        v: &ResidentView,
        now: SimTime,
        previous: Option<Receipt<'_>>,
    ) -> Decision {
        if v.id != self.owner {
            return Decision::stop(State::Paused, "План принадлежит другому жителю");
        }
        if self.refusals < 2
            && let Some(r) = previous
        {
            self.observe(v, now, r);
            self.unlock_trials();
        }
        self.rebudget(v);
        let decision = self.decide(v, now);
        self.latest = Some(decision.clone());
        decision
    }

    fn decide(&self, v: &ResidentView, now: SimTime) -> Decision {
        if self.refusals >= 2 {
            return Decision::stop(
                State::Paused,
                "Два отказа по этому намерению. Приостановлено до пересмотра условий; повторных обращений не будет.",
            );
        }
        let mut wait = None;
        for s in self.steps.iter().filter(|s| self.ready(s)) {
            let id = s.spec.id;
            let action = self.candidate(v, now, s);
            let (primitive, reason, recovery) = match action {
                Ok(p) => (
                    p,
                    format!("{} Критерий: {}", self.scope, s.criterion),
                    false,
                ),
                Err(Block::Wait(why)) => {
                    wait.get_or_insert(why);
                    continue;
                }
                Err(Block::Check(why)) => {
                    if self.reviewed.contains(&id) {
                        wait.get_or_insert(why);
                        continue;
                    }
                    match self.check(v, why) {
                        Ok(p) => (p, why.into(), true),
                        Err(_) => {
                            wait.get_or_insert(why);
                            continue;
                        }
                    }
                }
                Err(Block::Rest) => (
                    Primitive::SpendTime {
                        activity: Activity::Sleep,
                        minutes: 120,
                    },
                    "Перед новым шагом нужно восстановить силы".into(),
                    true,
                ),
            };
            let resources = if recovery {
                Resources {
                    minutes: if matches!(primitive, Primitive::SpendTime { .. }) {
                        120
                    } else {
                        5
                    },
                    ..Default::default()
                }
            } else {
                s.resources
            };
            let suggestion = Some(Suggestion {
                step: id,
                primitive,
                resources,
                recovery,
            });
            return Decision {
                state: State::Suggested,
                suggestion,
                reason,
            };
        }
        if let Some(why) = wait {
            Decision::stop(State::Waiting, why)
        } else if self
            .steps
            .iter()
            .all(|s| matches!(s.spec.task, Task::Check { .. }))
        {
            Decision::stop(
                State::Waiting,
                "Вопрос записан. Для продолжения нужно уточнить условия, результат ещё не получен",
            )
        } else if self.steps.iter().all(|s| self.completed(s.spec.id)) {
            Decision::stop(State::Finished, &self.scope)
        } else {
            Decision::stop(State::Paused, "Нет доступного шага: проверить зависимости")
        }
    }

    // Reviews with a recipient send mail even though Review itself has no `to`.
    // A matching title is not ownership, nor is an old id proof that nobody
    // revised the reminder while we were working.
    fn owned_check(&self, v: &ResidentView) -> Result<u32, Block> {
        let p = v
            .plans
            .iter()
            .find(|p| Some(p.id) == self.private_plan)
            .ok_or(Block::Wait(
                "Личного напоминания, созданного этим планом, больше нет",
            ))?;
        if p.to.is_some() || p.steps != self.private_revision {
            return Err(Block::Wait(
                "Личный план изменён вне планировщика. Оставить запись без изменений",
            ));
        }
        Ok(p.id)
    }

    fn check(&self, v: &ResidentView, what: &str) -> Result<Primitive, Block> {
        if self.private_plan.is_some() {
            return Ok(Primitive::Review {
                id: self.owned_check(v)?,
                update: "Уточняю условия, результат пока не подтверждён".into(),
                next: Some(what.into()),
                days: 1,
            });
        }
        if v.plans.len() >= 6 {
            return Err(Block::Wait(
                "Нет места в ежедневнике: сначала завершить один личный план",
            ));
        }
        let mut goal = clip(&self.goal, 150);
        if let Some(existing) = agenda(v, &goal) {
            if existing.to.is_some() {
                return Err(Block::Wait(
                    "Существующий план связан с перепиской; нужна отдельная личная цель",
                ));
            }
            // Even identical prefixes of long goals can refer to unrelated notes.
            goal = (2..=6)
                .map(|i| format!("{} · {}", clip(&self.goal, 146), i))
                .find(|name| agenda(v, name).is_none())
                .ok_or(Block::Wait("Нужна отдельная личная цель"))?;
        }
        Ok(Primitive::Plan {
            goal,
            next: what.into(),
            to: None,
            days: 1,
        })
    }

    fn candidate(&self, v: &ResidentView, now: SimTime, s: &Step) -> Result<Primitive, Block> {
        use Block::{Check, Wait};
        if self.retry == Some(s.spec.id)
            && !self.reviewed.contains(&s.spec.id)
            && self.blocked_cash.is_none()
        {
            return Err(Check(
                "Судья отклонил шаг. Уточнить доступные условия перед повторной попыткой",
            ));
        }
        match &s.spec.task {
            Task::Check { question } => return self.check(v, question),
            Task::AwaitReply { project, peer } => {
                if v.projects.iter().any(|p| {
                    p.id == *project && p.team == [self.owner, *peer] && p.status == Status::Invited
                }) {
                    return Err(Wait("Жду ответ на приглашение, повторно не обращаюсь"));
                }
                return Err(Check(
                    "Нет подтверждённого ответа по черновику. Проверить возможность работы без партнёра",
                ));
            }
            Task::Session { activity, minutes } => {
                return Ok(Primitive::SpendTime {
                    activity: *activity,
                    minutes: i64::from(*minutes),
                });
            }
            Task::CloseCheck {} => {
                return Ok(Primitive::Review {
                    id: self.owned_check(v)?,
                    update: "Опубликован игровой результат, не подтверждение внешнего эффекта"
                        .into(),
                    next: None,
                    days: 0,
                });
            }
            _ => {}
        }
        if v.age < 18 {
            return Err(Check(
                "Инициативы доступны с 18 лет. Подготовить личный список вопросов",
            ));
        }
        let next = match &s.spec.task {
            Task::Propose { action } => {
                if v.initiatives
                    .iter()
                    .filter(|c| {
                        active(c)
                            && (c.owner == v.id
                                || c.partner == Some(v.id)
                                || c.invite == Some(v.id))
                    })
                    .count()
                    >= 2
                {
                    return Err(Check(
                        "Оба места заняты. Сверить открытые дела и выбрать, какое завершить",
                    ));
                }
                let mut a = action.clone();
                if let Action::Propose { invite, .. } = &mut a
                    && invite.is_some_and(|id| self.refused(id) || !contact(v, id))
                {
                    *invite = None;
                }
                check_proposal(Some(v), &a).map_err(Check)?;
                a
            }
            Task::Trial { .. } | Task::Publish { .. } => {
                let Some(old) = self.card.as_ref() else {
                    return Err(Wait("Нет подтверждённого замысла"));
                };
                if old.stage == Stage::Stopped && old.attempts == 9 {
                    return Err(Check(
                        "Девять проб без готового результата. Работу остановили; проверить другой способ",
                    ));
                }
                let Some(c) = v
                    .initiatives
                    .iter()
                    .find(|c| c.id == old.id && c.owner == v.id)
                else {
                    return Err(Check(
                        "Инициатива недоступна. Уточнить состояние работы и возможность отдельного макета",
                    ));
                };
                if c.stage == Stage::Stopped
                    || c.partner != old.partner && old.partner.is_some()
                    || old.invite.is_some() && c.invite.is_none() && c.partner.is_none()
                {
                    return Err(Check(
                        "Работа остановлена или потерян партнёр. Уточнить условия отдельного макета",
                    ));
                }
                if c.invite.is_some() {
                    return Err(Wait("Нужен ответ партнёра, без повторного приглашения"));
                }
                if c != old {
                    return Err(Wait("Нужна подтверждённая запись об изменении карточки"));
                }
                if now.0.saturating_sub(c.updated.0) < MIN_PER_DAY {
                    return Err(Wait("После изменения инициативы нужно выждать сутки"));
                }
                if c.partner.is_some() && c.owner_work && !c.partner_work {
                    return Err(Wait(
                        "Нужен вклад второго автора; напоминание не отправляется",
                    ));
                }
                match &s.spec.task {
                    Task::Trial { target, note }
                        if next_stage(c.stage) == Some(*target) && c.attempts < 9 =>
                    {
                        if s.resources.min_uah > 0
                            && (!v.cash_uah.is_finite()
                                || v.cash_uah < f64::from(s.resources.min_uah)
                                || self.blocked_cash.is_some_and(|b| v.cash_uah <= b))
                        {
                            return Err(Check(
                                "Не хватает средств. Составить бесплатный макет на бумаге и пересчитать бюджет до новой пробы",
                            ));
                        }
                        let approach = if self.retry_trial {
                            format!("Повторить на другом примере: {}", clip(note, 170))
                        } else {
                            note.clone()
                        };
                        Action::Work {
                            id: c.id,
                            note: format!("{approach} · проба {}", c.attempts + 1),
                        }
                    }
                    Task::Publish { fee_uah }
                        if c.stage == Stage::Ready
                            && c.owner_work
                            && (c.partner.is_none() || c.partner_work) =>
                    {
                        Action::Publish {
                            id: c.id,
                            fee_uah: *fee_uah,
                        }
                    }
                    _ => return Err(Wait("Нужны подтверждённые результаты предыдущего этапа")),
                }
            }
            _ => unreachable!("non-initiative tasks handled above"),
        };
        if !v.energy.is_finite() || v.energy < s.resources.min_energy {
            return Err(Block::Rest);
        }
        Ok(Primitive::Initiative { action: next })
    }
}

enum Block {
    Wait(&'static str),
    Check(&'static str),
    Rest,
}

impl Decision {
    fn stop(state: State, reason: &str) -> Self {
        Self {
            state,
            reason: reason.into(),
            suggestion: None,
        }
    }
}

fn next_stage(stage: Stage) -> Option<Stage> {
    match stage {
        Stage::Draft => Some(Stage::Prototype),
        Stage::Prototype => Some(Stage::Testing),
        Stage::Testing => Some(Stage::Ready),
        _ => None,
    }
}

fn save(who: ResidentId, a: &ResolvedAction) -> Option<(&Card, Option<&crate::initiatives::Step>)> {
    let mut records = a.effects.iter().filter_map(|(id, d)| match d {
        Delta::Initiative { record } => Some((*id, record.as_ref())),
        _ => None,
    });
    let (id, Record::Save { card, step }) = records.next()? else {
        return None;
    };
    (id == who && records.next().is_none()).then_some((card, step.as_ref()))
}
