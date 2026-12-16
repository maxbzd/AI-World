use super::*;
use aiworld_core::{
    events::Event,
    model::{GodOp, Primitive},
    studio::Founder,
};
use rusqlite::Connection;
use std::path::PathBuf;
use std::sync::atomic::{AtomicUsize, Ordering};

struct Save(PathBuf);
impl Save {
    fn new() -> Result<Self> {
        static N: AtomicUsize = AtomicUsize::new(0);
        let dir = std::env::temp_dir().join(format!(
            "aiworld-92-{}-{}",
            std::process::id(),
            N.fetch_add(1, Ordering::SeqCst)
        ));
        fs::create_dir(&dir)?;
        Ok(Self(dir.join("test.db")))
    }
}
impl Drop for Save {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(self.0.parent().unwrap());
    }
}
fn fresh() -> Result<(Save, Sim, [u32; 3])> {
    let db = Save::new()?;
    let s = Sim::create(&db.0, pack()?, 92999, 18, brain())?;
    let mut adults = s
        .world
        .residents
        .values()
        .filter(|x| x.age(s.world.now) >= 18)
        .map(|x| x.id);
    let ids = [
        adults.next().unwrap(),
        adults.next().unwrap(),
        adults.next().unwrap(),
    ];
    Ok((db, s, ids))
}

#[test]
fn no_observer_or_cross_world_writes_and_no_phantom_reads() -> Result<()> {
    let (file, mut s, [a, b, ..]) = fresh()?;
    let before = journal(&file.0)?;
    let r = request(&s, a, None, site("Тест", None));
    for access in [
        Access::Disabled,
        access(None),
        access(Some(b)),
        Access::Enabled {
            world_id: "copy",
            actor: Some(a),
        },
    ] {
        assert!(!s.registry_command(access, r.clone())?.accepted);
    }
    assert!(s.read_registry(Access::Disabled, |_| ()).is_err());
    assert_eq!(journal(&file.0)?, before);
    let key = apply(&mut s, a, None, site("Тест", None))?;
    let mut mismatch = r.clone();
    mismatch.action = site("Тест-два", None);
    assert_eq!(
        s.registry_command(access(Some(a)), mismatch)?.reason,
        Reason::Conflict
    );
    let mut stale = r.clone();
    stale.request_id = "new".into();
    assert_eq!(
        s.registry_command(access(Some(a)), stale)?.reason,
        Reason::Stale
    );
    assert_eq!(
        lookup(
            &s,
            &ObjectRef {
                world_id: "other".into(),
                ..key.clone()
            }
        )?,
        Resolution::Unavailable
    );
    assert_eq!(
        lookup(
            &s,
            &ObjectRef {
                kind: Kind::App,
                ..key.clone()
            }
        )?,
        Resolution::Unavailable
    );
    assert_eq!(
        lookup(
            &s,
            &ObjectRef {
                version: Some(0),
                ..key
            }
        )?,
        Resolution::Unavailable
    );
    assert_eq!(journal(&file.0)?.1, before.1 + 1);
    Ok(())
}

