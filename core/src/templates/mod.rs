//! Deterministic, opt-in local composition for a resident. Read-only: the
//! resulting #102 create payload is a *proposal*, never a receipt. The caller
//! supplies an already-authorized actor and owns the world's revision.
mod copy;

use crate::{
    model::ResidentId,
    world::{Resident, World},
};
use copy::*;
use serde::{Deserialize, Serialize};

#[derive(Default, Clone, Copy, Debug, Eq, PartialEq)]
pub enum Mode {
    #[default]
    Off,
    /// Full-length prose only; a supported language must reach 0.5.
    Local,
    /// Offer short, pretranslated exercise cards when prose is unavailable.
    WithCards,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Decline {
    Disabled,
    Unavailable,
    NoLanguage,
    InvalidCombination,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Goal {
    Diary,
    Guide,
    Portfolio,
    Club,
}

impl Goal {
    fn name(self) -> Words {
        match self {
            Self::Diary => DIARY,
            Self::Guide => GUIDE,
            Self::Portfolio => PORTFOLIO,
            Self::Club => CLUB,
        }
    }
    fn route(self) -> &'static str {
        match self {
            Self::Diary => "/diary",
            Self::Guide => "/guide",
            Self::Portfolio => "/portfolio",
            Self::Club => "/club",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Proposal {
    pub language: &'static str,
    /// Shown privately in the workshop, never an evaluation of fluency on the site.
    pub cards: bool,
    pub goals: Vec<Goal>,
    /// The entire wire payload; do not send private reasoning to the editor.
    pub payload: Create,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Create {
    pub route: &'static str,
    pub content: Content,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Content {
    pub title: String,
    pub blocks: Vec<Block>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Plate {
    city: &'static str,
    alt: String,
}

/// Write-only subset of the wire contract. Never a second page store.
/// Deliberately no funds, products, dates, bookings or arbitrary URLs.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum Block {
    Text { text: String },
    Portfolio { title: String, description: String },
    Document { title: String, text: String },
    Contacts { resident_id: ResidentId },
    Photo { image: Plate },
    Gallery { images: Vec<Plate> },
}

struct Topic(Words, Words, Words, Goal);
fn topic(r: &Resident) -> Topic {
    use Goal::*;
    // Only fixed keys, never the authored profession or a person's biography.
    let key = r
        .occupation
        .as_ref()
        .map(|x| x.field.as_str())
        .or(r.profession.as_deref())
        .unwrap_or("");
    match key {
        "coding" | "engineering" | "it" | "technology" | "software_developer" | "it_support"
        | "engineer" => Topic(TECH, TECH_Q, TECH_A, Portfolio),
        "mentoring"
        | "teaching"
        | "education"
        | "teacher"
        | "university_lecturer"
        | "kindergarten_worker"
        | "student" => Topic(LESSON, LESSON_Q, LESSON_A, Guide),
        "care" | "health" | "nurse" | "doctor" | "dentist" | "pharmacist" => {
            Topic(CARE, CARE_Q, CARE_A, Guide)
        }
        "logistics" | "navigation" | "transport" | "driver" | "taxi_driver" | "courier" => {
            Topic(ROUTE, ROUTE_Q, ROUTE_A, Diary)
        }
        "cooking" | "hospitality" | "agriculture" | "food" | "waiter" | "cook" | "farmer_agri" => {
            Topic(FOOD, FOOD_Q, FOOD_A, Club)
        }
        "repair" | "mechanics" | "construction" | "craft" | "builder" | "repairman"
        | "factory_worker" | "cleaner" | "hairdresser_beauty" => {
            Topic(CRAFT, CRAFT_Q, CRAFT_A, Portfolio)
        }
        "music" => Topic(MUSIC, MUSIC_Q, MUSIC_A, Portfolio),
        "editing" | "art" | "design" | "artist_designer" | "journalist" | "marketer"
        | "freelancer" => Topic(ART, ART_Q, ART_A, Portfolio),
        "projects" | "retail" | "negotiation" | "service" | "business" | "manager"
        | "sales_manager" | "entrepreneur" | "shop_assistant" | "cashier" => {
            Topic(LIST, LIST_Q, LIST_A, Club)
        }
        "evidence" | "planning" | "operations" | "office" | "office_worker" | "accountant"
        | "lawyer" | "bank_clerk" | "civil_servant" => Topic(LIST, LIST_Q, LIST_A, Guide),
        _ => Topic(PLACE, PLACE_Q, PLACE_A, Diary),
    }
}

fn language(r: &Resident) -> Result<usize, Decline> {
    let mut strongest = None;
    for (i, code) in CODES.iter().enumerate() {
        if let Some(&v) = r.languages.get(*code)
            && (0.5..=1.0).contains(&v)
            && strongest.is_none_or(|(_, best)| v > best)
        {
            strongest = Some((i, v));
        }
    }
    strongest.map(|(i, _)| i).ok_or(Decline::NoLanguage)
}

fn preference(r: &Resident, trade: Goal, extended: bool) -> Vec<Goal> {
    use Goal::*;
    let t = r.traits;
    let mut scores = [
        (Diary, 1.0 - t.extraversion),
        (Guide, t.conscientiousness),
        (Portfolio, t.openness),
        (Club, 0.8 * t.extraversion + 0.2 * t.agreeableness),
    ];
    for (goal, score) in &mut scores {
        if *goal == trade {
            *score += 0.14;
        }
    }
    scores.sort_by(|a, b| b.1.total_cmp(&a.1));
    let mut goals = vec![scores[0].0];
    if extended && scores[0].1 - scores[1].1 <= 0.12 {
        goals.push(scores[1].0);
    }
    goals
}

fn lenses(r: &Resident) -> [usize; 6] {
    let t = r.traits;
    let affinity = [
        1.0 - t.openness,
        t.agreeableness,
        1.0 - t.extraversion,
        t.openness,
        t.conscientiousness,
        t.extraversion,
    ];
    let mut order = [0, 1, 2, 3, 4, 5];
    order.sort_by(|&a, &b| affinity[b].total_cmp(&affinity[a]));
    order
}

fn plate(language: usize, index: usize) -> Plate {
    // Illustration, not a claim about the resident's home or authorship.
    let (city, name) = [
        ("kyiv", "Kyiv"),
        ("berlin", "Berlin"),
        ("warsaw", "Warszawa"),
        ("london", "London"),
        ("lisbon", "Lisboa"),
        ("tokyo", "Tokyo"),
    ][index];
    Plate {
        city,
        alt: format!("{} · {name}", IMAGE[language]),
    }
}

/// Empty `composition`: let the resident choose. A non-empty sequence is an
/// explicit intervention (manual composition), never automatic behavior.
pub fn propose(
    w: &World,
    actor: ResidentId,
    mode: Mode,
    composition: &[Goal],
) -> Result<Proposal, Decline> {
    if mode == Mode::Off {
        return Err(Decline::Disabled);
    }
    let r = w
        .residents
        .get(&actor)
        .filter(|r| {
            actor != 0
                && r.id == actor
                && !r.real
                && r.alive
                && r.age(w.now) >= 18
                && !r.deployed
                && r.jail_until.is_none_or(|until| until <= w.now)
        })
        .ok_or(Decline::Unavailable)?;
    if composition.len() > 4
        || composition
            .iter()
            .enumerate()
            .any(|(i, g)| composition[..i].contains(g))
    {
        return Err(Decline::InvalidCombination);
    }
    let (lang, cards) = match language(r) {
        Ok(i) => (i, false),
        Err(Decline::NoLanguage) if mode == Mode::WithCards => {
            // R6 attenuates even an English-first starter's English by age.
            // Never infer another language from name, city, age or citizenship.
            // This path supplies short stock labels, not the full text.
            let i = CODES
                .iter()
                .enumerate()
                .filter_map(|(i, k)| {
                    let &v = r.languages.get(*k)?;
                    (v > 0.0 && v < 0.5).then_some((i, v))
                })
                .max_by(|a, b| a.1.total_cmp(&b.1))
                .ok_or(Decline::NoLanguage)?
                .0;
            (i, true)
        }
        Err(e) => return Err(e),
    };
    let Topic(name, q, a, trade) = topic(r);
    // Energy and skill bound how many sections and illustrations the resident
    // proposes. They are neither disclosed nor spent at preview time.
    let extended = r.body.energy >= 65.0 && r.skill >= 20.0;
    let goals = if composition.is_empty() {
        preference(r, trade, extended)
    } else {
        composition.to_vec()
    };
    let order = lenses(r);
    let (prompts, question, action, pick) = if cards {
        ([TRIM, FIRST, SHAPE, REORDER, CUT, VOICE], CARDS, DRAW, PICK)
    } else {
        ([ONE, NEW, QUIET, TWO, SMALL, SOUND], q, a, CHOOSE)
    };
    let subtitles = [ANGLE1, ANGLE2, ANGLE3, ANGLE4, ANGLE5, ANGLE6];
    let lead = goals[0];
    let title = format!(
        "{} · {} · {}",
        lead.name()[lang],
        name[lang],
        subtitles[order[0]][lang]
    );
    let mut lines = std::iter::once(action[lang]).chain(order.iter().map(|&n| prompts[n][lang]));
    // Each goal consumes one or two different lines; the four together
    // consume six at most. A proposal stays useful even without illustrations.
    let mut next = || lines.next().expect("six lines from seven");
    let mut blocks = vec![Block::Text {
        text: question[lang].into(),
    }];
    let document = |title: Words, text: &str| Block::Document {
        title: title[lang].into(),
        text: text.into(),
    };
    for &goal in &goals {
        match goal {
            Goal::Diary => blocks.push(Block::Text {
                text: if cards {
                    format!("{} · {}", DIARY[lang], next())
                } else {
                    format!("{} {}", NOTE[lang], next())
                },
            }),
            Goal::Guide => {
                blocks.push(document(CHECK, next()));
                blocks.push(document(COMPARE, next()));
            }
            Goal::Portfolio => blocks.push(Block::Portfolio {
                title: format!("{} · {}", STUDY[lang], name[lang]),
                description: next().into(),
            }),
            Goal::Club => {
                blocks.push(Block::Text {
                    text: pick[lang].into(),
                });
                blocks.push(document(MAKER, next()));
                blocks.push(document(READER, next()));
            }
        }
    }
    // Enduring styles are encoded by real #102 block choices, not an extra
    // field that an unmodified editor would reject or lose on re-opening.
    if extended && r.traits.openness > 0.6 {
        blocks.push(Block::Gallery {
            images: vec![plate(lang, order[0]), plate(lang, order[1])],
        });
    } else if r.body.energy >= 60.0 && r.traits.openness > 0.44 {
        blocks.insert(
            0,
            Block::Photo {
                image: plate(lang, order[0]),
            },
        );
    }
    if goals.contains(&Goal::Club) || r.traits.extraversion >= 0.58 {
        blocks.push(Block::Contacts { resident_id: actor });
    }
    let content = Content { title, blocks };
    Ok(Proposal {
        language: CODES[lang],
        cards,
        goals,
        payload: Create {
            route: lead.route(),
            content,
        },
    })
}

#[cfg(test)]
mod tests;
