//! Optional, offline-only use of a personal goal in one free-time slot.
//! No extra turn, prompt, message or timer. No second list of resident goals.
mod ambitions;
use crate::{
    agenda::Agenda,
    life::{self, Choice},
    model::{Portrait, Primitive, ResolvedAction},
    rng::Rng,
    store::Store,
    time::{MIN_PER_WEEK, SimTime},
    world::{Resident, World},
};
pub(crate) use ambitions::Experience;
use ambitions::{Evidence, FORMS};
use anyhow::Result;

pub const KEY: &str = "identity.free_time.v1";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Mode {
    Off,
    Memory,
    Focus,
}

/// Optional per-save override. Forked together with the rest of the metadata.
/// Without an override the CLI / application can opt in for one process.
pub fn set_mode(store: &Store, mode: Mode) -> Result<()> {
    store.meta_set(KEY, mode.label())
}

impl Mode {
    pub fn label(self) -> &'static str {
        match self {
            Self::Off => "off",
            Self::Memory => "memory",
            Self::Focus => "focus",
        }
    }

    pub fn resolve(saved: Option<String>) -> Self {
        match saved.or_else(|| std::env::var("AIWORLD_IDENTITY").ok()).as_deref() {
            Some("memory") => Self::Memory,
            Some("focus") => Self::Focus,
            _ => Self::Off,
        }
    }
}

pub fn mode(store: &Store) -> Result<Mode> {
    Ok(Mode::resolve(store.meta_get(KEY)?))
}

/// Called only after the normal scheduler, explicit actions and free_time
/// have allocated and validated a slot. Never re-roll a rejected action.
pub(crate) fn routine(
    store: &Store,
    w: &World,
    r: &Resident,
    at: SimTime,
    offline: bool,
    action: &mut ResolvedAction,
) -> Result<String> {
    let Primitive::Leisure { choice } = &action.primitive else {
        unreachable!("life::free_time only returns leisure")
    };
    if offline && let Some((replacement, label)) = suggest(w, r, at, mode(store)?, action) {
        *action = replacement;
        return Ok(label);
    }
    Ok(choice.label())
}

fn suggest(
    w: &World,
    r: &Resident,
    t: SimTime,
    mode: Mode,
    original: &ResolvedAction,
) -> Option<(ResolvedAction, String)> {
    let Primitive::Leisure { choice } = &original.primitive else {
        return None;
    };
    // Positive list: never take sleep, exercise, housework, unfinished
    // courses, social encounters or anything requiring a second person.
    if mode == Mode::Off
        || !original.ok
        || !matches!(
            choice.activity.as_str(),
            "book" | "practice" | "video" | "games" | "series" | "phone"
        )
        || choice.who != 0
        || !choice.text.is_empty()
        || w.now > t
        || !life::available(r, t)
        || r.age(t) < 18
        || r.real
        || r.cash_minor <= 0
        || r.wage_minor <= 0
        || r.body.energy < 35.
        || r.body.mood < 20.
        || w.paths.get(&r.id).is_some_and(|p| {
            p.study_model
                || p.pending.is_some()
                || p.fatigue >= 60.
                || p.booking.is_some()
                || p.skills
                    .get(&choice.subject)
                    .is_some_and(|s| s.part > 0 || !s.paused.is_empty())
        })
    {
        return None;
    }
    // Keep the resident's current obligations ahead of background interests.
    let blank = Agenda::default();
    let agenda = w.agendas.get(&r.id).unwrap_or(&blank);
    let memory = &agenda.experience;
    let plans = agenda
        .active
        .iter()
        .filter(|p| memory.plan_event(p.id, t).is_some());
    if plans
        .clone()
        .any(|p| p.to.is_some() && p.due <= t.plus_days(7))
    {
        return None;
    }
    if w.society.has_strategy(r.id) || w.society.has_orders(r.id) {
        let view = w.society.view(w, r.id, t, false);
        if view.strategy.is_some_and(|s| {
            s.plan.since <= t && s.plan.due <= t.plus_days(7) && s.current < s.plan.target
        }) || view.orders.iter().any(|o| o.deal.due <= t.plus_days(7))
        {
            return None;
        }
    }
    // Some weeks the ordinary habit wins. This stream has no name, text,
    // memory index, mutable counter or global RNG state in its key.
    let mut rng = Rng::keyed(
        w.seed,
        &[0x17FA, r.id as u64, t.0.div_euclid(MIN_PER_WEEK) as u64],
    );
    if !rng.chance(0.45 + f64::from(r.traits.conscientiousness) * 0.35) {
        return None;
    }
    let mut reason = String::new();
    let target = if let Some(p) = plans
        .filter(|p| p.to.is_none())
        .min_by_key(|p| (p.due, p.id))
    {
        // Unknown step: don't steer someone away from their live plan.
        let topic = subject(&p.next)?;
        let event = memory.plan_event(p.id, t)?;
        Target {
            topic,
            source: format!("план{}/A{event}", p.id),
            evidence: memory.evidence(t, topic),
        }
    } else {
        goal(r.portrait.as_ref()?, memory, mode, t, &mut reason)?
    };
    let e = &target.evidence;
    if e.setbacks >= 2 {
        return None;
    }
    if let Some(id) = e.refused {
        reason.push_str(&format!(" отказ A{id}"));
    } else if let Some((_, id, _)) = e.last {
        reason.push_str(&format!(" после A{id}"));
    }
    // Never repeat the last format or retry a recently refused one.
    // Let life::resolve determine cost, time, availability and outcome.
    for (i, &form) in FORMS.iter().enumerate() {
        if e.blocked[i] || e.last.is_some_and(|(_, _, f)| f == form) {
            continue;
        }
        let proposed = Choice {
            activity: form.into(),
            subject: target.topic.into(),
            ..Choice::default()
        };
        if proposed == *choice {
            return None;
        }
        let mut new = ResolvedAction::new(proposed.primitive());
        life::resolve(w, r, t, r.cash_minor, &proposed, &mut new);
        if new.ok
            && new.minutes <= original.minutes
            && new.cash_delta_for(r.id) >= original.cash_delta_for(r.id)
        {
            let label = format!(
                "{} · [личное #{}/{}{}]",
                proposed.label(),
                r.id,
                target.source,
                reason
            );
            return Some((new, label));
        }
    }
    None
}

