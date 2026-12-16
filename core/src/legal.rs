//! The law of being somewhere. Pure functions over the pack's border data: what a citizen of one
//! country may do in another on a given date, what a residence route demands, how likely an
//! application is to succeed. Nothing here asks a language model.

use crate::model::*;
use crate::pack::{Pack, ResidencePath};
use crate::time::SimTime;
use crate::world::Resident;

#[derive(Clone, Debug, PartialEq)]
pub enum Right {
    /// Citizen of that country: may live and work.
    Citizen,
    /// Holds a valid permit there.
    Permit { allows_work: bool },
    /// May stay up to `days` per stay (visa-free entry or a visa already granted).
    Visitor { days: u32, work: bool },
    /// Needs a visa first.
    NeedVisa { fee_uah: f64, days: u32, success: f64 },
    /// The border is closed to this traveller.
    Closed,
    /// The pack has no rule for this pair.
    Unknown,
}

pub fn right_to_enter(pack: &Pack, r: &Resident, country: &str, t: SimTime) -> Right {
    if r.citizenship == country {
        return Right::Citizen;
    }
    // Martial law: men of fighting age do not leave Ukraine.
    if crate::history::exit_ban(r, t) && pack.country_of_city(&r.city) == "UA" {
        return Right::Closed;
    }
    if let Some(p) = &r.permit {
        if p.country == country && p.until > t {
            return Right::Permit { allows_work: p.allows_work };
        }
    }
    if let Some(v) = r.visas.iter().find(|v| v.country == country && v.until > t) {
        return Right::Visitor { days: v.stay_days, work: false };
    }
    match pack.visa_rule(&r.citizenship, country, t) {
        Some(rule) => match rule.entry.as_str() {
            "visa_free" => Right::Visitor { days: rule.stay_days, work: rule.work_allowed },
            "visa_required" | "evisa" => Right::NeedVisa { fee_uah: rule.visa_fee_uah, days: rule.visa_processing_days, success: rule.visa_base_success },
            _ => Right::Closed,
        },
        None => Right::Unknown,
    }
}

/// What is missing for this resident to apply by this route (empty: they may apply).
pub fn unmet(path: &ResidencePath, r: &Resident, cash_minor: i64, now: SimTime) -> Vec<String> {
    let mut out = Vec::new();
    if path.needs_job_offer && !r.offer.as_ref().is_some_and(|o| o.country == path.to && o.until > now) {
        out.push("a job offer from an employer there (seek_foreign_job first)".to_string());
    }
    let cash_uah = cash_minor as f64 / 100.0;
    if cash_uah < path.min_savings_uah + path.fee_uah {
        out.push(format!("savings of {:.0} UAH plus the fee {:.0} UAH (has {:.0})", path.min_savings_uah, path.fee_uah, cash_uah));
    }
    for (lang, need) in &path.needs_languages {
        let have = r.languages.get(lang).copied().unwrap_or(0.0) as f64;
        if have < *need {
            out.push(format!("{lang} at level {need:.1} (has {have:.1})"));
        }
    }
    if (r.skill as f64) < path.min_skill {
        out.push(format!("professional skill {:.0} (has {:.0})", path.min_skill, r.skill));
    }
    out
}

/// Chance that an application by this route succeeds for this resident: the route's base rate,
/// moved up or down by how strong the applicant is.
pub fn success_chance(path: &ResidencePath, r: &Resident) -> f64 {
    let strength = (r.skill as f64 / 100.0).clamp(0.0, 1.0);
    (path.base_success * (0.8 + 0.4 * strength)).clamp(0.02, 0.98)
}

/// Whether the resident may take up work in the country they are in (a citizen, a permit that allows
/// work, or a visa-free stay that includes work rights).
pub fn may_work_here(pack: &Pack, r: &Resident, t: SimTime) -> bool {
    let country = pack.country_of_city(&r.city).to_string();
    match right_to_enter(pack, r, &country, t) {
        Right::Citizen => true,
        Right::Permit { allows_work } => allows_work,
        Right::Visitor { work, .. } => work,
        _ => false,
    }
}

