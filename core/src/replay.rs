//! Validate a complete saved game as it streams in. Store and the raw Sim::open
//! remain usable for research fixtures (including event fragments without births).
use crate::{
    business::pilot::{Alternative, Record},
    events::Event,
    model::Delta,
    time::SimTime,
    world::World,
};
use anyhow::{Context, Result, ensure};
use rusqlite::{Connection, OptionalExtension};

/// Read the clock and AUTOINCREMENT watermark within the same SQLite read
/// transaction as the events. A missing clock is not a request to restart.
pub struct SavedReplay {
    now: SimTime,
    last: i64,
    seen: i64,
    founders: u32,
    appstores_seal: Option<u64>,
    appstores_snapshot: Option<u64>,
}

impl SavedReplay {
    pub fn read(c: &Connection) -> Result<Self> {
        let (clock, last): (String, i64) = c
            .query_row(
                "SELECT value,seq FROM meta,sqlite_sequence WHERE key='now' AND name='events'",
                [],
                |r| Ok((r.get(0)?, r.get(1)?)),
            )
            .context("Повреждена дата или граница журнала сохранения")?;
        let now = SimTime(clock.parse().context("Повреждена дата сохранения")?);
        ensure!(
            (0..=SimTime::from_ymd(9999, 12, 31).0).contains(&now.0),
            "Неверная дата сохранения"
        );
        let appstores_seal:Option<u64>=c.query_row("SELECT value FROM meta WHERE key=?1", [crate::appstores::SEAL], |r| r.get::<_,String>(0)).optional()?.map(|v| v.parse()).transpose()?;
        Ok(Self {
            now,
            last,
            seen: 0,
            founders: 0,
            appstores_seal,
            appstores_snapshot: appstores_seal.map(|_|149),
        })
    }

    pub(crate) fn track_catalog_snapshot(&mut self){self.appstores_snapshot.get_or_insert(149);}
    pub(crate) fn catalog_snapshot(&self)->Option<String>{self.appstores_snapshot.map(|n|format!("{n:016x}"))}
    pub fn apply(&mut self, world: &mut World, seq: i64, at: SimTime, ev: &Event) -> Result<()> {
        ensure!(seq == self.seen + 1, "Разрыв журнала перед записью №{seq}");
        ensure!(
            matches!(ev, Event::WorldCreated { .. }) == (seq == 1),
            "Нет начала мира или повторный заголовок №{seq}"
        );
        // A turn may schedule its resolved steps after the visible time.
        // Never sort them by timestamp or replay them again at the next step.
        ensure!(
            at.0 >= 0
                && at <= SimTime::from_ymd(9999, 12, 31)
                && (at <= self.now || matches!(ev, Event::ActionResolved { .. })),
            "Дата мира отстаёт от журнала в записи №{seq}"
        );
        if let Some(before)=self.appstores_snapshot {
            if let Event::AppstoresV1{record}=ev && let Some(expected)=&record.request.snapshot {
                ensure!(expected == &format!("{before:016x}"), "Квитанция от другого продолжения мира №{seq}");
            }
            self.appstores_snapshot=Some(crate::appstores::advance_snapshot(before,seq,at,ev)?);
        }
        match ev {
            Event::WorldCreated {
                residents, start, ..
            } => {
                ensure!(*start == at, "Повреждена начальная дата");
                self.founders = *residents;
            }
            Event::Born { id, .. } => ensure!(
                !world.residents.contains_key(id),
                "Повторный номер жителя в записи №{seq}"
            ),
            Event::ActionResolved { id, actions, .. } => {
                crate::social::reading::check(world, *id, at, actions)
                    .with_context(|| format!("Ошибка подписки в записи №{seq}"))?;
            }
            Event::WorkMonthly { id, work, .. } if world.appstores.shops.contains_key(&crate::appstores::Product { owner:*id, work:*work }) => anyhow::bail!("Повторное расчётное начисление управляемому продукту"),
            Event::AppstoresV1 { record } => {
                ensure!(crate::appstores::Catalog::check(world, &record.request, seq-1, at)? == record.paid_minor, "Цена не совпадает с лицензией №{seq}");
            }
            Event::Effects { id, effects, .. } => {
                validate_receipt(world, *id, effects)
                    .with_context(|| format!("Ошибка квитанции в записи №{seq}"))?;
            }
            _ => {}
        }
        world.apply(at, ev);
        self.seen = seq;
        Ok(())
    }

