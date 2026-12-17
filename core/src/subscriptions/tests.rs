use super::*;
#[test]
fn anchor_survives_all_month_lengths_and_leap_centuries() {
    for year in [2019, 2020, 2021, 2099, 2100, 2399, 2400] {
        for mon in 1..=12 {
            for d in 1..=31 {
                let src = SimTime::from_ymd(year, mon, d).plus_minutes(17 * 60 + 43);
                if src.ymd() != (year, mon, d) {
                    continue;
                }
                let mut t = src;
                for _ in 0..24 {
                    let n = next_month(t, d).unwrap();
                    assert!(n > t);
                    let (y, m, _) = t.ymd();
                    let want = if m == 12 { (y + 1, 1) } else { (y, m + 1) };
                    let (ny, nm, nd) = n.ymd();
                    assert_eq!((ny, nm), want);
                    assert_eq!(n.minute_of_day(), 17 * 60 + 43);
                    assert!(nd <= d && (nd == d || n.plus_days(1).ymd().1 != nm));
                    t = n;
                }
            }
        }
    }
}
#[test]
fn fixed_and_chained_intervals_fail_controls() {
    let d = SimTime::from_ymd(2019, 12, 31);
    assert_ne!(d.plus_days(28), next_month(d, 31).unwrap());
    let jan = next_month(d, 31).unwrap();
    let feb = next_month(jan, 31).unwrap();
    assert_eq!(feb.ymd(), (2020, 2, 29));
    assert_eq!(next_month(feb, feb.ymd().2).unwrap().ymd(), (2020, 3, 29));
    assert_eq!(next_month(feb, 31).unwrap().ymd(), (2020, 3, 31));
}
#[test]
fn malformed_or_ambiguous_wire_inputs_fail() {
    for s in [
        r#"{"kind":"renew","subscription":1,"due":3,"new_payee":7}"#,
        r#"{"kind":"offer","service":"live-bank","trial_days":1,"single_minor":1,"family_minor":2}"#,
        r#"{"kind":"cancel","subscription":1.2,"due":3}"#,
    ] {
        assert!(serde_json::from_str::<Action>(s).is_err(), "{s}");
    }
    for key in ["", "two words", "/path", "é"] {
        assert!(!check_key(key));
    }
    assert!(!check_key(&"a".repeat(81)));
    assert!(check_key("case-02.A_4"));
}

#[test]
fn final_supported_year_is_not_rejected_in_january() {
    assert_eq!(
        next_month(SimTime::from_ymd(9999, 1, 31), 31)
            .unwrap()
            .ymd(),
        (9999, 2, 28)
    );
    assert!(next_month(SimTime::from_ymd(9999, 12, 1), 1).is_err());
}
