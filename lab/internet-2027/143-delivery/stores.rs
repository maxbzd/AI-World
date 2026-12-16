// Temporary build only: a single, known channel in the fictional catalogue.
pub struct Counter;
impl crate::checkout::Source for Counter {
    fn snapshot(
        &self,
        w: &World,
        id: &str,
        buyer: u32,
        cart: &crate::checkout::Cart,
        t: SimTime,
    ) -> Option<crate::checkout::Snapshot> {
        use crate::{checkout as c, delivery as d};
        if cart.submission_id.is_some()
            || cart.service_key != "amazon"
            || !w.stores.belongs(id)
            || t != w.now
        {
            return None;
        }
        let owner = w.businesses.get(&cart.seller)?.owner;
        let mut lots = vec![];
        let mut units = 0u16;
        for i in &cart.items {
            units = units.checked_add(i.quantity)?;
            let l = w.stores.lots.get(&i.lot_id)?;
            if l.withdrawn
                || l.owner != owner
                || l.edition.business_id != cart.seller
                || !l.supports(Channel::Amazon)
                || l.edition.bid_end.is_some()
            {
                return None;
            }
            l.edition.source(w, owner, t)?;
            lots.push(c::Lot {
                lot_id: i.lot_id,
                product_id: l.edition.product_id,
                available: l.free(t.0),
                price_minor: l.edition.price_minor,
            });
        }
        let m = match cart.method {
            c::Method::Pickup => d::Method::Pickup,
            c::Method::LocalDelivery => d::Method::LocalDelivery,
        };
        let terms = w.delivery_offer(buyer, cart.seller, units, m)?;
        Some(c::Snapshot {
            world_id: id.into(),
            revision: w.journal_revision,
            now_minute: t.0,
            seller: cart.seller,
            owner,
            service_key: cart.service_key.clone(),
            currency: "UAH".into(),
            lots,
            method: cart.method,
            delivery_minor: terms.delivery_minor,
            ready_minute: terms.ready_minute,
            intent: None,
        })
    }
}
pub(crate) fn allocatable(w: &World, q: &crate::checkout::Quote, t: SimTime) -> bool {
    q.items.iter().all(|item| {
        w.stores.lots.get(&item.lot_id).is_some_and(|l| {
            l.edition.business_id == q.seller
                && l.owner == q.owner
                && !l.withdrawn
                && l.edition.source(w, q.owner, t).is_some()
                && l.edition.product_id == item.product_id
                && l.edition.price_minor == item.price_minor
                && l.edition.bid_end.is_none()
                && l.free(t.0) >= item.quantity
        })
    })
}
impl Index {
    pub(crate) fn set_aside(&mut self, q: &crate::checkout::Quote, refund: bool) {
        for item in &q.items {
            let lot = self.lots.get_mut(&item.lot_id).expect("verified lot");
            if refund {
                lot.remaining += item.quantity
            } else {
                lot.remaining -= item.quantity
            }
        }
    }
}
