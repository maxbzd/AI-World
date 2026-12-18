//! Synthetic app delivery for *existing published* R6 works. No downloads, scripts or external accounts.
use crate::{time::SimTime, world::World};
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
pub mod desk;
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Product {
    pub owner: u32,
    pub work: u32,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Channel {
    AppStore,
    GooglePlay,
    Independent,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Os {
    Orchard,
    Droid,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Device {
    pub os: Os,
    pub level: u8,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Build {
    pub orchard: bool,
    pub droid: bool,
    pub min_level: u8,
    pub reminders: bool,
}
impl Build {
    fn works(self, d: Device) -> bool {
        self.min_level <= d.level
            && match d.os {
                Os::Orchard => self.orchard,
                Os::Droid => self.droid,
            }
    }
}
impl Channel {
    fn works(self, d: Device) -> bool {
        matches!(
            (self, d.os),
            (Self::Independent, _) | (Self::AppStore, Os::Orchard) | (Self::GooglePlay, Os::Droid)
        )
    }
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Intent {
    /// One website per published software work. Never create a second product.
    OpenShop {
        price_minor: i64,
    },
    Release {
        version: u16,
        build: Build,
    },
    List {
        channel: Channel,
        version: u16,
    },
    Delist {
        channel: Channel,
        version: u16,
    },
    Recall {
        version: u16,
    },
    Device {
        device: Device,
    },
    Install {
        channel: Channel,
        version: u16,
        allow_reminders: bool,
    },
    Switch {
        channel: Channel,
        version: u16,
        allow_reminders: bool,
    },
    PublishNote {
        text: String,
    },
    Remove {},
    OpenWeb {},
    OpenClient {},
    Reminder {},
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub actor: u32,
    pub product: Product,
    pub request_id: String,
    pub approved_minor: i64,
    pub world_id: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub snapshot: Option<String>,
    pub revision: i64,
    pub now: i64,
    pub intent: Intent,
}
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub request: Request,
    pub paid_minor: i64,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub struct Client {
    pub channel: Channel,
    pub version: u16,
    pub allow_reminders: bool,
}
#[derive(Debug, Clone, Default)]
pub struct Shop {
    pub price: i64,
    pub note: Option<(i64, String)>,
    pub builds: BTreeMap<u16, Build>,
    pub published_seq: BTreeMap<u16, i64>,
    pub recalled_seq: BTreeMap<u16, i64>,
    pub listings: BTreeSet<(Channel, u16)>,
    pub recalled: BTreeSet<u16>,
    pub licenses: BTreeSet<u32>,
    pub clients: BTreeMap<u32, Client>,
    pub readers: BTreeSet<u32>,
    pub reminders: BTreeMap<u32, i64>,
}
#[derive(Debug, Clone, Default)]
pub struct Catalog {
    pub shops: BTreeMap<Product, Shop>,
    pub devices: BTreeMap<u32, Device>,
    pub(crate) receipts: BTreeMap<(String, String), Record>,
    pub(crate) seal: Option<u64>,
}
pub const SEAL: &str = "appstores149_seal_v1";
fn person(w: &World, id: u32) -> Result<&crate::world::Resident> {
    w.residents
        .get(&id)
        .filter(|r| r.alive && !r.real)
        .context("Житель недоступен")
}
fn key(k: &str) -> bool {
    (1..=64).contains(&k.len())
        && k.bytes()
            .all(|x| x.is_ascii_alphanumeric() || matches!(x, b'-' | b'_' | b'.'))
}
impl Catalog {
    pub fn check(w: &World, r: &Request, rev: i64, at: SimTime) -> Result<i64> {
        let cost = Self::quote(w, r, rev, at)?;
        ensure!(
            r.approved_minor == cost,
            "Подтвердите точную сумму лицензии"
        );
        Ok(cost)
    }
    pub(super) fn quote(w: &World, r: &Request, rev: i64, at: SimTime) -> Result<i64> {
        let a = person(w, r.actor)?;
        ensure!(
            r.revision == rev && (0..i64::MAX).contains(&rev) && r.now == at.0,
            "Устаревший запрос"
        );
        ensure!(
            key(&r.request_id)
                && r.world_id.len() == 16
                && r.world_id.bytes().all(|x| x.is_ascii_hexdigit()),
            "Неверный ключ"
        );
        ensure!(
            !w.appstores
                .receipts
                .contains_key(&(r.world_id.clone(), r.request_id.clone())),
            "Повтор записи"
        );
        // Uninstall belongs to the resident even if a publisher dies. It neither
        // licenses new access nor edits historical receipts.
        if matches!(r.intent, Intent::Remove {}) {
            ensure!(
                w.appstores
                    .shops
                    .get(&r.product)
                    .is_some_and(|s| s.clients.contains_key(&r.actor)),
                "Клиент не установлен"
            );
            return Ok(0);
        }
        if matches!(
            r.intent,
            Intent::OpenWeb {}
                | Intent::OpenClient {}
                | Intent::Reminder {}
                | Intent::Install { .. }
                | Intent::Switch { .. }
        ) {
            ensure!(crate::life::available(a, at), "Житель сейчас недоступен");
        }
        let owner = person(w, r.product.owner)?;
        let mut works = owner.works.iter().filter(|v| v.id == r.product.work);
        let work = works.next().context("Нет доступного продукта")?;
        ensure!(
            works.next().is_none()
                && crate::works::kind(&work.kind).is_some_and(|k| k.id == "app")
                && work.published.is_some_and(|x| x <= at),
            "Продукт не опубликован"
        );
        let shop = w.appstores.shops.get(&r.product);
        if let Intent::OpenShop { price_minor } = r.intent {
            ensure!(
                r.actor == owner.id && shop.is_none() && (0..=100_000_000).contains(&price_minor),
                "Нельзя открыть витрину"
            );
            return Ok(0);
        }
        let s = shop.context("Витрина не открыта")?;
        let client = s.clients.get(&r.actor);
        let mut acquire = false;
        match &r.intent {
            Intent::OpenShop { .. } => unreachable!(),
            Intent::PublishNote { text } => {
                ensure!(
                    r.actor == owner.id
                        && !text.trim().is_empty()
                        && text.len() <= 1024
                        && text.chars().all(|c| !c.is_control() || c == '\n'),
                    "Нет права или неверный текст страницы"
                );
            }
            Intent::Release { version, build } => {
                ensure!(
                    r.actor == owner.id
                        && (1..=1024).contains(version)
                        && usize::from(*version) == s.builds.len() + 1
                        && (1..=32).contains(&build.min_level)
                        && (build.orchard || build.droid),
                    "Неверный выпуск"
                );
            }
            Intent::Recall { version } => {
                ensure!(
                    r.actor == owner.id
                        && s.builds.contains_key(version)
                        && !s.recalled.contains(version),
                    "Нельзя отозвать выпуск"
                );
            }
            Intent::List { channel, version } | Intent::Delist { channel, version } => {
                ensure!(
                    r.actor == owner.id && s.builds.contains_key(version),
                    "Нет права менять витрину"
                );
                let listed = s.listings.contains(&(*channel, *version));
                let b = s.builds[version];
                ensure!(
                    match r.intent {
                        Intent::List { .. } =>
                            !listed
                                && !s.recalled.contains(version)
                                && match channel {
                                    Channel::Independent => true,
                                    Channel::AppStore => b.orchard,
                                    Channel::GooglePlay => b.droid,
                                },
                        _ => listed,
                    },
                    "Выпуск недоступен"
                );
            }
            Intent::Device { device } => {
                ensure!(
                    (1..=32).contains(&device.level) && !w.appstores.devices.contains_key(&r.actor),
                    "Устройство уже выбрано или несовместимо"
                );
            }
            Intent::Install {
                channel,
                version,
                allow_reminders,
            }
            | Intent::Switch {
                channel,
                version,
                allow_reminders,
            } => {
                ensure!(r.actor != owner.id, "Владелец не является покупателем");
                let d = *w
                    .appstores
                    .devices
                    .get(&r.actor)
                    .context("Сначала выберите игровое устройство")?;
                let b = s.builds.get(version).context("Нет выпуска")?;
                ensure!(b.works(d) && channel.works(d), "Несовместимое устройство");
                ensure!(
                    s.listings.contains(&(*channel, *version)) && !s.recalled.contains(version),
                    "Выпуск недоступен"
                );
                ensure!(
                    *allow_reminders == b.reminders,
                    "Не согласованы разрешения этой версии"
                );
                let switching = client.is_some_and(|old| old.channel != *channel);
                ensure!(
                    matches!(r.intent, Intent::Switch { .. }) == switching,
                    "Смена каталога требует отдельного решения"
                );
                ensure!(
                    !client.is_some_and(|old| old.channel == *channel && old.version == *version),
                    "Уже установлено"
                );
                acquire = true;
            }
            Intent::Remove {} => ensure!(client.is_some(), "Клиент не установлен"),
            Intent::OpenWeb {} => {
                ensure!(r.actor != owner.id, "Владелец не является покупателем");
                acquire = true;
            }
            Intent::OpenClient {} | Intent::Reminder {} => {
                let cl = client.context("Клиент не установлен")?;
                ensure!(
                    s.licenses.contains(&r.actor) && !s.recalled.contains(&cl.version),
                    "Этот выпуск отозван"
                );
                if matches!(r.intent, Intent::Reminder {}) {
                    ensure!(cl.allow_reminders, "Нет разрешения на напоминание");
                }
            }
        }
        let charge = if acquire && !s.licenses.contains(&r.actor) {
            s.price
        } else {
            0
        };
        ensure!(
            charge == 0
                || (a.cash_minor >= charge
                    && owner.cash_minor.checked_add(charge).is_some()
                    && work.income_minor.checked_add(charge).is_some()),
            "Недостаточно средств или переполнение"
        );
        Ok(charge)
    }
    /// World validates the record at the saved clock before applying it. Payment is
    /// derived from an immutable license price, never from the client channel.
    pub fn put(&mut self, t: SimTime, x: &Record) {
        let r = &x.request;
        let p = r.product;
        if let Intent::OpenShop { price_minor } = r.intent {
            self.shops.insert(
                p,
                Shop {
                    price: price_minor,
                    ..Default::default()
                },
            );
        }
        if let Some(s) = self.shops.get_mut(&p) {
            match r.intent {
                Intent::OpenShop { .. } => {}
                Intent::PublishNote { ref text } => {
                    s.note = Some((r.revision + 1, text.clone()));
                }
                Intent::Release { version, build } => {
                    s.builds.insert(version, build);
                    s.published_seq.insert(version, r.revision + 1);
                }
                Intent::List { channel, version } => {
                    s.listings.insert((channel, version));
                }
                Intent::Delist { channel, version } => {
                    s.listings.remove(&(channel, version));
                }
                Intent::Recall { version } => {
                    s.recalled.insert(version);
                    s.recalled_seq.insert(version, r.revision + 1);
                    s.listings.retain(|(_, v)| *v != version);
                }
                Intent::Device { device } => {
                    self.devices.insert(r.actor, device);
                }
                Intent::Install {
                    channel,
                    version,
                    allow_reminders,
                }
                | Intent::Switch {
                    channel,
                    version,
                    allow_reminders,
                } => {
                    s.licenses.insert(r.actor);
                    s.clients.insert(
                        r.actor,
                        Client {
                            channel,
                            version,
                            allow_reminders,
                        },
                    );
                }
                Intent::Remove {} => {
                    s.clients.remove(&r.actor);
                }
                Intent::OpenWeb {} => {
                    s.licenses.insert(r.actor);
                    s.readers.insert(r.actor);
                }
                Intent::OpenClient {} => {
                    s.readers.insert(r.actor);
                }
                Intent::Reminder {} => {
                    s.reminders.insert(r.actor, t.0);
                }
            }
        }
        self.seal = Some(self.next_seal(t, x));
        self.receipts
            .insert((r.world_id.clone(), r.request_id.clone()), x.clone());
    }
    pub fn next_seal(&self, t: SimTime, x: &Record) -> u64 {
        use crate::rng::{fnv1a, mix};
        mix(
            self.seal.unwrap_or(149),
            mix(
                t.0 as u64,
                fnv1a(&serde_json::to_vec(x).expect("serializable typed request")),
            ),
        )
    }
}

/// A guard against restoring a different continuation over the very same file.
/// Not a signature: the file owner is trusted. Only requested on the owner path
/// or while replaying an existing managed save. Normalize the file-local scope
/// to compare the authoritative facts across independent copies.
pub(crate) fn advance_snapshot(
    previous: u64,
    seq: i64,
    t: SimTime,
    ev: &crate::events::Event,
) -> Result<u64> {
    use crate::{
        events::Event,
        rng::{fnv1a, mix},
    };
    let bytes = if let Event::AppstoresV1 { record } = ev {
        let mut normalized = record.clone();
        normalized.request.world_id.clear();
        serde_json::to_vec(&Event::AppstoresV1 { record: normalized })?
    } else {
        serde_json::to_vec(ev)?
    };
    Ok(mix(
        previous,
        mix(seq as u64, mix(t.0 as u64, fnv1a(&bytes))),
    ))
}
