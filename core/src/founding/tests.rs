use super::*;
#[test]
fn integer_income_is_conserved_at_each_two_person_split() {
    for bps in 1..WHOLE {
        let members = Map::from([
            (
                5,
                Terms {
                    bps,
                    duty: Duty::Build,
                },
            ),
            (
                7,
                Terms {
                    bps: WHOLE - bps,
                    duty: Duty::Check,
                },
            ),
        ]);
        for price in [1, 2, 101, 999_999, 1_000_000] {
            let a = payout(&members, 7, price).unwrap();
            assert_eq!(a[&5], price * i64::from(bps) / 10_000);
            assert_eq!(a.values().sum::<i64>(), price);
            assert!(a.values().all(|x| *x >= 0));
        }
    }
}
#[test]
fn refuse_incomplete_or_leaderless_agreement() {
    let m = Map::from([(
        1,
        Terms {
            bps: 9999,
            duty: Duty::Build,
        },
    )]);
    assert!(payout(&m, 1, 9).is_err());
    assert!(payout(&m, 2, 9).is_err());
}
#[test]
fn services_do_not_interpret_or_retain_input() {
    assert_eq!(Service::Distinct.use_it(&[-1, -1, 0, 7]), 3);
    assert_eq!(Service::Count.use_it(&[-1, -1, 0, 7]), 4);
    assert_eq!(Service::Distinct.use_it(&[]), 0);
}
