//! Single existing SQLite journal, not a second ledger. Only a short receipt,
//! an R6 leisure session and, if requested, a *free* R6 turn are persisted.
//! A recovered receipt carries no question, forecast or formerly visible data.
use super::*;
use crate::{
    events::Event,
    life::{Change, Entry},
    model::Delta,
    rng::{fnv1a, mix},
    store::Store,
    time::SimTime,
};
use anyhow::{Context, bail};
use std::collections::BTreeSet;

const PREFIX: &str = "assistant138/v1:";
const ACTIVITY: &str = "assistant138";
const BAD: &str = "Повреждена запись помощника";
const STALE: &str = "Состояние изменилось: заново откройте карточку";

#[derive(Serialize, Deserialize, Clone, Copy, PartialEq)]
#[serde(rename_all = "snake_case")]
enum Action {
    Read,
    Declined,
    Queued,
    Cancelled,
}

impl Action {
    fn label(self) -> &'static str {
        match self {
            Self::Read => "Консультация прочитана",
            Self::Declined => "Житель отказался от совета",
            Self::Queued => "Выбор отложен до хода R6. Обучение не подтверждено",
            Self::Cancelled => "Ход отменён; время чтения не возвращено",
        }
    }
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Mark {
    request: u64,
    input: u64,
    action: Action,
    minutes: i64,
    check: u64,
}

fn fingerprint(value: impl Serialize) -> Result<u64> {
    Ok(fnv1a(&serde_json::to_vec(&value)?))
}

impl Mark {
    // Checks accidental corruption, not a signature against a malicious file owner.
    fn check(&self, actor: u32, seq: i64, t: SimTime, effects: &[(u32, Delta)]) -> Result<u64> {
        fingerprint((
            actor,
            seq,
            t,
            self.request,
            self.input,
            self.action,
            self.minutes,
            effects,
        ))
    }
    fn receipt(&self, actor: u32, event_seq: i64, revision: i64, replayed: bool) -> Receipt {
        Receipt {
            accepted: true,
            reason: self.action.label(),
            actor,
            request_id: self.request,
            event_seq,
            revision,
            cost_minutes: self.minutes,
            cost_minor: 0,
            replayed,
        }
    }
}

fn changes(
    actor: u32,
    t: SimTime,
    action: Action,
    reading: i64,
    queued: Option<Choice>,
) -> Vec<(u32, Delta)> {
    let mut out = Vec::new();
    if action != Action::Cancelled {
        let entry = Entry {
            at: t,
            activity: ACTIVITY.into(),
            subject: String::new(),
            note: "Локальный помощник · чтение".into(),
            change: 0.,
            minutes: reading,
        };
        out.push((
            actor,
            life::delta(Change::Session {
                entry,
                skill: None,
                strain: 0.,
                social: 0.,
            }),
        ));
    }
    if matches!(action, Action::Queued | Action::Cancelled) {
        out.push((actor, life::delta(Change::Turn { choice: queued })));
    }
    out
}

fn record(d: &Delta) -> Option<&Change> {
    if let Delta::Life { record } = d {
        Some(record)
    } else {
        None
    }
}

fn decode(
    w: &World,
    id: u32,
    seq: i64,
    t: SimTime,
    cause: &str,
    effects: &[(u32, Delta)],
) -> Result<Option<Mark>> {
    let Some(data) = cause.strip_prefix(PREFIX) else {
        ensure!(!cause.starts_with("assistant138/") && !effects.iter().any(|(_,d)|
            matches!(record(d),Some(Change::Session{entry,..}) if entry.activity==ACTIVITY)),BAD);
        return Ok(None);
    };
    let mark: Mark = serde_json::from_str(data).context(BAD)?;
    let r = w.residents.get(&id).context(BAD)?;
    ensure!(
        mark.request > 0 && !r.real && mark.check == mark.check(id, seq, t, effects)?,
        BAD
    );
    if mark.action == Action::Cancelled {
        ensure!(
            mark.minutes == 0 && w.paths.get(&id).is_some_and(|p| p.pending.is_some()),
            BAD
        );
    } else {
        ensure!(
            life::available(r, t) && matches!(mark.minutes, 5 | 8 | 10 | 12),
            BAD
        );
    }
    let queued = if mark.action == Action::Queued {
        let Some(Change::Turn { choice: Some(c) }) = effects.get(1).and_then(|(_, d)| record(d))
        else {
            bail!(BAD)
        };
        ensure!(
            matches!(c.activity.as_str(), "video" | "practice" | "book")
                && c.text.is_empty()
                && c.who == 0
                && c.validate(w, r, t).is_ok(),
            BAD
        );
        Some(c.clone())
    } else {
        None
    };
    ensure!(
        effects == changes(id, t, mark.action, mark.minutes, queued),
        BAD
    );
    Ok(Some(mark))
}

