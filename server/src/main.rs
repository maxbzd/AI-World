use clap::Parser;
use std::path::PathBuf;

#[derive(Parser)]
#[command(name = "aiworld-server", about = "AI World: сетевой сервер (только 127.0.0.1)")]
struct Cli {
    /// Файл мира (SQLite), созданный командой `aiworld new`
    #[arg(long)]
    db: PathBuf,
    #[arg(long, default_value = "data/world/kyiv-2019")]
    pack: PathBuf,
    #[arg(long, default_value_t = 8787)]
    port: u16,
    /// Каталог со статикой (viewer), отдаётся по /
    #[arg(long = "static", default_value = "viewer")]
    static_dir: PathBuf,
}

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    tracing_subscriber::fmt().init();
    let cli = Cli::parse();
    let listener = tokio::net::TcpListener::bind(("127.0.0.1", cli.port)).await?;
    println!("aiworld-server: http://127.0.0.1:{}/", listener.local_addr()?.port());
    aiworld_server::serve(aiworld_server::Config { db: cli.db, pack: cli.pack, static_dir: Some(cli.static_dir) }, listener).await
}
