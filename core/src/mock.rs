//! A deterministic stand-in for a language model, used for tests and for running the engine
//! offline. It reads personality and state and picks plausible things; it is not intelligent.
//! Real models plug into the same `Mind` trait.

use crate::mind::*;
use crate::model::*;
use crate::rng::{Rng, fnv1a};
use anyhow::Result;

pub struct MockMind;

fn has_word(s: &str, w: &str) -> bool {
    s.split(|c: char| !c.is_alphanumeric()).any(|x| x == w)
}

impl Mind for MockMind {
    fn name(&self) -> &str {
        "mock-v1"
    }

    fn reflect(&self, req: &ReflectRequest) -> Result<ReflectResponse> {
        let v = &req.view;
        let h = fnv1a(serde_json::to_string(req).unwrap().as_bytes());
        let mut rng = Rng::keyed(h, &[1]);

        if req.reason == WakeReason::Distress || v.cash_uah < 0.0 {
            let mut intents = vec!["look for a better paid job".to_string()];
            if v.job.is_some() {
                intents.push("pick up extra work".to_string());
            }
            return Ok(ReflectResponse {
                thought: format!("Money is tight: {:.0} UAH. Something has to change.", v.cash_uah),
                intents,
                actions: vec![],
            });
        }

        let t = &v.traits;
        let has = |s: &str| v.owns.iter().any(|o| o == s);
        let mut c: Vec<(String, f64)> = Vec::new();

        if has("gym_membership_month") {
            c.push(("go work out".into(), 1.0 + 1.5 * t.conscientiousness as f64));
        } else {
            c.push((
                "get a gym membership".into(),
                0.3 + 1.5 * t.conscientiousness as f64 + if v.fitness < 40.0 { 1.0 } else { 0.0 },
            ));
        }
        c.push(("get a haircut".into(), 0.3 + (60.0 - v.appearance as f64).max(0.0) / 25.0));
        c.push(("study something new".into(), 0.3 + t.openness as f64));
        c.push(("rest and sleep".into(), 0.3 + (60.0 - v.energy as f64).max(0.0) / 20.0));
        if !v.nearby.is_empty() {
            let n = rng.pick(&v.nearby).clone();
            c.push((format!("meet {}", n.name), 0.4 + 2.0 * t.extraversion as f64));
            if v.cash_uah > 3000.0 && t.agreeableness > 0.55 {
                c.push((format!("help {} with money", n.name), 0.4));
            }
        }
        c.push((
            "buy a new smartphone".into(),
            if has("smartphone") { 0.02 } else { 0.1 + if v.cash_uah > 20_000.0 { 0.1 } else { 0.0 } },
        ));
        if v.cash_uah > 100_000.0 && v.appearance < 45.0 {
            c.push(("get a nose job (rhinoplasty)".into(), 0.1 + 0.3 * t.openness as f64));
        }
        if v.cash_uah > 200_000.0 && !has("car_used") {
            c.push(("buy a used car".into(), 0.15));
        }

        let mut intents = Vec::new();
        for _ in 0..2 {
            let w: Vec<f64> = c.iter().map(|x| x.1).collect();
            let i = rng.weighted(&w);
            intents.push(c.remove(i).0);
        }
        Ok(ReflectResponse { thought: format!("This week I want to {}.", intents.join(" and ")), intents, actions: vec![] })
    }

    fn decompose(&self, req: &DecomposeRequest) -> Result<Vec<Primitive>> {
        Ok(self.decompose_inner(req))
    }

    fn social(&self, req: &SocialRequest) -> Result<f64> {
        let c = req.view.nearby.iter().find(|n| n.id == req.to).map(|n| n.closeness as f64).unwrap_or(0.0);
        Ok((0.55 + 0.35 * c + 0.15 * (req.view.traits.agreeableness as f64 - 0.5)).clamp(0.05, 0.98))
    }
}

impl MockMind {
    fn decompose_inner(&self, req: &DecomposeRequest) -> Vec<Primitive> {
        let s = req.intent.to_lowercase();
        let v = &req.view;
        let named = v.nearby.iter().find(|n| s.contains(&n.name.to_lowercase()));
        let buy = |category: &str, tier: Tier| Primitive::Buy { category: category.to_string(), tier };

        if s.contains("help") && s.contains("money") {
            if let Some(n) = named {
                return vec![Primitive::Transfer { to: n.id, amount_minor: 50_000 }];
            }
        }
        if has_word(&s, "meet") || has_word(&s, "call") || has_word(&s, "talk") {
            if let Some(n) = named {
                return vec![
                    Primitive::Say { to: n.id, text: format!("Hi {}, do you have time to meet this week?", n.name) },
                    Primitive::SpendTime { activity: Activity::Socialize, minutes: 120 },
                ];
            }
            return vec![];
        }
        if s.contains("gym membership") {
            return vec![buy("gym_membership_month", Tier::Standard), Primitive::SpendTime { activity: Activity::Exercise, minutes: 90 }];
        }
        if s.contains("work out") || s.contains("workout") || has_word(&s, "run") {
            return vec![Primitive::SpendTime { activity: Activity::Exercise, minutes: 90 }];
        }
        if s.contains("haircut") {
            return vec![buy("haircut", Tier::Standard)];
        }
        if s.contains("phone") {
            let tier = if v.cash_uah < 15_000.0 {
                Tier::Budget
            } else if v.cash_uah > 150_000.0 {
                Tier::Premium
            } else {
                Tier::Standard
            };
            return vec![buy("smartphone", tier)];
        }
        if s.contains("rhinoplasty") || s.contains("nose job") {
            return vec![buy("plastic_surgery_rhinoplasty", Tier::Standard)];
        }
        if has_word(&s, "car") {
            let tier = if v.cash_uah < 300_000.0 { Tier::Budget } else { Tier::Standard };
            return vec![buy("car_used", tier)];
        }
        if s.contains("extra work") {
            return vec![Primitive::SpendTime { activity: Activity::WorkExtra, minutes: 240 }];
        }
        if has_word(&s, "job") {
            return vec![Primitive::SpendTime { activity: Activity::JobSearch, minutes: 180 }];
        }
        if has_word(&s, "study") || has_word(&s, "learn") || has_word(&s, "course") {
            return vec![Primitive::SpendTime { activity: Activity::Study, minutes: 120 }];
        }
        if has_word(&s, "sleep") || has_word(&s, "rest") {
            return vec![Primitive::SpendTime { activity: Activity::Sleep, minutes: 480 }];
        }
        vec![]
    }

}
