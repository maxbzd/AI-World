//! Offline, disposable example; no path to a player save or model provider.
#[path = "../../lab/world_sketch/convert.rs"]
mod convert;
#[path = "../../lab/world_sketch/preview.rs"]
mod preview;
#[cfg(test)]
#[path = "../../lab/world_sketch/tests.rs"]
mod tests;

use anyhow::{Result, ensure};
use clap::{Parser, ValueEnum};
use preview::Session;
use std::io::{self, Read};

const KYIV: &[u8] = include_bytes!("../../lab/world_sketch/kyiv.ru.json");
const STUDIO: &[u8] = include_bytes!("../../lab/world_sketch/studio.uk.json");
const CLARIFY: &[u8] = include_bytes!("../../lab/world_sketch/clarify.uk.json");
const QUESTIONS: &[u8] = include_bytes!("../../lab/world_sketch/questions.uk.json");

#[derive(Clone, Copy, ValueEnum)]
enum Sample {
    /// Киев: три основателя и конкурирующий семейный бизнес.
    Kyiv,
    /// Два существующих жителя, один новый и правка биографии.
    Studio,
    /// Две тёзки и вопрос, который нельзя пропустить.
    Clarify,
    /// Только запрос уточнения, без изменений в прежнем составе.
    Questions,
}

#[derive(Parser)]
#[command(about = "Учебный мир по сохранённому ответу. По умолчанию только предпросмотр.")]
struct Args {
    #[arg(value_enum, default_value = "kyiv")]
    sample: Sample,
    /// Вместо ответа из примера читать JSON из stdin, исходный состав тот же.
    #[arg(long)]
    stdin: bool,
    /// Код конкретного предпросмотра. Запустить месяц в одноразовом мире.
    #[arg(long)]
    approve: Option<String>,
}

fn main() -> Result<()> {
    let args = Args::parse();
    let mut session = Session::new(matches!(args.sample, Sample::Studio | Sample::Questions))?;
    let request = session.request()?;
    let mut buffer = Vec::new();
    let response = if args.stdin {
        io::stdin()
            .take(convert::MAX_BYTES as u64 + 1)
            .read_to_end(&mut buffer)?;
        &buffer[..]
    } else {
        match args.sample {
            Sample::Kyiv => KYIV,
            Sample::Studio => STUDIO,
            Sample::Clarify => CLARIFY,
            Sample::Questions => QUESTIONS,
        }
    };
    let preview = request.preview(&session, response)?;
    if let Some(code) = args.approve {
        preview.approve(&mut session, &code)?;
        let mut started = session.reopen()?;
        preview.verify_started(&started)?;
        let until = started.world.now.next_monthly(1, 0);
        let stats = started.run_until(until)?;
        let after = session.reopen()?;
        ensure!(
            after.world.now == until
                && after.world.digest() == started.world.digest()
                && stats.reflections > 0,
            "Проверка месяца не прошла"
        );
        println!(
            "Учебный запуск: {} · решений {} · мир после открытия {:016x}",
            after.world.now.date_string(),
            stats.reflections,
            after.world.digest()
        );
    } else {
        println!("{}", preview.render());
    }
    Ok(())
}