    pub fn finish(self, world: &mut World) -> Result<()> {
        ensure!(
            self.seen > 0 && self.seen == self.last,
            "Журнал мира пуст или оборван"
        );
        ensure!(
            world.residents.len() >= self.founders as usize,
            "Не хватает начальных записей жителей"
        );
        ensure!(world.appstores.seal == self.appstores_seal, "Повреждён журнал каталога");
        world.now = self.now;
        Ok(())
    }
}

// A pilot receipt is a projection, never a second source of charges. Validate
// against the historical terms (not today's prices) BEFORE applying any delta.
fn validate_receipt(w: &World, id: u32, effects: &[(u32, Delta)]) -> Result<()> {
    let mut rows = effects.iter().filter_map(|(who, delta)| match delta {
        Delta::Pilot { business, record } => Some((*who, *business, record.as_ref())),
        _ => None,
    });
    let Some((who, business, record)) = rows.next() else {
        return Ok(());
    };
    ensure!(
        rows.next().is_none()
            && id == who
            && w.residents.contains_key(&who)
            && w.businesses.contains_key(&business),
        "Неизвестный участник или две квитанции"
    );
    let mut amounts = vec![];
    for (actor, delta) in effects {
        ensure!(*actor == who, "Другой участник расчёта");
        match delta {
            Delta::Cash { amount } => amounts.push(("cash", 0, *amount)),
            Delta::BusinessCash { id, amount } => amounts.push(("till", *id, *amount)),
            Delta::Sale {
                business,
                amount_minor,
            } => amounts.push(("sale", *business, *amount_minor)),
            Delta::Stat { .. } | Delta::Life { .. } | Delta::Pilot { .. } => {}
            _ => anyhow::bail!("Неожиданная операция в квитанции"),
        }
    }
    let trial = w.pilots.get(business);
    let valid_amount = |n: i64| (1..=1_000_000_000).contains(&n);
    let mut expected = vec![];
    if let Record::Launch { terms: t } = record {
        ensure!(
            trial.is_none()
                && t.owner == id
                && t.seats > 0
                && valid_amount(t.price_minor)
                && valid_amount(t.setup_minor)
                && (0..=t.price_minor).contains(&t.commission_minor)
                && (0..=t.price_minor - t.commission_minor).contains(&t.tax_minor),
            "Повторный запуск или неверная смета"
        );
        expected.push(("till", business, -t.setup_minor));
    } else {
        let x = trial.context("Нет запуска практикума")?;
        let t = &x.terms;
        ensure!(
            x.stopped.is_none() && x.sold < t.seats,
            "Пилот уже завершён"
        );
        if matches!(record, Record::Stop) {
            ensure!(who == t.owner, "Чужая остановка");
        } else {
            ensure!(
                who != t.owner && !x.answered(who),
                "Ответ уже зарегистрирован"
            );
        }
        match record {
            Record::Sale {
                price_minor,
                commission_minor,
                tax_minor,
            } => {
                ensure!(
                    (*price_minor, *commission_minor, *tax_minor)
                        == (t.price_minor, t.commission_minor, t.tax_minor),
                    "Условия не совпадают"
                );
                expected.push((
                    "till",
                    business,
                    t.price_minor - t.commission_minor - t.tax_minor,
                ));
                expected.push(("cash", 0, -t.price_minor));
            }
            Record::Other {
                seller,
                price_minor,
            } => {
                ensure!(valid_amount(*price_minor), "Неверная цена занятия");
                if let Alternative::Product { business, .. } = seller {
                    expected.push(("sale", *business, *price_minor));
                }
                expected.push(("cash", 0, -*price_minor));
            }
            _ => {}
        }
    }
    ensure!(amounts == expected, "Проводки не совпадают с квитанцией");
    Ok(())
}
