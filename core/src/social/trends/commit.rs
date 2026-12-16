//! Apply a validated public post once and index its receipt on replay.
use super::*;
use crate::{rng::Rng, sim::Sim};
use rusqlite::{Connection, OptionalExtension, Transaction, TransactionBehavior};

const MANIFEST: &str = "trends130.digest";

pub(crate) fn manifest(db: &Connection) -> Result<Option<u64>> {
    let value: Option<String> = db
        .query_row("SELECT value FROM meta WHERE key=?1", [MANIFEST], |r| {
            r.get(0)
        })
        .optional()?;
    Ok(value.map(|s| s.parse()).transpose()?)
}

fn current(db: &Connection, w: &World) -> Result<bool> {
    let (seq,water,now):(i64,i64,String) = db.query_row(
        "SELECT MAX(seq),(SELECT seq FROM sqlite_sequence WHERE name='events'),(SELECT value FROM meta WHERE key='now') FROM events",
        [],|r|Ok((r.get(0)?,r.get(1)?,r.get(2)?)))?;
    Ok(seq == w.trends.revision
        && water == seq
        && now.parse::<i64>()? == w.now.0
        && manifest(db)? == w.trends.fingerprint())
}

// Detect accidental mutation. Not a signature against a hostile save editor.
fn checksum(a: &ResolvedAction, r: &Request, read: i64) -> Result<u64> {
    let mut bare = a.clone();
    bare.trend = None;
    Ok(fnv1a(&serde_json::to_vec(&(1, r, read, bare))?))
}

pub(super) fn inspect(
    w: &World,
    seq: i64,
    at: SimTime,
    event: &Event,
) -> Result<Option<(Credit, PostId)>> {
    let Event::ActionResolved {
        id,
        intent,
        actions,
    } = event
    else {
        return Ok(None);
    };
    let Some(mark) = actions.iter().find_map(|a| a.trend.as_deref()) else {
        return Ok(None);
    };
    let r = &mark.request;
    ensure!(
        actions.len() == 1
            && intent == LABEL
            && mark.payload_version == 1
            && *id == r.actor
            && seq == w.trends.revision + 1
            && at.0 >= 0
            && at <= SimTime::from_ymd(9999, 12, 31),
        "Неверная запись тренда №{seq}"
    );
    let root = w
        .trends
        .validate(w, at, r, mark.read_minutes, None)
        .map_err(|why| anyhow::anyhow!("Отклонена запись №{seq}: {why:?}"))?;
    let a = &actions[0];
    let Primitive::Post { text, topic } = &a.primitive else {
        anyhow::bail!("Ожидался пост №{seq}")
    };
    let [
        (
            who,
            Delta::Post {
                id: post,
                text: body,
                topic: title,
                new_followers,
                likes,
                comments,
            },
        ),
        (
            m,
            Delta::Stat {
                stat: Stat::Mood, ..
            },
        ),
        (learner, skill),
    ] = a.effects.as_slice()
    else {
        anyhow::bail!("Неверные последствия публикации №{seq}")
    };
    let minutes = 15 + text.chars().count() as i64 / 12;
    let author = &w.residents[id];
    ensure!(
        a.ok && a.price.is_none()
            && a.follow_origin.is_none()
            && *post == w.next_post_id()
            && [who, m, learner].iter().all(|person| *person == id)
            && body == text
            && title == topic
            && content(body, 500)
            && content(title, 40)
            && minutes + mark.read_minutes == a.minutes
            && author.followers.checked_add(*new_followers).is_some()
            && author
                .life
                .likes_received
                .checked_add(*likes as u64)
                .is_some()
            && author
                .life
                .comments_received
                .checked_add(*comments as u64)
                .is_some()
            && author.life.posts.checked_add(1).is_some()
            && *skill == life::experience(w, author, at, "writing", "experience", minutes)
            && checksum(a, r, mark.read_minutes)? == mark.checksum,
        "Повреждена публикация №{seq}"
    );
    Ok(Some((
        Credit {
            target: Reference {
                world_id: r.world_id.clone(),
                post_id: *post,
                version: 1,
                source_seq: seq,
                at_minute: at.0,
                author: *id,
                channel: r.channel.clone(),
            },
            title: title.clone(),
            origin: r.origin.clone(),
            cost_minutes: a.minutes,
            read_minutes: mark.read_minutes,
        },
        root.unwrap_or(*post),
    )))
}

