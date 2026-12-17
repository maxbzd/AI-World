use super::*;
use serde_json::{Value, json};
use std::ops::Bound::{Excluded, Unbounded};

impl Desk {
    /// Public calendar titles are never the issue body. All private results
    /// are resolved for the host's current reader, not the viewer in a URL.
    /// Each collection advances by its own last ID; a caller can page again.
    pub fn view(&self, channel: Option<Seq>, after: Seq) -> Result<Value> {
        self.fresh()?;
        ensure!(after >= 0, "invalid cursor");
        let w = &self.w;
        let t = w.now.0;
        let reader = match self.access {
            Access::Player(id) if active(w, id, w.now) => Some(id),
            Access::Observer => None,
            _ => bail!("unavailable"),
        };
        let mut v = json!({
            "simulation":"AI World", "world_id":self.world_id, "revision":self.rev,
            "minute":t, "period_minutes":PERIOD, "currency":"UAH", "limit":32
        });
        if let Some(a) = reader {
            v["actor"] = json!(a);
            v["cash_minor"] = json!(w.residents[&a].cash_minor);
        }
        let info = |id: Seq, c: &Channel| {
            let name = match c.service {
                Service::Patreon => "Patreon",
                Service::Substack => "Substack",
            };
            json!({
                "id":id, "author":c.author, "service_key":c.service, "service":name,
                "name":c.name, "member_minor":c.member_minor, "patron_minor":c.patron_minor
            })
        };
        if let Some(id) = channel {
            let c = w
                .support
                .channels
                .get(&id)
                .filter(|c| active(w, c.author, w.now))
                .ok_or_else(|| anyhow::anyhow!("unavailable"))?;
            let owner = reader == Some(c.author);
            let tier = reader
                .and_then(|a| c.active(a, t))
                .map_or(Tier::Free, |m| m.tier);
            v["channel"] = info(id, c);
            if let Some((period, m)) = reader.and_then(|a| c.latest(a)) {
                v["membership"] = json!({"period":period,"active":m.until>t,"tier":m.tier,"until":m.until,"next":m.next,"promised":m.promised,"explicit_renewal":true});
            }
            let mut calendar = Vec::new();
            let mut archive = Vec::new();
            let mut mail = Vec::new();
            for (&issue, i) in c
                .issues
                .range((Excluded(after), Unbounded))
                .filter(|(_, i)| owner || !i.withdrawn)
                .take(32)
            {
                let status = if i.withdrawn {
                    "withdrawn"
                } else if i.published.is_some() {
                    "published"
                } else if t >= i.due {
                    "overdue"
                } else {
                    "scheduled"
                };
                calendar.push(json!({"issue":issue,"title":i.title,"due_minute":i.due,"tier":i.tier,"status":status}));
                let Some(x) = &i.published else { continue };
                if i.withdrawn
                    || (!owner && i.tier > tier)
                    || x.document
                        .as_ref()
                        .is_some_and(|d| d.world_id != self.world_id || !reusable(w, c, d, w.now))
                {
                    continue;
                }
                let mut item = json!({"issue":issue,"release":x.seq,"minute":x.minute,"body":x.body,"late":x.minute>i.due});
                if let Some(d) = &x.document {
                    item["document"] = json!(d);
                }
                archive.push(item);
                if reader.is_some_and(|a| x.addressed.contains(&a)) {
                    mail.push(json!({"issue":issue,"release":x.seq}));
                }
            }
            v["calendar"] = json!(calendar);
            v["archive"] = json!(archive);
            if reader.is_some() && c.service == Service::Substack {
                v["inbox"] = json!(mail);
            }
            if let Some(a) = reader {
                let payments = c
                    .payments
                    .range((Excluded(after), Unbounded))
                    .filter(|(_, p)| owner || p.reader == a)
                    .take(32)
                    .map(|(&seq, p)| {
                        let mut unresolved = Vec::new();
                        if p.refunded.is_none()
                            && let Some(m) = &p.period
                        {
                            for &issue in &m.promised {
                                if !c.issues[&issue].fulfilled(w, c, w.now, m.until) {
                                    unresolved.push(issue);
                                }
                            }
                        }
                        json!({
                            "payment":seq, "amount_minor":p.total, "refunded":p.refunded,
                            "reader":p.reader, "outstanding":unresolved, "period":p.period
                        })
                    })
                    .collect::<Vec<_>>();
                v["payments"] = json!(payments);
            }
        } else {
            v["channels"] = json!(
                w.support
                    .channels
                    .range((Excluded(after), Unbounded))
                    .filter(|(_, c)| active(w, c.author, w.now))
                    .take(32)
                    .map(|(&id, c)| info(id, c))
                    .collect::<Vec<_>>()
            );
        }
        self.fresh()?;
        Ok(v)
    }
}
