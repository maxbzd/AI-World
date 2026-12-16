pub struct SupportHost;
impl crate::returns::Source for SupportHost {
    fn facts(&self, w: &World, id: &str, n: i64) -> Option<crate::returns::Facts> {
        support_facts(w, id, n, w.now)
    }
}
pub(crate) fn support_facts(
    w: &World,
    id: &str,
    n: i64,
    t: SimTime,
) -> Option<crate::returns::Facts> {
    use crate::returns::{Facts, Order};
    let p = w.delivery.parcels.get(&n)?;
    let m = &p.order;
    let [line] = m.items.as_slice() else {
        return None;
    };
    if m.order_id != n
        || m.world_id != id
        || !matches!(p.action, Action::Cancel | Action::Receive)
        || line.quantity != 1
        || p.at > t.0
        || !crate::checkout::support_matches(w, m)
    {
        return None;
    }
    let (service, fee_minor, refund) = w.payments.support_order(m)?;
    let support = w.businesses.get(&service)?.owner;
    let category = w
        .businesses
        .get(&m.seller)?
        .products
        .iter()
        .find(|x| x.id == line.product_id)?
        .category
        .clone();
    let spare = crate::stores::support_stock(w, m, t)?;
    Some(Facts {
        order: Order {
            world_id: id.into(),
            order_id: n,
            buyer: m.buyer,
            seller: m.seller,
            owner: m.owner,
            service,
            support,
            transaction_id: m.payment_ref,
            currency: m.currency.clone(),
            amount_minor: m.total_minor,
            fee_minor,
            delivery_minor: m.delivery_minor,
            delivery_seq: p.latest,
            deadline: m.terms().deadline,
            end_minute: p.at,
            cancelled: p.action == Action::Cancel,
            lot_id: line.lot_id,
            product_id: line.product_id,
            category,
        },
        spare,
        refund,
    })
}