// The only already-paid format accepted is #112 v1. Resolve only metadata
// of this actor's specific receipt in this store. No post, mail or opinion
// text crosses this boundary. #112 validates its event when restoring.
fn completed(db: &Connection, r: &Request) -> Result<bool> {
    let Some(seq) = r.read_event else {
        return Ok(true);
    };
    let Some(p) = r.origin.parent() else {
        return Ok(false);
    };
    Ok(db.query_row(
        "SELECT EXISTS(
          SELECT 1 FROM events
          WHERE seq=?1 AND kind='effects' AND subject=?2 AND t>=?3 AND t+2<=?4 AND t+1440>?4
            AND json_extract(payload,'$.id')=?2
            AND json_array_length(payload,'$.effects')=1
            AND json_extract(payload,'$.effects[0][0]')=?2
            AND json_extract(payload,'$.effects[0][1].type')='source_receipt'
            AND json_extract(payload,'$.effects[0][1].record.payload_version')=1
            AND json_extract(payload,'$.effects[0][1].record.command.actor')=?2
            AND json_extract(payload,'$.effects[0][1].record.command.world_id')=?5
            AND json_extract(payload,'$.effects[0][1].record.command.expected_minute')=t
            AND json_extract(payload,'$.effects[0][1].record.command.expected_revision')=seq-1
            AND json_extract(payload,'$.effects[0][1].record.command.payload.kind')='read'
            AND json_extract(payload,'$.effects[0][1].record.command.target.id')=?6
            AND json_extract(payload,'$.effects[0][1].record.command.target.version')=?7
            AND json_extract(payload,'$.effects[0][1].record.command.target.world_id')=?5
            AND json_extract(payload,'$.effects[0][1].record.command.target.kind')='post'
            AND json_extract(payload,'$.effects[0][1].record.command.target.source_seq')=?8
            AND json_extract(payload,'$.effects[0][1].record.command.target.author')=?9
            AND json_extract(payload,'$.effects[0][1].record.command.target.at_minute')=?3
            AND json_extract(payload,'$.effects[0][1].record.effect.cost_minutes')=2)",
        rusqlite::params![
            seq,
            r.actor,
            p.at_minute,
            r.expected_minute,
            r.world_id,
            p.post_id,
            p.version,
            p.source_seq,
            p.author
        ],
        |row| row.get(0),
    )?)
}

impl Sim {
    pub fn trend_view(&self, access: &Access<'_>, target: &Reference) -> Check<View> {
        if !current(self.store.trend_db(), &self.world).map_err(|_| Reason::Unavailable)? {
            return Err(Reason::Stale);
        }
        self.world.trends.view(self.world.now, target, access)
    }

    /// Explicit opt-in; do not call on feed render. A retry returns the
    /// original receipt, not new work. Cancellation before commit is a veto.
    pub fn publish_trend(&mut self, host: &Admission<'_>, c: Command) -> Result<Outcome> {
        self.publish_checked(host, c, |_| Ok(()))
    }

