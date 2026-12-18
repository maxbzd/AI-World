//! One SQLite file holds a whole world: events, the cache of every model call, and metadata.
//! Forking a world is copying the file.

use crate::events::Event;
use crate::time::SimTime;
use anyhow::{Context, Result, bail};
use rusqlite::{Connection, OptionalExtension, params};
use std::cell::{Cell, RefCell};
use std::collections::HashMap;
use std::path::Path;

struct LlmRow {
    kind: String,
    model: String,
    request: String,
    response: String,
}

pub struct Store {
    conn: Connection,
    consent167_open_version: i64,
    in_tx: Cell<bool>,
    /// Model answers received but not yet written. They are written at commit, and also after a
    /// rollback, so a failed run never loses answers that were already paid for.
    pending: RefCell<HashMap<String, LlmRow>>,
}

impl Store {
    pub fn create(path: &Path) -> Result<Store> {
        if path.exists() {
            bail!("{} already exists; choose another name or delete it", path.display());
        }
        if let Some(dir) = path.parent().filter(|d| !d.as_os_str().is_empty()) {
            std::fs::create_dir_all(dir).with_context(|| format!("creating {}", dir.display()))?;
        }
        let s = Self::connect(path)?;
        s.conn.execute_batch(
            "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
             CREATE TABLE events (
                 seq INTEGER PRIMARY KEY AUTOINCREMENT,
                 t INTEGER NOT NULL,
                 kind TEXT NOT NULL,
                 subject INTEGER,
                 payload TEXT NOT NULL);
             CREATE INDEX events_subject ON events(subject, seq);
             CREATE INDEX events_kind ON events(kind, seq);
             CREATE TABLE llm_calls (
                 key TEXT PRIMARY KEY,
                 kind TEXT NOT NULL,
                 model TEXT NOT NULL,
                 request TEXT NOT NULL,
                 response TEXT NOT NULL);",
        )?;
        Ok(s)
    }

    pub fn open(path: &Path) -> Result<Store> {
        if !path.exists() {
            bail!("{} does not exist; create a world first", path.display());
        }
        Self::connect(path)
    }

    fn connect(path: &Path) -> Result<Store> {
        let conn = Connection::open(path).with_context(|| format!("opening {}", path.display()))?;
        conn.execute_batch("PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;")?;
        let consent167_open_version = conn.query_row("PRAGMA data_version", [], |r| r.get(0))?;
        Ok(Store { conn, consent167_open_version, in_tx: Cell::new(false), pending: RefCell::new(HashMap::new()) })
    }

    pub fn begin(&self) -> Result<()> {
        if !self.in_tx.get() {
            self.conn.execute_batch("BEGIN")?;
            self.in_tx.set(true);
        }
        Ok(())
    }

    fn flush_llm(&self) -> Result<()> {
        for (key, r) in self.pending.borrow_mut().drain() {
            self.conn.execute(
                "INSERT OR REPLACE INTO llm_calls (key, kind, model, request, response) VALUES (?1, ?2, ?3, ?4, ?5)",
                params![key, r.kind, r.model, r.request, r.response],
            )?;
        }
        Ok(())
    }

    pub fn commit(&self) -> Result<()> {
        if self.in_tx.get() {
            self.flush_llm()?;
            self.conn.execute_batch("COMMIT")?;
            self.in_tx.set(false);
        } else if !self.pending.borrow().is_empty() {
            self.conn.execute_batch("BEGIN")?;
            self.flush_llm()?;
            self.conn.execute_batch("COMMIT")?;
        }
        Ok(())
    }

    pub fn rollback(&self) -> Result<()> {
        if self.in_tx.get() {
            self.conn.execute_batch("ROLLBACK")?;
            self.in_tx.set(false);
        }
        self.commit() // writes the pending model answers in their own transaction
    }

