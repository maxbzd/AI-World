//! Optional offline categorical naive Bayes. Fit once on local, deliberately
//! synthetic examples. No text, IDs, prompts, network, stored model or weights.
//! The model can rank safe moves only; vetoes and rendering are shared.
use super::{Audience, Character, Intent, Move};
#[derive(Clone, Copy)]
pub(super) struct Situation {
    question: bool,
    offer: bool,
    cautious: bool,
    dissent: bool,
    close: bool,
    curious: bool,
}
impl Situation {
    pub(super) fn new(p: Character, audience: Audience, intent: Intent, can_help: bool) -> Self {
        Self {
            question: intent == Intent::Question
                || intent == Intent::Need
                    && !(can_help
                        && p.kind >= 0.45
                        && (p.outgoing >= 0.4 || audience == Audience::Friends)),
            offer: can_help
                && intent == Intent::Need
                && p.kind >= 0.45
                && (p.outgoing >= 0.4 || audience == Audience::Friends),
            cautious: p.careful >= 0.58,
            dissent: p.kind < 0.42,
            close: audience == Audience::Friends,
            curious: p.open >= 0.55,
        }
    }
    pub(super) fn choose(self) -> Move {
        if self.offer {
            Move::Help
        } else if self.question {
            Move::Ask
        } else if self.dissent || self.cautious && !self.close && !self.curious {
            Move::Differ
        } else if self.close || !self.curious {
            Move::Agree
        } else {
            Move::Ask
        }
    }
    fn vector(self) -> [bool; 6] {
        [
            self.question,
            self.offer,
            self.cautious,
            self.dissent,
            self.close,
            self.curious,
        ]
    }
}

pub struct Local {
    counts: [u32; 4],
    yes: [[u32; 6]; 4],
}
const LABELS: [Move; 4] = [Move::Ask, Move::Agree, Move::Differ, Move::Help];
impl Local {
    pub fn train() -> Self {
        // Separate tiny training set of interactions, not the evaluation cards.
        // feature order = question, possible offer, careful, skeptical, close, open.
        let mut model = Self {
            counts: [0; 4],
            yes: [[0; 6]; 4],
        };
        for (label, examples) in [
            [0b100011, 0b101000, 0b100001, 0b100100, 0b001001],
            [0b000010, 0b000000, 0b000011, 0b001010, 0b000001],
            [0b001100, 0b000110, 0b000100, 0b001101, 0b001000],
            [0b010001, 0b010010, 0b011010, 0b010011, 0b011000],
        ]
        .iter()
        .enumerate()
        {
            for x in examples {
                model.counts[label] += 1;
                for j in 0..6 {
                    model.yes[label][j] += (x >> (5 - j)) & 1;
                }
            }
        }
        model
    }
    pub(super) fn select(&self, s: Situation) -> Move {
        let mut best = (0.0, Move::Ask);
        for (i, label) in LABELS.iter().copied().enumerate() {
            if label == Move::Help && !s.offer || s.question && label != Move::Ask {
                continue;
            }
            let n = self.counts[i];
            let mut value = (n + 1) as f64;
            for (j, v) in s.vector().iter().enumerate() {
                let yes = self.yes[i][j];
                value *= ((if *v { yes } else { n - yes }) + 1) as f64 / (n + 2) as f64;
            }
            if value > best.0 {
                best = (value, label)
            }
        }
        best.1
    }
}
