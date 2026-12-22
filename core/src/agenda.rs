//! Personal projects and promised check-ins. Rebuilt solely from the event stream.
use crate::{
    mind::ResidentView,
    model::{Primitive, ResidentId, ResolvedAction},
    time::SimTime,
};
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Plan {
    pub id: u32,
    pub goal: String,
    pub next: String,
    pub to: Option<ResidentId>,
    pub due: SimTime,
    pub date: String,
    pub steps: u32,
}
#[derive(Debug, Clone, Serialize)]
struct Episode {
    at: SimTime,
    text: String,
    peer: Option<ResidentId>,
    importance: i32,
    #[serde(skip)]
    tokens: Vec<u64>,
}
#[derive(Default, Debug, Clone, Serialize)]
pub struct Agenda {
    pub active: Vec<Plan>,
    pub waiting: std::collections::BTreeSet<ResidentId>,
    serial: u32,
    episodes: Vec<Episode>,
    // Derived on replay. Do not change the serialized agenda or legacy world digests.
    #[serde(skip)]
    pub(crate) experience: crate::identity::Experience,
}
impl Agenda {
    pub fn validate(&self, p: &Primitive) -> Result<(), &'static str> {
        let short = |s: &str| !s.trim().is_empty() && s.chars().count() <= 150;
        match p {
            Primitive::Plan {
                goal, next, days, ..
            } => {
                if self.active.len() >= 6 || self.serial == u32::MAX {
                    return Err("Сначала разберите открытые планы");
                }
                if !short(goal) || !short(next) || !(1..=3650).contains(days) {
                    return Err("Нужны цель, следующий шаг и срок от 1 до 3650 дней");
                }
                if self
                    .active
                    .iter()
                    .any(|x| x.goal.trim().to_lowercase() == goal.trim().to_lowercase())
                {
                    return Err("Такая цель уже есть");
                }
            }
            Primitive::Review {
                id,
                update,
                next,
                days,
            } => {
                if !self.active.iter().any(|x| x.id == *id) {
                    return Err("План уже закрыт или не найден");
                }
                if !short(update)
                    || next
                        .as_ref()
                        .is_some_and(|s| !short(s) || !(1..=3650).contains(days))
                {
                    return Err("Уточните итог, шаг и срок");
                }
            }
            _ => return Err("Неизвестная операция"),
        }
        Ok(())
    }
    pub fn record(&mut self, t: SimTime, intent: &str, a: &ResolvedAction) {
        let public = !crate::society::institutions::internal_receipt(std::slice::from_ref(a));
        self.record_receipt(t, intent, a, public);
    }
    /// Apply mechanical plan/evidence changes even when the shared intent cannot
    /// enter general biography, episodes, or future recall. The SQLite receipt
    /// remains the complete owner record; do not search or censor user-supplied text.
    pub(crate) fn record_receipt(&mut self, t: SimTime, intent: &str, a: &ResolvedAction, public: bool) {
        use Primitive::*;
        self.experience.record(t, a);
        let (peer, importance) = match &a.primitive {
            Plan {
                goal,
                next,
                days,
                to,
            } if a.ok => {
                self.serial += 1;
                self.experience.plan(self.serial, t, true);
                let due = t.plus_days(*days as i64);
                self.active.push(self::Plan {
                    id: self.serial,
                    goal: goal.clone(),
                    next: next.clone(),
                    due,
                    date: due.date_string(),
                    to: *to,
                    steps: 0,
                });
                (*to, 4)
            }
            Review { id, next, days, .. } if a.ok => {
                let Some(i) = self.active.iter().position(|x| x.id == *id) else {
                    return;
                };
                self.experience.plan(*id, t, next.is_some());
                let peer = self.active[i].to;
                if let Some(step) = next {
                    let p = &mut self.active[i];
                    p.steps += 1;
                    p.next = step.clone();
                    p.due = t.plus_days(*days as i64);
                    p.date = p.due.date_string();
                } else {
                    self.active.remove(i);
                }
                (peer, 5)
            }
            Society { .. } if a.ok => (a.effects.iter().find_map(|(_, delta)| match delta {
                crate::model::Delta::Message { to, .. } => Some(*to),
                _ => None,
            }), 4),
            Message { to, .. } | Say { to, .. } | Transfer { to, .. } => (Some(*to), 2),
            Meet { who, .. } | Date { who } | Propose { who } => (Some(*who), 4),
            SpendTime { .. } | Buy { .. } | Move { .. } | Follow { .. } if a.ok => return,
            Noop => return,
            _ => (None, if a.ok { 3 } else { 2 }),
        };
        if !public { return; }
        let text = format!(
            "{} · {} · {}",
            if a.ok {
                "Действие"
            } else {
                "Отказ"
            },
            intent.chars().take(100).collect::<String>(),
            a.note.chars().take(340).collect::<String>()
        );
        self.remember(t, text, peer, importance);
    }
    pub fn remember(
        &mut self,
        at: SimTime,
        text: String,
        peer: Option<ResidentId>,
        importance: i32,
    ) {
        self.episodes.retain(|e| e.text != text || e.peer != peer);
        self.episodes.push(Episode {
            at,
            tokens: tokens(&text),
            text,
            peer,
            importance,
        });
        if self.episodes.len() > 96 {
            let i = (0..64)
                .min_by_key(|&i| self.episodes[i].importance)
                .unwrap();
            self.episodes.remove(i);
        }
    }
    pub fn history(&self) -> Vec<String> {
        self.episodes
            .iter()
            .rev()
            .take(16)
            .map(|e| format!("{} · {}", e.at.date_string(), e.text))
            .collect()
    }
    pub fn recall(&self, v: &ResidentView, memories: &[String], t: SimTime) -> Vec<String> {
        let cues = v
            .inbox
            .iter()
            .flat_map(|m| [&m.from, &m.text])
            .chain(self.active.iter().flat_map(|p| [&p.goal, &p.next]))
            .chain(v.diary.iter().rev().take(2))
            .map(String::as_str)
            .collect::<Vec<_>>()
            .join(" ")
            .to_lowercase();
        let terms = tokens(&cues);
        let score = |keys: &[u64]| {
            keys.iter()
                .filter(|k| terms.binary_search(k).is_ok())
                .take(6)
                .count() as i32
                * 4
        };
        let mut ranked: Vec<_> = self
            .episodes
            .iter()
            .filter(|e| e.at <= t)
            .map(|e| {
                let contact = e
                    .peer
                    .is_some_and(|id| v.inbox.iter().any(|m| m.from_id == id));
                (
                    score(&e.tokens)
                        + e.importance
                        + 12 * i32::from(contact)
                        + i32::from(e.at.plus_days(30) >= t),
                    format!("{} · {}", e.at.date_string(), e.text),
                )
            })
            .collect();
        ranked.reverse();
        ranked.extend(
            memories
                .iter()
                .map(|m| (score(&tokens(m)) + 3, m.chars().take(420).collect())),
        );
        ranked.sort_by_key(|x| std::cmp::Reverse(x.0));
        ranked.into_iter().take(8).map(|x| x.1).collect()
    }
}
fn tokens(s: &str) -> Vec<u64> {
    let mut v: Vec<_> = s
        .to_lowercase()
        .split(|c: char| !c.is_alphanumeric())
        .filter(|w| {
            w.chars().nth(3).is_some()
                && !matches!(*w, "wanted" | "thought" | "действие" | "from" | "отказ")
        })
        .map(|w| crate::rng::fnv1a(w.as_bytes()))
        .collect();
    v.sort_unstable();
    v.dedup();
    v
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn recall_looks_beyond_the_first_page_and_excludes_future_mail() {
        let mut v = crate::mind::sample_view();
        v.inbox = vec![crate::mind::InboxView {
            from_id: 7,
            from: "Марк".into(),
            text: "Помнишь киноклуб?".into(),
            date: v.date.clone(),
        }];
        let mut memories = vec!["Школа".to_owned(); 30];
        memories.push("Марк создал киноклуб".into());
        let mut a = Agenda::default();
        a.remember(SimTime(1), "афиша".into(), Some(7), 3);
        a.remember(SimTime(3), "будущее".into(), Some(7), 3);
        let r = a.recall(&v, &memories, SimTime(2));
        assert!(r.iter().any(|x| x.contains("киноклуб")));
        assert!(r[0].contains("афиша"));
        assert!(!r.iter().any(|x| x.contains("будущее")));
    }
}