    pub fn append(&self, t: SimTime, ev: &Event) -> Result<i64> {
        self.conn.execute(
            "INSERT INTO events (t, kind, subject, payload) VALUES (?1, ?2, ?3, ?4)",
            params![t.0, ev.kind(), ev.subject(), serde_json::to_string(ev)?],
        )?;
        Ok(self.conn.last_insert_rowid())
    }

    /// A random edition identifier, NOT an access credential. Persist it in the
    /// one native event: replay does not draw a second identifier.
    pub(crate) fn consent167_stamp(&self)->Result<String>{
        Ok(self.conn.query_row("SELECT lower(hex(randomblob(16)))",[],|r|r.get(0))?)
    }

    /// Another SQLite connection may have revoked a publication after this
    /// simulator opened. Deny projections until reopen; never serve old RAM.
    pub fn consent167_fresh(&self) -> Result<bool> {
        let current:i64=self.conn.query_row("PRAGMA data_version",[],|r|r.get(0))?;
        Ok(current==self.consent167_open_version && self.meta_get("studio")?.as_deref()!=Some("pending"))
    }

    /// One atomic compare-and-append; no second event log or payment. A stale
    /// second process cannot write over a changed policy or clock.
    pub(crate) fn consent167_append(&self, t:SimTime, event:&Event, expected:u64)->Result<()> {
        anyhow::ensure!(matches!(event,Event::Consent167{..}), "wrong event");
        let tx=rusqlite::Transaction::new_unchecked(&self.conn,rusqlite::TransactionBehavior::Immediate)?;
        anyhow::ensure!(self.consent167_fresh()?,"world changed; reopen before retry");
        let n=tx.execute("INSERT INTO events(t,kind,subject,payload)
            SELECT ?1,'consent167',NULL,?2 WHERE
            (SELECT COUNT(*) FROM events WHERE kind='consent167')=?3 AND
            (SELECT value FROM meta WHERE key='now')=?4",
            params![t.0,serde_json::to_string(event)?,i64::try_from(expected)?,t.0.to_string()])?;
        anyhow::ensure!(n==1,"world changed; reopen before retry");
        tx.commit()?;
        Ok(())
    }

    /// Only used inside the initial roster transaction. Never rewrite a played save.
    pub(crate) fn replace_draft(&self, t: SimTime, roster: &[Event]) -> Result<()> {
        if !self.in_tx.get() || self.meta_get("studio")?.as_deref() != Some("pending") {
            bail!("Мир уже запущен");
        }
        let mut header = Vec::new();
        for (at, mut event) in self.load_events()? {
            match &mut event {
                Event::WorldCreated { residents, .. } => {
                    *residents = roster.iter().filter(|e| matches!(e, Event::Born { .. })).count() as u32;
                    header.push((at, event));
                }
                Event::Reseeded { .. } => header.push((at, event)),
                Event::Born { .. } | Event::Portrait { .. } if at == t => {}
                _ => bail!("Мир уже содержит игровые события"),
            }
        }
        if !matches!(header.first(), Some((_, Event::WorldCreated { .. }))) {
            bail!("Нет начальных данных мира");
        }
        self.conn.execute("DELETE FROM events", [])?;
        self.conn.execute("DELETE FROM sqlite_sequence WHERE name='events'", [])?;
        for (at, ev) in header { self.append(at, &ev)?; }
        for ev in roster { self.append(t, ev)?; }
        Ok(())
    }

    pub(crate) fn saved_replay(&self) -> Result<crate::replay::SavedReplay> {
        crate::replay::SavedReplay::read(&self.conn)
    }