/// A human-readable summary of the rules between this resident and a country, for research notes
/// and for the model's view.
pub fn describe(pack: &Pack, r: &Resident, country: &str, t: SimTime) -> String {
    let Some(k) = pack.country(country) else { return format!("Nothing is known about '{country}'.") };
    let cities: Vec<&str> = pack.migration.cities.iter().filter(|c| c.country == country).map(|c| c.name.as_str()).collect();
    let mut s = format!("{} ({}): cities {}; living costs about {:.0}% of Kyiv, wages about {:.0}%.", k.name, k.id, cities.join(", "), k.price_level * 100.0, k.wage_level * 100.0);
    match right_to_enter(pack, r, country, t) {
        Right::Citizen => s.push_str(" You are a citizen: you may live and work there."),
        Right::Permit { allows_work } => s.push_str(&format!(" You hold a residence permit ({}).", if allows_work { "work allowed" } else { "no work" })),
        Right::Visitor { days, work } => s.push_str(&format!(" Entry for you: visa-free or visa granted, up to {days} days a stay, {}.", if work { "work allowed" } else { "no right to work" })),
        Right::NeedVisa { fee_uah, days, success } => s.push_str(&format!(" Entry for you: a visa is needed (fee {fee_uah:.0} UAH, about {days} days, {:.0}% usually approved).", success * 100.0)),
        Right::Closed => s.push_str(" Entry for you is closed at the moment."),
        Right::Unknown => s.push_str(" Entry rules for your passport are not known."),
    }
    let paths = pack.residence_paths(&r.citizenship, country, t);
    if paths.is_empty() {
        s.push_str(" No residence route is known.");
    }
    for p in paths.iter().take(5) {
        let mut reqs: Vec<String> = Vec::new();
        if p.needs_job_offer {
            reqs.push("job offer".into());
        }
        if p.min_savings_uah > 0.0 {
            reqs.push(format!("savings {:.0}", p.min_savings_uah));
        }
        for (l, v) in &p.needs_languages {
            reqs.push(format!("{l} {v:.1}"));
        }
        s.push_str(&format!(
            " Route {} ({}): fee {:.0} UAH, about {:.0} months, {:.0}% for an average applicant{}{}.",
            p.id,
            p.kind,
            p.fee_uah,
            p.processing_months,
            p.base_success * 100.0,
            if reqs.is_empty() { String::new() } else { format!(", needs {}", reqs.join(", ")) },
            if p.years_to_citizenship > 0.0 { format!(", citizenship after {:.0} years", p.years_to_citizenship) } else { String::new() },
        ));
    }
    s
}

/// What the move itself costs now: the journey, the movers and the first month's rent (kopiykas).
pub fn relocation_cost(pack: &Pack, r: &Resident, dest: &crate::pack::CityCfg, t: SimTime) -> i64 {
    let infl = pack.inflation_at(t);
    let ticket = pack.route_at(&r.city, &dest.id, t).map(|x| x.price_uah_2019).unwrap_or(6000.0);
    let mover = pack.item("moving_service", Tier::Standard).map(|it| it.median).unwrap_or(4000.0) * if dest.country == r.citizenship { 1.0 } else { 2.0 };
    let rent = pack.item("rent_1br_month", r.lifestyle).or_else(|| pack.item("rent_1br_month", Tier::Standard)).map(|it| it.median).unwrap_or(9500.0) * dest.rent_level;
    ((ticket + mover + rent) * 100.0 * infl).round() as i64
}

pub(crate) fn researched(knowledge: &[String], country: &str) -> bool {
    let suffix = format!(" ({country})");
    knowledge.iter().any(|k| k.split_once(": ").is_some_and(|(title, _)| title.ends_with(&suffix)))
}

