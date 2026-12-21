use super::*;
use crate::replay::SavedReplay;
use rusqlite::{Connection, OpenFlags, TransactionBehavior, params};
use std::{
    hash::{Hash, Hasher},
    path::Path,
    time::Duration,
};

#[derive(Debug, Deserialize)]
#[serde(tag = "method", rename_all = "snake_case", deny_unknown_fields)]
pub enum Request {
    View {
        actor: Who,
    },
    Use {
        scope: String,
        actor: Who,
        product: Id,
        data: Vec<i32>,
    },
    Act {
        scope: String,
        request_id: String,
        expected_revision: i64,
        expected_minute: i64,
        actor: Who,
        product: Id,
        op: Op,
    },
    /// One voluntary decision per local day, no human-selected actor.
    Turn {
        scope: String,
        expected_revision: i64,
        expected_minute: i64,
    },
}
struct Previous {
    seq: Id,
    minute: i64,
    actor: Who,
    product: Id,
    op: Op,
}
#[derive(Default)]
struct Session {
    world: World,
    ledger: Ledger,
    revision: Id,
    seen: Map<String, Previous>,
}
fn key(s: &str) -> bool {
    (1..=80).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b":._-".contains(&b))
}
fn scope(path: &Path, header: &str) -> Result<String> {
    let mut h = std::collections::hash_map::DefaultHasher::new();
    path.canonicalize()?.hash(&mut h);
    header.hash(&mut h);
    let meta = path.metadata()?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        meta.dev().hash(&mut h);
        meta.ino().hash(&mut h);
    }
    if let Ok(created) = meta.created() {
        created.hash(&mut h);
    }
    Ok(format!("save:{:016x}", h.finish()))
}
fn has(tx: &Connection, name: &str) -> Result<bool> {
    Ok(tx.query_row(
        "SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='table' AND name=?1)",
        [name],
        |r| r.get(0),
    )?)
}
impl Session {
    fn load(tx: &Connection) -> Result<Self> {
        let mut s = Self::default();
        let mut replay = SavedReplay::read(tx)?;
        let own = has(tx, "founding_150_data")?;
        let software = has(tx, "software_137_data")?;
        let mut st=tx.prepare(if own {"SELECT e.seq,e.t,e.kind,e.subject,e.payload,d.request,d.product,d.op FROM events e LEFT JOIN founding_150_data d ON d.seq=e.seq ORDER BY e.seq"}else{"SELECT seq,t,kind,subject,payload,NULL,NULL,NULL FROM events ORDER BY seq"})?;
        let mut rows = st.query([])?;
        while let Some(row) = rows.next()? {
            let seq: i64 = row.get(0)?;
            let t = SimTime(row.get(1)?);
            let kind: String = row.get(2)?;
            let subject: Option<Who> = row.get(3)?;
            let raw = row.get_ref(4)?.as_str()?;
            let ev: Event = serde_json::from_str(raw)?;
            let request: Option<String> = row.get(5)?;
            if let Event::Effects { id, cause, .. } = &ev
                && cause == CAUSE
            {
                let k = request.context("missing founding receipt")?;
                let product = row.get(6)?;
                let op: Op = serde_json::from_str(row.get_ref(7)?.as_str()?)?;
                ensure!(
                    key(&k) && kind == "effects" && subject == Some(*id),
                    "invalid founding receipt index"
                );
                ensure!(
                    ev == s
                        .ledger
                        .transition(&s.world, t, seq, *id, product, &op)
                        .with_context(|| format!("invalid founding receipt {seq}"))?,
                    "native amounts differ at {seq}"
                );
                ensure!(
                    s.seen
                        .insert(
                            k,
                            Previous {
                                seq,
                                minute: t.0,
                                actor: *id,
                                product,
                                op
                            }
                        )
                        .is_none(),
                    "duplicate request"
                );
            } else {
                ensure!(request.is_none(), "attachment to unrelated event");
                match &ev {
                    Event::ActionResolved { id, actions, .. } => {
                        for a in actions.iter().filter(|a| a.ok) {
                            s.ledger.reserve(t, *id, a.minutes);
                        }
                    }
                    Event::Effects { id, cause, .. } if cause == "software_137_v1" => {
                        ensure!(software, "missing software evidence");
                        let (project, op): (i64, String) = tx.query_row(
                            "SELECT project,op FROM software_137_data WHERE seq=?1",
                            [seq],
                            |r| Ok((r.get(0)?, r.get(1)?)),
                        )?;
                        let op: Value = serde_json::from_str(&op)?;
                        let name = op["kind"].as_str().context("invalid software action")?;
                        let min = match name {
                            "submit" => 60,
                            "create" | "review" | "test" => 20,
                            "issue" | "preview" | "release" => 10,
                            "invite" | "join" | "leave" | "install" => 5,
                            _ => bail!("unsupported software action"),
                        };
                        ensure!(
                            kind == "effects"
                                && subject == Some(*id)
                                && ev
                                    == Event::Effects {
                                        id: *id,
                                        cause: "software_137_v1".into(),
                                        effects: vec![(
                                            *id,
                                            Delta::Stat {
                                                stat: Stat::Energy,
                                                d: -(min as f32) / 10.0
                                            }
                                        )]
                                    },
                            "invalid software receipt"
                        );
                        if name == "create" {
                            ensure!(
                                project == 0
                                    && op["title"].as_str().is_some_and(|v| !v.is_empty())
                                    && op["private"].is_boolean(),
                                "invalid software origin"
                            );
                        }
                        s.ledger.reserve(t, *id, min);
                        if name == "create" && project == 0 {
                            s.ledger.origins.insert(seq, (*id, "software137"));
                        }
                    }
                    _ if kind == "product85" => {
                        // The combined binary must know this native event. No fallback parser for unknown gameplay.
                        let v: Value = serde_json::from_str(raw)?;
                        ensure!(
                            v["type"] == "product85" && subject.is_none(),
                            "invalid product receipt"
                        );
                        let rec = &v["record"];
                        let actor =
                            u32::try_from(rec["actor"].as_u64().context("missing product actor")?)?;
                        s.ledger.reserve(
                            t,
                            actor,
                            rec["cost_minutes"]
                                .as_i64()
                                .context("missing product minutes")?,
                        );
                        if rec["request"]["kind"] == "found" {
                            s.ledger.origins.insert(seq, (actor, "founders85"));
                        }
                    }
                    _ => {}
                }
            }
            replay.apply(&mut s.world, seq, t, &ev)?;
            s.revision = seq;
        }
        replay.finish(&mut s.world)?;
        if own {
            let count: i64 =
                tx.query_row("SELECT count(*) FROM founding_150_data", [], |r| r.get(0))?;
            ensure!(count == s.seen.len() as i64, "orphan founding receipt");
        }
        Ok(s)
    }
    fn act(
        &mut self,
        tx: &Connection,
        req: &str,
        expected: Id,
        actor: Who,
        product: Id,
        op: Op,
    ) -> Result<Value> {
        ensure!(key(req), "invalid request id");
        if let Some(old) = self.seen.get(req) {
            ensure!(
                old.actor == actor
                    && old.product == product
                    && old.op == op
                    && old.seq - 1 == expected,
                "request conflict"
            );
            return Ok(
                json!({"accepted":true,"seq":old.seq,"product":if matches!(op,Op::Start{..}){old.seq}else{product},"original_cost_minutes":op.minutes(),"revision":self.revision,"replayed":true,"charged_now_minutes":0}),
            );
        }
        ensure!(expected == self.revision, "stale revision");
        let seq = expected.checked_add(1).context("sequence exhausted")?;
        let t = self.world.now;
        let ev = self
            .ledger
            .transition(&self.world, t, seq, actor, product, &op)?;
        tx.execute(
            "INSERT INTO events(t,kind,subject,payload) VALUES (?1,?2,?3,?4)",
            params![t.0, ev.kind(), ev.subject(), serde_json::to_string(&ev)?],
        )?;
        ensure!(seq == tx.last_insert_rowid(), "unexpected sequence");
        tx.execute_batch("CREATE TABLE IF NOT EXISTS founding_150_data(seq INTEGER PRIMARY KEY,request TEXT NOT NULL UNIQUE,product INTEGER NOT NULL,op TEXT NOT NULL)")?;
        tx.execute(
            "INSERT INTO founding_150_data VALUES(?1,?2,?3,?4)",
            params![seq, req, product, serde_json::to_string(&op)?],
        )?;
        Ok(
            json!({"accepted":true,"seq":seq,"original_cost_minutes":op.minutes(),"revision":seq,"product":if matches!(op,Op::Start{..}){seq}else{product},"replayed":false,"charged_now_minutes":op.minutes()}),
        )
    }
    fn turn(&mut self, tx: &Connection, expected: Id) -> Result<Value> {
        ensure!(expected == self.revision, "stale revision");
        let w = &self.world;
        let day = w.now.0.div_euclid(1440);
        let req = format!("policy150:{day}");
        if self.seen.contains_key(&req) {
            return Ok(json!({"accepted":false,"reason":"already considered","revision":expected}));
        }
        let mut choices = vec![];
        for r in w
            .residents
            .values()
            .filter(|r| valid(w, r.id, w.now).is_ok() && !self.ledger.employee_only.contains(&r.id))
        {
            // Previous, closed or partnered products do not shadow a later active solo.
            for (&id, p) in self.ledger.products.iter().filter(|(_, p)| {
                p.lead == r.id
                    && !p.closed
                    && !p.ready
                    && p.members.len() == 1
                    && p.form == Form::Solo
            }) {
                let op = if p.labor.values().sum::<i64>() < PROTOTYPE_MIN {
                    Op::Work
                } else {
                    Op::Ready
                };
                choices.push((0, r.id, id, op)); // transition checks only this action's price
            }
            if !self.ledger.products.values().any(|p| p.founder == r.id)
                && wants_start(
                    r.skill,
                    r.traits.openness,
                    r.traits.conscientiousness,
                    r.cash_minor,
                )
            {
                let service = if r.traits.extraversion > 0.5 {
                    Service::Count
                } else {
                    Service::Distinct
                };
                choices.push((
                    1,
                    r.id,
                    0,
                    Op::Start {
                        title: format!("Мастерская {}", r.id),
                        form: Form::Solo,
                        service,
                        price_minor: 101,
                        company: None,
                    },
                ));
            }
        }
        choices.sort_by_key(|(priority, id, _, _)| {
            (
                *priority,
                crate::rng::mix(w.seed, crate::rng::mix(day as u64, *id as u64)),
            )
        });
        for (_, actor, id, op) in choices {
            if self
                .ledger
                .clone()
                .transition(w, w.now, expected + 1, actor, id, &op)
                .is_ok()
            {
                return self.act(tx, &req, expected, actor, id, op);
            }
        }
        Ok(json!({"accepted":false,"reason":"no willing resident","revision":expected}))
    }
}
/// Trusted single-player operator, not an HTTP endpoint or account authentication.
pub fn call(path: &Path, req: Request) -> Result<Value> {
    let write = matches!(req, Request::Act { .. } | Request::Turn { .. });
    let flags = if write {
        OpenFlags::SQLITE_OPEN_READ_WRITE
    } else {
        OpenFlags::SQLITE_OPEN_READ_ONLY
    };
    let mut cn = Connection::open_with_flags(path, flags | OpenFlags::SQLITE_OPEN_NO_MUTEX)?;
    cn.busy_timeout(Duration::from_secs(3))?;
    let tx = cn.transaction_with_behavior(if write {
        TransactionBehavior::Immediate
    } else {
        TransactionBehavior::Deferred
    })?;
    let pending: bool = tx.query_row(
        "SELECT EXISTS(SELECT 1 FROM meta WHERE key='studio' AND value='pending')",
        [],
        |r| r.get(0),
    )?;
    ensure!(!pending, "pending roster");
    let h: String = tx.query_row("SELECT payload FROM events WHERE seq=1", [], |r| r.get(0))?;
    let guard = scope(path, &h)?;
    let mut s = Session::load(&tx)?;
    let v = match req {
        Request::View { actor } => {
            let mut v = s.ledger.view(&s.world, actor)?;
            v["scope"] = json!(guard);
            v["revision"] = json!(s.revision);
            v["now_minute"] = json!(s.world.now.0);
            v
        }
        Request::Use {
            scope,
            actor,
            product,
            data,
        } => {
            ensure!(scope == guard, "wrong save");
            s.ledger.execute(&s.world, actor, product, &data)?
        }
        Request::Act {
            scope,
            request_id,
            expected_revision,
            expected_minute,
            actor,
            product,
            op,
        } => {
            ensure!(
                scope == guard && !request_id.starts_with("policy150:"),
                "wrong save or reserved key"
            );
            let minute = s
                .seen
                .get(&request_id)
                .map_or(s.world.now.0, |old| old.minute);
            ensure!(expected_minute == minute, "stale clock");
            s.act(&tx, &request_id, expected_revision, actor, product, op)?
        }
        Request::Turn {
            scope,
            expected_revision,
            expected_minute,
        } => {
            ensure!(scope == guard, "wrong save");
            ensure!(s.world.now.0 == expected_minute, "stale clock");
            s.turn(&tx, expected_revision)?
        }
    };
    tx.commit()?;
    Ok(v)
}

pub(crate) fn scheduled_turn(tx: &Connection) -> Result<Option<Event>> {
    let mut s = Session::load(tx)?;
    let rev = s.revision;
    let v = s.turn(tx, rev)?;
    if v["accepted"] != true {
        return Ok(None);
    }
    let seq = v["seq"].as_i64().context("missing receipt sequence")?;
    let payload: String = tx.query_row("SELECT payload FROM events WHERE seq=?1", [seq], |r| {
        r.get(0)
    })?;
    Ok(Some(serde_json::from_str(&payload)?))
}

/// The ordinary save opener must also reject missing, conflicting or orphaned
/// receipts. Unmodified saves do not pay for a second replay.
pub(crate) fn validate_if_used(c: &Connection, seen: bool) -> Result<()> {
    if !seen && !has(c, "founding_150_data")? {
        return Ok(());
    }
    if c.is_autocommit() {
        let tx = c.unchecked_transaction()?;
        Session::load(&tx)?;
        tx.commit()?;
    } else {
        Session::load(c)?;
    }
    Ok(())
}
