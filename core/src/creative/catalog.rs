//! No implicit grants when a source module is absent. The disposable
//! integration build wires this boundary to #102 and #105; local native
//! works and original tiles do not require either dependency.
use super::*;
pub(super) fn approved(_: &World, _: &str, _: u32, _: Source, _: SimTime) -> Option<String> {
    None
}
