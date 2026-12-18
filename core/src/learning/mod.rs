//! Local, owner-controlled R6 editorial practicum. No background hook, network, grades for reading,
//! new clock or currency. Methods check a narrow editorial property, not the truth of an article.
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Method {
    FirstAndLength,
    Vocabulary,
    Order,
}
fn words(s: &str) -> Vec<String> {
    s.split_whitespace().map(str::to_lowercase).collect()
}
impl Method {
    pub fn accepts(self, left: &str, right: &str) -> bool {
        let (a, b) = (words(left), words(right));
        match self {
            Self::FirstAndLength => a.first() == b.first() && a.len() == b.len(),
            Self::Vocabulary => a.iter().collect::<BTreeSet<_>>() == b.iter().collect(),
            Self::Order => a == b,
        }
    }
}
// The case is immutable input to a submitted attempt. The only strings exposed to the runtime are
// bounded synthetic lesson materials; callers do not submit prompts or real messages.
pub fn pair(case: u8) -> Result<(String, String)> {
    const CASES: &[(&str, &str)] = &[
        ("Маяк сегодня открыт", "Маяк сегодня открыт"),
        ("Редактор правит план", "Редактор правит текст"),
        ("Мастер учит редактора", "Редактора учит мастер"),
        ("Не сейчас позже", "Сейчас не позже"),
        (
            "Сначала проверить потом печатать",
            "Сначала печатать потом проверить",
        ),
        ("Слово за слово", "Слово за за слово"),
        ("Читать  ВНИМАТЕЛЬНО", "читать внимательно"),
        ("Не все макеты готовы", "Все макеты готовы"),
        ("Ученик проверил две главы", "Ученик сверил две главы"),
        ("Окно открыто утром", "Окно закрыто утром"),
        ("Типограф печатает афишу", "Афишу печатает типограф"),
        ("Не нужно пропускать пример", "Нужно не пропускать пример"),
    ];
    if let Some(&(a, b)) = CASES.get(case as usize) {
        return Ok((a.into(), b.into()));
    }
    // Four reserved IDs fail closed. For new exercises, select fictional copy locally rather
    // than accepting private text or assigning a grade according to actor or seed.
    ensure!(case >= 16, "unknown case");
    let n = (case - 16) as usize;
    let topic = n / 6;
    let author = ["редактор", "ученик", "корректор", "издатель", "составитель"][topic % 5];
    let item = [
        "статью",
        "страницу",
        "заметку",
        "правку",
        "заявку",
        "афишу",
        "версию",
        "рукопись",
    ][topic / 5];
    let original = format!("Сначала {author} проверяет {item} потом печатает");
    let copy = match n % 6 {
        0 => original.to_uppercase(),
        1 => format!("Сначала {author} печатает {item} потом проверяет"),
        2 => format!("Сначала {author} отменяет {item} потом печатает"),
        3 => format!("Сначала {author} проверяет {item} потом потом печатает"),
        4 => original.replace(" ", "   "),
        _ => format!("Сначала {author} не проверяет {item} потом печатает"),
    };
    Ok((original, copy))
}
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Op {
    Introduce {
        learner: u32,
        sourced: bool,
    },
    Enroll {
        origin: i64,
        peer: u32,
        sourced: bool,
    },
    CheckIn {
        lesson: i64,
    },
    Counter {
        lesson: i64,
        case: u8,
    },
    Apply {
        lesson: i64,
        case: u8,
        seen: Option<i64>,
    },
    Report {
        attempt: i64,
    },
    Try {
        lesson: i64,
        case: u8,
        seen: Option<i64>,
    },
}
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub struct Attempt {
    pub method: Method,
    pub accepts: bool,
    pub correct: bool,
    pub memory: String,
}
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub struct Receipt {
    pub seq: i64,
    pub action: i64,
    pub at: i64,
    pub actor: u32,
    pub peer: u32,
    pub minutes: i64,
    pub plan: u32,
    pub attempt: Option<Attempt>,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Row {
    pub request: String,
    pub op: Op,
    pub out: Receipt,
}
pub(super) const TAG: &str = "learning173/v1:";
pub(super) const INTENT: &str = "Практикум №173";
// Manually labelled before scoring: only unchanged word order/content counts. Case, leading
// whitespace and extra spaces alone are allowed. Labels never enter a resident's method choice.
fn gold(case: u8) -> Result<bool> {
    if case >= 16 {
        return Ok(matches!((case - 16) % 6, 0 | 4));
    }
    [
        true, false, false, false, false, false, true, false, false, false, false, false,
    ]
    .get(case as usize)
    .copied()
    .ok_or_else(|| anyhow::anyhow!("unknown case"))
}
pub(super) fn decide(
    day_gap: i64,
    known: Method,
    fresh_counter: bool,
    case: u8,
) -> Result<Attempt> {
    ensure!(day_gap >= 0, "future experience");
    let (method, memory) = if fresh_counter {
        (Method::Order, "revised")
    } else if day_gap > 120 {
        (Method::FirstAndLength, "forgotten")
    } else if day_gap >= 30 {
        (known, "doubtful")
    } else {
        (known, "recalled")
    };
    let (left, right) = pair(case)?;
    let accepts = method.accepts(&left, &right);
    Ok(Attempt {
        method,
        accepts,
        correct: accepts == gold(case)?,
        memory: memory.into(),
    })
}
pub mod game;
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn alternatives_do_not_use_oracle_as_input() {
        let hits = |m: Method| {
            (0..12)
                .filter(|&n| {
                    let (a, b) = pair(n).unwrap();
                    m.accepts(&a, &b) == gold(n).unwrap()
                })
                .count()
        };
        assert_eq!(hits(Method::FirstAndLength), 8);
        assert_eq!(hits(Method::Vocabulary), 6);
        assert_eq!(hits(Method::Order), 12);
    }
    #[test]
    fn transfer_to_unseen_fictional_copy_and_positive_controls() {
        use std::collections::BTreeSet;
        let mut originals = BTreeSet::new();
        let mut correct = [0; 3];
        let mut positive = 0;
        for case in 16..=u8::MAX {
            let (a, b) = pair(case).unwrap();
            originals.insert(a.clone());
            let label = gold(case).unwrap();
            positive += usize::from(label);
            for (i, m) in [Method::FirstAndLength, Method::Vocabulary, Method::Order]
                .into_iter()
                .enumerate()
            {
                correct[i] += usize::from(m.accepts(&a, &b) == label);
            }
        }
        assert_eq!(originals.len(), 40);
        assert_eq!(positive, 80);
        assert_eq!(correct, [160, 160, 240]);
        for n in 12..16 {
            assert!(pair(n).is_err() && gold(n).is_err());
        }
    }
    #[test]
    fn retains_doubts_forgets_and_revises() {
        assert_eq!(
            decide(30, Method::Vocabulary, false, 4).unwrap().memory,
            "doubtful"
        );
        assert!(decide(30, Method::Vocabulary, false, 4).unwrap().accepts);
        assert!(!decide(30, Method::Vocabulary, true, 4).unwrap().accepts);
        assert_eq!(
            decide(180, Method::Order, false, 4).unwrap().method,
            Method::FirstAndLength
        );
        assert!(decide(-1, Method::Order, false, 4).is_err());
    }
}
