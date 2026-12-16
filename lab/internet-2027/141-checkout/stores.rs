// A local pickup scenario, not #143 transport or a general delivery promise.
pub struct LocalPickup {
    pub binding: Option<(crate::forms::Target, i64)>,
}
impl crate::checkout::Source for LocalPickup {
    fn snapshot(
        &self,
        w: &World,
        world_id: &str,
        _actor: u32,
        c: &crate::checkout::Cart,
        t: SimTime,
    ) -> Option<crate::checkout::Snapshot> {
        if c.method != crate::checkout::Method::Pickup
            || !w.stores.belongs(world_id)
            || w.stores.last_minute > t.0
        {
            return None;
        }
        let channel = match c.service_key.as_str() {
            "workshop" => Channel::Workshop,
            "amazon" => Channel::Amazon,
            "etsy" => Channel::Etsy,
            "rozetka" => Channel::Rozetka,
            _ => return None,
        };
        let owner = w.businesses.get(&c.seller)?.owner;
        let mut lots = Vec::new();
        for choice in &c.items {
            let lot = w.stores.lots.get(&choice.lot_id)?;
            if lot.withdrawn
                || !lot.supports(channel)
                || lot.owner != owner
                || lot.edition.business_id != c.seller
            {
                return None;
            }
            lot.edition.source(w, owner, t)?;
            lots.push(crate::checkout::Lot {
                lot_id: choice.lot_id,
                product_id: lot.edition.product_id,
                price_minor: lot.edition.price_minor,
                available: lot.free(t.0),
            });
        }
        let intent = if let Some(id) = c.submission_id {
            let (page, lot) = self.binding.as_ref()?;
            if page.world_id != world_id {
                return None;
            }
            Some(crate::forms::intent_for_checkout(w, page, id, *lot, t)?)
        } else {
            None
        };
        Some(crate::checkout::Snapshot {
            world_id: world_id.into(),
            revision: w.journal_revision,
            now_minute: t.0,
            seller: c.seller,
            owner,
            service_key: c.service_key.clone(),
            currency: "UAH".into(),
            lots,
            method: c.method,
            delivery_minor: 0,
            ready_minute: t.0 + 60,
            intent,
        })
    }
}
