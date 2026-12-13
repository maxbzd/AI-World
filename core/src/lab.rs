//! Shared, pre-decision features for offline training and local inference.
//! No world seed, ID, future random draw, title, hidden difficulty or quality.
use crate::{
    life,
    time::{MIN_PER_DAY, SimTime},
    world::{Resident, World},
};

pub const FORMATS: [&str; 6] = [
    "book",
    "course",
    "video",
    "practice",
    "mentor",
    "conference",
];
pub const N: usize = 21;
pub const VERSION: &str = "study-v1";

pub fn features(w: &World, r: &Resident, t: SimTime, subject: &str, format: usize) -> [f32; N] {
    let x = life::skill(w, r.id, subject, t);
    let path = w.paths.get(&r.id);
    let k = FORMATS[format];
    let part = if x.last_format == k {
        x.part
    } else {
        x.paused.get(k).map_or(0, |(_, p, _)| *p)
    };
    // Only count feedback about the edition still in progress.
    let prior = path.filter(|_| part > 0).and_then(|p| {
        p.history
            .iter()
            .rev()
            .find(|e| e.activity == k && e.subject == subject && e.at <= t)
    });
    let mut v = [0.; N];
    v[format] = 1.;
    v[6..].copy_from_slice(&[
        r.body.energy / 100.,
        r.body.health / 100.,
        r.body.mood / 100.,
        path.map_or(0., |p| p.fatigue / 100.),
        r.traits.openness,
        r.traits.conscientiousness,
        x.theory / 100.,
        x.practice / 100.,
        x.error.min(1.),
        if x.minutes == 0 {
            1.
        } else {
            ((t.0 - x.at.0) as f32 / (MIN_PER_DAY * 7) as f32).clamp(0., 1.)
        },
        (x.minutes > 0) as u8 as f32,
        part as f32 / 6.,
        prior.is_some_and(|e| e.change > 0.01) as u8 as f32,
        prior.is_some_and(|e| e.change <= 0.01) as u8 as f32,
        (x.error > 0.01) as u8 as f32,
    ]);
    v
}

// Small enough to ship inside the binary. Never load weights from a save or the network.
#[derive(serde::Deserialize)]
struct Model {
    version: String,
    formats: [String; 6],
    #[serde(flatten)]
    probability: Network,
    gain: Network,
}

#[derive(serde::Deserialize)]
struct Network {
    w: [[f32; N]; 24],
    b: [f32; 24],
    out: [f32; 24],
    bias: f32,
}

#[derive(Clone, Copy, serde::Serialize)]
pub struct Prediction {
    pub probability: f32,
    pub gain: f32,
}

fn predict(v: &[f32; N]) -> Prediction {
    static NET: std::sync::OnceLock<Model> = std::sync::OnceLock::new();
    let n = NET.get_or_init(|| {
        let n: Model = serde_json::from_str(include_str!("../../lab/study-v1.json"))
            .expect("embedded study model");
        assert_eq!(n.version, VERSION);
        assert_eq!(n.formats, FORMATS);
        n
    });
    Prediction {
        probability: 1. / (1. + libm::expf(-forward(&n.probability, v))),
        gain: forward(&n.gain, v),
    }
}

fn forward(n: &Network, v: &[f32; N]) -> f32 {
    let mut logit = n.bias;
    for (i, row) in n.w.iter().enumerate() {
        let z = row.iter().zip(v).fold(n.b[i], |sum, (w, x)| sum + w * x);
        logit += n.out[i] * z.max(0.);
    }
    logit
}

pub fn forecast(w: &World, r: &Resident, t: SimTime, subject: &str) -> [Prediction; 6] {
    std::array::from_fn(|i| predict(&features(w, r, t, subject, i)))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn embedded_weights_agree_with_training_runtime() {
        let cases: Vec<([f32; N], f32, f32)> =
            serde_json::from_str(include_str!("../../lab/fixtures.json")).unwrap();
        assert_eq!(cases.len(), 6);
        for (x, p, gain) in cases {
            assert!((predict(&x).probability - p).abs() < 0.00001);
            assert!((predict(&x).gain - gain).abs() < 0.00001);
        }
    }
}
