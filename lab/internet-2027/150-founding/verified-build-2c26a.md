# Verification checkpoint · 2c26aa2

Native Linux build succeeded on a fresh detached checkout of `2c26aa2b10df037ef610a49b982d1e5dfeeb420f` with `cargo build --locked --offline -p aiworld-core --bin aiworld`, rustc 1.100.1, dev profile without debug symbols. Compiler reported success in 59.98 s; CLI SHA256 `9885095024f567a3ed47ea71eadb0bfdea07c8f5102193d6f05ffcb0280248e3`. The first sparse-copy attempt failed because seven existing assets used by include_str! had been omitted. Original data/lab files were restored from the pinned tree; no production assets or tests were replaced. 

The isolated dependency composition applies on #85 `3d914c850b975f9204550f41f2304071871f098b` and #137 `b505636ff6d8cae2c7eaa86e7c75e9bc95cc9b22`. This checkpoint establishes compilation and composition, not gameplay acceptance, a Windows result or independent QA.