pub(crate) fn verify(
    w: &World,
    id: u32,
    seq: i64,
    t: SimTime,
    cause: &str,
    effects: &[(u32, Delta)],
) -> Result<()> {
    decode(w, id, seq, t, cause, effects).map(|_| ())
}

struct State {
    world: World,
    stamp: Snapshot,
    queued_seq: Option<i64>,
    occupied_until: i64,
    found: Option<(i64, Mark)>,
}

fn file_identity(db: &Path) -> Result<u64> {
    let path = db.canonicalize()?;
    let metadata = path.metadata()?;
    #[cfg(unix)]
    let identity = {
        use std::os::unix::fs::MetadataExt;
        (metadata.dev(), metadata.ino())
    };
    #[cfg(not(unix))]
    let identity = metadata.created()?;
    fingerprint((path.as_os_str().as_encoded_bytes(), identity))
}

fn load(
    store: &Store,
    identity: u64,
    pack: &Pack,
    actor: u32,
    request: Option<u64>,
) -> Result<State> {
    ensure!(
        store.meta_get("studio")?.as_deref() != Some("pending"),
        "Сначала запустите мир"
    );
    let mut check = store.saved_replay()?;
    let mut world = World::default();
    let mut revision = 0;
    let mut header = 0;
    let mut digest = 0;
    let mut requests = BTreeSet::new();
    let mut found = None;
    let mut queued_seq = None;
    let mut occupied_until = 0;
    store.visit_events(|seq, t, e| {
        if let Event::WorldCreated { pack_hash, .. } = &e {
            ensure!(*pack_hash == pack.hash, "Неверный пакет мира");
            header = fingerprint(&e)?;
        }
        if let Event::Effects { id, cause, effects } = &e {
            if effects.iter().any(|(who, d)| {
                *who == actor
                    && matches!(record(d), Some(Change::Turn { .. } | Change::Played { .. }))
            }) {
                queued_seq = None;
            }
            if let Some(mark) = decode(&world, *id, seq, t, cause, effects)? {
                ensure!(requests.insert((*id, mark.request)), BAD);
                if *id == actor {
                    if mark.action == Action::Queued {
                        queued_seq = Some(seq);
                    }
                    if Some(mark.request) == request {
                        found = Some((seq, mark));
                    }
                }
            }
        }
        if let Event::ActionResolved { id, actions, .. } = &e {
            if *id == actor {
                let end = actions
                    .iter()
                    .fold(t.0, |end, a| end.saturating_add(a.minutes.max(0)));
                occupied_until = occupied_until.max(end);
            }
            // R6 can already have folded future-dated action effects into a save.
            // Do not extract a personal forecast from such a snapshot.
            if *id == actor
                || actions
                    .iter()
                    .any(|a| a.effects.iter().any(|(who, _)| *who == actor))
            {
                occupied_until = occupied_until.max(t.0);
            }
        }
        check.apply(&mut world, seq, t, &e)?;
        if world.paths.get(&actor).is_none_or(|p| p.pending.is_none()) {
            queued_seq = None;
        }
        revision = seq;
        digest = mix(digest, fingerprint((seq, t, &e))?);
        Ok(())
    })?;
    check.finish(&mut world)?;
    world.price_level = pack.inflation_at(world.now);
    let stamp = Snapshot {
        actor,
        quote: String::new(),
        world_id: format!("local-{:016x}", mix(identity, header)),
        revision,
        at_minute: world.now.0,
        fingerprint: format!("{digest:016x}"),
    };
    Ok(State {
        world,
        stamp,
        queued_seq,
        occupied_until,
        found,
    })
}

