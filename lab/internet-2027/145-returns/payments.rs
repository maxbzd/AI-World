// Read the authoritative cumulative position, not a balance difference.
impl Index {
    pub(crate) fn support_order(
        &self,
        m: &crate::delivery::Manifest,
    ) -> Option<(u32, i64, Option<crate::returns::Receipt>)> {
        let p = self
            .scopes
            .get(&m.world_id)?
            .positions
            .get(&format!("order:{}", m.order_id))?;
        let t = &p.terms;
        if t.payer != Account::Resident(m.buyer)
            || t.recipient != Account::Business(m.seller)
            || t.amount_minor != m.total_minor
            || t.currency != m.currency
            || p.transaction_id != m.payment_ref
            || t.basis_ref.version != 1
            || t.basis_ref.world_id != m.world_id
        {
            return None;
        }
        let receipt = match p.status {
            Status::Settled if p.refunded_minor == 0 => None,
            Status::PartiallyRefunded | Status::Refunded => Some(crate::returns::Receipt {
                transaction_id: p.transaction_id,
                refund_seq: p.last_seq,
                total_minor: p.refunded_minor,
            }),
            _ => return None,
        };
        Some((t.service, t.fee_minor, receipt))
    }
}
