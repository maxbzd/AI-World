//! Pure, integer-only distribution of a single in-game receipt.
//! Compile this file with rustc --test for a dependency-free accounting check.
use std::collections::BTreeMap;

pub(crate) fn distribute(
    shares: impl IntoIterator<Item = (u32, u16)>,
    lead: u32,
    price: i64,
) -> Option<BTreeMap<u32, i64>> {
    if !(1..=1_000_000).contains(&price) {
        return None;
    }
    let mut result = BTreeMap::new();
    let mut weight = 0u32;
    let mut remaining = price;
    for (who, bps) in shares {
        weight = weight.checked_add(u32::from(bps))?;
        if bps == 0 || weight > 10_000 {
            return None;
        }
        let part = price * i64::from(bps) / 10_000;
        if result.insert(who, part).is_some() {
            return None;
        }
        remaining -= part;
    }
    if weight != 10_000 {
        return None;
    }
    *result.get_mut(&lead)? += remaining;
    Some(result)
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn partition_and_compare_to_naive_floor_on_same_terms() {
        let mut naive_losses = 0u32;
        let mut n = 0;
        for b in 1..10_000u16 {
            for p in [1i64, 2, 101, 999_999, 1_000_000] {
                let other = 10_000 - b;
                let naive = p * i64::from(b) / 10_000 + p * i64::from(other) / 10_000;
                naive_losses += u32::from(naive != p);
                let split = distribute([(2, b), (8, other)], 8, p).unwrap();
                assert_eq!(split.values().sum::<i64>(), p);
                assert_eq!(split[&2], p * i64::from(b) / 10_000);
                n += 1;
            }
        }
        assert_eq!(n, 49_995);
        assert!(naive_losses > 0);
        println!("cases={n}, naive_floor_losses={naive_losses}, conserved_failures=0");
    }
    #[test]
    fn rejects_missing_authority_invalid_price_duplicate_and_overbooked_shares() {
        assert!(distribute([(2, 10_000)], 3, 22).is_none());
        assert!(distribute([(2, 10_000)], 2, 0).is_none());
        assert!(distribute([(2, 10_000)], 2, i64::MAX).is_none());
        assert!(distribute([(2, 5000), (2, 5000)], 2, 22).is_none());
        assert!(distribute([(2, 8000), (3, 3000)], 2, 22).is_none());
        assert!(distribute([(2, 0), (3, 10_000)], 2, 22).is_none());
    }
}
