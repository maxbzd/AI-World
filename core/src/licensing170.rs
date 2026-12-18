//! Author-owned fictional licences. The sole accounting source is the native R6 journal;
//! no extra currency or scheduler. Clients never submit amounts, ticks or payees for a use/refund.
use crate::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    sim::Sim,
    time::SimTime,
    world::World,
};
use anyhow::{Context, Result, bail, ensure};
use rusqlite::{Connection, OpenFlags, OptionalExtension, TransactionBehavior, params};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

#[derive(Clone, Copy, Debug, Serialize, Deserialize, Eq, PartialEq, Ord, PartialOrd)]
#[serde(rename_all = "snake_case")]
pub enum Right {
    Show,
    Translate,
    Adapt,
    Distribute,
}
#[derive(Clone, Copy, Debug, Serialize, Deserialize, Eq, PartialEq, Ord, PartialOrd)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum Account {
    Resident(u32),
    Company(u32),
}
#[derive(Clone, Debug, Serialize, Deserialize, Eq, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Service {
    pub operator: u32,
    pub key: String,
}
#[derive(Clone, Debug, Serialize, Deserialize, Eq, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Member {
    pub resident: u32,
    pub bp: u16,
}
#[derive(Clone, Debug, Serialize, Deserialize, Eq, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Publisher {
    pub account: Account,
    pub bp: u16,
}
/// Optional edition bound by its author to this licence. It never embeds the source text.
#[derive(Clone, Debug, Serialize, Deserialize, Eq, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Source {
    pub world: String,
    pub id: u32,
    pub version: u64,
    pub stamp: String,
}
#[derive(Clone, Debug, Serialize, Deserialize, Eq, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Grant {
    pub work: u32,
    pub service: Service,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source: Option<Source>,
    pub rights: Vec<Right>,
    pub start: i64,
    pub end: i64,
    pub price_minor: i64,
    pub author_bp: u16,
    pub team: Vec<Member>,
    pub publisher: Option<Publisher>,
}
#[derive(Clone, Debug, Serialize, Deserialize, Eq, PartialEq)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Op {
    Grant {
        terms: Grant,
    },
    Revoke {
        grant: i64,
    },
    Use {
        /// Stable service-side identity of ONE fictional usage, independent of a transport retry key.
        #[serde(default, skip_serializing_if = "Option::is_none")]
        usage: Option<String>,
        grant: i64,
        service: Service,
        right: Right,
    },
    Refund {
        sale: i64,
    },
}
#[derive(Clone, Debug, Serialize, Deserialize, Eq, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub world: String,
    pub key: String,
    pub expected: i64,
    pub minute: i64,
    pub op: Op,
}
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Amount {
    pub account: Account,
    pub minor: i64,
}
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Record {
    schema: u8,
    pub seq: i64,
    pub actor: u32,
    pub input: Request,
    pub transfers: Vec<Amount>,
    /// Number of units awarded after exact integer floors, not a fee.
    pub rounding: u8,
    checksum: u64,
}
#[derive(Clone, Debug, Default)]
pub struct Book {
    seal: u64,
    modern: bool,
    nonce: Option<String>,
    rows: BTreeMap<i64, Record>,
    keys: BTreeMap<(u32, String), i64>,
    usages: BTreeSet<(u32, String, String)>,
    revoked: BTreeSet<i64>,
    refunded: BTreeSet<i64>,
}
impl Book {
    fn row(&self, id: i64) -> Result<&Record> {
        self.rows.get(&id).context("unknown record")
    }
    pub fn grant(&self, id: i64) -> Result<(u32, &Grant)> {
        let r = self.row(id)?;
        if let Op::Grant { terms } = &r.input.op {
            Ok((r.actor, terms))
        } else {
            bail!("not a grant")
        }
    }
    fn next_seal(&self, r: &Record) -> u64 {
        self.seal.rotate_left(13).wrapping_mul(0x100000001b3) ^ r.checksum
    }
    fn insert(&mut self, r: &Record) {
        self.seal = self.next_seal(r);
        self.modern |= r.schema >= 2;
        self.nonce.get_or_insert_with(|| {
            r.input
                .world
                .split_once('-')
                .expect("validated file scope")
                .0
                .to_owned()
        });
        if let Op::Use { usage, service, .. } = &r.input.op {
            self.usages.insert((
                r.actor,
                service.key.clone(),
                usage.as_ref().unwrap_or(&r.input.key).clone(),
            ));
        }
        match r.input.op {
            Op::Revoke { grant } => {
                self.revoked.insert(grant);
            }
            Op::Refund { sale } => {
                self.refunded.insert(sale);
            }
            _ => {}
        }
        self.keys.insert((r.actor, r.input.key.clone()), r.seq);
        self.rows.insert(r.seq, r.clone());
    }
}
fn key(s: &str) -> bool {
    (1..=64).contains(&s.len())
        && s.bytes()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'-' | b'_'))
}
fn person(w: &World, id: u32) -> Result<&crate::world::Resident> {
    w.residents
        .get(&id)
        .filter(|r| r.alive && !r.real)
        .context("unknown or ineligible fictional resident")
}
fn title(w: &World, author: u32, id: u32, now: i64) -> Result<&str> {
    w.residents
        .get(&author)
        .filter(|r| !r.real)
        .and_then(|r| {
            r.works
                .iter()
                .find(|x| x.id == id && x.published.is_some_and(|t| t.0 <= now))
        })
        .map(|x| x.title.as_str())
        .context("no such published original by this author")
}
fn balance(w: &World, a: Account) -> Result<i64> {
    match a {
        Account::Resident(id) => Ok(w
            .residents
            .get(&id)
            .filter(|r| !r.real)
            .context("missing fictional beneficiary")?
            .cash_minor),
        Account::Company(id) => Ok(w.businesses.get(&id).context("missing company")?.cash_minor),
    }
}
fn interests(g: &Grant, author: u32) -> Result<Vec<(Account, u16)>> {
    ensure!(g.team.len() <= 16, "too many beneficiaries");
    let mut rows = vec![(Account::Resident(author), g.author_bp)];
    let mut prior = 0;
    for m in &g.team {
        ensure!(
            m.resident > prior,
            "team must have stable ascending unique IDs"
        );
        prior = m.resident;
        rows.push((Account::Resident(m.resident), m.bp));
    }
    if let Some(p) = &g.publisher {
        rows.push((p.account, p.bp));
    }
    let accts: BTreeSet<_> = rows.iter().map(|r| r.0).collect();
    ensure!(
        accts.len() == rows.len() && !accts.contains(&Account::Resident(g.service.operator)),
        "duplicate wallets or self-payment"
    );
    ensure!(
        rows.iter().all(|r| r.1 > 0) && rows.iter().map(|r| u32::from(r.1)).sum::<u32>() == 10_000,
        "shares must total 10000 bp"
    );
    Ok(rows)
}
/// Largest remainder, using immutable role order as the tie-break: author, sorted team, publisher.
pub fn split(price: i64, shares: &[(Account, u16)]) -> Result<(Vec<Amount>, u8)> {
    ensure!(
        (0..=1_000_000_000_000).contains(&price)
            && !shares.is_empty()
            && shares.len() <= 18
            && shares.iter().all(|x| x.1 > 0)
            && shares.iter().map(|x| u32::from(x.1)).sum::<u32>() == 10_000,
        "invalid price or shares"
    );
    let nums: Vec<_> = shares
        .iter()
        .map(|x| i128::from(price) * i128::from(x.1))
        .collect();
    let mut out: Vec<_> = shares
        .iter()
        .zip(&nums)
        .map(|(s, n)| Amount {
            account: s.0,
            minor: (n / 10_000) as i64,
        })
        .collect();
    let left = price - out.iter().map(|x| x.minor).sum::<i64>();
    let mut ord: Vec<_> = (0..out.len()).collect();
    ord.sort_by_key(|&i| (-(nums[i] % 10_000), i));
    for i in ord.into_iter().take(left as usize) {
        out[i].minor += 1;
    }
    Ok((out, left as u8))
}
fn permitted<'a>(
    w: &'a World,
    actor: u32,
    grant: i64,
    service: &Service,
    right: Right,
    now: SimTime,
) -> Result<&'a str> {
    person(w, actor)?;
    let (author, g) = w.licensing170.grant(grant)?;
    ensure!(
        g.service == *service
            && service.operator == actor
            && !w.licensing170.revoked.contains(&grant)
            && g.start <= now.0
            && now.0 < g.end
            && g.rights.contains(&right),
        "no active permission on this service"
    );
    title(w, author, g.work, now.0)
}
fn effects(w: &World, actor: u32, input: &Request, at: SimTime) -> Result<(Vec<Amount>, u8)> {
    person(w, actor)?;
    ensure!(
        key(&input.key) && key(&input.world) && input.minute == at.0 && input.expected > 0,
        "invalid command envelope"
    );
    let b = &w.licensing170;
    let (legs, round) = match &input.op {
        Op::Grant { terms: g } => {
            title(w, actor, g.work, at.0)?;
            if let Some(src) = &g.source {
                ensure!(
                    src.id > 0 && src.version > 0 && key(&src.world) && key(&src.stamp),
                    "invalid source edition"
                );
            }
            person(w, g.service.operator)?;
            ensure!(
                key(&g.service.key)
                    && g.start >= at.0
                    && g.start < g.end
                    && g.end <= SimTime::from_ymd(9999, 12, 31).0,
                "invalid service or term"
            );
            ensure!(
                !g.rights.is_empty()
                    && g.rights.len() <= 4
                    && g.rights.iter().copied().collect::<BTreeSet<_>>().len() == g.rights.len(),
                "invalid permissions"
            );
            let v = interests(g, actor)?;
            split(g.price_minor, &v)?;
            for (a, _) in v {
                match a {
                    Account::Resident(id) => {
                        person(w, id)?;
                    }
                    Account::Company(id) => {
                        let company = w
                            .businesses
                            .get(&id)
                            .filter(|x| x.open)
                            .context("unknown or closed publisher")?;
                        person(w, company.owner)?;
                    }
                }
            }
            // Do not allow two contradictory tariffs for the same original/surface/right/time.
            for (id, r) in &b.rows {
                if r.actor == actor && !b.revoked.contains(id) {
                    if let Op::Grant { terms: o } = &r.input.op {
                        ensure!(
                            !(g.service == o.service
                                && g.work == o.work
                                && g.start < o.end
                                && o.start < g.end
                                && g.rights.iter().any(|x| o.rights.contains(x))),
                            "overlapping permission"
                        );
                    }
                }
            }
            (vec![], 0)
        }
        Op::Revoke { grant } => {
            let (author, _) = b.grant(*grant)?;
            ensure!(
                author == actor && !b.revoked.contains(grant),
                "not the author or already revoked"
            );
            (vec![], 0)
        }
        Op::Use {
            grant,
            service,
            right,
            usage,
        } => {
            let usage = usage.as_ref().unwrap_or(&input.key);
            ensure!(
                key(usage)
                    && !b
                        .usages
                        .contains(&(actor, service.key.clone(), usage.clone())),
                "usage already recorded or invalid reference"
            );
            permitted(w, actor, *grant, service, *right, at)?;
            let (author, g) = b.grant(*grant)?;
            let shares = interests(g, author)?;
            for &(account, _) in &shares {
                match account {
                    Account::Resident(id) => {
                        person(w, id)?;
                    }
                    Account::Company(id) => {
                        ensure!(
                            w.businesses.get(&id).is_some_and(|c| c.open),
                            "publisher closed; issue new terms"
                        );
                    }
                }
            }
            let (mut legs, rem) = split(g.price_minor, &shares)?;
            legs.insert(
                0,
                Amount {
                    account: Account::Resident(actor),
                    minor: -g.price_minor,
                },
            );
            (legs, rem)
        }
        Op::Refund { sale } => {
            let s = b.row(*sale)?;
            ensure!(
                matches!(s.input.op, Op::Use { .. })
                    && s.actor == actor
                    && !b.refunded.contains(sale),
                "not your outstanding paid use"
            );
            (
                s.transfers
                    .iter()
                    .map(|x| Amount {
                        account: x.account,
                        minor: -x.minor,
                    })
                    .collect(),
                s.rounding,
            )
        }
    };
    for x in &legs {
        let old = balance(w, x.account)?;
        let next = old.checked_add(x.minor).context("wallet overflow")?;
        ensure!(
            x.minor >= 0 || next >= 0,
            "insufficient original wallet; no partial transfer"
        )
    }
    Ok((legs, round))
}
fn checksum(r: &Record) -> Result<u64> {
    let bytes =
        serde_json::to_vec(&(r.schema, r.seq, r.actor, &r.input, &r.transfers, r.rounding))?;
    Ok(bytes.into_iter().fold(0xcbf29ce484222325u64, |v, b| {
        (v ^ u64::from(b)).wrapping_mul(0x100000001b3)
    }))
}
fn record(
    w: &World,
    seq: i64,
    actor: u32,
    input: Request,
    at: SimTime,
    version: u8,
) -> Result<Record> {
    ensure!(
        matches!(version, 1 | 2) && !(version == 1 && w.licensing170.modern),
        "invalid historical licensing version"
    );
    if let Op::Use { usage, .. } = &input.op {
        ensure!(
            version == 1 || usage.is_some(),
            "missing stable usage reference"
        );
    }
    ensure!(
        input.expected.checked_add(1) == Some(seq)
            && !w
                .licensing170
                .keys
                .contains_key(&(actor, input.key.clone())),
        "stale or duplicate request"
    );
    let (nonce, file) = input.world.split_once('-').context("invalid file scope")?;
    ensure!(
        nonce.len() == 32
            && file.len() == 16
            && nonce
                .bytes()
                .chain(file.bytes())
                .all(|b| b.is_ascii_hexdigit())
            && w.licensing170.nonce.as_deref().is_none_or(|n| n == nonce),
        "changed world identity"
    );
    let (transfers, rounding) = effects(w, actor, &input, at)?;
    let mut r = Record {
        schema: version,
        seq,
        actor,
        input,
        transfers,
        rounding,
        checksum: 0,
    };
    r.checksum = checksum(&r)?;
    Ok(r)
}
pub(crate) fn replay(w: &World, seq: i64, at: SimTime, r: &Record) -> Result<()> {
    ensure!(
        record(w, seq, r.actor, r.input.clone(), at, r.schema)? == *r,
        "invalid licensing receipt or altered payment"
    );
    Ok(())
}
pub(crate) fn verify(w: &World, store: &crate::store::Store) -> Result<()> {
    let b = &w.licensing170;
    let expected = (!b.rows.is_empty()).then(|| format!("{:016x}", b.seal));
    let stored = store.meta_get("licensing170-seal")?;
    // Original unmerged v1 wrote per-receipt checks but no rolling witness.
    // Reopen those copies without rewriting history; the first v2 command seals the whole prefix.
    ensure!(
        expected == stored || (!b.modern && !b.rows.is_empty() && stored.is_none()),
        "royalty history missing or replaced"
    );
    if let Some(n) = b.nonce.as_deref() {
        ensure!(
            Some(n) == store.meta_get("licensing170-instance")?.as_deref(),
            "licence belongs to another world"
        );
    }
    Ok(())
}
pub(crate) fn fold(w: &mut World, at: SimTime, r: &Record) {
    // World::apply is public and is also used with loose events. Never mutate a wallet
    // (or panic on a missing target) merely because a caller bypassed saved replay.
    if replay(w, r.seq, at, r).is_err() {
        return;
    }

    for x in &r.transfers {
        match x.account {
            Account::Resident(id) => {
                let person = w.residents.get_mut(&id).expect("validated resident");
                person.cash_minor += x.minor;
                person.life.peak_cash = person.life.peak_cash.max(person.cash_minor);
            }
            Account::Company(id) => {
                w.businesses
                    .get_mut(&id)
                    .expect("validated publisher")
                    .cash_minor += x.minor
            }
        }
    }
    w.licensing170.insert(r);
}
#[derive(Clone, Debug, Deserialize)]
#[serde(tag = "mode", rename_all = "snake_case", deny_unknown_fields)]
pub enum Mode {
    Init,
    Desk,
    Statement {
        world: String,
        after: i64,
        limit: usize,
    },
    View {
        world: String,
        grant: i64,
        service: Service,
        right: Right,
    },
    Submit {
        request: Request,
    },
}
/// Local, trusted owner intervention; actor is selected by the host, not parsed from a command body.
/// BEGIN IMMEDIATE prevents two independent CLI processes validating the same balance/revision.
pub fn local(db: &Path, pack: &Path, actor: u32, mode: Mode, enable: bool) -> Result<Value> {
    local_with_source(db, pack, actor, mode, enable, |_, _, _, _, _| false)
}
/// For an integration host with a pinned edition resolver. Called inside the writer transaction
/// on the exact R6 snapshot, never on a caller-supplied boolean. The standalone CLI denies linked
/// grants: one cannot turn a licence into consent or read through a missing source module.
pub fn local_with_source<F>(
    db: &Path,
    pack: &Path,
    actor: u32,
    mode: Mode,
    enable: bool,
    source: F,
) -> Result<Value>
where
    F: Fn(&World, u32, u32, &Source, Right) -> bool,
{
    ensure!(enable, "licensing is OFF; explicit owner --enable required");
    let p = db.canonicalize().context("select existing save")?;
    let mut conn = Connection::open_with_flags(&p, OpenFlags::SQLITE_OPEN_READ_WRITE)?;
    let tx = conn.transaction_with_behavior(TransactionBehavior::Immediate)?;
    let sim = Sim::open_saved(
        &p,
        Pack::load(pack)?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )?;
    ensure!(
        sim.store.meta_get("studio")?.as_deref() != Some("pending"),
        "finish the roster first"
    );
    let w = &sim.world;
    let me = person(w, actor)?;
    let mut nonce: Option<String> = tx
        .query_row(
            "select value from meta where key='licensing170-instance'",
            [],
            |r| r.get(0),
        )
        .optional()?;
    if nonce.is_none() && matches!(mode, Mode::Init) {
        tx.execute("insert into meta(key,value) values ('licensing170-instance',lower(hex(randomblob(16))))",[])?;
        nonce = Some(tx.query_row(
            "select value from meta where key='licensing170-instance'",
            [],
            |r| r.get(0),
        )?);
    }
    let nonce = nonce.context("initialise this copied world explicitly first")?;
    ensure!(
        nonce.len() == 32 && nonce.bytes().all(|b| b.is_ascii_hexdigit()),
        "invalid world identity"
    );
    // The local file location distinguishes a fork made by the stock copy primitive.
    // It is not an access secret. No path is stored in the journal.
    let file_id = p
        .as_os_str()
        .as_encoded_bytes()
        .iter()
        .fold(0xcbf29ce484222325u64, |n, &b| {
            (n ^ u64::from(b)).wrapping_mul(0x100000001b3)
        });
    let scope = format!("{nonce}-{file_id:016x}");
    let revision: i64 = tx.query_row("select max(seq) from events", [], |r| r.get(0))?;
    let result = match mode {
        Mode::Init | Mode::Desk => {
            json!({"world":scope,"revision":revision,"minute":w.now.0,"actor":actor,"balance_minor":me.cash_minor,"currency":"UAH","works":me.works.iter().filter(|x|x.published.is_some_and(|t|t<=w.now)).map(|x|json!({"id":x.id,"title":x.title})).collect::<Vec<_>>(),
        "grants":w.licensing170.rows.values().filter_map(|r|if let Op::Grant{terms:g}=&r.input.op{(actor==r.actor||actor==g.service.operator).then(||{let mut terms=serde_json::to_value(g).expect("serializable terms");if actor!=r.actor{terms.as_object_mut().unwrap().remove("source");}json!({"id":r.seq,"author":r.actor,"terms":terms,"source_required":g.source.is_some(),"revoked":w.licensing170.revoked.contains(&r.seq)})})}else{None}).collect::<Vec<_>>() })
        }
        Mode::Statement {
            world,
            after,
            limit,
        } => {
            ensure!(
                world == scope && after >= 0 && (1..=100).contains(&limit),
                "wrong world or invalid page"
            );
            let mut entries = Vec::new();
            for (&seq, r) in w
                .licensing170
                .rows
                .range((std::ops::Bound::Excluded(after), std::ops::Bound::Unbounded))
            {
                let Some(leg) = r
                    .transfers
                    .iter()
                    .find(|x| x.account == Account::Resident(actor))
                else {
                    continue;
                };
                let (kind, grant, sale) = match r.input.op {
                    Op::Use { grant, .. } => ("usage", grant, seq),
                    Op::Refund { sale } => {
                        let Op::Use { grant, .. } = w.licensing170.row(sale)?.input.op else {
                            bail!("invalid refund source")
                        };
                        ("refund", grant, sale)
                    }
                    _ => continue,
                };
                entries.push(json!({"seq":seq,"minute":r.input.minute,"kind":kind,"grant":grant,"sale":sale,"delta_minor":leg.minor}));
                if entries.len() == limit + 1 {
                    break;
                }
            }
            let more = entries.len() > limit;
            entries.truncate(limit);
            json!({"world":scope,"actor":actor,"currency":"UAH","more":more,"entries":entries})
        }
        Mode::View {
            world,
            grant,
            service,
            right,
        } => {
            ensure!(world == scope, "wrong or replaced world");
            let good_source = w.licensing170.grant(grant).is_ok_and(|(a, g)| {
                g.source
                    .as_ref()
                    .is_none_or(|l| source(w, a, actor, l, right))
            });
            if !good_source {
                json!({"allowed":false})
            } else {
                match permitted(w, actor, grant, &service, right, w.now) {
                    Ok(title) => json!({"allowed":true,"title":title}),
                    Err(_) => json!({"allowed":false}),
                }
            }
        }
        Mode::Submit { request: q } => {
            ensure!(q.world == scope, "wrong or replaced world");
            if let Some(id) = w.licensing170.keys.get(&(actor, q.key.clone())) {
                let old = w.licensing170.row(*id)?;
                ensure!(old.input == q, "request key used for different command");
                json!({"duplicate":true,"receipt":old})
            } else {
                ensure!(
                    revision == q.expected && q.minute == w.now.0,
                    "stale world; reread desk"
                );
                match &q.op {
                    Op::Grant { terms: g } => {
                        if let Some(link) = &g.source {
                            ensure!(
                                g.rights.iter().all(|&right| source(
                                    w,
                                    actor,
                                    g.service.operator,
                                    link,
                                    right
                                )),
                                "source permission denied"
                            );
                        }
                    }
                    Op::Use { grant, right, .. } => {
                        let (a, g) = w.licensing170.grant(*grant)?;
                        if let Some(link) = &g.source {
                            ensure!(
                                source(w, a, actor, link, *right),
                                "source permission denied"
                            );
                        }
                    }
                    // Never require a revoked edition to refund money or revoke rights.
                    _ => {}
                }
                let seq = revision.checked_add(1).context("journal limit")?;
                let r = record(w, seq, actor, q, w.now, 2)?;
                let ev = Event::Licensing170 {
                    record: Box::new(r.clone()),
                };
                tx.execute(
                    "insert into events(t,kind,subject,payload) values(?1,?2,NULL,?3)",
                    params![w.now.0, ev.kind(), serde_json::to_string(&ev)?],
                )?;
                ensure!(tx.last_insert_rowid() == seq, "journal mismatch");
                tx.execute("insert into meta(key,value) values ('licensing170-seal',?1) on conflict(key) do update set value=excluded.value",[format!("{:016x}",w.licensing170.next_seal(&r))])?;
                json!({"duplicate":false,"receipt":r})
            }
        }
    };
    drop(sim);
    tx.commit()?;
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn account(i: u32) -> Account {
        Account::Resident(i)
    }
    #[test]
    fn every_minor_unit_is_conserved_even_at_split_limits() {
        for cents in [
            0,
            1,
            2,
            3,
            9,
            999,
            10_000,
            12_345,
            99_999_991,
            1_000_000_000_000,
        ] {
            for b1 in (1..9900).step_by(47) {
                let b2 = (10_000 - b1) / 3;
                let s = vec![
                    (account(8), b1),
                    (account(2), b2),
                    (Account::Company(8), 10_000 - b1 - b2),
                ];
                let (amounts, left) = split(cents, &s).unwrap();
                assert_eq!(cents, amounts.iter().map(|x| x.minor).sum::<i64>());
                assert_eq!(
                    amounts
                        .iter()
                        .zip(&s)
                        .filter(|(a, (_, bp))| i128::from(a.minor)
                            > i128::from(cents) * i128::from(*bp) / 10_000)
                        .count(),
                    usize::from(left)
                );
                for (x, (_, bp)) in amounts.iter().zip(s) {
                    let n = i128::from(cents) * i128::from(bp);
                    assert!((i128::from(x.minor) * 10_000 - n).abs() < 10_000);
                }
            }
        }
    }
    #[test]
    fn tied_remainders_use_stable_role_precedence_and_never_generate_currency() {
        let s = [
            (account(8), 2500),
            (account(2), 2500),
            (account(3), 2500),
            (Account::Company(2), 2500),
        ];
        let (a, r) = split(2, &s).unwrap();
        assert_eq!(r, 2);
        assert_eq!(a.iter().map(|x| x.minor).collect::<Vec<_>>(), [1, 1, 0, 0]);
        for price in [-1, 1_000_000_000_001, i64::MAX] {
            assert!(split(price, &s).is_err())
        }
        for shares in [&[][..], &[(account(1), 0)][..], &[(account(1), 9999)][..]] {
            assert!(split(1, shares).is_err())
        }
    }
}