#[test]
fn recheck_pseudonym_consent_and_remove_hidden_fields() -> Result<()> {
    let (_file, mut s, [owner, ..]) = fresh()?;
    let key = apply(&mut s, owner, None, site("Открыт", None))?;
    let account = ObjectRef {
        world_id: WORLD.into(),
        id: 11,
        kind: Kind::Account,
        version: None,
    };
    // Test boundary only. No actual #81 account is created by the registry.
    let grant = |world: &str| PublicLink {
        account: account.clone(),
        app: ObjectRef {
            world_id: world.into(),
            id: 2,
            kind: Kind::App,
            version: Some(1),
        },
        owner: Owner::Resident(owner),
        handle: "twins".into(),
    };
    let public = read(&s, |d| d.by_account(&account, |_| Some(grant(WORLD))))?.unwrap();
    assert_eq!(public.objects[0].target, key);
    assert!(read(&s, |d| d.by_account(&account, |_| None))?.is_none());
    assert!(read(&s, |d| d.by_account(&account, |_| Some(grant("other"))))?.is_none());
    let hidden = apply(
        &mut s,
        owner,
        Some(&key),
        Action::Visibility {
            visibility: Visibility::Public,
        },
    )?;
    let card = serde_json::to_value(latest(&s, &hidden)?)?;
    for field in [
        "owner_kind",
        "owner_id",
        "owner",
        "author",
        "actor",
        "offer",
        "editor",
        "app_id",
    ] {
        assert!(card.get(field).is_none(), "{card}");
    }
    assert!(read(&s, |d| d.by_account(&account, |_| Some(grant(WORLD))))?.is_none());
    let closed = apply(
        &mut s,
        owner,
        Some(&hidden),
        Action::Visibility {
            visibility: Visibility::Private,
        },
    )?;
    assert_eq!(lookup(&s, &key)?, Resolution::Unavailable);
    assert_eq!(lookup(&s, &closed)?, Resolution::Unavailable);
    assert!(read(&s, |d| d.by_name("Открыт"))?.is_empty());
    assert_eq!(
        s.read_registry(access(Some(owner)), |d| d.editable())?,
        vec![closed]
    );
    Ok(())
}

#[test]
fn no_sale_without_buyer_price_funds_or_current_terms() -> Result<()> {
    let (_file, mut s, [seller, buyer, other]) = fresh()?;
    let key = apply(&mut s, seller, None, site("Обмен", None))?;
    for amount_minor in [-1, 0, i64::MAX] {
        deny(
            &mut s,
            seller,
            Some(&key),
            Action::Offer {
                buyer,
                amount_minor,
            },
            Reason::Invalid,
        )?;
    }
    let offer = apply(
        &mut s,
        seller,
        Some(&key),
        Action::Offer {
            buyer,
            amount_minor: PRICE,
        },
    )?;
    deny(&mut s, other, Some(&offer), buy(), Reason::Unavailable)?;
    deny(
        &mut s,
        buyer,
        Some(&offer),
        Action::Buy {
            amount_minor: PRICE - 1,
            visibility: Visibility::Public,
        },
        Reason::Unavailable,
    )?;
    s.god(
        vec![buyer],
        vec![GodOp::SetCash { uah: 0.0 }],
        "Контроль нулевого кошелька",
    )?;
    deny(
        &mut s,
        buyer,
        Some(&offer),
        buy(),
        Reason::InsufficientFunds,
    )?;
    let changed = apply(
        &mut s,
        seller,
        Some(&offer),
        Action::Rename {
            name: "Не те условия".into(),
        },
    )?;
    deny(&mut s, buyer, Some(&offer), buy(), Reason::Unavailable)?;
    deny(&mut s, buyer, Some(&changed), buy(), Reason::Unavailable)?;
    Ok(())
}

#[test]
fn stale_reader_and_two_writers_are_not_two_sales() -> Result<()> {
    let (file, mut s, [seller, buyer, ..]) = fresh()?;
    s.god(
        vec![buyer],
        vec![GodOp::SetCash { uah: 1_000.0 }],
        "Условия проверки",
    )?;
    let key = apply(&mut s, seller, None, site("Дважды", None))?;
    let terms = apply(
        &mut s,
        seller,
        Some(&key),
        Action::Offer {
            buyer,
            amount_minor: PRICE,
        },
    )?;
    let mut stale = open(&file.0)?;
    let r = request(&s, buyer, Some(&terms), buy());
    let actor = access(Some(buyer));
    let result = s.registry_command(actor, r.clone())?;
    assert_eq!(result.reason, Reason::Applied);
    let mut newer = r.clone();
    newer.expected_revision = result.revision;
    assert_eq!(stale.registry_command(actor, newer)?.reason, Reason::Stale);
    assert!(read(&stale, |d| d.by_name("Дважды")).is_err());
    drop(stale);
    drop(s);
    let mut restored = open(&file.0)?;
    let retry = restored.registry_command(actor, r)?;
    assert_eq!(retry.reason, Reason::Replayed);
    assert_eq!(retry.event_ids, result.event_ids);
    assert_eq!(restored.world.residents[&buyer].cash_minor, 100_000 - PRICE);
    Ok(())
}

