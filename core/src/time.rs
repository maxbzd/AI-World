//! Simulation time: whole minutes since 2019-01-01 00:00 (local city time).
//! No dependency on a calendar crate: the world needs only dates and weekdays.

use serde::{Deserialize, Serialize};
use std::fmt;

pub const MIN_PER_HOUR: i64 = 60;
pub const MIN_PER_DAY: i64 = 1440;
pub const MIN_PER_WEEK: i64 = 10_080;
const EPOCH_YEAR: i64 = 2019;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
#[serde(transparent)]
pub struct SimTime(pub i64);

// Howard Hinnant's civil-calendar algorithms (proleptic Gregorian).
fn days_from_civil(y: i64, m: i64, d: i64) -> i64 {
    let y = if m <= 2 { y - 1 } else { y };
    let era = (if y >= 0 { y } else { y - 399 }) / 400;
    let yoe = y - era * 400;
    let mp = (m + 9) % 12;
    let doy = (153 * mp + 2) / 5 + d - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146_097 + doe - 719_468
}

fn civil_from_days(z: i64) -> (i64, i64, i64) {
    let z = z + 719_468;
    let era = (if z >= 0 { z } else { z - 146_096 }) / 146_097;
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    (if m <= 2 { y + 1 } else { y }, m, d)
}

impl SimTime {
    pub fn from_ymd(y: i32, m: u32, d: u32) -> Self {
        let days = days_from_civil(y as i64, m as i64, d as i64) - days_from_civil(EPOCH_YEAR, 1, 1);
        SimTime(days * MIN_PER_DAY)
    }

    pub fn ymd(self) -> (i32, u32, u32) {
        let days = self.0.div_euclid(MIN_PER_DAY) + days_from_civil(EPOCH_YEAR, 1, 1);
        let (y, m, d) = civil_from_days(days);
        (y as i32, m as u32, d as u32)
    }

    /// Parses "YYYY-MM-DD".
    pub fn parse(s: &str) -> Option<Self> {
        let mut it = s.trim().split('-');
        let y: i32 = it.next()?.parse().ok()?;
        let m: u32 = it.next()?.parse().ok()?;
        let d: u32 = it.next()?.parse().ok()?;
        if it.next().is_some() || !(1..=12).contains(&m) || !(1..=31).contains(&d) {
            return None;
        }
        Some(Self::from_ymd(y, m, d))
    }

    pub fn minute_of_day(self) -> i64 {
        self.0.rem_euclid(MIN_PER_DAY)
    }

    /// 0 = Monday. 2019-01-01 was a Tuesday.
    pub fn weekday(self) -> u32 {
        (self.0.div_euclid(MIN_PER_DAY) + 1).rem_euclid(7) as u32
    }

    pub fn plus_minutes(self, m: i64) -> Self {
        SimTime(self.0 + m)
    }

    pub fn plus_days(self, d: i64) -> Self {
        SimTime(self.0 + d * MIN_PER_DAY)
    }

    pub fn years_since(self, earlier: SimTime) -> f64 {
        (self.0 - earlier.0) as f64 / (365.25 * MIN_PER_DAY as f64)
    }

    pub fn date_string(self) -> String {
        let (y, m, d) = self.ymd();
        format!("{y:04}-{m:02}-{d:02}")
    }

    /// First moment strictly after `self` that falls on `day` of some month, `minute` minutes into the day.
    /// `day` must be 1..=28.
    pub fn next_monthly(self, day: u32, minute: i64) -> SimTime {
        let (mut y, mut m, _) = self.ymd();
        loop {
            let cand = SimTime::from_ymd(y, m, day).plus_minutes(minute);
            if cand > self {
                return cand;
            }
            m += 1;
            if m > 12 {
                m = 1;
                y += 1;
            }
        }
    }

    /// First moment strictly after `self` congruent to `phase` modulo `period`.
    pub fn next_periodic(self, phase: i64, period: i64) -> SimTime {
        let k = (self.0 - phase).div_euclid(period) + 1;
        SimTime(phase + k * period)
    }
}

impl fmt::Display for SimTime {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let mod_ = self.minute_of_day();
        write!(f, "{} {:02}:{:02}", self.date_string(), mod_ / 60, mod_ % 60)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn epoch_and_roundtrip() {
        assert_eq!(SimTime::from_ymd(2019, 1, 1).0, 0);
        for (y, m, d) in [(2019, 12, 31), (2020, 2, 29), (2022, 2, 24), (2018, 6, 15), (1990, 3, 1)] {
            assert_eq!(SimTime::from_ymd(y, m, d).ymd(), (y, m, d));
        }
    }

    #[test]
    fn weekdays() {
        assert_eq!(SimTime::from_ymd(2019, 1, 1).weekday(), 1); // Tuesday
        assert_eq!(SimTime::from_ymd(2022, 2, 24).weekday(), 3); // Thursday
        assert_eq!(SimTime::from_ymd(2018, 12, 31).weekday(), 0); // Monday
    }

    #[test]
    fn monthly_and_periodic() {
        let t = SimTime::from_ymd(2019, 1, 5).plus_minutes(8 * 60);
        assert_eq!(t.next_monthly(5, 8 * 60).date_string(), "2019-02-05");
        assert_eq!(SimTime(0).next_monthly(1, 0).date_string(), "2019-02-01");
        let p = SimTime(100).next_periodic(30, MIN_PER_WEEK);
        assert_eq!(p.0, 30 + MIN_PER_WEEK);
        assert!(SimTime(-5).next_periodic(30, MIN_PER_WEEK).0 == 30);
    }
}
