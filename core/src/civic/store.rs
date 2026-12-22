// This method lives in the store module, alongside the one world connection.
impl Store {
    pub(crate) fn civic_data_version(&self) -> Result<i64> {
        Ok(self
            .conn
            .query_row("PRAGMA data_version", [], |r| r.get(0))?)
    }
    pub(crate) fn civic_check_index(&self) -> Result<()> {
        let mismatch:bool=self.conn.query_row("SELECT EXISTS(SELECT 1 FROM events WHERE (kind='civic' OR json_extract(payload,'$.type')='civic') AND (kind != 'civic' OR subject IS NOT NULL OR json_extract(payload,'$.type') IS NOT 'civic'))",[],|r|r.get(0))?;
        if mismatch {
            bail!("Повреждён индекс городского портала");
        }
        Ok(())
    }
    pub fn civic_head(&self) -> Result<i64> {
        Ok(self
            .conn
            .query_row("SELECT COALESCE(MAX(seq),0) FROM events", [], |r| r.get(0))?)
    }
    pub(crate) fn civic_append(&self, head: i64, t: SimTime, ev: &Event) -> Result<()> {
        if self.in_tx.get() {
            bail!("Дождитесь завершения операции мира");
        }
        let n=self.conn.execute("INSERT INTO events (seq,t,kind,subject,payload) SELECT ?1+1,?2,'civic',NULL,?3 WHERE (SELECT COALESCE(MAX(seq),0) FROM events)=?1",
            params![head,t.0,serde_json::to_string(ev)?])?;
        if n != 1 {
            bail!("Журнал изменился до записи");
        }
        Ok(())
    }
}