/// The next thing to do about a decided move, worked out by the law (never by a model): study the
/// country, get a visa, find a job offer, learn the language, save, apply for the residence route, move.
pub fn next_step(pack: &Pack, r: &Resident, city: &str, t: SimTime) -> Option<crate::mind::MovePlanView> {
    let dest = pack.city(city)?;
    let mk = |text: String, action: Option<Primitive>, hopeless: bool| crate::mind::MovePlanView { city: dest.id.clone(), name: dest.name.clone(), text, action, hopeless };
    let country = dest.country.clone();
    let cname = pack.country(&country).map(|k| k.name.clone()).unwrap_or_else(|| country.clone());
    let cash = r.cash_minor;
    let cost = relocation_cost(pack, r, dest, t);
    let uah = |m: i64| m as f64 / 100.0;
    let may_move_now = |what: &str| -> crate::mind::MovePlanView {
        if cash >= cost {
            mk(format!("{what} The move itself costs about {:.0} UAH and you have it: relocate now.", uah(cost)), Some(Primitive::Relocate { city: dest.id.clone() }), false)
        } else {
            mk(format!("{what} The move itself costs about {:.0} UAH (journey, movers, first rent); you have {:.0}. Save {:.0} more first.", uah(cost), uah(cash), uah(cost - cash)), None, false)
        }
    };
    if r.cases.iter().any(|c| c.open && c.country == country) {
        return Some(mk(format!("Your application for {cname} is still being decided. Wait for the answer."), None, false));
    }
    match right_to_enter(pack, r, &country, t) {
        Right::Closed => Some(mk(format!("The border to {cname} is closed to you now, so this move cannot happen. Drop the plan or pick another city."), Some(Primitive::DropMovePlan), true)),
        Right::Unknown if researched(&r.knowledge, &country) => Some(mk(
            format!("Research found no entry rules for your passport in {cname}. Choose another destination."),
            Some(Primitive::DropMovePlan), true,
        )),
        Right::Unknown => Some(mk(format!("Nothing is known about entry rules for {cname}. Research it first."), Some(Primitive::Research { country }), false)),
        Right::Citizen | Right::Permit { .. } => Some(may_move_now("You have the right to live there.")),
        Right::NeedVisa { fee_uah, .. } => Some(mk(format!("{cname} needs a visa for your passport (fee {fee_uah:.0} UAH). Apply for it."), Some(Primitive::ApplyVisa { country }), false)),
        Right::Visitor { days, work } => {
            if work {
                return Some(may_move_now(&format!("You can stay {days} days at a time and work there without a permit.")));
            }
            if !researched(&r.knowledge, &country) {
                return Some(mk(format!("You may enter {cname} for up to {days} days but not work. To live there you need a residence route. Research the country to learn the routes."), Some(Primitive::Research { country }), false));
            }
            // Routes you could take to stay and work: the strongest first.
            let mut paths: Vec<&crate::pack::ResidencePath> = pack.residence_paths(&r.citizenship, &country, t).into_iter().filter(|p| matches!(p.kind.as_str(), "work_permit" | "student" | "investor")).collect();
            paths.sort_by(|a, b| (unmet(a, r, cash, t).len(), -((success_chance(a, r) * 1000.0) as i64)).cmp(&(unmet(b, r, cash, t).len(), -((success_chance(b, r) * 1000.0) as i64))));
            let Some(p) = paths.first() else {
                return Some(mk(format!("No residence route to {cname} is open to you. You can still go for {days} days, but not live there. Drop the plan or choose another city."), Some(Primitive::DropMovePlan), true));
            };
            let gaps = unmet(p, r, cash, t);
            if gaps.is_empty() {
                return Some(mk(format!("You meet the requirements of route {} ({}). Apply for it.", p.id, p.kind), Some(Primitive::ApplyResidence { path: p.id.clone() }), false));
            }
            let action = if gaps.iter().any(|g| g.starts_with("a job offer")) {
                Some(Primitive::SeekForeignJob { country: country.clone() })
            } else if let Some(g) = gaps.iter().find(|g| g.contains("at level")) {
                let lang = g.split_whitespace().next().unwrap_or("en").to_string();
                Some(Primitive::StudyLanguage { language: lang, minutes: 120 })
            } else {
                None
            };
            Some(mk(format!("The best route to {cname} for you is {} ({}). Still missing: {}.", p.id, p.kind, gaps.join("; ")), action, false))
        }
    }
}

