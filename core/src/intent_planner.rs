//! A suggestion, never a resolver. Only a caller-supplied, committed result can
//! advance a step. In particular, finishing a work session is not passing a trial.
use crate::{
    agenda::Plan,
    initiatives::{Action, Card, Record, Stage, Track},
    life::SUBJECTS,
    mind::ResidentView,
    model::{Activity, Delta, Primitive, ResidentId, ResolvedAction},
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
    steps: Vec<Step>,
    done: BTreeSet<u8>,
    latest: Option<Decision>,
    last_serial: Option<u64>,
    card: Option<Card>,
    private_plan: Option<u32>,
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

fn check_proposal(v: &ResidentView, action: &Action) -> Result<(), &'static str> {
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
fn validate(specs: &[Spec], v: &ResidentView) -> Result<(), &'static str> {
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
                    || *peer == v.id
                    || !v.projects.iter().any(|p| {
                        p.id == *project && p.team == [v.id, *peer] && p.status == Status::Invited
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
                reached(Stage::Published) && previous().any(|t| matches!(t, Task::Check { .. }))
            }
            _ => true,
        };
        if !linked {
            return Err("Нет зависимости от обязательного предыдущего этапа");
        }
    }
    Ok(())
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
                        Stage::Prototype => "Успешное испытание перевело карточку в Prototype",
                        Stage::Testing => "Успешное испытание перевело карточку в Testing",
                        _ => "Успешное испытание перевело карточку в Ready",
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
    chain(vec![Task::Check {question:"Какой один наблюдаемый результат нужен, сколько есть времени и средств, чьё нужно согласие?".into()}])
}

fn agenda<'a>(v: &'a ResidentView, goal: &str) -> Option<&'a Plan> {
    let key = clip(goal, 150).to_lowercase();
    v.plans.iter().find(|p| p.goal.trim().to_lowercase() == key)
}

fn offline(goal: &str, v: &ResidentView) -> (Vec<Spec>, String) {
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
    let mut tasks = vec![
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
    ];
    if agenda(v, goal).is_none() {
        tasks.push(Task::CloseCheck {});
    }
    (chain(tasks), PILOT.into())
}

fn read_model(raw: &str) -> Result<Vec<Spec>, &'static str> {
    if raw.len() > 16384 {
        return Err("Слишком длинный JSON");
    }
    let b: Blueprint = serde_json::from_str(raw)
        .map_err(|_| "Недопустимый формат плана или неподдерживаемая операция")?;
    Ok(b.steps)
}