#[test]
fn interrupted_insert_and_corrupt_replay_fail_closed() -> Result<()> {
    let (file, mut s, [actor, ..]) = fresh()?;
    let r = request(&s, actor, None, site("Сбой", None));
    let before = s.world.digest();
    let db = Connection::open(&file.0)?;
    db.execute_batch("CREATE TRIGGER stop92 BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT,'interrupted'); END;")?;
    assert!(s.registry_command(access(Some(actor)), r.clone()).is_err());
    assert_eq!(s.world.digest(), before);
    assert_eq!(open(&file.0)?.world.digest(), before);
    db.execute_batch("DROP TRIGGER stop92")?;
    assert_eq!(
        s.registry_command(access(Some(actor)), r)?.reason,
        Reason::Applied
    );
    drop(s);
    assert_eq!(db.execute("UPDATE events SET payload=json_set(payload,'$.record.payload_version',2) WHERE kind='registry'",[])?,1);
    assert!(open(&file.0).is_err());
    assert!(Sim::open(&file.0, pack()?, brain()).is_err());
    Ok(())
}

#[test]
fn domain_reservation_is_canonical_and_never_reused() -> Result<()> {
    let (_file, mut s, [a, b, ..]) = fresh()?;
    let key = apply(&mut s, a, None, site("Имя", None))?;
    for name in [
        "https://x.sim",
        "x.sim/a",
        "-x.sim",
        "a..sim",
        "a.org",
        "а.sim",
        "a.sim\n",
        "a.sim:1",
    ] {
        deny(
            &mut s,
            a,
            Some(&key),
            Action::BindDomain { name: name.into() },
            Reason::Invalid,
        )?;
    }
    let domain = apply(
        &mut s,
        a,
        Some(&key),
        Action::BindDomain {
            name: "My.sim".into(),
        },
    )?;
    let link = latest(&s, &domain)?.target;
    apply(&mut s, a, Some(&link), Action::Close)?;
    let other = apply(&mut s, b, None, site("Имя", None))?;
    deny(
        &mut s,
        b,
        Some(&other),
        Action::BindDomain {
            name: "my.SIM".into(),
        },
        Reason::Conflict,
    )?;
    assert_eq!(read(&s, |d| d.domain("my.sim"))?, Resolution::Archived);
    assert_eq!(read(&s, |d| d.by_name("Имя"))?.len(), 1);
    Ok(())
}

