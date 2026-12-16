#[path = "../../lab/internet-2027/92-registry/run.rs"]
mod route;
fn main() -> anyhow::Result<()> {
    route::run()
}