impl IntentPlan {
    /// Invalid model output fails closed to a private question, not to a guessed effect.
    pub fn new(goal: &str, v: &ResidentView, model_json: Option<&str>) -> Self {
        let goal = goal.split_whitespace().collect::<Vec<_>>().join(" ");
        let goal = if goal.is_empty() {
            "Уточнить цель".to_owned()
        } else {
            goal
        };
        let input = match model_json {
            Some(raw) => {
                read_model(raw).map(|s| (s, "Только подтверждённые критерии шагов.".into()))
            }
            None => Ok(offline(&goal, v)),
        };
        let (specs, mut scope) = input
            .and_then(|(s, scope)| {
                validate(&s, v)?;
                Ok((s, scope))
            })
            .unwrap_or_else(|e| (clarify(), format!("{e}. {QUESTION}")));
        let kind = track(&specs);
        if model_json.is_some() && specs.iter().any(|s| matches!(s.task, Task::Propose { .. })) {
            scope = PILOT.into();
        }
        let mut plan = Self {
            owner: v.id,
            goal,
            scope,
            steps: specs.into_iter().map(|s| Step::compile(s, kind)).collect(),
            done: BTreeSet::new(),
            latest: None,
            last_serial: None,
            card: None,
            private_plan: None,
            refused: BTreeSet::new(),
            refusals: 0,
            blocked_cash: None,
            reviewed: BTreeSet::new(),
            retry: None,
        };
        plan.rebudget(v);
        plan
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

    fn observe(&mut self, v: &ResidentView, r: Receipt<'_>) {
        if self.last_serial.is_some_and(|n| r.serial <= n) {
            return;
        }
        self.last_serial = Some(r.serial);
        let a = r.action;
        // A reply to a shared draft affects only the precise outstanding invitation.
        if let Primitive::ProjectReply { project, accept } = a.primitive
            && a.ok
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
        if r.actor != self.owner {
            self.observe_partner(r.actor, a);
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
        if recovery {
            if matches!(
                a.primitive,
                Primitive::Plan { .. } | Primitive::Review { .. }
            ) {
                self.reviewed.insert(step);
                self.retry = None;
            }
            return;
        }
        let recorded = match &a.primitive {
            Primitive::Plan { goal, next, .. } => {
                if let Some(p) = agenda(v, goal).filter(|p| p.to.is_none() && p.next == *next) {
                    self.private_plan = Some(p.id);
                    true
                } else {
                    false
                }
            }
            Primitive::Review {
                id,
                next: Some(next),
                ..
            } => agenda(v, &self.goal)
                .is_some_and(|p| p.id == *id && p.to.is_none() && p.next == *next),
            Primitive::Review { id, next: None, .. } => {
                self.private_plan == Some(*id) && !v.plans.iter().any(|p| p.id == *id)
            }
            Primitive::SpendTime { minutes, .. } => a.minutes == *minutes,
            Primitive::Initiative { action } => {
                let Some((c, trial)) = save(self.owner, a) else {
                    return;
                };
                match action {
                    Action::Propose {
                        title,
                        method,
                        need,
                        track,
                        field,
                        parent,
                        invite,
                    } if c.owner == self.owner
                        && c.stage == Stage::Draft
                        && c.attempts == 0
                        && trial.is_none()
                        && c.title == title.trim()
                        && c.method == method.trim()
                        && c.need == need.trim()
                        && c.field == *field
                        && c.track == *track
                        && c.parent == *parent
                        && c.invite == *invite
                        && c.partner.is_none() =>
                    {
                        self.card = Some(c.clone());
                        true
                    }
                    Action::Work { .. } => {
                        self.trial(self.owner, action, c, trial);
                        return;
                    }
                    Action::Publish { id, fee_uah }
                        if self
                            .card
                            .as_ref()
                            .is_some_and(|old| old.id == *id && old.stage == Stage::Ready)
                            && c.id == *id
                            && c.owner == self.owner
                            && c.stage == Stage::Published
                            && c.fee_uah == *fee_uah
                            && trial.is_none() =>
                    {
                        self.card = Some(c.clone());
                        true
                    }
                    _ => false,
                }
            }
            _ => false,
        };
        if recorded {
            self.done.insert(step);
            self.retry = None;
        }
    }

    fn observe_partner(&mut self, actor: ResidentId, a: &ResolvedAction) {
        let Some(old) = self.card.as_ref() else {
            return;
        };
        let Primitive::Initiative { action } = &a.primitive else {
            return;
        };
        let Some((c, trial)) = save(actor, a) else {
            return;
        };
        if !a.ok || c.id != old.id || c.owner != self.owner {
            return;
        }
        match action {
            Action::Reply { id, accept }
                if *id == c.id
                    && old.invite == Some(actor)
                    && c.invite.is_none()
                    && c.partner == accept.then_some(actor)
                    && c.stage == old.stage
                    && trial.is_none() =>
            {
                self.card = Some(c.clone());
                if !accept {
                    self.decline(actor);
                }
            }
            Action::Work { .. } if old.partner == Some(actor) => {
                self.trial(actor, action, c, trial)
            }
            Action::Stop { id }
                if old.partner == Some(actor) && *id == c.id && c.stage == Stage::Stopped =>
            {
                self.card = Some(c.clone());
            }
            _ => {}
        }
    }

    fn trial(
        &mut self,
        actor: ResidentId,
        action: &Action,
        c: &Card,
        trial: Option<&crate::initiatives::Step>,
    ) {
        let (Some(old), Action::Work { id, note }, Some(t)) = (&self.card, action, trial) else {
            return;
        };
        if old.id != *id
            || c.id != *id
            || c.owner != self.owner
            || c.partner != old.partner
            || t.who != actor
            || t.note != note.trim()
            || t.at != c.updated
            || old.attempts.checked_add(1) != Some(c.attempts)
        {
            return;
        }
        let Some(target) = next_stage(old.stage) else {
            return;
        };
        if t.passed && c.stage == target {
            if let Some(s) = self.steps.iter().find(|s| {
                self.ready(s) && matches!(s.spec.task, Task::Trial{target:t,..} if t==target)
            }) {
                self.done.insert(s.spec.id);
            }
        } else if t.passed || (c.stage != old.stage && c.stage != Stage::Stopped) {
            return;
        }
        // A failed trial consumes resources too. Keep the next note unique but
        // leave the dependency locked even when ResolvedAction.ok was true.
        self.card = Some(c.clone());
        self.blocked_cash = None;
        self.retry = None;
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
            self.observe(v, r);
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

    // Reviews of plans with a recipient send mail in Judge::plan, even though
    // the Review primitive itself has no recipient. Never use those as notes.
    fn check(&self, v: &ResidentView, what: &str) -> Result<Primitive, Block> {
        match agenda(v, &self.goal) {
            Some(p) if p.to.is_some() => Err(Block::Wait(
                "Существующий план связан с перепиской; нужна отдельная личная цель",
            )),
            Some(p) => Ok(Primitive::Review {
                id: p.id,
                update: "Уточняю условия, результат пока не подтверждён".into(),
                next: Some(what.into()),
                days: 1,
            }),
            None if v.plans.len() >= 6 => Err(Block::Wait(
                "Нет места в ежедневнике: сначала завершить один личный план",
            )),
            None => Ok(Primitive::Plan {
                goal: clip(&self.goal, 150),
                next: what.into(),
                to: None,
                days: 1,
            }),
        }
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
                let p = agenda(v, &self.goal)
                    .filter(|p| p.to.is_none() && self.private_plan == Some(p.id))
                    .ok_or(Wait(
                        "Личного напоминания, созданного этим планом, больше нет",
                    ))?;
                return Ok(Primitive::Review {
                    id: p.id,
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
                check_proposal(v, &a).map_err(Check)?;
                a
            }
            Task::Trial { .. } | Task::Publish { .. } => {
                let Some(old) = self.card.as_ref() else {
                    return Err(Wait("Нет подтверждённого замысла"));
                };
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
                        Action::Work {
                            id: c.id,
                            note: format!("{} · проба {}", note, c.attempts + 1),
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
    a.effects.iter().find_map(|(id, d)| {
        if *id == who
            && let Delta::Initiative { record } = d
            && let Record::Save { card, step } = record.as_ref()
        {
            Some((card, step.as_ref()))
        } else {
            None
        }
    })
}