    /// One ordered read snapshot. Borrow the SQLite text only until the next step;
    /// replay can drop each decoded event before reading the next one.
    pub(crate) fn visit_events(&self, mut visit: impl FnMut(i64, SimTime, Event) -> Result<()>) -> Result<()> {
        let mut st = self.conn.prepare("SELECT t, payload, seq, kind, subject FROM events ORDER BY seq")?;
        let mut rows = st.query([])?;
        while let Some(row) = rows.next()? {
            let t = SimTime(row.get(0)?);
            let payload = row.get_ref(1)?.as_str()?;
            let ev:Event=serde_json::from_str(payload).context("corrupt event payload")?;
            let consent_header=row.get_ref(3)?.as_str()?=="consent167";
            if consent_header || matches!(ev,Event::Consent167{..}) {
                anyhow::ensure!(consent_header && matches!(ev,Event::Consent167{..}) && row.get::<_,Option<i64>>(4)?.is_none(),"Protected record header mismatch");
            }
            visit(row.get(2)?, t, ev)?;
        }
        Ok(())
    }

    pub fn load_events(&self) -> Result<Vec<(SimTime, Event)>> {
        let mut out = Vec::new();
        self.visit_events(|_, t, event| {
            out.push((t, event));
            Ok(())
        })?;
        Ok(out)
    }

