//! The real history the world runs through, from 2019: the quarantine of 2020–21 and the war from
//! 24 February 2022. Dates are real; the strength of each effect (how much demand fell, how
//! often people were mobilised) is an estimate for the model, not measured data.

pub mod digital;

use crate::time::SimTime;
use crate::world::Resident;
use crate::model::Sex;

fn d(y: i32, m: u32, day: u32) -> SimTime {
    SimTime::from_ymd(y, m, day)
}

pub struct Moment {
    pub at: SimTime,
    pub title: &'static str,
    pub text: &'static str,
}

/// Dated events that make the newspaper.
pub fn timeline() -> Vec<Moment> {
    vec![
        Moment { at: d(2019, 4, 21), title: "Президентские выборы: победа Владимира Зеленского", text: "Во втором туре Зеленский получил около 73% голосов." },
        Moment { at: d(2019, 7, 21), title: "Досрочные парламентские выборы", text: "Партия «Слуга народа» получила парламентское большинство." },
        Moment { at: d(2020, 3, 12), title: "В Украине вводят карантин из-за COVID-19", text: "Закрываются школы, кафе, кинотеатры, спортзалы и торговые центры." },
        Moment { at: d(2020, 3, 17), title: "Границы закрыты для иностранцев", text: "Международное пассажирское сообщение остановлено." },
        Moment { at: d(2020, 5, 22), title: "Карантин смягчают", text: "Открываются кафе, парикмахерские и часть магазинов." },
        Moment { at: d(2020, 11, 14), title: "Карантин выходного дня", text: "По выходным закрыты рестораны, торговые центры и фитнес-клубы." },
        Moment { at: d(2021, 1, 8), title: "Жёсткий карантин («локдаун»)", text: "Закрыты рестораны, развлекательные заведения и непродовольственная торговля." },
        Moment { at: d(2021, 3, 27), title: "Третья волна коронавируса", text: "Киев и ряд областей возвращаются к строгим ограничениям." },
        Moment { at: d(2021, 11, 1), title: "Рекордная волна «дельты»", text: "Заболеваемость достигает максимумов, вводятся пропуска для общественного транспорта." },
        Moment { at: d(2022, 2, 24), title: "Россия начинает полномасштабное вторжение в Украину", text: "Введено военное положение. Мужчинам 18–60 лет запрещён выезд из страны." },
        Moment { at: d(2022, 3, 1), title: "Массовый отъезд из Украины", text: "Миллионы женщин и детей уезжают в Польшу, Румынию, Молдову и дальше; ЕС вводит временную защиту." },
    ]
}

pub fn war(t: SimTime) -> bool {
    t >= d(2022, 2, 24)
}

fn months_since(t: SimTime, from: SimTime) -> f64 {
    ((t.0 - from.0) as f64 / (30.44 * 1440.0)).max(0.0)
}

/// How strict the quarantine was: 0 none, 1 full lockdown, in between partial restrictions.
pub fn lockdown(t: SimTime) -> f64 {
    let spans: [(SimTime, SimTime, f64); 6] = [
        (d(2020, 3, 12), d(2020, 5, 22), 1.0),
        (d(2020, 11, 14), d(2020, 12, 1), 0.5),
        (d(2021, 1, 8), d(2021, 1, 25), 1.0),
        (d(2021, 3, 27), d(2021, 4, 30), 0.7),
        (d(2021, 10, 25), d(2021, 12, 1), 0.4),
        (d(2020, 6, 1), d(2020, 6, 2), 0.0),
    ];
    spans.iter().filter(|(a, b, _)| t >= *a && t < *b).map(|s| s.2).fold(0.0, f64::max)
}

