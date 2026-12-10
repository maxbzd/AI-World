//! World state: a pure fold over the event log. No dice, no prices, no models in here.

use crate::events::Event;
use crate::mind::{NearbyView, ResidentView};
use crate::model::*;
use crate::rng::fnv1a;
use crate::time::SimTime;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

const DIARY_LEN: usize = 40;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct OwnedItem {
    pub category: String,
    pub tier: Tier,
    pub bought_at: SimTime,
    pub valid_days: i64,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Resident {
    pub id: ResidentId,
    pub name: String,
    pub sex: Sex,
    pub born: SimTime,
    pub traits: Traits,
    pub body: Body,
    pub skill: f32,
    pub district: String,
    pub profession: Option<String>,
    pub wage_minor: i64,
    pub cash_minor: i64,
    pub owns_home: bool,
    pub lifestyle: Tier,
    pub relations: BTreeMap<ResidentId, f32>,
    pub items: Vec<OwnedItem>,
    pub diary: Vec<String>,
    pub alive: bool,
    pub died: Option<SimTime>,
    pub last_distress: Option<SimTime>,
}

impl Resident {
    pub fn age(&self, now: SimTime) -> u32 {
        now.years_since(self.born).max(0.0) as u32
    }

    pub fn has_active(&self, category: &str, now: SimTime) -> bool {
        self.items.iter().any(|i| {
            i.category == category && (i.valid_days == 0 || i.bought_at.plus_days(i.valid_days) > now)
        })
    }
}

#[derive(Clone, Debug, Default)]
pub struct World {
    pub now: SimTime,
    pub start: SimTime,
    pub seed: u64,
    pub residents: BTreeMap<ResidentId, Resident>,
}

impl World {
    fn push_diary(&mut self, id: ResidentId, line: String) {
        if let Some(r) = self.residents.get_mut(&id) {
            r.diary.push(line);
            if r.diary.len() > DIARY_LEN {
                r.diary.remove(0);
            }
        }
    }

    fn apply_delta(&mut self, t: SimTime, rid: ResidentId, d: &Delta) {
        let Some(r) = self.residents.get_mut(&rid) else { return };
        match d {
            Delta::Cash { amount } => r.cash_minor += amount,
            Delta::Stat { stat, d } => match stat {
                Stat::Health => r.body.health = clamp100(r.body.health + d),
                Stat::Energy => r.body.energy = clamp100(r.body.energy + d),
                Stat::Fitness => r.body.fitness = clamp100(r.body.fitness + d),
                Stat::Appearance => r.body.appearance = clamp100(r.body.appearance + d),
                Stat::Mood => r.body.mood = clamp100(r.body.mood + d),
                Stat::Skill => r.skill = clamp100(r.skill + d),
            },
            Delta::Relation { with, d } => {
                let e = r.relations.entry(*with).or_insert(0.0);
                *e = (*e + d).clamp(-1.0, 1.0);
            }
            Delta::MoveTo { district } => r.district = district.clone(),
            Delta::GainItem { category, tier, valid_days } => {
                r.items.retain(|i| i.valid_days == 0 || i.bought_at.plus_days(i.valid_days) > t);
                r.items.push(OwnedItem { category: category.clone(), tier: *tier, bought_at: t, valid_days: *valid_days });
            }
            Delta::SetJob { profession, wage_minor } => {
                r.profession = profession.clone();
                r.wage_minor = *wage_minor;
            }
        }
    }

    pub fn apply(&mut self, t: SimTime, ev: &Event) {
        match ev {
            Event::WorldCreated { seed, start, .. } => {
                self.seed = *seed;
                self.start = *start;
                self.now = *start;
            }
            Event::Born { id, name, sex, born, traits, body, skill, district, profession, wage_minor, cash_minor, owns_home, lifestyle } => {
                self.residents.insert(
                    *id,
                    Resident {
                        id: *id,
                        name: name.clone(),
                        sex: *sex,
                        born: *born,
                        traits: *traits,
                        body: *body,
                        skill: *skill,
                        district: district.clone(),
                        profession: profession.clone(),
                        wage_minor: *wage_minor,
                        cash_minor: *cash_minor,
                        owns_home: *owns_home,
                        lifestyle: *lifestyle,
                        relations: BTreeMap::new(),
                        items: vec![],
                        diary: vec![],
                        alive: true,
                        died: None,
                        last_distress: None,
                    },
                );
            }
            Event::Reflected { id, thought, .. } => {
                self.push_diary(*id, format!("{}: I thought: {}", t.date_string(), thought));
            }
            Event::ActionResolved { id, intent, actions } => {
                for a in actions {
                    for (rid, d) in &a.effects {
                        self.apply_delta(t, *rid, d);
                    }
                }
                let summary: Vec<String> = actions
                    .iter()
                    .map(|a| {
                        if !a.note.is_empty() {
                            a.note.clone()
                        } else if a.ok {
                            "done".to_string()
                        } else {
                            "nothing happened".to_string()
                        }
                    })
                    .collect();
                self.push_diary(*id, format!("{}: I wanted to '{}' -> {}", t.date_string(), intent, summary.join("; ")));
            }
            Event::Payday { id, amount_minor } => self.apply_delta(t, *id, &Delta::Cash { amount: *amount_minor }),
            Event::LivingCosts { id, amount_minor, .. } => self.apply_delta(t, *id, &Delta::Cash { amount: -*amount_minor }),
            Event::Effects { effects, .. } => {
                for (rid, d) in effects {
                    self.apply_delta(t, *rid, d);
                }
            }
            Event::Distress { id } => {
                if let Some(r) = self.residents.get_mut(id) {
                    r.last_distress = Some(t);
                }
                self.push_diary(*id, format!("{}: I am in financial trouble.", t.date_string()));
            }
            Event::Died { id, cause } => {
                if let Some(r) = self.residents.get_mut(id) {
                    r.alive = false;
                    r.died = Some(t);
                }
                self.push_diary(*id, format!("{}: died ({cause})", t.date_string()));
            }
            Event::Reseeded { seed } => self.seed = *seed,
        }
    }

    /// What a resident (and, later, the model that plays them) is allowed to see.
    pub fn view(&self, id: ResidentId, now: SimTime) -> ResidentView {
        let r = &self.residents[&id];
        let mut nearby: Vec<NearbyView> = self
            .residents
            .values()
            .filter(|o| o.alive && o.id != id && o.district == r.district)
            .map(|o| NearbyView { id: o.id, name: o.name.clone(), closeness: r.relations.get(&o.id).copied().unwrap_or(0.0) })
            .collect();
        nearby.sort_by(|a, b| b.closeness.partial_cmp(&a.closeness).unwrap().then(a.id.cmp(&b.id)));
        nearby.truncate(8);
        let mut owns: Vec<String> = r.items.iter().filter(|i| r.has_active(&i.category, now)).map(|i| i.category.clone()).collect();
        owns.sort();
        owns.dedup();
        let skip = r.diary.len().saturating_sub(6);
        ResidentView {
            id,
            name: r.name.clone(),
            age: r.age(now),
            date: now.date_string(),
            district: r.district.clone(),
            cash_uah: r.cash_minor as f64 / 100.0,
            job: r.profession.clone(),
            mood: r.body.mood,
            health: r.body.health,
            energy: r.body.energy,
            fitness: r.body.fitness,
            appearance: r.body.appearance,
            skill: r.skill,
            sex: r.sex,
            traits: r.traits,
            diary: r.diary[skip..].to_vec(),
            nearby,
            owns,
        }
    }

    /// Fingerprint of the whole state, for determinism tests and experiment bookkeeping.
    pub fn digest(&self) -> u64 {
        fnv1a(&serde_json::to_vec(&(self.seed, &self.residents)).expect("world serializes"))
    }

    pub fn alive_ids(&self) -> Vec<ResidentId> {
        self.residents.values().filter(|r| r.alive).map(|r| r.id).collect()
    }
}
