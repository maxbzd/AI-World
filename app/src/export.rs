//! "Выгрузить всё": one zip with everything that happened in a world, written to be read by a
//! person (or by an analyst): the conversations, each resident's thoughts and deeds, a table of
//! every action, the economy, how the models behaved. API keys are never included.

use crate::app::*;
use aiworld_core::time::SimTime;
use anyhow::{Context, Result};
use rusqlite::{Connection, OpenFlags};
use serde_json::{Value, json};
use std::collections::{BTreeMap, HashMap};
use std::io::Write;
use std::path::PathBuf;
use zip::write::SimpleFileOptions;

pub struct Opts {
    /// Put the world file itself in the zip: with it the whole history can be replayed exactly.
    pub include_db: bool,
    /// Every request to a model with its answer, not just a sample.
    pub full_calls: bool,
}

/// What only the running world can tell (its state now, counters of the models).
#[derive(Default)]
pub struct Live {
    pub snapshot: Option<Value>,
    pub stats: Option<Value>,
    pub rankings: Option<Value>,
    pub usage: Option<Value>,
}

fn date_of(t: i64) -> String {
    aiworld_server::adapter::format_time(t)
}

fn clip(s: &str, n: usize) -> String {
    let s: String = s.split_whitespace().collect::<Vec<_>>().join(" ");
    if s.chars().count() <= n { s } else { format!("{}…", s.chars().take(n).collect::<String>()) }
}

fn csv(s: &str) -> String {
    format!("\"{}\"", s.replace('"', "\"\"").replace(['\n', '\r'], " "))
}

fn norm_note(s: &str) -> String {
    let mut out = String::new();
    let mut digits = false;
    for c in s.chars() {
        if c.is_ascii_digit() {
            if !digits {
                out.push('N');
            }
            digits = true;
        } else {
            digits = false;
            out.push(c);
        }
    }
    clip(&out, 90)
}

struct Msg {
    seq: i64,
    t: i64,
    from: u32,
    to: u32,
    kind: &'static str,
    text: String,
    ok: bool,
}

/// One line about an action, readable without knowing the engine.
fn describe_action(a: &Value) -> String {
    let p = &a["primitive"];
    let kind = p["kind"].as_str().unwrap_or("?");
    let mut rest = p.clone();
    if let Some(o) = rest.as_object_mut() {
        o.remove("kind");
    }
    let detail = if rest.as_object().is_some_and(|o| o.is_empty()) { String::new() } else { format!(" {}", clip(&rest.to_string(), 220)) };
    let ok = if a["ok"].as_bool().unwrap_or(false) { "ok" } else { "НЕ вышло" };
    let note = a["note"].as_str().unwrap_or("");
    format!("{kind}{detail} → {ok}: {}", clip(note, 220))
}

