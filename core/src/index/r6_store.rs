//! Narrow read-only bridge from the existing R6 journal. Do not make the
//! connection or raw event payload available to the index or its clients.
use super::Store;
use crate::world::PostRec;
use anyhow::{Result, ensure};
use std::collections::BTreeMap;

impl Store {
    pub(crate) fn index108_current(&self, revision: u64, minute: i64) -> bool {
        let Ok(seq) = i64::try_from(revision) else {
            return false;
        };
        !self.in_tx.get() && self.conn.is_autocommit() && self.conn.query_row(
            "SELECT seq=?1 AND (SELECT MAX(seq) FROM events)=?1
              AND (SELECT value FROM meta WHERE key='now')=?2
              AND NOT EXISTS (SELECT 1 FROM meta WHERE key='studio' AND value='pending')
              AND NOT EXISTS (SELECT 1 FROM events WHERE kind IN ('social_v7','reaction_v7','boundary_v7'))
             FROM sqlite_sequence WHERE name='events'",
            (seq, minute.to_string()), |r| r.get(0)
        ).unwrap_or(false)
    }

    /// Read only confirmed post effects, not the intent or an action with
    /// zero effect. End as soon as the visible R6 window has been accounted
    /// for. The journal is ordered by seq, not by publication time.
    pub(crate) fn index108_sources(
        &self,
        posts: &[PostRec],
        minute: i64,
    ) -> Result<BTreeMap<u32, u64>> {
        let mut pending: BTreeMap<_, _> = posts
            .iter()
            .filter(|p| p.at.0 <= minute)
            .map(|p| (p.id, p))
            .collect();
        let mut result = BTreeMap::new();
        let mut stmt = self.conn.prepare(
            "SELECT e.seq, e.t, e.subject, json_extract(f.value, '$[1].id'),
                   json_extract(f.value, '$[1].topic'), json_extract(f.value, '$[1].text')
             FROM events e CROSS JOIN json_each(e.payload, '$.actions') a
                  CROSS JOIN json_each(a.value, '$.effects') f
             WHERE e.kind='action_resolved' AND e.t<=?1
               AND json_extract(a.value,'$.ok')=1
               AND json_extract(f.value,'$[1].type')='post'
               AND json_extract(f.value,'$[0]')=e.subject
               AND json_extract(e.payload,'$.id')=e.subject
             ORDER BY e.seq DESC",
        )?;
        let mut rows = stmt.query([minute])?;
        while !pending.is_empty() {
            let Some(r) = rows.next()? else {
                anyhow::bail!("missing committed post")
            };
            let id: u32 = r.get(3)?;
            let Some(post) = pending.remove(&id) else {
                continue;
            };
            ensure!(
                r.get::<_, i64>(1)? == post.at.0
                    && r.get::<_, u32>(2)? == post.author
                    && r.get_ref(4)?.as_str()? == post.topic
                    && r.get_ref(5)?.as_str()? == post.text,
                "post projection mismatch"
            );
            result.insert(id, u64::try_from(r.get::<_, i64>(0)?)?);
        }
        Ok(result)
    }
}
