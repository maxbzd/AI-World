// Included ONLY in the throw-away pinned #140-145 test build.
// One real journal over 180 days: original support/refund route then owner
// purchases at scheduled observation points, ordinary local MockMind in between.
fn tradecheck_long(mut s: Sim, path: &std::path::Path, gross_start: i64) -> Result<()> {
    let origin = s.world.now.0;
    let observer=m::Access::Observe{world_id:world145()};
    let catalog=s.stores_catalog(m::Access::God{world_id:world145(),actor:1})?;
    let product=catalog.products.into_iter().find(|p|p.business_id==1).expect("initial physical product");
    let category=s.world.businesses[&1].products.iter()
        .find(|p|p.id==product.product_id).expect("native category").category.clone();
    let price=2347;
    let lot=shop(&mut s,1,None,m::Action::Publish{edition:m::Edition{
       business_id:1,product_id:product.product_id,price_minor:price,variant:"Контроль".into(),
       units:9,handmade:true,bid_end:None,
    }})?.lot_id.expect("mixed published lot");
    let mut windows=Vec::new();
    for day in [1,15,30,60,90,120,150,179] {
        advance(&mut s,gross_start+day*1440)?;
        let before=balances(&s);
        let before_inventory=serde_json::to_value(&s.world.residents[&2].items)?;
        let before_items=s.world.residents[&2].items.len();
        let before_stock=m::tradecheck_physical_stock(&s.world,lot).expect("published physical lot");
        let before_units=s.stores_catalog(observer)?.offers.into_iter()
            .find(|p|p.lot_id==lot).map(|p|p.remaining);
        let revision=s.world.journal_revision;
        let out=shop(&mut s,2,Some(lot),m::Action::Buy{service_key:m::Channel::Amazon,price_minor:price})?;
        let after=balances(&s);
        let after_stock=m::tradecheck_physical_stock(&s.world,lot).expect("physical lot after a sale or refusal");
        let after_units=s.stores_catalog(observer)?.offers.into_iter()
            .find(|p|p.lot_id==lot).map(|p|p.remaining);
        windows.push(json!({"day":day,"minute":s.world.now.0,"before":before,"after":after,
          "start_seq":revision,"end_seq":s.world.journal_revision,"accepted":out.accepted,"reason":out.reason,
          "lot":lot,"buyer":2,"seller":1,"price":price,"before_units":before_units,"after_units":after_units,
          "before_stock":before_stock,"after_stock":after_stock,
          "before_items":before_items,"after_items":s.world.residents[&2].items.len(),
          "before_inventory":before_inventory,"after_inventory":s.world.residents[&2].items,"category":category}));
        // Reopen via the native validator, not a new world or a copied ledger.
        s=open(path)?;
    }
    advance(&mut s,gross_start+180*1440)?;
    let observed=s.world.digest(); let re=open(path)?;
    assert_eq!(observed, re.world.digest());
    let db=Connection::open(path)?;
    db.execute("VACUUM INTO ?1", [std::env::var("TRADECHECK_LONG_DB")?])?;
    println!("MIXED147 {}",json!({"seed":seed(),"world_id":world145(),"snapshot_minute":origin,
      "from":gross_start,"through":re.world.now.0,"final_revision":re.world.journal_revision,
      "closing_stock":m::tradecheck_physical_stock(&re.world,lot).expect("closing physical lot"),
      "lot":lot,"placed":9,"windows":windows,"digest":observed}));
    Ok(())
}