pub fn build(app: &App, id: &str, opts: &Opts, live: &Live) -> Result<PathBuf> {
    let dir = app.world_dir(id);
    let meta = read_meta(&dir).with_context(|| format!("нет мира «{id}»"))?;
    let db = dir.join("world.db");
    let conn = Connection::open_with_flags(&db, OpenFlags::SQLITE_OPEN_READ_ONLY | OpenFlags::SQLITE_OPEN_NO_MUTEX).context("не удалось открыть файл мира")?;
    conn.busy_timeout(std::time::Duration::from_secs(10))?;
    let peek = peek_world(&db);

    // ---- read the whole log once
    let mut names: BTreeMap<u32, String> = BTreeMap::new();
    let mut counts: BTreeMap<String, u64> = BTreeMap::new();
    let mut msgs: Vec<Msg> = Vec::new();
    let mut timeline: HashMap<u32, Vec<(i64, i64, String)>> = HashMap::new();
    let mut actions_csv = String::from("date,resident_id,resident,intent,kind,ok,minutes,note,details\n");
    let mut ok_by_kind: BTreeMap<String, (u64, u64)> = BTreeMap::new();
    let mut fail_notes: HashMap<(String, String), u64> = HashMap::new();
    let mut reflections = 0u64;
    let mut empty_thoughts = 0u64;
    let mut meets = (0u64, 0u64, 0u64); // good, awkward, no-show
    let mut events: Vec<(i64, i64, String, Option<i64>, Value)> = Vec::new();
    // Per resident: (actions ok, actions refused, messages written, meetings made, distress months, starting cash).
    let mut per: HashMap<u32, (u64, u64, u64, u64, u64, f64)> = HashMap::new();
    {
        let mut st = conn.prepare("SELECT seq, t, kind, subject, payload FROM events ORDER BY seq")?;
        let rows = st.query_map([], |r| Ok((r.get::<_, i64>(0)?, r.get::<_, i64>(1)?, r.get::<_, String>(2)?, r.get::<_, Option<i64>>(3)?, r.get::<_, String>(4)?)))?;
        for row in rows {
            let (seq, t, kind, subject, payload) = row?;
            let v: Value = serde_json::from_str(&payload).unwrap_or(Value::Null);
            *counts.entry(kind.clone()).or_default() += 1;
            if kind == "born" {
                if let (Some(i), Some(n)) = (v["id"].as_u64(), v["name"].as_str()) {
                    names.insert(i as u32, n.to_string());
                }
            }
            // Everything later needs the names, so keep the events and go through them again.
            if matches!(kind.as_str(), "reflected" | "action_resolved" | "died" | "distress" | "case_decided" | "business_closed" | "defaulted" | "born") {
                events.push((seq, t, kind, subject, v));
            }
        }
    }
    let name = |i: u32| names.get(&i).cloned().unwrap_or_else(|| format!("#{i}"));
    for (seq, t, kind, _subject, v) in &events {
        let id = v["id"].as_u64().unwrap_or(0) as u32;
        match kind.as_str() {
            "born" => { per.entry(id).or_default().5 = v["cash_minor"].as_f64().unwrap_or(0.0) / 100.0; timeline.entry(id).or_default().push((*seq, *t, format!("**{}** — появился в мире ({}, {}).", date_of(*t), v["profession"].as_str().unwrap_or("без профессии"), v["district"].as_str().unwrap_or("")))); }
            "reflected" => {
                reflections += 1;
                let thought = v["thought"].as_str().unwrap_or("").trim();
                if thought.len() < 4 {
                    empty_thoughts += 1;
                }
                let intents: Vec<String> = v["intents"].as_array().map(|a| a.iter().filter_map(|x| x.as_str().map(|s| s.to_string())).collect()).unwrap_or_default();
                timeline.entry(id).or_default().push((*seq, *t, format!("**{}** — 💭 ({}) {}\n   Хочет: {}", date_of(*t), v["reason"].as_str().unwrap_or("?"), if thought.is_empty() { "(мысль не записана)".into() } else { clip(thought, 600) }, if intents.is_empty() { "—".into() } else { intents.join("; ") })));
            }
            "action_resolved" => {
                let intent = v["intent"].as_str().unwrap_or("");
                let mut lines = vec![format!("**{}** — ▶ «{}»", date_of(*t), clip(intent, 200))];
                for a in v["actions"].as_array().cloned().unwrap_or_default() {
                    let p = &a["primitive"];
                    let k = p["kind"].as_str().unwrap_or("?").to_string();
                    let ok = a["ok"].as_bool().unwrap_or(false);
                    let e = ok_by_kind.entry(k.clone()).or_default();
                    { let pr = per.entry(id).or_default(); if ok { pr.0 += 1 } else if k != "noop" { pr.1 += 1 } if ok && k == "message" { pr.2 += 1 } if ok && k == "meet" { pr.3 += 1 } }
                    if ok { e.0 += 1 } else { e.1 += 1; *fail_notes.entry((k.clone(), norm_note(a["note"].as_str().unwrap_or("")))).or_default() += 1 }
                    actions_csv.push_str(&format!("{},{},{},{},{},{},{},{},{}\n", date_of(*t), id, csv(&name(id)), csv(intent), k, ok, a["minutes"].as_i64().unwrap_or(0), csv(a["note"].as_str().unwrap_or("")), csv(&clip(&p.to_string(), 300))));
                    match k.as_str() {
                        "message" | "say" => {
                            let to = p["to"].as_u64().unwrap_or(0) as u32;
                            let text = p["text"].as_str().unwrap_or("").to_string();
                            lines.push(format!("   {} {} → {}: «{}»{}", if k == "say" { "🗣" } else { "✉" }, name(id), name(to), text, if ok { String::new() } else { format!("  [НЕ вышло: {}]", a["note"].as_str().unwrap_or("")) }));
                            msgs.push(Msg { seq: *seq, t: *t, from: id, to, kind: if k == "say" { "say" } else { "message" }, text, ok });
                            if ok {
                                timeline.entry(to).or_default().push((*seq, *t, format!("**{}** — ◀ {} от {}: «{}»", date_of(*t), if k == "say" { "сказал(а) лично" } else { "сообщение" }, name(id), clip(p["text"].as_str().unwrap_or(""), 400))));
                            }
                        }
                        "meet" => {
                            let to = p["who"].as_u64().unwrap_or(0) as u32;
                            let note = a["note"].as_str().unwrap_or("").to_string();
                            if note.contains("did not turn up") { meets.2 += 1 } else if note.contains("went well") { meets.0 += 1 } else if ok { meets.1 += 1 }
                            lines.push(format!("   🤝 встреча с {}: {}", name(to), note));
                            msgs.push(Msg { seq: *seq, t: *t, from: id, to, kind: "meet", text: note, ok });
                        }
                        _ => lines.push(format!("   • {}", describe_action(&a))),
                    }
                }
                timeline.entry(id).or_default().push((*seq, *t, lines.join("\n")));
            }
            "died" => timeline.entry(id).or_default().push((*seq, *t, format!("**{}** — ✝ умер(ла): {}", date_of(*t), v["cause"].as_str().unwrap_or("")))),
            "distress" => { per.entry(id).or_default().4 += 1; timeline.entry(id).or_default().push((*seq, *t, format!("**{}** — ⚠ финансовый кризис (деньги кончились)", date_of(*t)))); }
            "case_decided" => timeline.entry(id).or_default().push((*seq, *t, format!("**{}** — ⚖ решение по заявлению: {} ({})", date_of(*t), if v["approved"].as_bool().unwrap_or(false) { "одобрено" } else { "отказ" }, clip(v["note"].as_str().unwrap_or(""), 200)))),
            _ => {}
        }
    }

    // ---- conversations by pair
    let mut pairs: BTreeMap<(u32, u32), Vec<&Msg>> = BTreeMap::new();
    for m in &msgs {
        pairs.entry((m.from.min(m.to), m.from.max(m.to))).or_default().push(m);
    }
    let mut pair_list: Vec<_> = pairs.iter().collect();
    pair_list.sort_by_key(|(_, v)| std::cmp::Reverse(v.len()));
    let mut conv = String::from("# Все разговоры\n\nПереписка и встречи, по парам людей; самые длинные — первыми. ✉ — сообщение, 🗣 — слова лично, 🤝 — встреча.\n\n");
    for ((a, b), list) in &pair_list {
        let n_msg = list.iter().filter(|m| m.kind != "meet").count();
        conv.push_str(&format!("## {} ↔ {}  ({} реплик, {} встреч)\n\n", name(*a), name(*b), n_msg, list.iter().filter(|m| m.kind == "meet").count()));
        let mut sorted: Vec<&Msg> = list.to_vec();
        sorted.sort_by_key(|m| m.seq);
        for m in sorted {
            let sym = match m.kind { "say" => "🗣", "meet" => "🤝", _ => "✉" };
            if m.kind == "meet" {
                conv.push_str(&format!("- `{}` 🤝 {} → {}: {}\n", date_of(m.t), name(m.from), name(m.to), m.text));
            } else {
                conv.push_str(&format!("- `{}` {sym} **{}**: {}{}\n", date_of(m.t), name(m.from), m.text, if m.ok { "" } else { "  _(не дошло)_" }));
            }
        }
        conv.push('\n');
    }
    let mut dialogues_csv = String::from("date,from_id,from,to_id,to,kind,delivered,text\n");
    for m in &msgs {
        dialogues_csv.push_str(&format!("{},{},{},{},{},{},{},{}\n", date_of(m.t), m.from, csv(&name(m.from)), m.to, csv(&name(m.to)), m.kind, m.ok, csv(&m.text)));
    }

    // ---- model calls
    let mut calls_by_model: BTreeMap<(String, String), (u64, u64, u64)> = BTreeMap::new();
    let mut call_rows: Vec<(String, String, String, String)> = Vec::new();
    {
        let mut st = conn.prepare("SELECT kind, model, request, response FROM llm_calls")?;
        let rows = st.query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?, r.get::<_, String>(2)?, r.get::<_, String>(3)?)))?;
        for row in rows {
            let (k, m, rq, rs) = row?;
            let e = calls_by_model.entry((m.clone(), k.clone())).or_default();
            e.0 += 1;
            e.1 += rs.len() as u64;
            if rs.trim().len() < 25 {
                e.2 += 1;
            }
            call_rows.push((k, m, rq, rs));
        }
    }
    let total_calls = call_rows.len();
    let step = if opts.full_calls || total_calls <= 300 { 1 } else { total_calls / 300 };
    let mut calls_jsonl = String::new();
    for (i, (k, m, rq, rs)) in call_rows.iter().enumerate() {
        if i % step != 0 {
            continue;
        }
        let rq: Value = serde_json::from_str(rq).unwrap_or(Value::String(rq.clone()));
        let rs: Value = serde_json::from_str(rs).unwrap_or(Value::String(rs.clone()));
        calls_jsonl.push_str(&json!({"kind": k, "model": m, "request": rq, "response": rs}).to_string());
        calls_jsonl.push('\n');
    }

    // ---- summary
    let mut sm = String::new();
    sm.push_str(&format!("# Выгрузка мира «{}»\n\n", meta.name));
    sm.push_str(&format!("- Программа: AI World {} ; выгрузка сделана {} (UTC)\n- Мир: `{}`, создан {}, зерно случайности {}\n- Дата в мире: **{}**\n- Жителей: {} (живых: {})\n- Событий в журнале: {}\n- Размышлений жителей: {}  (пустых мыслей: {})\n- Сообщений и реплик: {}  в {} парах; встреч: {} (хороших {}, неловких {}, не пришли {})\n\n", version(), stamp(now_unix()), id, stamp(meta.created), meta.seed, peek.date, peek.residents.unwrap_or(0), peek.alive.unwrap_or(0), peek.events, reflections, empty_thoughts, msgs.iter().filter(|m| m.kind != "meet").count(), pairs.len(), msgs.iter().filter(|m| m.kind == "meet").count(), meets.0, meets.1, meets.2));
    sm.push_str("## Действия: что вышло и что нет\n\n| действие | вышло | отказ |\n|---|---:|---:|\n");
    for (k, (o, f)) in &ok_by_kind {
        sm.push_str(&format!("| {k} | {o} | {f} |\n"));
    }
    let mut fails: Vec<_> = fail_notes.iter().collect();
    fails.sort_by_key(|(_, n)| std::cmp::Reverse(**n));
    sm.push_str("\n## Самые частые отказы\n\n");
    for ((k, note), n) in fails.iter().take(30) {
        sm.push_str(&format!("- {n}× **{k}**: {note}\n"));
    }
    sm.push_str("\n## Самые длинные разговоры\n\n");
    for ((a, b), l) in pair_list.iter().take(12) {
        sm.push_str(&format!("- {} ↔ {}: {} записей\n", name(*a), name(*b), l.len()));
    }
    sm.push_str("\n## Модели: вызовы по виду\n\n| модель | вид | вызовов | средняя длина ответа | пустых/коротких |\n|---|---|---:|---:|---:|\n");
    for ((m, k), (n, len, empty)) in &calls_by_model {
        sm.push_str(&format!("| {m} | {k} | {n} | {} | {empty} |\n", len / n.max(&1)));
    }
    if let Some(u) = &live.usage {
        sm.push_str("\n## Модели: счётчики этой сессии\n\n```json\n");
        sm.push_str(&serde_json::to_string_pretty(u).unwrap_or_default());
        sm.push_str("\n```\n");
    }
    if let Some(w) = &live.snapshot {
        let res = w["residents"].as_array().cloned().unwrap_or_default();
        let mut cash: Vec<f64> = res.iter().filter(|r| r["alive"] != false).filter_map(|r| r["cash_uah"].as_f64()).collect();
        cash.sort_by(|a, b| a.partial_cmp(b).unwrap());
        if !cash.is_empty() {
            let q = |p: f64| cash[((cash.len() - 1) as f64 * p).round() as usize];
            sm.push_str(&format!("\n## Деньги жителей (грн)\n\np10 {:.0}, медиана {:.0}, p90 {:.0}; в минусе: {}\n", q(0.1), q(0.5), q(0.9), cash.iter().filter(|c| **c < 0.0).count()));
        }
        sm.push_str(&format!("\nОткрытых компаний: {}\n", w["businesses"].as_array().map(|b| b.iter().filter(|x| x["open"] == true).count()).unwrap_or(0)));
    }
    sm.push_str("\n## События по видам\n\n");
    for (k, n) in &counts {
        sm.push_str(&format!("- {k}: {n}\n"));
    }

    // ---- which model played whom, and how those people fared
    let mut model_of: HashMap<u32, String> = HashMap::new();
    for (k, m, rq, _) in &call_rows {
        if k == "reflect" {
            if let Some(i) = serde_json::from_str::<Value>(rq).ok().and_then(|v| v["view"]["id"].as_u64()) {
                model_of.entry(i as u32).or_insert_with(|| m.clone());
            }
        }
    }
    let mut score = String::from("# Какая модель как играла\n\nКаждого жителя ведёт одна модель (так распределяются люди между подключёнными моделями). Здесь люди сгруппированы по модели. Это не оценка «ума» — у групп разные люди, — но на достаточно большом числе жителей разница видна.\n\n");
    let snap_res: HashMap<u32, &Value> = live.snapshot.as_ref().and_then(|w| w["residents"].as_array()).map(|a| a.iter().filter_map(|r| r["id"].as_u64().map(|i| (i as u32, r))).collect()).unwrap_or_default();
    let mut groups: BTreeMap<String, Vec<u32>> = BTreeMap::new();
    for (rid, m) in &model_of {
        groups.entry(m.clone()).or_default().push(*rid);
    }
    if groups.is_empty() {
        score.push_str("Модели в этом мире не вызывались (или журнал вызовов пуст): жителей вела встроенная простая логика.\n");
    } else {
        score.push_str("| модель | жителей | действий вышло | отказов | доля отказов | сообщений | встреч | кризисов | деньги: было → стало (среднее, грн) | настроение | здоровье |\n|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|\n");
        for (m, ids) in &groups {
            let n = ids.len() as f64;
            let (mut ok, mut no, mut ms, mut mt, mut ds, mut c0) = (0u64, 0u64, 0u64, 0u64, 0u64, 0f64);
            let (mut c1, mut mood, mut hp, mut ns) = (0f64, 0f64, 0f64, 0f64);
            for i in ids {
                let p = per.get(i).copied().unwrap_or_default();
                ok += p.0; no += p.1; ms += p.2; mt += p.3; ds += p.4; c0 += p.5;
                if let Some(r) = snap_res.get(i) {
                    ns += 1.0;
                    c1 += r["cash_uah"].as_f64().unwrap_or(0.0);
                    mood += r["body"]["mood"].as_f64().unwrap_or(0.0);
                    hp += r["body"]["health"].as_f64().unwrap_or(0.0);
                }
            }
            let share = if ok + no > 0 { 100.0 * no as f64 / (ok + no) as f64 } else { 0.0 };
            let money = if ns > 0.0 { format!("{:.0} → {:.0}", c0 / n, c1 / ns) } else { format!("{:.0} → ?", c0 / n) };
            let (mo, he) = if ns > 0.0 { (format!("{:.0}", mood / ns), format!("{:.0}", hp / ns)) } else { ("?".into(), "?".into()) };
            score.push_str(&format!("| {m} | {} | {ok} | {no} | {share:.0}% | {ms} | {mt} | {ds} | {money} | {mo} | {he} |\n", ids.len()));
        }
        score.push_str("\n## Надёжность ответов\n\n| модель | вид запроса | вызовов | пустых/коротких ответов |\n|---|---|---:|---:|\n");
        for ((m, k), (n, _len, empty)) in &calls_by_model {
            score.push_str(&format!("| {m} | {k} | {n} | {empty} |\n"));
        }
    }

    // ---- settings summary (no keys)
    let s = app.settings.read().unwrap().clone();
    let svc = crate::settings::describe(&app.providers(), &s).unwrap_or(Value::Null);
    let svc_short: Vec<Value> = svc["services"].as_array().cloned().unwrap_or_default().iter().map(|x| json!({"service": x["title"], "keys": x["n_keys"], "models_on": x["models"].as_array().map(|m| m.iter().filter(|y| y["enabled"] == true).map(|y| y["name"].clone()).collect::<Vec<_>>())})).collect();
    let settings_summary = json!({"mode": s.mode, "paid_ok": s.paid_ok, "parallel": s.parallel, "services": svc_short, "custom_models": s.custom.len()});

    // ---- write the zip
    std::fs::create_dir_all(app.exports_dir())?;
    let fname = format!("AIWorld-export-{}-{}-{}.zip", id, peek.date, stamp(now_unix()).replace([' ', ':'], "").replace('-', ""));
    let out = app.exports_dir().join(&fname);
    let f = std::fs::File::create(&out).with_context(|| format!("не удалось создать {}", out.display()))?;
    let mut z = zip::ZipWriter::new(f);
    let opt = SimpleFileOptions::default().compression_method(zip::CompressionMethod::Deflated).compression_level(Some(6)).large_file(true);
    let mut put = |path: &str, data: &[u8]| -> Result<()> {
        z.start_file(path, opt)?;
        z.write_all(data)?;
        Ok(())
    };
    put("README.txt", readme(&meta.name, &peek.date, opts).as_bytes())?;
    put("summary.md", sm.as_bytes())?;
    put("models/scoreboard.md", score.as_bytes())?;
    put("dialogues/conversations.md", conv.as_bytes())?;
    put("dialogues/messages.csv", dialogues_csv.as_bytes())?;
    put("actions.csv", actions_csv.as_bytes())?;
    let mut ids: Vec<u32> = names.keys().copied().collect();
    ids.sort();
    for rid in ids {
        let mut head = format!("# {} (#{rid})\n\n", name(rid));
        if let Some(r) = live.snapshot.as_ref().and_then(|w| w["residents"].as_array()).and_then(|a| a.iter().find(|r| r["id"].as_u64() == Some(rid as u64))) {
            head.push_str(&format!("- возраст {}, профессия: {}, район: {}\n- деньги: {} грн, зарплата: {} грн\n- характер (0..1): {}\n- жив: {}\n\n", r["age"], r["profession"].as_str().unwrap_or("—"), r["district"].as_str().unwrap_or(""), r["cash_uah"], r["wage_uah"], r["traits"], r["alive"]));
            if let Some(d) = r["diary"].as_array() {
                head.push_str("## Дневник (последние записи)\n\n");
                for l in d.iter().rev().take(15).rev() {
                    head.push_str(&format!("- {}\n", l.as_str().unwrap_or("")));
                }
                head.push('\n');
            }
        }
        head.push_str("## Хронология\n\n");
        let mut items = timeline.remove(&rid).unwrap_or_default();
        items.sort_by_key(|x| x.0);
        for (_, _, text) in items {
            head.push_str(&text);
            head.push_str("\n\n");
        }
        let safe: String = name(rid).chars().map(|c| if c.is_alphanumeric() { c } else { '_' }).collect();
        put(&format!("residents/{rid:03}-{safe}.md"), head.as_bytes())?;
    }
    if let Some(v) = &live.snapshot {
        put("state/world.json", serde_json::to_string_pretty(v)?.as_bytes())?;
    }
    if let Some(v) = &live.stats {
        put("state/stats.json", serde_json::to_string_pretty(v)?.as_bytes())?;
    }
    if let Some(v) = &live.rankings {
        put("state/rankings.json", serde_json::to_string_pretty(v)?.as_bytes())?;
    }
    put("models/calls.jsonl", calls_jsonl.as_bytes())?;
    put("models/settings-summary.json", serde_json::to_string_pretty(&settings_summary)?.as_bytes())?;
    for (file, name) in [("llm.jsonl", "models/raw-answers-tail.jsonl"), ("app.log", "app.log")] {
        let p = app.logs_dir().join(file);
        if let Ok(data) = std::fs::read(&p) {
            let keep = if file == "llm.jsonl" { 3_000_000 } else { 400_000 };
            let start = data.len().saturating_sub(keep);
            // Start at a line boundary so the file does not begin in the middle of a record.
            let start = if start > 0 { data[start..].iter().position(|b| *b == b'\n').map(|i| start + i + 1).unwrap_or(start) } else { 0 };
            put(name, &data[start..])?;
        }
    }
    put("version.json", serde_json::to_string_pretty(&json!({"app": "AI World", "version": version(), "os": std::env::consts::OS, "arch": std::env::consts::ARCH, "world_id": id, "exported_utc": stamp(now_unix()), "options": {"include_db": opts.include_db, "full_calls": opts.full_calls}}))?.as_bytes())?;
    drop(put);
    if opts.include_db {
        let tmp = app.exports_dir().join(format!(".tmp-{id}.db"));
        let _ = std::fs::remove_file(&tmp);
        conn.execute("VACUUM INTO ?1", [tmp.to_string_lossy().as_ref()])?;
        z.start_file("world/world.db", opt)?;
        let mut f = std::fs::File::open(&tmp)?;
        std::io::copy(&mut f, &mut z)?;
        drop(f);
        let _ = std::fs::remove_file(&tmp);
        z.start_file("world/meta.json", opt)?;
        z.write_all(&serde_json::to_vec_pretty(&meta)?)?;
        // The photos people added to residents travel with the world.
        if let Ok(rd) = std::fs::read_dir(dir.join("photos")) {
            for e in rd.flatten() {
                let path = e.path();
                let Some(name) = path.file_name().and_then(|n| n.to_str()).map(str::to_string) else { continue };
                if name.starts_with('.') || !path.is_file() {
                    continue;
                }
                z.start_file(format!("world/photos/{name}"), opt)?;
                z.write_all(&std::fs::read(&path)?)?;
            }
        }
    }
    z.finish()?;
    app.log(&format!("export written: {fname}"));
    Ok(out)
}

