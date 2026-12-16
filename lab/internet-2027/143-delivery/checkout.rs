// Temporary coordinator for this acceptance route. A single Payment event
// consumes the reservation and allocates stock. Never invoke an extra Buy.
use crate::{delivery as d, payments as p};

pub(crate) fn admissible(w: &World, c: &p::Command, t: SimTime) -> bool {
    let r = &c.terms;
    let key = &r.basis_ref;
    let Some(e) = w.checkout.orders.get(&key.id) else {
        return false;
    };
    let q = &e.terms;
    if key.version != 1
        || key.world_id != q.world_id
        || r.payer != p::Account::Resident(q.buyer)
        || r.recipient != p::Account::Business(q.seller)
        || r.currency != q.currency
        || r.amount_minor != q.total_minor
        || r.service != 2
        || r.fee_minor != 345
    {
        return false;
    }
    match c.kind {
        p::Operation::Pay => {
            let Some(b) = w.businesses.get(&q.seller) else {
                return false;
            };
            let Some(buyer) = w.residents.get(&q.buyer) else {
                return false;
            };
            e.state(t.0) == State::Reserved
                && q.now_minute <= t.0
                && buyer.city == q.address.city
                && b.city == buyer.city
                && buyer.away_now(t).is_none()
                && person(w, q.buyer, t)
                && (q.method == Method::Pickup || q.address.district == buyer.district)
                && crate::stores::allocatable(w, q, t)
        }
        p::Operation::Refund {
            transaction_id,
            total_minor,
        } => {
            total_minor == q.total_minor
                && e.state(t.0) == State::Paid
                && e.allocation
                    .as_ref()
                    .is_some_and(|m| m.payment_ref == transaction_id)
                && w.delivery.cancelled(key.id)
        }
        _ => false,
    }
}
pub(crate) fn settle(w: &mut World, r: &p::Record) {
    let basis = &r.command.terms.basis_ref;
    if basis.kind != "order" {
        return;
    }
    let entry = w
        .checkout
        .orders
        .get_mut(&basis.id)
        .expect("validated reservation");
    let q = &entry.terms;
    let refund = r.status == p::Status::Refunded;
    w.stores.set_aside(q, refund);
    if refund {
        entry.refunded = true;
        return;
    }
    entry.allocation = Some(d::Manifest {
        order_id: basis.id,
        world_id: q.world_id.clone(),
        payment_ref: r.transaction_id,
        seller: q.seller,
        owner: q.owner,
        buyer: q.buyer,
        city: q.address.city.clone(),
        warehouse: w.businesses[&q.seller].district.clone(),
        home: w.residents[&q.buyer].district.clone(),
        method: if q.method == Method::Pickup {
            d::Method::Pickup
        } else {
            d::Method::LocalDelivery
        },
        created_minute: q.now_minute,
        paid_minute: r.command.expected_minute,
        ready_minute: q.ready_minute,
        currency: q.currency.clone(),
        total_minor: q.total_minor,
        delivery_minor: q.delivery_minor,
        items: q
            .items
            .iter()
            .map(|i| d::Line {
                lot_id: i.lot_id,
                product_id: i.product_id,
                price_minor: i.price_minor,
                quantity: i.quantity,
            })
            .collect(),
    });
}

// Operator authorizes this particular fictional carrier in the local test.
pub struct DeliveryHost(pub u32);
impl d::Source for DeliveryHost {
    fn settled(&self, w: &World, id: &str, order_id: i64) -> Option<d::Manifest> {
        let e = w.checkout.orders.get(&order_id)?;
        let m = e.allocation.as_ref()?;
        (m.world_id == id && e.state(w.now.0) == State::Paid && w.payments.is_settled(m))
            .then(|| m.clone())
    }
    fn may_carry(&self, _: &World, _: &d::Manifest, id: u32) -> bool {
        id == self.0
    }
}