fn transaction<T>(
    db: &Path,
    pack: &Pack,
    actor: u32,
    request: Option<u64>,
    f: impl FnOnce(&Store, State) -> Result<T>,
) -> Result<T> {
    let identity = file_identity(db)?;
    let store = Store::open(db)?;
    store.begin()?;
    // Read, re-check and append in one SQLite snapshot. A competing writer
    // either sees the original receipt or gets a retryable SQLite conflict.
    let result = load(&store, identity, pack, actor, request).and_then(|s| f(&store, s));
    let result = result.and_then(|value| {
        ensure!(file_identity(db)? == identity, STALE);
        store.commit()?;
        Ok(value)
    });
    if result.is_err() {
        store.rollback()?;
    }
    result
}

fn quote(q: &Question) -> Result<String> {
    Ok(format!("{:016x}", fingerprint((lab::VERSION, q))?))
}

pub(super) fn preview(db: &Path, pack: &Pack, actor: u32, q: &Question) -> Result<Preview> {
    transaction(db, pack, actor, None, |_, s| {
        ensure!(
            s.occupied_until <= s.world.now.0,
            "Житель занят действием R6"
        );
        Ok(Preview {
            advice: answer(&s.world, actor, q)?,
            snapshot: Snapshot {
                quote: quote(q)?,
                ..s.stamp
            },
        })
    })
}

pub(super) fn intervene(db: &Path, pack: &Pack, c: &Command) -> Result<Receipt> {
    let actor = c.actor;
    transaction(db, pack, actor, Some(c.request_id), |store, mut s| {
        ensure!(
            s.stamp.world_id == c.expected.world_id && actor == c.expected.actor,
            STALE
        );
        s.stamp.quote = match &c.intent {
            Intent::Read { question }
            | Intent::Decline { question }
            | Intent::Queue { question } => quote(question)?,
            Intent::Cancel { .. } => c.expected.quote.clone(),
        };
        ensure!(s.stamp.quote == c.expected.quote, STALE);
        // Omit the file binding from the stored checksum so exact independent
        // replays of a synthetic world have identical journal rows.
        let input = fingerprint((
            actor,
            c.expected.revision,
            c.expected.at_minute,
            &c.expected.fingerprint,
            &c.intent,
        ))?;
        if let Some((seq, mark)) = s.found {
            ensure!(
                mark.input == input,
                "Этот request_id уже использован для другой команды"
            );
            return Ok(mark.receipt(actor, seq, s.stamp.revision, true));
        }
        ensure!(s.stamp == c.expected, STALE);
        let now = s.world.now;
        let (action, minutes, queued) = match &c.intent {
            Intent::Cancel { queued_seq } => {
                ensure!(
                    s.queued_seq == Some(*queued_seq),
                    "Ход уже исполнен, отменён или заменён"
                );
                (Action::Cancelled, 0, None)
            }
            Intent::Read { question }
            | Intent::Decline { question }
            | Intent::Queue { question } => {
                ensure!(s.occupied_until <= now.0, "Житель занят действием R6");
                let advice = answer(&s.world, actor, question)?;
                if let Some(reason) = advice.cannot_read {
                    bail!(reason);
                }
                let minutes = advice.reading_minutes;
                match &c.intent {
                    Intent::Queue { .. } => {
                        if let Some(reason) = advice.cannot_queue {
                            bail!(reason);
                        }
                        let selected = choice(
                            advice.recommendation.as_deref().context(BAD)?,
                            &question.subject,
                        );
                        selected
                            .validate(&s.world, &s.world.residents[&actor], now)
                            .map_err(anyhow::Error::msg)?;
                        (Action::Queued, minutes, Some(selected))
                    }
                    Intent::Decline { .. } => (Action::Declined, minutes, None),
                    _ => (Action::Read, minutes, None),
                }
            }
        };
        let seq = s.stamp.revision.checked_add(1).context(BAD)?;
        let effects = changes(actor, now, action, minutes, queued);
        let mut mark = Mark {
            request: c.request_id,
            input,
            action,
            minutes,
            check: 0,
        };
        mark.check = mark.check(actor, seq, now, &effects)?;
        let cause = format!("{PREFIX}{}", serde_json::to_string(&mark)?);
        verify(&s.world, actor, seq, now, &cause, &effects)?;
        let actual = store.append(
            now,
            &Event::Effects {
                id: actor,
                cause,
                effects,
            },
        )?;
        ensure!(actual == seq, STALE);
        Ok(mark.receipt(actor, seq, seq, false))
    })
}
