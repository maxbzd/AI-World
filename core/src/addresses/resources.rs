//! #92/#102 are separate branches. Without an authoritative projection,
//! no client-supplied site/page can become public. See the #92 joint test.
use super::*;

pub(super) fn reserved(_world: &World, _host: &str) -> bool {
    false
}

pub(super) fn published(
    _world: &World,
    _target: &ObjectRef,
    _controller: Option<u32>,
    _at: SimTime,
) -> bool {
    false
}

/// No permanent registrar is present on this base. Only the adapter for
/// #92 can supply a verified permanent root and its site version.
pub(super) fn permanent(_world: &World, _scope: &str, _host: &str) -> Option<(Hop, ObjectRef)> {
    None
}
