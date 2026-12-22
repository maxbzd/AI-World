//! Structural repair, never templating: request missing paths only, then run
//! the unchanged creation() validator over the full, independent proposal.
use super::*;

const MAX_GAPS: usize = 8;

fn gaps(node: &Value, form: &Value, path: &str, out: &mut Vec<String>) -> Result<()> {
    if path == "languages" || !form.is_object() {
        return check_shape(node, form, path);
    }
    let node = node.as_object().context("object expected")?;
    let form = form.as_object().unwrap();
    ensure!(
        node.keys()
            .all(|k| form.contains_key(k) || (path.is_empty() && k == "occupation")),
        "unknown path"
    );
    for (name, shape) in form {
        let field = if path.is_empty() {
            name.to_owned()
        } else {
            format!("{path}.{name}")
        };
        if let Some(current) = node.get(name) {
            gaps(current, shape, &field, out)?;
        } else {
            out.push(field);
            ensure!(out.len() <= MAX_GAPS, "too many gaps");
        }
    }
    Ok(())
}

pub(crate) fn missing(value: &Value, sample: &Value) -> Option<Vec<String>> {
    let obj = value.as_object()?;
    let card = obj.get("person")?;
    check_reply(obj.get("reply")?.as_str()?).ok()?;
    // No second request for a question, two-field fragment, malformed data,
    // forbidden fields or an invalid envelope.
    if obj.len() != 2 || !card["portrait"].is_object() || card["name"].as_str()?.trim().is_empty() {
        return None;
    }
    let mut out = Vec::new();
    gaps(card, sample, "", &mut out).ok()?;
    (!out.is_empty()).then_some(out)
}

pub(crate) fn apply(mut proposal: Value, expected: &[String], response: Value) -> Result<Value> {
    const BAD: &str = "studio: incomplete fill";
    let body = response.as_object().context(BAD)?;
    let fill = response["fill"].as_object().context(BAD)?;
    ensure!(
        body.len() == 1 && !expected.is_empty() && fill.len() == expected.len(),
        BAD
    );
    for path in expected {
        let item = fill.get(path).context(BAD)?;
        let mut node = &mut proposal["person"];
        let mut parts = path.split('.').peekable();
        while let Some(part) = parts.next() {
            let obj = node.as_object_mut().context(BAD)?;
            if parts.peek().is_none() {
                ensure!(!obj.contains_key(part), BAD);
                obj.insert(part.into(), item.clone());
                break;
            }
            node = obj.get_mut(part).context(BAD)?;
        }
    }
    Ok(proposal)
}

#[cfg(test)]
mod tests;
