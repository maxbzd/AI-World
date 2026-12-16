//! A recurring activity is an ordinary, fallible Meet. Discovery is local to the
//! city and indifferent to sex, orientation, availability for dating or marriage.
use super::*;

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Activity {
    Hobby(usize),
    Club(u32),
}
// Only known, public activity labels, never arbitrary dossier or club text.
// Each inventory entry is an actual hobby used by casting::rule_based.
const ACTIVITIES: [(&str, &str); 16] = [
    ("шахматы", "шахматный разбор"),
    ("бег по утрам", "утренняя пробежка"),
    ("чтение допоздна", "книжный клуб"),
    ("походы в карпаты", "разбор маршрута"),
    ("игра на гитаре", "репетиция дуэта"),
    ("кино и разбор фильмов", "киноклуб"),
    ("кулинария", "обмен рецептами"),
    ("велосипед по набережной", "велопрогулка"),
    ("йога", "йога в парке"),
    ("фотография города", "фотопрогулка"),
    ("теннис", "теннисная партия"),
    ("танцы", "репетиция танца"),
    ("садовые эксперименты на балконе", "обмен рассадой"),
    ("старые винилы", "вечер винила"),
    ("программирование для души", "парная практика"),
    ("настольные игры с друзьями", "вечер настолок"),
];
const CLUB: &str = "занятие клуба #";

impl Activity {
    fn place(self) -> String {
        match self {
            Self::Hobby(i) => ACTIVITIES[i].1.into(),
            Self::Club(id) => format!("{CLUB}{id}"),
        }
    }
    pub fn from_place(place: &str) -> Option<Self> {
        if let Some(number) = place.strip_prefix(CLUB) {
            let id = number.parse::<u32>().ok()?;
            return (id > 0 && number == id.to_string()).then_some(Self::Club(id));
        }
        ACTIVITIES
            .iter()
            .position(|(_, label)| *label == place)
            .map(Self::Hobby)
    }
}