    pub(super) fn publish_checked(
        &mut self,
        host: &Admission<'_>,
        c: Command,
        before_commit: impl FnOnce(&Connection) -> Result<()>,
    ) -> Result<Outcome> {
        let w = &self.world;
        let r = &c.request;
        let reject = |reason| {
            Ok(Outcome {
                accepted: false,
                reason,
                revision: w.trends.revision,
                event_refs: vec![],
                target: None,
                cost_minutes: 0,
                amount_minor: 0,
            })
        };
        if host.actor != r.actor
            || host.view.active_world != r.world_id
            || !w.trends.scope(&r.world_id)
        {
            return reject(Reason::Denied);
        }
        if !content(&c.title, 40) || !content(&c.text, 500) {
            return reject(Reason::Invalid);
        }
        let tx = Transaction::new_unchecked(self.store.trend_db(), TransactionBehavior::Immediate)?;
        if !current(&tx, w)? {
            return reject(Reason::Stale);
        }
        if let Some(id) = w.trends.requests.get(&r.request_id) {
            let credit = &w.trends.works[id];
            if credit.target.author != host.actor
                || w.trends
                    .path(&credit.target, w.now, Some(&host.view))
                    .is_err()
            {
                return reject(Reason::Denied);
            }
            let seq = credit.target.source_seq;
            let (t, kind, subject, payload): (i64, String, u32, String) = tx.query_row(
                "SELECT t,kind,subject,payload FROM events WHERE seq=?1",
                [seq],
                |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?, row.get(3)?)),
            )?;
            let e: Event = serde_json::from_str(&payload)?;
            ensure!(
                kind == e.kind()
                    && Some(subject) == e.subject()
                    && subject == host.actor
                    && credit.target.at_minute == t,
                "Повреждён индекс №{seq}"
            );
            let Event::ActionResolved {
                intent, actions, ..
            } = e
            else {
                anyhow::bail!("Нет публикации №{seq}")
            };
            let [a] = actions.as_slice() else {
                anyhow::bail!("Нет действия №{seq}")
            };
            let Some(m) = a.trend.as_deref() else {
                anyhow::bail!("Нет атрибуции №{seq}")
            };
            ensure!(
                intent == LABEL
                    && m.payload_version == 1
                    && m.checksum == checksum(a, &m.request, m.read_minutes)?,
                "Повреждён повтор №{seq}"
            );
            if &m.request != r
                || a.primitive
                    != (Primitive::Post {
                        text: c.text,
                        topic: c.title,
                    })
            {
                return reject(Reason::Conflict);
            }
            return Ok(credit.outcome());
        }
        if self.store.meta_get("studio")?.as_deref() == Some("pending") || !(host.approves)(&c) {
            return reject(Reason::Denied);
        }
        if let Err(reason) = w
            .trends
            .validate(w, w.now, r, host.read_minutes, Some(&host.view))
        {
            return reject(reason);
        }
        if !completed(&tx, r)? {
            return reject(Reason::Denied);
        }
        let who = r.actor;
        let author = &w.residents[&who];
        let mut rng = Rng::keyed(
            w.seed,
            &[who as u64, w.now.0 as u64, 0, fnv1a(LABEL.as_bytes())],
        );
        let mut a = ResolvedAction::new(Primitive::Post {
            text: c.text.clone(),
            topic: c.title.clone(),
        });
        // Same post judgement as R6, without building a resident's private view.
        crate::judge::resolve_post(
            &self.pack,
            w,
            author,
            w.now,
            &mut rng,
            w.next_post_id(),
            &c.text,
            &c.title,
            &mut a,
        );
        if !a.ok {
            return reject(Reason::Unavailable);
        }
        life::enrich(w, author, w.now, &mut a);
        a.minutes += host.read_minutes;
        let end = w.now.plus_minutes(a.minutes);
        if a.minutes > host.free_minutes
            || end > SimTime::from_ymd(9999, 12, 31)
            || w.paths
                .get(&who)
                .and_then(|p| p.booking.as_ref())
                .is_some_and(|b| b.when >= w.now && b.when < end)
        {
            return reject(Reason::Busy);
        }
        let hash = checksum(&a, r, host.read_minutes)?;
        a.trend = Some(Box::new(Receipt {
            payload_version: 1,
            request: c.request,
            read_minutes: host.read_minutes,
            checksum: hash,
        }));
        let event = Event::ActionResolved {
            id: who,
            intent: LABEL.into(),
            actions: vec![a],
        };
        let seq = w.trends.revision + 1;
        let Some((credit, _)) = inspect(w, seq, w.now, &event)? else {
            anyhow::bail!("Нужна атрибуция")
        };
        ensure!(
            self.store.append(w.now, &event)? == seq,
            "Сменилась ревизия"
        );
        self.store
            .meta_set(MANIFEST, &mix(w.trends.digest, hash).to_string())?;
        before_commit(&tx)?;
        tx.commit()?;
        self.world.apply(self.world.now, &event);
        self.stats.events += 1;
        Ok(credit.outcome())
    }
}
