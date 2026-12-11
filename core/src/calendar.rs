//! The everyday calendar a person lives by: the weekday, the season and weather of Kyiv, public
//! holidays and the person's own birthday. It gives residents reasons to do things (go to a
//! party, call a friend, stay in from the cold) instead of an endless identical week.
//! Dates are real; the weather is the monthly average for Kyiv, not a forecast.

use crate::time::SimTime;

const WEEKDAYS: [&str; 7] = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const MONTHS: [&str; 12] = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

/// Average daily temperature in Kyiv by month, degrees Celsius.
const KYIV_TEMP: [i32; 12] = [-4, -3, 2, 9, 15, 18, 20, 19, 14, 8, 2, -2];

/// Orthodox Easter (the date Ukraine celebrated it), 2019 to 2030.
const EASTER: [(i32, u32, u32); 12] = [
    (2019, 4, 28),
    (2020, 4, 19),
    (2021, 5, 2),
    (2022, 4, 24),
    (2023, 4, 16),
    (2024, 5, 5),
    (2025, 4, 20),
    (2026, 4, 12),
    (2027, 5, 2),
    (2028, 4, 16),
    (2029, 4, 8),
    (2030, 4, 28),
];

/// (month, day, name, what people do). Fixed-date occasions of Kyiv life.
const FIXED: [(u32, u32, &str, &str); 14] = [
    (1, 1, "New Year", "a day off; families and friends gather, shops and cafes are mostly closed"),
    (1, 7, "Orthodox Christmas", "a day off; family dinner, carols, visits to relatives"),
    (1, 14, "Old New Year", "an informal second New Year; friends meet and cook together"),
    (1, 19, "Epiphany", "many go to church; some take a dip in an ice hole"),
    (1, 25, "Tatiana Day (Students' Day)", "students celebrate"),
    (2, 14, "Valentine's Day", "couples and people hoping to meet someone go out; flowers and gifts"),
    (3, 8, "International Women's Day", "a day off; men give women flowers and gifts"),
    (5, 1, "Labour Day", "a day off; picnics and trips out of the city"),
    (5, 9, "Victory Day", "a day off; ceremonies at memorials"),
    (6, 28, "Constitution Day", "a day off"),
    (8, 24, "Independence Day", "a day off; concerts and a parade in the centre"),
    (10, 14, "Defenders' Day", "a day off"),
    (12, 25, "Catholic Christmas", "a day off"),
    (12, 31, "New Year's Eve", "everyone prepares a feast; last-minute shopping, parties"),
];

fn next_occurrence(now: SimTime, m: u32, d: u32) -> SimTime {
    let (y, _, _) = now.ymd();
    let this = SimTime::from_ymd(y, m, d);
    if this.0 >= now.0 - now.minute_of_day() { this } else { SimTime::from_ymd(y + 1, m, d) }
}

fn in_days(now: SimTime, at: SimTime) -> i64 {
    (at.0 - (now.0 - now.minute_of_day())) / 1440
}

fn when(n: i64) -> String {
    match n {
        0 => "today".to_string(),
        1 => "tomorrow".to_string(),
        n => format!("in {n} days"),
    }
}

/// A few English lines for the model: the day, the weather, what is coming up this week.
pub fn lines(now: SimTime, born: SimTime) -> Vec<String> {
    let (y, m, d) = now.ymd();
    let temp = KYIV_TEMP[(m - 1) as usize];
    let season = match m {
        12 | 1 | 2 => "winter: frost, short days, icy pavements",
        3..=5 => "spring",
        6..=8 => "summer",
        _ => "autumn",
    };
    let mut v = vec![format!("Calendar: {}, {} {} {}; {}, usually about {}°C in Kyiv.", WEEKDAYS[now.weekday() as usize], d, MONTHS[(m - 1) as usize], y, season, temp)];
    let mut ahead: Vec<(i64, String)> = vec![];
    for (fm, fd, name, what) in FIXED {
        let n = in_days(now, next_occurrence(now, fm, fd));
        if n <= 7 {
            ahead.push((n, format!("{name} {} ({what})", when(n))));
        }
    }
    for (ey, em, ed) in EASTER {
        let n = in_days(now, SimTime::from_ymd(ey, em, ed));
        if (0..=7).contains(&n) {
            ahead.push((n, format!("Orthodox Easter {} (a Sunday; church, painted eggs, family meals)", when(n))));
        }
    }
    let (_, bm, bd) = born.ymd();
    let bn = in_days(now, next_occurrence(now, bm, bd.min(28)));
    if bn <= 7 {
        ahead.push((bn, format!("Your own birthday {}", when(bn))));
    }
    ahead.sort();
    for (_, s) in ahead.into_iter().take(3) {
        v.push(format!("Coming up: {s}."));
    }
    v
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn christmas_week_is_announced() {
        let l = lines(SimTime::from_ymd(2019, 1, 3), SimTime::from_ymd(1990, 6, 1));
        assert!(l[0].contains("Thursday"), "{l:?}");
        assert!(l.iter().any(|s| s.contains("Orthodox Christmas in 4 days")), "{l:?}");
    }

    #[test]
    fn birthday_and_easter() {
        let l = lines(SimTime::from_ymd(2019, 4, 25), SimTime::from_ymd(1980, 4, 27));
        assert!(l.iter().any(|s| s.contains("birthday in 2 days")), "{l:?}");
        assert!(l.iter().any(|s| s.contains("Easter in 3 days")), "{l:?}");
    }
}