/// How widespread the virus was, 0..1 (waves of 2020–22). An estimate shaped by the real curve.
pub fn covid_level(t: SimTime) -> f64 {
    let waves: [(SimTime, f64, f64); 6] = [
        (d(2020, 4, 20), 0.3, 40.0),
        (d(2020, 11, 25), 0.8, 45.0),
        (d(2021, 4, 5), 0.7, 40.0),
        (d(2021, 11, 10), 1.0, 40.0),
        (d(2022, 2, 8), 0.75, 25.0),
        (d(2020, 8, 1), 0.15, 30.0),
    ];
    let mut lv: f64 = 0.0;
    for (at, peak, width) in waves {
        let days = (t.0 - at.0) as f64 / 1440.0;
        lv = lv.max(peak * libm::exp(-(days * days) / (2.0 * width * width)));
    }
    if t < d(2020, 3, 1) { 0.0 } else { lv.min(1.0) }
}

/// What the world does to a kind of business this month: the quarantine hits places people gather
/// and favours the online ones; the war cuts demand for everything but essentials, then it recovers.
pub fn demand_factor(archetype: &str, t: SimTime) -> f64 {
    let mut f = 1.0;
    let l = lockdown(t);
    if l > 0.0 {
        let hit = match archetype {
            "food_venue" | "entertainment_venue" | "hospitality" | "fitness_club" | "beauty_salon" => 0.65,
            "local_service" | "retail_shop" | "education" | "transport_service" | "repair_workshop" | "creative_studio" => 0.35,
            _ => 0.0,
        };
        let boost = match archetype {
            "online_store" | "software_startup" | "media_company" | "game_studio" | "pharmacy" | "logistics" => 0.15,
            _ => 0.0,
        };
        f *= 1.0 - hit * l + boost * l;
    }
    if war(t) {
        let recover = (months_since(t, d(2022, 2, 24)) / 9.0).min(1.0);
        let essential = matches!(archetype, "pharmacy" | "clinic" | "agriculture" | "logistics" | "energy_utility" | "wholesale_trade");
        f *= if essential { 1.0 } else { 0.45 + 0.35 * recover };
    }
    f
}

/// Martial law: men aged 18 to 60 may not leave Ukraine.
pub fn exit_ban(r: &Resident, now: SimTime) -> bool {
    war(now) && r.sex == Sex::Male && (18..=60).contains(&r.age(now)) && r.citizenship == "UA"
}

/// Monthly chance that a man of fighting age in Ukraine is called up (an estimate).
pub fn mobilization_chance(r: &Resident, t: SimTime) -> f64 {
    if r.real || !war(t) || r.sex != Sex::Male || !(25..=60).contains(&r.age(t)) || r.citizenship != "UA" || r.body.health < 45.0 {
        return 0.0;
    }
    // A wave of volunteers in the first two months, then call-ups at a steady pace.
    if months_since(t, d(2022, 2, 24)) < 2.0 { 0.03 } else { 0.005 }
}

/// What the person lives through, in a few English lines for the model playing them.
pub fn situation(t: SimTime, in_ukraine: bool) -> Vec<String> {
    let mut v = vec![];
    if t >= d(2020, 3, 12) && t < d(2022, 2, 24) {
        let l = lockdown(t);
        if l >= 0.9 {
            v.push("COVID-19 lockdown: cafes, gyms, cinemas and most shops are closed, people stay home, borders are shut.".to_string());
        } else if l > 0.0 {
            v.push("COVID-19 quarantine restrictions are in force: gatherings are limited and some places are closed.".to_string());
        } else if covid_level(t) > 0.3 {
            v.push(format!("COVID-19 is spreading (wave level {:.0}%): infection is a real risk.", covid_level(t) * 100.0));
        }
    }
    if war(t) && in_ukraine {
        v.push("War: Russia invaded Ukraine on 24 February 2022. Martial law: men aged 18-60 may not leave the country. Air-raid alarms, power cuts and shelling are part of life; many businesses are struggling; mobilisation is under way; millions have left for Poland and elsewhere in the EU.".to_string());
    } else if war(t) {
        v.push("War in Ukraine since 24 February 2022; Ukrainians in the EU have temporary protection. Family and friends at home are in danger.".to_string());
    }
    v
}
