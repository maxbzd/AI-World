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
