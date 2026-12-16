// Appended to the pinned #140 module in the throwaway test build.
pub(crate) fn support_stock(w: &World, m: &crate::delivery::Manifest, at: SimTime) -> Option<bool> {
    let [i] = m.items.as_slice() else { return None };
    let lot = w.stores.lots.get(&i.lot_id)?;
    if !w.stores.belongs(&m.world_id)
        || lot.owner != m.owner
        || lot.edition.business_id != m.seller
        || lot.edition.product_id != i.product_id
        || lot.edition.price_minor != i.price_minor
        || lot.edition.bid_end.is_some()
    {
        return None;
    }
    let held = w.checkout_reserved(&m.world_id, i.lot_id, at)?;
    Some(!lot.withdrawn && lot.edition.source(w, m.owner, at).is_some() && lot.free(at.0) > held)
}
impl Index {
    pub(crate) fn quarantine_exchange(&mut self, lot: i64) {
        let l = self.lots.get_mut(&lot).expect("checked spare");
        l.remaining = l.remaining.checked_sub(1).expect("checked stock");
    }
}
