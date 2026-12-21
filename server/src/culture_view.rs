//! Presentation only. The validated SQLite journal (including the owner's reason) is never rewritten.
use aiworld_core::{life::{Choice, SUBJECTS}, model::Primitive};
use serde_json::Value;
const REASON: &str = "Местная традиция · практическое занятие";

fn practice(subject: &str) -> String {
    Choice { activity: "practice".into(), subject: subject.into(), ..Default::default() }.label()
}

// R6 stores diary, episode and recall lines as already-rendered strings. Replace the
// engine-generated intent slot, not a player's post, name, note or biography. Use the
// same label as an ordinary practice, not a second public synonym for "Adopt".
fn history(line: &mut String) {
    // The biography can contain an unrelated occurrence in a resident's name.
    // Only replace occurrences in generated slots; use descending offsets.
    let replacements: Vec<_> = line.match_indices(REASON).filter_map(|(pos, _)| {
        let (before, tail) = line.split_at(pos);
        let after = &tail[REASON.len()..];
        let note = if before.ends_with(": I wanted to '") {
            after.strip_prefix("' -> ")?
        } else if before.ends_with("Действие · ") {
            after.strip_prefix(" · ")?
        } else { return None };
        let (key, _, _) = SUBJECTS.iter().find(|(_, title, _)|
            note.strip_prefix(*title).is_some_and(|s| s.starts_with(" · ")))?;
        Some((pos, practice(key)))
    }).collect();
    for (pos, label) in replacements.into_iter().rev() {
        line.replace_range(pos..pos + REASON.len(), &label);
    }
}

pub(crate) fn strings(list: &mut Value) {
    if let Some(rows) = list.as_array_mut() {
        for s in rows { if let Value::String(line) = s { history(line); } }
    }
}

pub(crate) fn feed(v: &mut Value) {
    if v["type"] == "reflected" {
        if let Some(r) = v.get_mut("recalled") { strings(r); }
        return;
    }
    if let Some(a) = v.get("actions").and_then(Value::as_array)
        .and_then(|r| r.iter().find(|a| a.pointer("/culture/step").and_then(Value::as_str)==Some("adopt"))) {
        let p = a.get("primitive").cloned().and_then(|p| serde_json::from_value::<Primitive>(p).ok());
        if let Some(Primitive::Leisure { choice }) = p {
            v["intent"] = Value::String(choice.label());
        } else if let Some(o) = v.as_object_mut() { o.remove("intent"); }
    }
}

pub(crate) fn dossier(v: &mut Value, generated_biography: bool) {
    for field in ["diary", "episodes"] {
        if let Some(xs) = v.get_mut(field) { strings(xs); }
    }
    if let Some(xs) = v.pointer_mut("/reflection/recalled") { strings(xs); }
    if let Some(Value::String(s)) = v.get_mut("facts") { history(s); }
    if generated_biography && let Some(Value::String(s)) = v.get_mut("biography") { history(s); }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn presentation_preserves_nonprotocol_text_and_matches_native_practice() {
        let label = practice("management");
        for (a, b) in [("2019: I wanted to '", "' -> "), ("2019 · Действие · "," · ")] {
            let mut s = format!("{a}{REASON}{b}Управление командой · следующий шаг");
            history(&mut s);
            assert_eq!(s, format!("{a}{label}{b}Управление командой · следующий шаг"));
        }
        let mut own = format!("Свободный текст: {REASON}");
        let prior=own.clone(); history(&mut own); assert_eq!(own, prior);
        let mut embedded = format!("{REASON}: I wanted to '{REASON}' -> Управление командой · ok");
        history(&mut embedded);
        assert_eq!(embedded, format!("{REASON}: I wanted to '{label}' -> Управление командой · ok"));
    }
}
