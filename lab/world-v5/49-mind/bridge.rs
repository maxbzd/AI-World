// Compiled in a temporary copy only. Never resolves an action or assigns a price.
use crate::{
    mind::{ReflectRequest, ReflectResponse},
    model::{Activity, Primitive},
};
use anyhow::{Result, bail, ensure};
use serde_json::{Value, json};
use std::io::{self, Write};

pub fn input() -> Result<String> {
    let mut line = String::new();
    ensure!(io::stdin().read_line(&mut line)? > 0, "controller stopped");
    Ok(line)
}
pub fn emit(v: Value) -> Result<()> {
    println!("{}", v);
    io::stdout().flush()?;
    Ok(())
}
fn steps(code: &str, peer: Option<u32>) -> Result<Vec<Primitive>> {
    use Activity::*;
    let mut actions = vec![];
    for word in code.split('+') {
        if word == "meet" {
            actions.push(Primitive::Meet {
                who: peer.ok_or_else(|| anyhow::anyhow!("no known contact"))?,
                place: "walk".into(),
            });
            continue;
        }
        if word == "message" {
            actions.push(Primitive::Message {
                to: peer.ok_or_else(|| anyhow::anyhow!("no known contact"))?,
                text: "Когда тебе будет удобно поговорить?".into(),
            });
            continue;
        }
        let (activity, minutes) = match word {
            "sleep" => (Sleep, 120),
            "rest" => (Relax, 60),
            "exercise" => (Exercise, 60),
            "work" => (WorkExtra, 90),
            "search" => (JobSearch, 120),
            "study" => (Study, 60),
            "socialize" => (Socialize, 60),
            _ => bail!("unknown step"),
        };
        actions.push(Primitive::SpendTime { activity, minutes });
    }
    ensure!(
        actions.len() == 1 || (actions.len() == 2 && actions[0] != actions[1]),
        "bad combination"
    );
    Ok(actions)
}
pub fn choose(
    req: &ReflectRequest,
    stock: &mut ReflectResponse,
    source: &mut String,
) -> Result<()> {
    let v = &req.view;
    let peer = v.nearby.first().map(|n| n.id);
    let facts = json!({
        "id":v.id,"date":v.date,"age":v.age,"job":v.job,
        "pay":v.finance.iter().any(|s|s.starts_with("Income: about ")),
        "cash":v.cash_uah,"skill":v.skill,"fitness":v.fitness,
        "mood":v.mood,"energy":v.energy,"contact":peer.is_some(),
        "brief":v.essence.lines().next().unwrap_or("").chars().take(220).collect::<String>(),
        "family":!v.family.is_empty(),
        "busy":!v.inbox.is_empty() || !v.plans.is_empty() || !v.projects.is_empty()
             || stock.actions.first().is_some_and(|a|a.iter().any(|p|!matches!(p,Primitive::SpendTime{..}))),
    });
    emit(json!({"ask":facts,"stock":stock.intents.first()}))?;
    let reply: [String; 2] = serde_json::from_str(&input()?)?;
    let [mode, code] = reply;
    if code == "stock" {
        return Ok(());
    }
    ensure!(
        matches!(mode.as_str(), "B" | "C" | "D" | "E" | "probe"),
        "unknown mode"
    );
    let (intents, actions) = match code.as_str() {
        "invalid" | "decline" | "defer" => (vec![], vec![]),
        _ => (
            vec![format!("Мой выбор: {code}")],
            vec![steps(&code, peer)?],
        ),
    };
    ensure!(
        !code.split('+').any(|s| s == "work") || (v.job.is_some() && facts["pay"] == true),
        "no regular work"
    );
    *source = format!("lab49-{mode}");
    *stock = ReflectResponse {
        thought: format!("Выбор: {code}"),
        intents,
        actions,
        lookup: None,
    };
    Ok(())
}
