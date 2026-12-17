use super::*;
use crate::rng::{fnv1a, mix};
use rusqlite::{Connection, Transaction, TransactionBehavior};
use std::path::Path;

/// A local save handle, not a public ID. Recompute on every write to reject a
/// stale open window, a same-seed fork and a replaced save at the same path.
/// Systems without stable file creation time fail closed instead of trusting the seed.
pub(crate) fn file_key(path: &Path) -> Option<u64> {
    let path = path.canonicalize().ok()?;
    let meta = path.metadata().ok()?;
    let birth = meta
        .created()
        .ok()?
        .duration_since(std::time::UNIX_EPOCH)
        .ok()?;
    let key = mix(
        fnv1a(path.as_os_str().as_encoded_bytes()),
        birth.as_nanos() as u64,
    );
    #[cfg(unix)]
    let key = {
        use std::os::unix::fs::MetadataExt;
        mix(key, mix(meta.dev(), meta.ino()))
    };
    Some(key)
}

#[derive(Debug, Serialize)]
pub struct Receipt {
    pub accepted: bool,
    pub reason: &'static str,
    pub event_refs: [i64; 1],
    pub revision: i64,
    pub cost_minutes: i64,
    pub amount_minor: i64,
    pub fee_minor: i64,
}

fn receipt(c: &Command, seq: i64, revision: i64, retry: bool) -> Receipt {
    let booked = if let Action::Book { quote, .. } = &c.action {
        quote.arrival - quote.start
    } else {
        0
    };
    Receipt {
        accepted: true,
        reason: if retry {
            "already_recorded"
        } else {
            "recorded"
        },
        event_refs: [seq],
        revision,
        cost_minutes: booked,
        amount_minor: 0,
        fee_minor: 0,
    }
}

fn cursor(db: &Connection) -> Result<(i64, i64)> {
    let (revision,watermark,clock):(i64,i64,String)=db.query_row(
       "SELECT (SELECT MAX(seq) FROM events),seq,value FROM sqlite_sequence,meta WHERE name='events' AND key='now'",[],
       |r|Ok((r.get(0)?,r.get(1)?,r.get(2)?)))?;
    ensure!(watermark == revision, "Оборван журнал");
    Ok((revision, clock.parse()?))
}

impl Sim {
    /// Bounded owner view. Receipts resolve to the original booking, not an
    /// inferred success based on today's balance.
    pub fn ride_arrivals(&self) -> Result<Vec<(i64, SimTime, Arrival)>> {
        let stamp = self.ride_stamp()?;
        let mut st=self.store.ride_db().prepare("SELECT seq,t,payload FROM events WHERE kind='ride_v1' AND seq<=?1 AND json_extract(payload,'$.entry.kind')='arrival' ORDER BY seq DESC LIMIT 20")?;
        let mut rows = st.query([stamp.expected_revision])?;
        let mut receipts = Vec::new();
        while let Some(row) = rows.next()? {
            let event: Event = serde_json::from_str(row.get_ref(2)?.as_str()?)?;
            if let Event::RideV1 { entry } = event
                && let Entry::Arrival { result } = *entry
            {
                receipts.push((row.get(0)?, SimTime(row.get(1)?), result));
            }
        }
        Ok(receipts)
    }

    pub fn ride_stamp(&self) -> Result<Stamp> {
        let db = self.store.ride_db();
        let opened = self.store.ride_key.context("Нет устойчивого ключа файла")?;
        let current = db.path().and_then(|s| file_key(Path::new(s)));
        ensure!(current == Some(opened), "Файл мира заменён");
        let (seq, now) = cursor(db)?;
        ensure!(
            (seq, now) == (self.world.rides.revision, self.world.now.0),
            "Мир изменился. Откройте заново"
        );
        ensure!(
            self.store.meta_get("studio")?.as_deref() != Some("pending"),
            "Студия ещё не завершена"
        );
        Ok(Stamp {
            world_id: format!("{:016x}", mix(opened, self.world.seed)),
            expected_revision: seq,
            now_minute: now,
        })
    }

    /// Prevent a stale simulator from advancing over a concurrent ride, even
    /// if it originally loaded the world before anyone enabled this lab.
    pub(crate) fn guard_rides(&self) -> Result<()> {
        let db = self.store.ride_db();
        if self.world.rides.seen.is_empty() {
            let changed: bool = db.query_row(
                "SELECT EXISTS(SELECT 1 FROM events WHERE kind='ride_v1' AND seq>?)",
                [self.world.rides.revision],
                |r| r.get(0),
            )?;
            ensure!(!changed, "Обновите мир после изменения поездок");
        } else {
            ensure!(
                cursor(db)? == (self.world.rides.revision, self.world.now.0),
                "Обновите мир после изменения календаря"
            );
        }
        Ok(())
    }

    /// Owner interventions only. A retry acknowledges the original command,
    /// never a second booking or a guarantee that the booking is still live.
    pub fn ride_confirm(&mut self, owner_actor: u32, c: Command) -> Result<Receipt> {
        ensure!(
            std::env::var("AIWORLD_RIDES").as_deref() == Ok("1"),
            "Поездки выключены"
        );
        ensure!(owner_actor == c.actor, "Выбран другой участник");
        let db = self.store.ride_db();
        ensure!(db.is_autocommit(), "Мир занят");
        let tx = Transaction::new_unchecked(db, TransactionBehavior::Immediate)?;
        let stamp = self.ride_stamp()?;
        ensure!(c.stamp.world_id == stamp.world_id, "Открыт другой мир");
        if let Some(&seq) = self.world.rides.seen.get(&key(&c)) {
            let stored: String =
                tx.query_row("SELECT payload FROM events WHERE seq=?", [seq], |r| {
                    r.get(0)
                })?;
            let ev: Event = serde_json::from_str(&stored)?;
            ensure!(
                matches!(ev,Event::RideV1{entry} if matches!(entry.as_ref(), Entry::Request{command} if command==&c)),
                "Запрос с этим ключом уже существует"
            );
            return Ok(receipt(&c, seq, stamp.expected_revision, true));
        }
        ensure!(
            c.stamp == stamp,
            "Устаревший ответ. Получите условия заново"
        );
        let seq = stamp.expected_revision + 1;
        let t = self.world.now;
        let row = Entry::Request { command: c.clone() };
        validate(&self.world, Some(&self.pack), t, seq, &row)?;
        let ev = Event::RideV1 {
            entry: Box::new(row),
        };
        ensure!(self.store.append(t, &ev)? == seq, "Неверный номер записи");
        tx.commit()?;
        self.world.apply(t, &ev);
        self.stats.events += 1;
        if let Action::Book { quote, .. } = &c.action {
            self.schedule_ride(seq, SimTime(quote.arrival));
        }
        Ok(receipt(&c, seq, seq, false))
    }
}