#[test]
fn existing_business_and_published_app_not_a_second_company() -> Result<()> {
    let (file, mut s, [who, other, ..]) = fresh()?;
    s.god(
        vec![who],
        vec![GodOp::SetCash { uah: 2_000_000.0 }],
        "Исходный капитал",
    )?;
    let action = s.act_now(
        who,
        "Открыть мастерскую",
        vec![Primitive::StartBusiness {
            name: "Первая".into(),
            archetype: "other".into(),
            pitch: "Мастерская".into(),
            capital_uah: 500_000.0,
        }],
        s.world.now,
    )?;
    assert!(action[0].ok, "{}", action[0].note);
    let id = *s.world.businesses.keys().next().unwrap();
    let start = s.act_now(
        who,
        "Обновить каталог",
        vec![Primitive::CreateWork {
            work: "app".into(),
            title: "Работы".into(),
        }],
        s.world.now,
    )?;
    assert!(start[0].ok);
    let op = Action::PublishWork {
        work_id: 1,
        business_id: Some(id),
        visibility: Visibility::PublicWithOwner,
    };
    deny(&mut s, who, None, op.clone(), Reason::Unavailable)?;
    s.run_until(s.world.now.plus_days(200))?;
    assert!(s.world.businesses[&id].open);
    let firms = s.world.businesses.len();
    let key = apply(&mut s, who, None, op)?;
    let create = Action::CreateSite {
        name: "Сайт компании".into(),
        app: Some(key.clone()),
        business_id: Some(id),
        visibility: Visibility::PublicWithOwner,
    };
    deny(&mut s, other, None, create.clone(), Reason::Unavailable)?;
    let linked = apply(&mut s, who, None, create)?;
    assert!(matches!(latest(&s,&linked)?.details,Details::Site{app_id:Some(i),..} if i==key.id));
    apply(
        &mut s,
        who,
        Some(&key),
        Action::Visibility {
            visibility: Visibility::Public,
        },
    )?;
    assert!(matches!(
        latest(&s, &linked)?.details,
        Details::Site { app_id: None, .. }
    ));
    assert_eq!(s.world.businesses.len(), firms);
    let t = s.world.now;
    s.store.append(
        t,
        &Event::BusinessClosed {
            id,
            reason: "Контроль остановки".into(),
        },
    )?;
    drop(s);
    let restored = open(&file.0)?;
    assert_eq!(lookup(&restored, &key.latest())?, Resolution::Archived);
    assert_eq!(lookup(&restored, &linked.latest())?, Resolution::Archived);
    Ok(())
}

#[test]
fn studio_replaces_roster_and_keeps_consistent_seq() -> Result<()> {
    let file = Save::new()?;
    let mut s = Sim::create_studio(&file.0, pack()?, 92998, 8, brain())?;
    s.store.meta_set("studio", "pending")?;
    let people = s
        .world
        .residents
        .values()
        .map(|r| Founder::from_resident(r, s.world.now))
        .collect();
    let revision = format!("{:016x}", s.world.digest());
    s.start_cast(people, &revision)?;
    let actor = s
        .world
        .residents
        .values()
        .find(|r| r.age(s.world.now) >= 18)
        .unwrap()
        .id;
    let key = apply(&mut s, actor, None, site("После студии", None))?;
    let next = apply(&mut s, actor, None, site("Второй", None))?;
    assert_ne!(key.id, next.id);
    drop(s);
    let reopened = open(&file.0)?;
    assert_eq!(reopened.world.journal_revision, journal(&file.0)?.1 as i64);
    assert_eq!(
        read(&reopened, |d| d.by_owner(Owner::Resident(actor)))?.len(),
        2
    );
    Ok(())
}

#[test]
fn copied_world_cannot_execute_source_offer() -> Result<()> {
    let (_file, mut s, [a, b, ..]) = fresh()?;
    let k = apply(&mut s, a, None, site("Копия", None))?;
    let offer = apply(
        &mut s,
        a,
        Some(&k),
        Action::Offer {
            buyer: b,
            amount_minor: PRICE,
        },
    )?;
    let fork = Save::new()?;
    s.fork(&fork.0, Some(92000))?;
    let mut copy = open(&fork.0)?;
    let session = Access::Enabled {
        world_id: "fork",
        actor: Some(b),
    };
    let local = ObjectRef {
        world_id: "fork".into(),
        ..offer.clone()
    };
    let mut purchase = request(&copy, b, Some(&local), buy());
    purchase.world_id = "fork".into();
    assert_eq!(copy.read_registry(session, |d| d.offer(&local))?, None);
    assert_eq!(
        copy.read_registry(session, |d| d.resolve(&offer))?,
        Resolution::Unavailable
    );
    assert_eq!(
        copy.registry_command(session, purchase)?.reason,
        Reason::Unavailable
    );
    Ok(())
}
