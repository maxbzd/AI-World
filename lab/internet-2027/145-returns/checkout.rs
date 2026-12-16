// Real paid allocation persists across refunds. It cannot be swapped for a
// reservation or for a new order relying on the same transaction number.
pub(crate) fn support_matches(w: &World, m: &d::Manifest) -> bool {
    w.checkout
        .orders
        .get(&m.order_id)
        .and_then(|e| e.allocation.as_ref())
        == Some(m)
}
