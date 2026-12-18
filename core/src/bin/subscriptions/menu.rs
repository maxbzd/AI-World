//! Line-oriented interface for the local owner; usable with just a keyboard.
use aiworld_core::subscriptions::{Desk, Request};
use anyhow::{Context, Result, bail};
use serde_json::{Value, json};
use std::io::{BufRead, Write};
pub fn run(d: &mut Desk, actor: u32, input: impl BufRead, mut out: impl Write) -> Result<()> {
    let mut lines = input.lines();
    loop {
        let v = d.inspect()?;
        writeln!(
            out,
            "AI World · СИМУЛЯЦИЯ · режим владельца · житель №{actor} · кошелёк {} коп.",
            v["wallet_minor"]
        )?;
        writeln!(out, "Календарь:")?;
        if v["calendar"].as_array().is_none_or(Vec::is_empty) {
            writeln!(out, "  Нет подписок.")?
        }
        for row in v["calendar"].as_array().into_iter().flatten() {
            writeln!(
                out,
                "  №{} {} | до {} | доступ: {} | разрешено на следующий период: {} коп.",
                row["subscription"],
                row["service"],
                row["due_date"],
                row["access_now"],
                row["authorized_next_minor"]
            )?
        }
        writeln!(out, "Предложения: {}", v["offers"])?;
        writeln!(out, "Семейные места: {}", v["shared"])?;
        writeln!(
            out,
            "Команды: offer media|saas|club ЦЕНА ЦЕНА_СЕМЬИ ДНИ; start ОФЕРТА single|family; next ПОДПИСКА single|family; renew / cancel / accept / leave ПОДПИСКА; invite ПОДПИСКА ЖИТЕЛЬ; exit."
        )?;
        write!(out, "> ")?;
        out.flush()?;
        let Some(line) = lines.next() else { break };
        let line = line?;
        if line.trim() == "exit" {
            break;
        }
        if line.trim().is_empty() {
            continue;
        }
        let parsed = (|| -> Result<(Value, i64)> {
            let tok: Vec<_> = line.split_whitespace().collect();
            let id = |i: usize| -> Result<i64> {
                Ok(tok.get(i).context("нет аргумента")?.parse()?)
            };
            let item = |key: &str, col: &str, n: i64| -> Result<&Value> {
                v[col]
                    .as_array()
                    .context("нет списка")?
                    .iter()
                    .find(|x| x[key].as_i64() == Some(n))
                    .context("нет записи")
            };
            let price = |offer: &Value, tier: &str| -> Result<i64> {
                match tier {
                    "single" => Ok(offer["single_minor"].as_i64().context("цена")?),
                    "family" => Ok(offer["family_minor"].as_i64().context("цена")?),
                    _ => bail!("тариф single или family"),
                }
            };
            Ok(match tok.as_slice() {
                ["offer", s, _, _, _] => (
                    json!({"kind":"offer","service":s,"single_minor":id(2)?,"family_minor":id(3)?,"trial_days":id(4)?}),
                    0,
                ),
                ["start", _, tier] => {
                    let oid = id(1)?;
                    let o = item("offer", "offers", oid)?;
                    let p = price(o, tier)?;
                    (
                        json!({"kind":"start","offer":oid,"tier":tier}),
                        if o["trial_days"] == 0 { p } else { 0 },
                    )
                }
                ["next", _, tier] => {
                    let sid = id(1)?;
                    let s = item("subscription", "calendar", sid)?;
                    let o = item("offer", "offers", s["offer"].as_i64().context("оферта")?)?;
                    (
                        json!({"kind":"next","subscription":sid,"due":s["through_exclusive"],"tier":tier}),
                        price(o, tier)?,
                    )
                }
                [k @ ("renew" | "cancel"), _] => {
                    let sid = id(1)?;
                    let s = item("subscription", "calendar", sid)?;
                    (
                        json!({"kind":k,"subscription":sid,"due":s["through_exclusive"]}),
                        if *k == "renew" {
                            s["authorized_next_minor"].as_i64().context("цена")?
                        } else {
                            0
                        },
                    )
                }
                ["invite", _, _] => (
                    json!({"kind":"invite","subscription":id(1)?,"person":id(2)?}),
                    0,
                ),
                [k @ ("leave" | "accept"), _] => (json!({"kind":k,"subscription":id(1)?}), 0),
                _ => bail!("неизвестная команда или число аргументов"),
            })
        })();
        let (action, quote) = match parsed {
            Ok(p) => p,
            Err(e) => {
                writeln!(out, "Отказ: {e}")?;
                continue;
            }
        };
        let id = format!("menu-{}-{}-{}", actor, v["revision"], v["minute"]);
        writeln!(
            out,
            "Подтвердить {}? Сумма {} коп.{} Введите ДА.",
            action,
            quote,
            if action["kind"] == "next" {
                " Разрешение на следующий период; сейчас 0."
            } else {
                ""
            }
        )?;
        out.flush()?;
        match lines.next().transpose()? {
            Some(x) if x.trim() == "ДА" => {}
            None => break,
            _ => {
                writeln!(out, "Отменено без записи.")?;
                continue;
            }
        }
        let r: Request = serde_json::from_value(
            json!({"world_id":v["world_id"],"request_id":id,"expected_revision":v["revision"],"expected_minute":v["minute"],"actor":actor,"quote_minor":quote,"action":action}),
        )?;
        match d.send(r) {
            Ok(result) => writeln!(
                out,
                "Квитанция №{}: {} коп.",
                result.event_ref, result.amount_minor
            )?,
            Err(e) => writeln!(out, "Отказ: {e}")?,
        }
    }
    Ok(())
}