struct Target {
    topic: &'static str,
    source: String,
    evidence: Evidence,
}

fn goal(
    p: &Portrait,
    memory: &Experience,
    mode: Mode,
    t: SimTime,
    reason: &mut String,
) -> Option<Target> {
    // P is the last Portrait event of this owner. M refers to the owner's
    // memory list at the decision (including later God edits). One-based.
    let cues: Vec<_> = p
        .memories
        .iter()
        .take(32)
        .enumerate()
        .filter_map(|(i, text)| recollection(text).map(|topic| (topic, format!("M{}", i + 1))))
        .chain(recollection(&p.biography).map(|topic| (topic, "био".into())))
        .collect();
    let mut best = None;
    let mut score = 0;
    let mut blocked = None;
    for (kind, goals) in [("Б", &p.goals.short_term), ("Д", &p.goals.long_term)] {
        for (i, text) in goals.iter().take(8).enumerate() {
            let Some(topic) = subject(text) else { continue };
            let evidence = memory.evidence(t, topic);
            if evidence.setbacks >= 2 {
                blocked = evidence.bad_event;
                continue;
            }
            let mut source = format!("P:{kind}{}", i + 1);
            let mut value = if kind == "Б" { 3 } else { 1 };
            if let Some((_, key)) = cues.iter().find(|(name, _)| *name == topic) {
                value += 3;
                source.push_str(&format!("+{key}"));
            }
            if mode == Mode::Focus {
                if kind == "Д" {
                    // A specific first-person interest can still outweigh this.
                    value += 4;
                }
                if let Some((at, event, _)) = evidence.last
                    && at > t.plus_days(-14)
                {
                    if kind == "Д" {
                        blocked = Some(event);
                    }
                    continue;
                }
            }
            if value > score {
                score = value;
                best = Some(Target {
                    topic,
                    source,
                    evidence,
                });
            }
        }
    }
    if let Some(id) = blocked {
        reason.push_str(&format!(" пауза A{id}"));
    }
    best
}

// The words are hints for a matching, existing aspiration, not proof of a
// fact or an instruction. Never consult messages, secret text or diary prose.
fn recollection(text: &str) -> Option<&'static str> {
    // An unrelated second sentence may describe a different person.
    let cue = text
        .chars()
        .take(360)
        .take_while(|c| !matches!(c, '.' | '?' | '!' | ';' | '\n'))
        .collect::<String>()
        .to_lowercase();
    if [
        "я люблю ",
        "я изучал",
        "я учил",
        "мне нрав",
        "люблю ",
        "i love ",
        "i studied ",
    ]
    .iter()
    .any(|s| cue.starts_with(s))
    {
        subject(&cue)
    } else {
        None
    }
}

/// Small, deliberately conservative vocabulary, not a natural-language
/// interpreter. One unambiguous topic or no suggestion.
fn subject(text: &str) -> Option<&'static str> {
    let text = text.chars().take(360).collect::<String>().to_lowercase();
    let mut hit = None;
    for word in text.split(|c: char| !c.is_alphanumeric()) {
        let key = match word {
            "не"
            | "никогда"
            | "бросить"
            | "прекратить"
            | "перестать"
            | "not"
            | "never"
            | "stop" => return None,
            "программировать"
            | "программирование"
            | "программированию"
            | "python"
            | "coding"
            | "programming" => "coding",
            "гитаре" | "гитару" | "музыку" | "музыкой" | "музыка" | "music" => {
                "music"
            }
            "рисовать" | "рисование" | "рисованию" | "drawing" => {
                "drawing"
            }
            "фотографировать" | "фотографию" | "фотография" | "photography" => {
                "photo"
            }
            "английский" | "испанский" | "французский" | "языки" | "english" => {
                "language"
            }
            "бюджет" | "расходы" | "финансы" | "budget" => "finance",
            "готовить" | "кулинарию" | "кулинария" | "cooking" => {
                "cooking"
            }
            "написать" if text.contains("книгу") || text.contains("роман") => {
                "writing"
            }
            "построить" if text.contains("дело") => "strategy",
            "создать" if text.contains("семью") => "parenting",
            "выступать" | "выступления" | "speaking" => "speaking",
            _ => continue,
        };
        if hit.is_some_and(|k| k != key) {
            return None;
        }
        hit = Some(key);
    }
    hit
}

#[cfg(test)]
mod trials;

#[cfg(test)]
mod tests;
