//! Beliefs are a projection of the resident's own experience. Replaying a save
//! produces the same evidence, without changing the original personality.
use crate::world::Resident;
use serde::Serialize;

#[derive(Serialize)]
pub struct Belief {
    pub title: &'static str,
    pub score: i32,
    pub reason: String,
    pub stance: &'static str,
}

fn belief(title: &'static str, evidence: i64, reason: String, poles: [&'static str; 2]) -> Belief {
    let score = 50 + (evidence * 50 / (evidence.abs() + 35)) as i32;
    let stance = match score {
        0..=43 => poles[0],
        57.. => poles[1],
        _ => "Пока нет твёрдого мнения",
    };
    Belief {
        title,
        score,
        reason,
        stance,
    }
}

pub fn derive(r: &Resident) -> [Belief; 3] {
    let l = &r.life;
    let close = r.relations.values().filter(|x| **x >= 0.4).count() as i64;
    let conflict = r.relations.values().filter(|x| **x <= -0.25).count() as i64;
    let lost = l.peak_cash.saturating_sub(r.cash_minor.max(0)).max(0);
    let drawdown = if l.peak_cash >= 100_000 {
        (100. * lost as f64 / l.peak_cash as f64).round() as i64
    } else {
        0
    };
    let defaults = i64::from(l.defaults);
    [
        belief(
            "Доверие к людям",
            close * 9 - conflict * 13 - i64::from(l.breakups) * 12,
            format!(
                "Близких связей — {close}, конфликтов — {conflict}, расставаний — {}",
                l.breakups
            ),
            ["Доверие нужно заслужить", "На людей можно положиться"],
        ),
        belief(
            "Ценность запаса",
            drawdown / 3 + defaults * 25 - (i64::from(l.businesses_founded) * 6).min(24),
            format!(
                "Наличные ниже пика на {drawdown}%. Неплатежей — {defaults}, открыто компаний — {}",
                l.businesses_founded
            ),
            [
                "Свободные деньги стоит вкладывать",
                "Лучше иметь запас на чёрный день",
            ],
        ),
        belief(
            "Готовность к переменам",
            i64::from(l.moves) * 9
                + i64::from(l.trips).min(10) * 3
                + i64::from(l.cases_approved) * 6
                - i64::from(l.cases_refused) * 9
                - i64::from(l.deportations) * 20,
            format!(
                "Переездов — {}, поездок — {}, одобрений — {}, отказов — {}, депортаций — {}",
                l.moves, l.trips, l.cases_approved, l.cases_refused, l.deportations
            ),
            [
                "Безопаснее остаться на месте",
                "Новые места открывают возможности",
            ],
        ),
    ]
}

pub fn inform(r: &Resident, view: &mut crate::mind::ResidentView) {
    let beliefs = derive(r);
    for b in &beliefs {
        if (b.score - 50).abs() >= 7 {
            view.essence
                .push_str(&format!("\nМоё мнение: {}. Опыт: {}.", b.stance, b.reason));
        }
    }
    let shift = |v: f32, i: usize| (v + (beliefs[i].score - 50) as f32 / 200.).clamp(0., 1.);
    view.traits.extraversion = shift(view.traits.extraversion, 0);
    view.traits.conscientiousness = shift(view.traits.conscientiousness, 1);
    view.traits.openness = shift(view.traits.openness, 2);
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn evidence_changes_direction_and_saturates() {
        let score = |n| belief("", n, String::new(), ["", ""]).score;
        assert_eq!(score(0), 50);
        assert!(score(-10) < 50 && score(10) > 50);
        assert!(score(100000) < 100 && score(-100000) > 0);
    }
}