fn hobbies(person: &Resident) -> u32 {
    let mut mask = 0;
    if let Some(p) = &person.portrait {
        for s in p
            .daily_life
            .hobbies
            .iter()
            .take(24)
            .filter(|s| s.len() < 160)
        {
            let s = s.trim().to_lowercase();
            if let Some(index) = ACTIVITIES.iter().position(|(name, _)| *name == s) {
                mask |= 1 << index;
            }
        }
    }
    mask
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Suggestion {
    pub who: u32,
    activity: Activity,
    returning: bool,
}
impl Suggestion {
    pub fn intent(&self) -> String {
        let verb = if self.returning {
            "Ещё раз"
        } else {
            "Вместе"
        };
        format!("{verb} с #{}: {}", self.who, self.activity.place())
    }
    pub fn action(&self) -> Primitive {
        Primitive::Meet {
            who: self.who,
            place: self.activity.place(),
        }
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub(super) struct Sessions {
    tried: Option<i64>,
    last: Option<i64>,
    attended: u32,
}

/// A no-show also has ok=true and spends time. Require positive movement in
/// both directions for attendance; a flat (+0.01) meeting is not a warm contact.
pub fn attended(id: u32, who: u32, a: &ResolvedAction) -> bool {
    id != who
        && a.ok
        && matches!(a.primitive, Primitive::Meet { who:x,.. } if x==who)
        && [(id, who), (who, id)].iter().all(|(src, to)| {
            a.effects.iter().any(|(x,delta)| x==src
                && matches!(delta,Delta::Relation {with,d} if with==to && *d>0. && d.is_finite()))
        })
}

// Do not offer an extra appointment across a pre-existing calendar slot.
// These are the R6 upper bounds for each Meet (including travel) and Date.
fn free_slot(w: &World, id: u32, at: SimTime, duration: i64) -> bool {
    !w.paths
        .get(&id)
        .and_then(|p| p.booking.as_ref())
        .is_some_and(|b| b.when >= at && b.when.0 < at.0.saturating_add(duration))
}

impl State {
    pub(super) fn observe_session(&mut self, id: u32, day: i64, action: &ResolvedAction) {
        if let Primitive::Meet { who, ref place } = action.primitive
            && let Some(activity) = Activity::from_place(place)
            && action.ok
            && who != id
        {
            let (x, y) = key(id, who);
            let st = self.sessions.entry((x, y, activity)).or_default();
            st.tried = Some(day);
            if attended(id, who, action) && st.last != Some(day) {
                st.attended += 1;
                st.last = Some(day);
            }
        }
    }
    pub fn suggest(&self, w: &World, me: &Resident, at: SimTime) -> Option<Suggestion> {
        if !self.options?.activities || !available(me, at) || me.body.energy < 25. {
            return None;
        }
        let own = hobbies(me);
        let clubs: Vec<_> = w
            .groups
            .values()
            .filter(|g| g.members.contains(&me.id))
            .collect();
        if own == 0 && clubs.is_empty() {
            return None;
        }
        let day = at.0.div_euclid(MIN_PER_DAY);
        let mut best = None;
        for other in w.residents.values() {
            if other.id == me.id
                || other.city != me.city
                || !available(other, at)
                // A missed out-of-district Meet still costs the traveller.
                // Reuse MockMind's low-liquid-cash threshold for suggestions;
                // free local meetings and the guest's balance are unaffected.
                || (me.district != other.district && me.cash_minor < 300_000)
                || me.relations.get(&other.id).is_some_and(|d| *d < -0.05)
            {
                continue;
            }
            let minutes = if me.district == other.district {
                120
            } else {
                190
            };
            if !free_slot(w, me.id, at, minutes) || !free_slot(w, other.id, at, minutes) {
                continue;
            }
            let mask = own & hobbies(other);
            let activity = if mask != 0 {
                Activity::Hobby(mask.trailing_zeros() as usize)
            } else if let Some(g) = clubs.iter().find(|g| g.members.contains(&other.id)) {
                Activity::Club(g.id)
            } else {
                continue;
            };
            let (a, b) = key(me.id, other.id);
            let record = self
                .sessions
                .get(&(a, b, activity))
                .copied()
                .unwrap_or_default();
            // No pressure on someone who did not turn up. An attended session
            // can repeat the next week; allow more room after a third one.
            if let Some(last_try) = record.tried {
                let gap = if record.last != record.tried || record.attended >= 3 {
                    21
                } else {
                    6
                };
                if day - last_try < gap {
                    continue;
                }
            }
            let return_visit = record.last.is_some_and(|d| day - d <= 42) && record.attended < 3;
            let local = me.district == other.district;
            let tie = crate::rng::fnv1a(format!("{}:{a}:{b}:{}", self.origin, day / 28).as_bytes());
            let score = (return_visit, local, tie);
            if best.as_ref().is_none_or(|(prior, _)| score > *prior) {
                best = Some((
                    score,
                    Suggestion {
                        who: other.id,
                        activity,
                        returning: record.last.is_some(),
                    },
                ));
            }
        }
        best.map(|(_, choice)| choice)
    }

    /// If the random neighbour wasn't a date candidate, a resident may also
    /// remember a recent contact across town. Never query their private choice.
    pub fn express(&self, w: &World, me: &Resident, at: SimTime) -> Option<(u32, f32)> {
        if !self.options?.express
            || !self.initiates_today(me.id, at)
            || !free(me)
            || !free_slot(w, me.id, at, 120)
        {
            return None;
        }
        me.relations
            .iter()
            .filter_map(|(&who, &score)| {
                let other = w.residents.get(&who)?;
                let tr = self.track(me.id, who);
                (score > 0.1
                    && free(other)
                    && free_slot(w, who, at, 120)
                    && self.permits(me.sex, other.sex)
                    && self.ready(me, other, at)
                    && safe(w, me, other, at)
                    && (tr.pause_until == 0 || tr.last >= tr.pause_until))
                    .then_some((who, score))
            })
            .max_by(|a, b| a.1.total_cmp(&b.1))
    }
}
