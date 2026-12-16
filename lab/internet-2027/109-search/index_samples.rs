//! Test-only Source, never linked into Desktop. Compilation needs #108.
use aiworld_core::index::{
    Content, Head, Index, Key, Kind, Metadata, Source, Status, Target, Viewer, Visibility,
};
use serde_json::{Value, json};
use std::collections::BTreeMap;

const W: &str = "test-109";
const NOW: i64 = 180000;
const READER: Viewer = Viewer::Resident(91);
type Row = (u64, Kind, u64, String, String, String, i64);

struct Catalog {
    records: BTreeMap<Key, (Row, Metadata)>,
    revision: u64,
}
impl Source for Catalog {
    fn head(&self) -> Option<Head<'_>> {
        Some(Head {
            world_id: W,
            revision: self.revision,
            at_minute: NOW,
        })
    }
    fn keys(&self) -> Vec<Key> {
        self.records.keys().copied().collect()
    }
    fn find(&self, _: Viewer, k: Key) -> Option<Metadata> {
        Some(self.records.get(&k)?.1.clone())
    }
    fn open(&self, _: Viewer, t: &Target) -> Option<Content<'_>> {
        let (r, m) = self.records.get(&t.key())?;
        assert!(
            m.visibility == Visibility::Public && m.public_context && m.published_minute <= NOW
        );
        (&m.target == t).then(|| Content {
            target: t.clone(),
            title: &r.4,
            text: &r.5,
        })
    }
}

fn main() {
    let mut src = Catalog {
        records: BTreeMap::new(),
        revision: 1000,
    };
    let data = std::fs::read_to_string("lab/internet-2027/109-search/corpus.json").unwrap();
    let rows: Vec<Row> = serde_json::from_str(&data).unwrap();
    for r in rows {
        let target = Target {
            world_id: W.into(),
            kind: r.1,
            id: r.0,
            version: 1,
            app_id: Some(8),
        };
        let m = Metadata {
            target,
            source_seq: r.0,
            published_minute: NOW - r.6 * 1440,
            expires_minute: None,
            language: None,
            status: Status::Live,
            visibility: Visibility::Public,
            public_context: true,
            listed: true,
        };
        assert!(src.records.insert(m.target.key(), (r, m)).is_none());
    }
    let mut idx = Index::enabled(W);
    idx.sync(&src).unwrap();
    let hits = idx.page(&src, READER, None, None, 512).unwrap();
    assert_eq!(hits.len(), 36);
    let documents:Vec<Value>=hits.iter().map(|hit|{
        assert_eq!(idx.resolve(&src,READER,&hit.target).as_ref(),Some(hit));
        let row=&src.records[&hit.target.key()].0;
        json!({"target":hit.target,"source_seq":hit.source_seq,"author":row.2,"name":row.3,
            "title":hit.title,"text":hit.text,"published_minute":hit.published_minute,
            "expires_minute":null,"public_context":true,"listed":true,"visibility":"public","status":"live"})
    }).collect();
    let first = hits
        .iter()
        .find(|h| h.target.id == 1)
        .unwrap()
        .target
        .clone();
    drop(hits);
    let before =
        json!({"world_id":W,"revision":src.revision,"now_minute":NOW,"documents":documents});
    // A previously public page is closed. Exact prior edition may not be reopened.
    src.revision += 1;
    src.records.get_mut(&first.key()).unwrap().1.visibility = Visibility::Private;
    assert!(idx.resolve(&src, READER, &first).is_none());
    idx.sync(&src).unwrap();
    assert!(idx.resolve(&src, READER, &first).is_none());
    let public = idx.page(&src, READER, None, None, 512).unwrap();
    assert_eq!(public.len(), 35);
    let after: Vec<_> = public.into_iter().map(|h| h.target.id).collect();
    assert!(!after.contains(&1));
    println!("{}", json!({"before":before,"visible_after":after}));
}
