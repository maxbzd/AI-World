//! A build-time capability, not an unchecked grant in client JSON. Without
//! an authoritative registry only native R6 posts can be linked. The joint
//! assembly installs #92 here for both command processing and replay.
use super::*;

pub(super) struct Catalog {
    pub reserved: fn(&World, &str) -> bool,
    pub published: fn(&World, &ObjectRef, Option<u32>, SimTime) -> bool,
    pub permanent: fn(&World, &str, &str) -> Option<(Hop, ObjectRef)>,
}

pub(super) const CATALOG: Option<Catalog> = None;

pub(super) fn reserved(w: &World, host: &str) -> bool {
    CATALOG.is_some_and(|db| (db.reserved)(w, host))
}
pub(super) fn published(
    w: &World,
    target: &ObjectRef,
    controller: Option<u32>,
    at: SimTime,
) -> bool {
    CATALOG.is_some_and(|db| (db.published)(w, target, controller, at))
}
pub(super) fn permanent(w: &World, scope: &str, host: &str) -> Option<(Hop, ObjectRef)> {
    (CATALOG?.permanent)(w, scope, host)
}