    /// Events about one resident (and the God events that touched them), oldest first. Reflections
    /// are left out unless asked for: they are the bulk of the log. `limit` keeps the newest.
    pub fn events_of(&self, id: u32, with_reflections: bool, limit: usize) -> Result<Vec<(SimTime, Event)>> {
        let mut st = self.conn.prepare(
            "SELECT t, payload FROM (SELECT seq, t, payload FROM events WHERE (subject = ?1 AND (?2 OR kind <> 'reflected') AND kind NOT IN ('payday','living_costs','consumption'))
                OR kind = 'god' ORDER BY seq DESC LIMIT ?3 * 4) ORDER BY seq",
        )?;
        let rows = st.query_map(params![id, with_reflections, limit as i64], |r| Ok((r.get::<_, i64>(0)?, r.get::<_, String>(1)?)))?;
        let mut out = Vec::new();
        for row in rows {
            let (t, payload) = row?;
            let ev: Event = serde_json::from_str(&payload).context("corrupt event payload")?;
            if let Event::God { targets, .. } = &ev {
                if !targets.contains(&id) {
                    continue;
                }
            }
            out.push((SimTime(t), ev));
        }
        let skip = out.len().saturating_sub(limit);
        Ok(out.split_off(skip))
    }

    /// All month-end price lists, oldest first.
    pub fn quotes(&self) -> Result<Vec<(SimTime, Vec<(u32, i64)>)>> {
        let mut st = self.conn.prepare("SELECT t, payload FROM events WHERE kind = 'quotes' ORDER BY seq")?;
        let rows = st.query_map([], |r| Ok((r.get::<_, i64>(0)?, r.get::<_, String>(1)?)))?;
        let mut out = Vec::new();
        for row in rows {
            let (t, payload) = row?;
            if let Event::Quotes { prices } = serde_json::from_str(&payload).context("corrupt event payload")? {
                out.push((SimTime(t), prices));
            }
        }
        Ok(out)
    }

    /// Events that make news: the newest `limit` of the kinds a newspaper cares about.
    pub fn news_events(&self, limit: usize) -> Result<Vec<(i64, SimTime, Event)>> {
        let mut st = self.conn.prepare(
            "SELECT seq, t, payload FROM (SELECT seq, t, payload FROM events WHERE
                kind IN ('case_decided','status_lost','died','business_closed','creator_income','god_never')
                OR (kind = 'action_resolved' AND (payload LIKE '%\"type\":\"found_business\"%' OR payload LIKE '%\"type\":\"stake\"%'
                    OR payload LIKE '%\"type\":\"move_city\"%' OR payload LIKE '%\"type\":\"employ\"%' OR payload LIKE '%\"type\":\"post\"%'
                    OR payload LIKE '%\"type\":\"float\"%' OR payload LIKE '%\"type\":\"couple\"%' OR payload LIKE '%\"type\":\"uncouple\"%'))
                OR (kind = 'born' AND payload NOT LIKE '%\"mother\":null%')
                OR kind = 'estate'
                OR (kind = 'work_monthly' AND payload NOT LIKE '%\"finished_quality\":null%')
                OR (kind = 'effects' AND payload LIKE '%\"type\":\"convict\"%')
                OR (kind = 'action_resolved' AND payload LIKE '%\"type\":\"convict\"%')
                OR (kind = 'health_monthly' AND (payload LIKE '%\"cancer\"%' OR payload LIKE '%\"heart_disease\"%'))
                OR (kind = 'effects' AND payload LIKE '%\"type\":\"uncouple\"%')
                ORDER BY seq DESC LIMIT ?1) ORDER BY seq",
        )?;
        let rows = st.query_map([limit as i64], |r| Ok((r.get::<_, i64>(0)?, r.get::<_, i64>(1)?, r.get::<_, String>(2)?)))?;
        let mut out = Vec::new();
        for row in rows {
            let (seq, t, payload) = row?;
            out.push((seq, SimTime(t), serde_json::from_str(&payload).context("corrupt event payload")?));
        }
        Ok(out)
    }

    pub fn event_counts(&self) -> Result<Vec<(String, i64)>> {
        let mut st = self.conn.prepare("SELECT kind, COUNT(*) FROM events GROUP BY kind ORDER BY COUNT(*) DESC")?;
        let rows = st.query_map([], |r| Ok((r.get(0)?, r.get(1)?)))?;
        Ok(rows.collect::<rusqlite::Result<Vec<_>>>()?)
    }

    pub fn meta_get(&self, key: &str) -> Result<Option<String>> {
        Ok(self.conn.query_row("SELECT value FROM meta WHERE key=?1", [key], |r| r.get(0)).optional()?)
    }

    pub fn meta_set(&self, key: &str, value: &str) -> Result<()> {
        self.conn.execute(
            "INSERT INTO meta (key, value) VALUES (?1, ?2) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            params![key, value],
        )?;
        Ok(())
    }

    /// Returns (request, response) of a cached model call.
    pub fn llm_get(&self, key: &str) -> Result<Option<(String, String)>> {
        Ok(self.llm_get_with_model(key)?.map(|(req,resp,_)|(req,resp)))
    }

    pub(crate) fn llm_get_with_model(&self,key:&str)->Result<Option<(String,String,String)>> {
        if let Some(r) = self.pending.borrow().get(key) {
            return Ok(Some((r.request.clone(), r.response.clone(), r.model.clone())));
        }
        Ok(self
            .conn
            .query_row("SELECT request, response, model FROM llm_calls WHERE key=?1", [key], |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)))
            .optional()?)
    }

    pub fn llm_put(&self, key: &str, kind: &str, model: &str, request: &str, response: &str) -> Result<()> {
        self.pending.borrow_mut().insert(
            key.to_string(),
            LlmRow { kind: kind.into(), model: model.into(), request: request.into(), response: response.into() },
        );
        Ok(())
    }

    pub fn llm_call_count(&self) -> Result<i64> {
        let stored: i64 = self.conn.query_row("SELECT COUNT(*) FROM llm_calls", [], |r| r.get(0))?;
        Ok(stored + self.pending.borrow().len() as i64)
    }

    /// Copy every cached model call from another world file (used to replay without calling models).
    pub fn import_llm_calls(&self, other: &Path) -> Result<()> {
        self.commit()?;
        self.conn.execute("ATTACH DATABASE ?1 AS src", [other.to_string_lossy().as_ref()])?;
        let r = self.conn.execute("INSERT OR IGNORE INTO llm_calls SELECT key, kind, model, request, response FROM src.llm_calls", []);
        self.conn.execute_batch("DETACH DATABASE src")?;
        r?;
        Ok(())
    }

    /// A consistent copy of the whole world in a new file: the fork primitive.
    pub fn fork_to(&self, out: &Path) -> Result<()> {
        if out.exists() {
            bail!("{} already exists", out.display());
        }
        self.commit()?;
        self.conn.execute("VACUUM INTO ?1", [out.to_string_lossy().as_ref()])?;
        Ok(())
    }
}
