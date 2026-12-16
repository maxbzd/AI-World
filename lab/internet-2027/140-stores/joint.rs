// This file is imported ONLY in the disposable joint build.
use super::*;
use aiworld_core::builder as b;

fn builder(s: &mut Sim, owner: u32, target: Option<u64>, action: b::Action) -> Result<u64> {
    let request = b::Request {
        world_id: KEY.into(),
        request_id: format!("page.{}", s.world.journal_revision),
        actor: owner,
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        target,
        action,
    };
    let out = s.builder_command(
        b::Access::Enabled {
            world_id: KEY,
            actor: Some(owner),
        },
        request,
    )?;
    assert!(out.accepted);
    Ok(out.page_id.unwrap())
}
fn page(s: &mut Sim, owner: u32, caption: &str, price: i64) -> Result<u64> {
    let id = builder(
        s,
        owner,
        None,
        b::Action::Create {
            site_id: None,
            route: "/shop".into(),
            content: b::Content {
                title: "Студия".into(),
                blocks: vec![b::Block::Product {
                    title: caption.into(),
                    amount_minor: price,
                }],
            },
        },
    )?;
    builder(s, owner, Some(id), b::Action::Publish)?;
    Ok(id)
}

// A publisher supplies the explicit page, immutable version and lot. Never infer
// identity by looking for a title in a search result. The standalone page only
// contains a single product; the bound version fixes its exact block.
fn quote(s: &Sim, id: u64, version: u64, lot: i64, buyer: u32) -> Result<Option<Request>> {
    let key = b::PageRef {
        world_id: KEY.into(),
        site_id: id,
        page_id: id,
        version: None,
    };
    let access = b::Access::Enabled {
        world_id: KEY,
        actor: None,
    };
    let Some(publi) = s.read_builder(access, |d| d.open(&key))? else {
        return Ok(None);
    };
    if publi.page.key.version != Some(version) {
        return Ok(None);
    }
    let [
        b::Block::Product {
            title,
            amount_minor,
        },
    ] = publi.content.blocks.as_slice()
    else {
        return Ok(None);
    };
    let catalog = s.stores_catalog(Access::Observe { world_id: KEY })?;
    let Some(row) = catalog.offers.iter().find(|row| row.lot_id == lot) else {
        return Ok(None);
    };
    if s.world.businesses[&row.business_id].owner != publi.page.owner_id
        || title != &row.variant
        || *amount_minor != row.price_minor
        || row.available == 0
    {
        return Ok(None);
    }
    // One transaction below checks this same world, revision, minute,
    // product, seller, price and remaining stock. Withdrawal increments revision.
    Ok(Some(req(
        s,
        buyer,
        Some(lot),
        Action::Buy {
            service_key: Channel::Workshop,
            price_minor: *amount_minor,
        },
    )))
}

#[test]
fn real_product_blocks_version_owner_price_and_withdrawal() -> Result<()> {
    for seed in [140003, 140101, 140202] {
        let (db, mut s, mut edition) = seeded(seed)?;
        edition.units = 2;
        let title = edition.variant.clone();
        let lot = publish(&mut s, edition)?;
        let wrong = page(&mut s, 3, &title, PRICE)?;
        let expensive = page(&mut s, 1, &title, PRICE + 1)?;
        let id = page(&mut s, 1, &title, PRICE)?;
        drop(s);
        let mut s = open(&db)?;
        for (page, v) in [(wrong, 1), (expensive, 1), (id, 2)] {
            assert!(quote(&s, page, v, lot, 2)?.is_none());
        }
        let q = quote(&s, id, 1, lot, 2)?.unwrap();
        let before = (
            s.world.residents[&2].cash_minor,
            s.world.businesses[&1].cash_minor,
        );
        let out = s.stores_command(as_actor(2), q)?;
        assert_eq!(out.reason, Reason::Applied);
        let stale = quote(&s, id, 1, lot, 3)?.unwrap();
        builder(&mut s, 1, Some(id), b::Action::Withdraw)?;
        assert_eq!(s.stores_command(as_actor(3), stale)?.reason, Reason::Stale);
        let fresh = open(&db)?;
        assert!(quote(&fresh, id, 1, lot, 3)?.is_none());
        let after = (
            fresh.world.residents[&2].cash_minor,
            fresh.world.businesses[&1].cash_minor,
        );
        assert_eq!(after, (before.0 - PRICE, before.1 + PRICE));
        assert_eq!(fresh.stores_catalog(as_actor(1))?.offers[0].remaining, 1);
        assert_eq!(fresh.world.digest(), s.world.digest());
        println!(
            "{}",
            json!({"seed":seed,"builder":id,"lot":lot,"sale":out.event_refs[0],
                 "before":before,"after":after,"rejected":["owner","price","version","stale","withdrawn"]})
        );
    }
    Ok(())
}
