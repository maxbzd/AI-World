//! Deterministic adversarial source. Lab only: no synthetic rows in a Sim.
use super::*;
use std::{cell::Cell, collections::BTreeMap};

#[derive(Clone)]
pub struct Doc {
    pub meta: Metadata,
    pub title: String,
    pub body: String,
}

/// The oracle deliberately has no dependency on Index or its tokenizer.
impl Doc {
    pub fn visible(&self, now: i64, rev: u64) -> bool {
        let m = &self.meta;
        m.status == Status::Live
            && m.visibility == Visibility::Public
            && m.listed
            && m.public_context
            && m.published_minute <= now
            && m.expires_minute.unwrap_or(i64::MAX) > now
            && m.source_seq <= rev
    }
    pub fn tokens(&self) -> std::collections::BTreeSet<String> {
        format!("{} {}", self.title, self.body)
            .to_lowercase()
            .split(|c: char| !(c.is_alphabetic() || c.is_numeric()))
            .filter(|s| !s.is_empty())
            .map(str::to_owned)
            .collect()
    }
}

pub struct Corpus {
    pub world: String,
    pub docs: BTreeMap<Key, Doc>,
    pub now: i64,
    pub revision: Cell<u64>,
    pub reads: Cell<usize>,
    pub blocked: Option<u32>,
    pub fault: Fault,
}

#[cfg_attr(not(test), allow(dead_code))]
#[derive(Copy, Clone, PartialEq, Eq)]
pub enum Fault {
    None,
    Interrupted,
    Stale,
    Duplicate,
    Swapped,
    Personal,
    Revoked,
    Disabled,
}

fn mix(mut n: u64) -> u64 {
    n = (n ^ (n >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
    n = (n ^ (n >> 27)).wrapping_mul(0x94d049bb133111eb);
    n ^ (n >> 31)
}

impl Corpus {
    pub fn new(seed: u64, count: u64) -> Self {
        let world = format!("fiction-{seed}");
        let mut docs = BTreeMap::new();
        for n in 1..=count {
            let salt = mix(mix(seed) ^ n);
            let kind = [
                Kind::Post,
                Kind::Document,
                Kind::Comment,
                Kind::Page,
                Kind::Site,
                Kind::App,
            ][(n % 6) as usize];
            let target = Target {
                world_id: world.clone(),
                kind,
                id: n,
                version: 1,
                app_id: matches!(kind, Kind::Comment | Kind::Post).then_some(1 + salt % 7),
            };
            let key = target.key();
            let mut meta = Metadata {
                target,
                source_seq: n,
                published_minute: 700,
                expires_minute: None,
                language: Some(if salt % 2 == 0 { "ru" } else { "uk" }.into()),
                status: Status::Live,
                visibility: Visibility::Public,
                listed: true,
                public_context: true,
            };
            if n > 10 {
                match salt % 20 {
                    0 => meta.published_minute = 1001,
                    1 => meta.expires_minute = Some(1001),
                    2 => meta.visibility = Visibility::Group,
                    3 => meta.public_context = false,
                    4 => meta.status = Status::Paused,
                    5 => meta.listed = false,
                    _ => (),
                }
            }
            let topic = if salt % 2 == 0 {
                "Город, мастерская"
            } else {
                "Місто, майстерня"
            };
            docs.insert(
                key,
                Doc {
                    meta,
                    title: format!("Клуб {}", n % 41),
                    body: format!(
                        "{topic} • ТЕМА{} • запис{} • розклад району {}",
                        salt % 23,
                        n,
                        salt % 91
                    ),
                },
            );
        }
        Self {
            world,
            docs,
            now: 1000,
            revision: Cell::new(count),
            reads: Cell::new(0),
            blocked: None,
            fault: Fault::None,
        }
    }

    pub fn bump(&self) -> u64 {
        let seq = self.revision.get() + 1;
        self.revision.set(seq);
        seq
    }

    pub fn edit(&mut self, seed: u64) {
        let keys: Vec<_> = self.docs.keys().copied().collect();
        for i in 0..100 {
            let k = keys[((seed as usize) % 100) + i * 100];
            let seq = self.bump();
            if i % 10 == 1 {
                self.docs.remove(&k);
                continue;
            }
            let doc = self.docs.get_mut(&k).unwrap();
            let m = &mut doc.meta;
            m.source_seq = seq;
            match i % 10 {
                0 => m.visibility = Visibility::Private,
                2 => m.language = Some("en".into()),
                3 => m.status = Status::Closed,
                4 => m.public_context = false,
                5 => m.listed = false,
                6 => m.expires_minute = Some(1000),
                7 => m.status = Status::Live,
                _ => {
                    m.target.version += 1;
                    doc.title = "Уточнение".into();
                    doc.body = format!("Зміна нова{}", k.id);
                }
            }
        }
    }
}

impl Source for Corpus {
    fn head(&self) -> Option<Head<'_>> {
        assert!(self.fault != Fault::Disabled);
        Some(Head {
            world_id: &self.world,
            revision: self.revision.get(),
            at_minute: self.now,
        })
    }
    fn keys(&self) -> Vec<Key> {
        let mut keys: Vec<_> = self.docs.keys().copied().collect();
        if self.fault == Fault::Duplicate {
            keys.push(keys[0]);
        }
        keys
    }
    fn find(&self, viewer: Viewer, key: Key) -> Option<Metadata> {
        if matches!(viewer, Viewer::Resident(id) if self.blocked==Some(id)) {
            return None;
        }
        Some(self.docs.get(&key)?.meta.clone())
    }
    fn open(&self, viewer: Viewer, target: &Target) -> Option<Content<'_>> {
        self.reads.set(self.reads.get() + 1);
        let d = self.docs.get(&target.key())?;
        // A permission bug must fail a test, not just hide text at the end.
        assert!(
            d.visible(self.now, self.revision.get()),
            "read of an ineligible source"
        );
        let mut target = d.meta.target.clone();
        match self.fault {
            Fault::Interrupted => return None,
            Fault::Revoked if viewer == Viewer::Observer => return None,
            Fault::Stale => {
                self.bump();
            }
            Fault::Swapped => target.id += 1,
            _ => (),
        }
        Some(Content {
            target,
            title: &d.title,
            text: if self.fault == Fault::Personal && viewer != Viewer::Observer {
                "личный текст"
            } else {
                &d.body
            },
        })
    }
}