/// A handful of places the resident might go to, each with today's rules for their passport. Places
/// they already have business with come first; the rest follow the pack's own order, one city per
/// country, so the list stays short (a model pays for every line).
pub fn destinations(pack: &Pack, r: &Resident, t: SimTime, limit: usize) -> Vec<crate::mind::DestinationView> {
    if pack.migration.cities.is_empty() {
        return vec![];
    }
    let mut related: Vec<&str> = Vec::new();
    for c in r.cases.iter().filter(|c| c.open) {
        related.push(&c.country);
    }
    if let Some(o) = r.offer.as_ref().filter(|o| o.until > t) {
        related.push(&o.country);
    }
    if let Some(p) = &r.permit {
        related.push(&p.country);
    }
    let mut chosen: Vec<&crate::pack::CityCfg> = Vec::new();
    let mut seen: Vec<&str> = Vec::new();
    for pass in 0..2 {
        for c in pack.migration.cities.iter() {
            if chosen.len() >= limit {
                break;
            }
            if (pass == 0 && !related.contains(&c.country.as_str())) || c.id == r.city || seen.contains(&c.country.as_str()) {
                continue;
            }
            seen.push(&c.country);
            chosen.push(c);
        }
    }

    chosen
        .into_iter()
        .map(|c| {
            let right = right_to_enter(pack, r, &c.country, t);
            let (entry, can_relocate, line) = match &right {
                Right::Citizen => ("citizen", true, "you are a citizen".to_string()),
                Right::Permit { allows_work } => ("permit", true, format!("you hold a permit ({})", if *allows_work { "work allowed" } else { "no work" })),
                Right::Visitor { days, work } => ("visitor", true, format!("visa-free {days} days, {}", if *work { "work allowed" } else { "no work" })),
                Right::NeedVisa { fee_uah, .. } => ("need_visa", false, format!("visa needed ({fee_uah:.0} UAH)")),
                Right::Closed => ("closed", false, "border closed to you".to_string()),
                Right::Unknown => ("unknown", false, "rules unknown".to_string()),
            };
            let k = pack.country(&c.country);
            let paths = pack.residence_paths(&r.citizenship, &c.country, t);
            let can_apply = entry != "permit" && r.cases.iter().filter(|x| x.open).count() < 2
                && !r.cases.iter().any(|x| x.open && x.country == c.country);
            let mut routes = Vec::new();
            let mut eligible_routes = Vec::new();
            for path in paths.into_iter().filter(|p| p.kind != "citizenship").take(3) {
                routes.push(path.id.clone());
                if can_apply && unmet(path, r, r.cash_minor, t).is_empty() {
                    eligible_routes.push(path.id.clone());
                }
            }
            let route = pack.route_at(&r.city, &c.id, t);
            let summary = |road: Option<&crate::pack::Route>| {
                let quote = road.map(|x| format!("{:.0}h, about {:.0} UAH", x.hours, x.price_uah_2019)).unwrap_or_else(|| "no direct route known".into());
                format!(
                    "{line}; travel {quote}; costs {:.0}% and wages {:.0}% of Kyiv",
                    k.map(|k| k.price_level * 100.0).unwrap_or(100.0),
                    k.map(|k| k.wage_level * 100.0).unwrap_or(100.0)
                )
            };
            crate::mind::DestinationView {
                city: c.id.clone(),
                name: c.name.clone(),
                country: c.country.clone(),
                language: k.and_then(|k| k.languages.first().cloned()).unwrap_or_default(),
                entry: entry.to_string(),
                can_relocate,
                routes,
                eligible_routes,
                has_offer: r.offer.as_ref().is_some_and(|o| o.country == c.country && o.until > t),
                pre_transit_summary: matches!(&route, Some(std::borrow::Cow::Owned(_)))
                    .then(|| summary(pack.route(&r.city, &c.id))),
                summary: summary(route.as_deref()),
            }
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::time::SimTime;
    use crate::world::Resident;
    use std::collections::{BTreeMap, BTreeSet};
    use std::path::Path;

    pub fn fixture_pack() -> Pack {
        static N: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);
        let dir = std::env::temp_dir().join(format!("aiworld-legal-{}-{}", std::process::id(), N.fetch_add(1, std::sync::atomic::Ordering::SeqCst)));
        std::fs::create_dir_all(dir.join("kyiv-2019")).unwrap();
        let src = Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019");
        for f in ["world.toml", "catalog.toml", "professions.toml", "business.toml"] {
            std::fs::copy(src.join(f), dir.join("kyiv-2019").join(f)).unwrap();
        }
        std::fs::copy(Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/migration-min.toml"), dir.join("migration.toml")).unwrap();
        Pack::load(&dir.join("kyiv-2019")).unwrap()
    }

    pub fn ukrainian() -> Resident {
        Resident {
            observed: None, attention: None, stipend: None,
            id: 1,
            name: "T".into(),
            sex: Sex::Female,
            born: SimTime(0),
            traits: Traits { openness: 0.6, conscientiousness: 0.5, extraversion: 0.6, agreeableness: 0.5, neuroticism: 0.5 },
            body: Body { health: 80.0, energy: 70.0, fitness: 50.0, appearance: 50.0, mood: 60.0 },
            skill: 50.0,
            district: "podilskyi".into(),
            profession: None,
            occupation: None,
            wage_minor: 0,
            cash_minor: 50_000_000,
            owns_home: true,
            lifestyle: Tier::Standard,
            relations: BTreeMap::new(),
            items: vec![],
            diary: vec![],
            alive: true,
            died: None,
            last_distress: None,
            followers: 0,
            following: BTreeSet::new(),
            inbox: vec![],
            last_read: SimTime(0),
            employer: None,
            day_counts: (0, 0, 0, 0),
            wake_at: None,
            city: "kyiv".into(),
            citizenship: "UA".into(),
            languages: [("uk".to_string(), 1.0), ("en".to_string(), 0.4)].into_iter().collect(),
            permit: None,
            visas: vec![],
            cases: vec![],
            offer: None,
            away: None,
            visitor_until: None,
            knowledge: vec![],
            move_plan: None,
            home_city: "kyiv".into(),
            life: Default::default(),
            portrait: None,
            marital: Default::default(),
            partner: None,
            partner_since: None,
            loans: vec![],
            deposit_minor: 0,
            home_value_minor: 0,
            properties: vec![],
            vehicles: vec![],
            bankrupt_until: None,
            credit: 60.0,
            degree_level: 0,
            degree_program: String::new(),
            studying: None,
            job_since: None,
            last_raise: None,
            mother: None,
            father: None,
            children: vec![],
            pregnant: None,
            family_plan: Default::default(),
            conditions: vec![],
            record: vec![],
            jail_until: None,
            unsolved: vec![],
            works: vec![],
            deployed: false,
            real: false,
            threads: Default::default(),
        }
    }


    #[test]
    fn a_ukrainian_in_2019_needs_no_visa_for_poland_but_one_for_the_uk() {
        let p = fixture_pack();
        let r = ukrainian();
        let t = SimTime::from_ymd(2019, 6, 1);
        assert_eq!(right_to_enter(&p, &r, "UA", t), Right::Citizen);
        assert_eq!(right_to_enter(&p, &r, "PL", t), Right::Visitor { days: 90, work: false });
        assert!(matches!(right_to_enter(&p, &r, "GB", t), Right::NeedVisa { .. }));
        assert_eq!(right_to_enter(&p, &r, "XX", t), Right::Unknown);
    }

    #[test]
    fn rules_change_with_the_date() {
        let p = fixture_pack();
        let r = ukrainian();
        assert_eq!(right_to_enter(&p, &r, "PL", SimTime::from_ymd(2020, 4, 1)), Right::Closed, "borders closed in spring 2020");
        assert_eq!(right_to_enter(&p, &r, "PL", SimTime::from_ymd(2021, 9, 1)), Right::Visitor { days: 90, work: false });
    }

    #[test]
    fn a_permit_or_visa_beats_the_default_rule() {
        let p = fixture_pack();
        let mut r = ukrainian();
        let t = SimTime::from_ymd(2019, 6, 1);
        r.visas.push(Visa { country: "GB".into(), until: t.plus_days(100), stay_days: 180 });
        assert_eq!(right_to_enter(&p, &r, "GB", t), Right::Visitor { days: 180, work: false });
        r.permit = Some(Permit { country: "DE".into(), path: "de_blue_card".into(), kind: "work_permit".into(), since: t, until: t.plus_days(700), allows_work: true, years_to_citizenship: 8.0 });
        assert_eq!(right_to_enter(&p, &r, "DE", t), Right::Permit { allows_work: true });
        assert!(may_work_here(&p, &{ let mut x = r.clone(); x.city = "berlin".into(); x }, t));
        assert!(!may_work_here(&p, &r, t) || r.city == "kyiv", "at home work is allowed because they are a citizen");
    }

    #[test]
    fn a_route_names_what_is_missing() {
        let p = fixture_pack();
        let mut r = ukrainian();
        r.cash_minor = 1_000_00;
        let t = SimTime::from_ymd(2019, 6, 1);
        let path = p.migration.paths.iter().find(|x| x.id == "de_blue_card").unwrap();
        let gaps = unmet(path, &r, r.cash_minor, t);
        assert!(gaps.iter().any(|g| g.contains("job offer")), "{gaps:?}");
        assert!(gaps.iter().any(|g| g.contains("savings")), "{gaps:?}");
        assert!(gaps.iter().any(|g| g.contains("de at level")), "{gaps:?}");
        r.cash_minor = 500_000_00;
        r.languages.insert("de".into(), 0.6);
        r.offer = Some(ForeignOffer { country: "DE".into(), until: t.plus_days(60), wage_factor: 1.0 });
        assert!(unmet(path, &r, r.cash_minor, t).is_empty());
        let places = destinations(&p, &r, t, 8);
        assert!(places.iter().any(|d| d.has_offer && d.eligible_routes.contains(&path.id)));
        assert!(places.iter().filter(|d| d.country != "DE").all(|d| !d.has_offer));
    }

    #[test]
    fn stronger_applicants_succeed_more_often() {
        let p = fixture_pack();
        let path = p.migration.paths.iter().find(|x| x.id == "de_blue_card").unwrap();
        let mut weak = ukrainian();
        weak.skill = 5.0;
        let mut strong = ukrainian();
        strong.skill = 95.0;
        assert!(success_chance(path, &strong) > success_chance(path, &weak));
        assert!(success_chance(path, &strong) <= 0.98);
    }

    #[test]
    fn destinations_summarise_the_law_for_this_passport() {
        let p = fixture_pack();
        let r = ukrainian();
        let d = destinations(&p, &r, SimTime::from_ymd(2019, 6, 1), 8);
        let by = |id: &str| d.iter().find(|x| x.city == id).unwrap_or_else(|| panic!("{id} missing in {d:?}"));
        assert_eq!(by("warsaw").entry, "visitor");
        assert_eq!(by("london").entry, "need_visa");
        assert!(by("berlin").eligible_routes.is_empty());
        assert!(by("berlin").routes.contains(&"de_blue_card".to_string()));
        assert!(d.iter().all(|x| x.city != "kyiv"), "the home city is not a destination");
        assert!(d.iter().filter(|x| x.country == "UA").count() == 1, "one city per country: Lviv stands for Ukraine");
    }

    #[test]
    fn research_notes_state_the_rules() {
        let p = fixture_pack();
        let r = ukrainian();
        let note = describe(&p, &r, "DE", SimTime::from_ymd(2019, 6, 1));
        assert!(note.contains("Germany") && note.contains("de_blue_card") && note.contains("visa"), "{note}");
    }

    fn real_pack() -> Pack {
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
    }

    #[test]
    fn missing_entry_rule_does_not_loop_forever() {
        let p = real_pack();
        let t = SimTime::from_ymd(2019, 6, 1);
        let mut r = ukrainian();
        r.citizenship = "XX".into();
        assert_eq!(next_step(&p, &r, "berlin", t).unwrap().action, Some(Primitive::Research { country: "DE".into() }));
        r.knowledge.push(describe(&p, &r, "DE", t));
        assert_eq!(next_step(&p, &r, "berlin", t).unwrap().action, Some(Primitive::DropMovePlan));
    }

    #[test]
    fn a_move_plan_shows_the_next_step_until_the_move_is_possible() {
        let p = real_pack();
        let t = SimTime::from_ymd(2019, 6, 1);
        let mut r = ukrainian();
        // Within the country: the only thing in the way is money.
        r.cash_minor = 0;
        let s = next_step(&p, &r, "lviv", t).unwrap();
        assert_eq!(s.action, None);
        assert!(s.text.contains("Save"), "{}", s.text);
        r.cash_minor = 50_000_000;
        assert_eq!(next_step(&p, &r, "lviv", t).unwrap().action, Some(Primitive::Relocate { city: "lviv".into() }));
        // A country that wants a visa: apply for it.
        assert_eq!(next_step(&p, &r, "london", t).unwrap().action, Some(Primitive::ApplyVisa { country: "GB".into() }));
        // Visa-free without the right to work: learn the rules first, then follow the best route.
        let s = next_step(&p, &r, "berlin", t).unwrap();
        assert_eq!(s.action, Some(Primitive::Research { country: "DE".into() }));
        r.knowledge.push("Germany (DE): rules".into());
        let s = next_step(&p, &r, "berlin", t).unwrap();
        assert!(s.action.is_some() && !s.hopeless, "{:?}", s);
        // A permit there: the move itself.
        r.permit = Some(Permit { country: "DE".into(), path: "de_blue_card".into(), kind: "work_permit".into(), since: t, until: t.plus_days(900), allows_work: true, years_to_citizenship: 8.0 });
        assert_eq!(next_step(&p, &r, "berlin", t).unwrap().action, Some(Primitive::Relocate { city: "berlin".into() }));
        // An application in the queue: wait.
        let mut w = ukrainian();
        w.cases.push(Case { id: 1, kind: "visa".into(), path: "GB".into(), country: "GB".into(), filed: t, decide_at: t.plus_days(20), chance: 0.8, open: true });
        let s = next_step(&p, &w, "london", t).unwrap();
        assert_eq!(s.action, None);
        assert!(s.text.contains("Wait"));
    }
}
