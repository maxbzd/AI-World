//! Only for an exclusively owned, loaded R6 save. A revision is not a
//! capability; the caller must also resolve the current post and world.
use super::Store;

impl Store {
    pub fn localization_revision(&self, now: i64) -> Option<u64> {
        if self.in_tx.get() || !self.conn.is_autocommit() {
            return None;
        }
        // V7 may have closed accounts. Refuse the entire legacy adapter then;
        // filtering R6 rows by words, account names or topic cannot grant access.
        self.conn.query_row(
            "SELECT seq FROM sqlite_sequence WHERE name='events'
             AND seq BETWEEN 1 AND 9007199254740991
             AND seq=(SELECT MAX(seq) FROM events)
             AND (SELECT value FROM meta WHERE key='now')=?1
             AND NOT EXISTS (SELECT 1 FROM meta WHERE key='studio' AND value='pending')
             AND NOT EXISTS (SELECT 1 FROM events WHERE kind IN ('social_v7','reaction_v7','boundary_v7'))",
            [now.to_string()], |r| r.get::<_, i64>(0)).ok()?.try_into().ok()
    }
}
