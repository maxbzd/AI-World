// In the joint test only. An explicit exact page→lot mapping is required:
// the form does not identify a product just because two prices coincide.
pub(crate) fn intent_for_checkout(
    w: &World,
    target: &Target,
    id: i64,
    lot_id: i64,
    at: SimTime,
) -> Option<crate::checkout::Intent> {
    let scope = w.forms.0.get(&target.world_id)?;
    let entry = scope.entries.get(&id)?;
    let page = scope.current(target).ok()?;
    if entry.target != *target
        || entry.terms != page.terms
        || entry.cancelled_seq.is_some()
        || entry.at_minute > at.0
        || !source_available(w, &target.world_id, target.owner_id, &page.terms, at)
    {
        return None;
    }
    let Answer::Order { quantity } = entry.answer else {
        return None;
    };
    Some(crate::checkout::Intent {
        submission_id: id,
        buyer: entry.actor,
        owner: target.owner_id,
        lot_id,
        quantity: u16::from(quantity),
        unit_minor: entry.terms.unit_minor,
        total_minor: entry.total_minor,
    })
}