fn readme(world: &str, date: &str, o: &Opts) -> String {
    format!(
        "AI World — выгрузка мира «{world}» на дату {date}\n\
         ======================================================\n\n\
         Если включён файл мира, он содержит полную историю, включая закрытую игровую переписку. Перед передачей проверьте состав архива. В нём:\n\n\
         models/scoreboard.md     — какая модель как играла: отказы, деньги, настроение людей по моделям\n\
         summary.md               — главное: цифры, что получалось и что нет, самые длинные разговоры, поведение моделей\n\
         dialogues/conversations.md — все разговоры и встречи, по парам людей\n\
         dialogues/messages.csv   — то же таблицей\n\
         residents/*.md           — по файлу на каждого жителя: мысли, желания, действия, полученные сообщения\n\
         actions.csv              — таблица всех действий (что хотел, что вышло, почему отказ)\n\
         state/*.json             — состояние мира: люди, деньги, компании, рейтинги\n\
         models/calls.jsonl       — {calls}\n\
         models/raw-answers-tail.jsonl — последние сырые ответы моделей (видно, где они ошибаются)\n\
         app.log                  — журнал программы\n\
         {db}\n\
         \nВ архив НЕ попадают: API-ключи и пароли (они хранятся отдельно и никуда не выгружаются).\n\
         Внутри — только вымышленные жители и то, что вы сами про них написали.\n",
        calls = if o.full_calls { "все запросы к моделям с ответами" } else { "выборка запросов к моделям с ответами (примерно 300)" },
        db = if o.include_db { "world/world.db            — сам файл мира: по нему всю историю можно воспроизвести точь-в-точь" } else { "(файл мира не приложен)" },
    )
}

#[allow(dead_code)]
fn _unused(_: SimTime) {}
