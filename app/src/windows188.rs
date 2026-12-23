//! Compile-time lab identity. Without the build switch, stable and Preview are unchanged.
pub const ENABLED: bool = matches!(option_env!("AIWORLD_LAB188"), Some(s) if matches!(s.as_bytes(), [b'1']));
pub const PRODUCT: &str = "AI World Lab 188";
pub const PORTABLE: &str = "Lab188Data";
pub const fn port(portable: bool) -> u16 { if portable { 19189 } else { 19188 } }
