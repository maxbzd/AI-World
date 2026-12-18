// This file only builds in the temporary, pinned composition.
use crate::{delivery as ship, delivery::Source, maps};

struct Kitchen;
impl ship::Source for Kitchen {
    fn settled(&self, w: &World, world: &str, id: i64) -> Option<ship::Manifest> {
        if w.food.id.as_deref() != Some(world) {
            return None;
        }
        let o = w.food.orders.get(&id)?;
        let (paid, r) = o.paid.as_ref()?;
        let l = w.food.lots.get(&o.lot)?;
        if o.cancelled || o.eaten.is_some() {
            return None;
        }
        Some(ship::Manifest {
            world_id: world.into(),
            order_id: id,
            payment_ref: r.payment_ref?,
            buyer: o.buyer,
            seller: l.business,
            owner: l.owner,
            items: vec![ship::Line {
                lot_id: o.lot,
                product_id: l.product,
                quantity: 1,
                price_minor: l.price_minor,
            }],
            currency: "UAH".into(),
            total_minor: r.charged_minor,
            city: l.city.clone(),
            warehouse: l.district.clone(),
            home: o.home.clone(),
            method: match o.method {
                Method::Pickup => ship::Method::Pickup,
                Method::Delivery => ship::Method::LocalDelivery,
            },
            created_minute: o.created,
            paid_minute: *paid,
            ready_minute: r.ready_minute?,
            delivery_minor: r.courier_minor,
        })
    }
    fn may_carry(&self, w: &World, m: &ship::Manifest, actor: u32) -> bool {
        w.food
            .orders
            .get(&m.order_id)
            .is_some_and(|o| o.courier == Some(actor))
    }
}
fn tx(s: &mut Sim, actor: u32, order_id: i64, action: ship::Action) -> Result<ship::Outcome> {
    let c = ship::Command {
        actor,
        order_id,
        action,
        world_id: HOST.into(),
        request_id: format!("ship-{}", s.world.journal_revision),
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
    };
    s.delivery_command(
        ship::Access::God {
            world_id: HOST,
            actor,
        },
        &Kitchen,
        c,
    )
}
fn point(s: &Sim) -> Result<Value> {
    let snap = maps::snapshot(s, HOST, "kyiv")?;
    let card = snap["points"]
        .as_array()
        .unwrap()
        .iter()
        .find(|p| p["business"] == 1)
        .context("Нет ресторана")?;
    ensure!(
        card["district"] == s.world.businesses[&1].district && card["open_now"] == true,
        "Закрыто или другая точка"
    );
    Ok(card.clone())
}
fn publish(s: &mut Sim, version: i64, start: u16) -> Result<i64> {
    let q = maps::Request {
        world_id: HOST.into(),
        request_id: format!("hours-{start}"),
        business: 1,
        actor: 1,
        version,
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        action: maps::Action::Publish {
            listing: maps::Listing {
                district: "podilskyi".into(),
                hours: Some(maps::Hours { start, end: 1260 }),
            },
        },
    };
    Ok(maps::execute(s, HOST, q)?["revision"].as_i64().unwrap())
}

#[test]
fn joint_food_map_to_paid_delivery_to_meal() -> Result<()> {
    let seeds = std::env::var("FOOD159_SEEDS").unwrap_or_else(|_| "159001,159002".into());
    for token in seeds.split(',') {
        for method in [Method::Pickup, Method::Delivery] {
            let seed = token.parse::<u64>()?;
            let (dir, mut s) = sample(seed)?;
            assert!(point(&s).is_err());
            let close = publish(&mut s, 0, 900)?;
            assert!(point(&s).is_err());
            let card = publish(&mut s, close, 540)?;
            let lot = stock(&mut s, 1)?;
            let listing = point(&s)?;
            assert_eq!(listing["source_seq"], card);
            let row = &menu(&s, 3)["menu"][0];
            assert_eq!(row["business"], listing["business"]);
            assert_eq!(row["district"], listing["district"]);
            let id = reserve(&mut s, 3, lot, Platform::Wolt, method)?;
            let buyer = cash(&s, 3);
            let driver = cash(&s, 4);
            let before = s.world.residents[&3].items.len();
            assert!(Kitchen.settled(&s.world, HOST, id).is_none());
            advance(&mut s, 2)?;
            if method == Method::Delivery {
                apply(
                    &mut s,
                    3,
                    Action::Invite {
                        order: id,
                        courier: 4,
                    },
                )?;
                apply(&mut s, 4, Action::Volunteer { order: id })?;
                advance(&mut s, 1)?;
            }
            let payment = cmd(&s, 3, pay(&s, id));
            let paid = s.food_command(god(3), payment.clone())?;
            assert!(paid.accepted);
            assert!(Kitchen.settled(&s.world, "wrong", id).is_none());
            let pack = tx(&mut s, 3, id, ship::Action::Pack)?;
            ensure!(pack.accepted, "pack={pack:?}");
            let runner = if method == Method::Pickup { 3 } else { 4 };
            assert!(!tx(&mut s, runner, id, ship::Action::Depart)?.accepted);
            advance(&mut s, 20)?;
            drop(s);
            let mut s = open(&dir.db())?;
            assert_eq!(s.food_command(god(3), payment)?.reason, "replayed");
            let depart = tx(&mut s, runner, id, ship::Action::Depart)?;
            ensure!(depart.accepted, "depart={depart:?}");
            advance(&mut s, 15)?;
            deny(&mut s, 3, Action::Eat { order: id })?;
            let receive = tx(&mut s, 3, id, ship::Action::Receive)?;
            ensure!(receive.accepted, "receive={receive:?}");
            assert_eq!(s.world.residents[&3].items.len(), before + 1);
            assert!(!tx(&mut s, 3, id, ship::Action::Receive)?.accepted);
            let later = if method == Method::Pickup { 20 } else { 1 };
            advance(&mut s, later)?;
            drop(s);
            let mut s = open(&dir.db())?;
            let eaten = apply(&mut s, 3, Action::Eat { order: id })?;
            let last = s.world.food.revision;
            drop(s);
            let s = open(&dir.db())?;
            assert_eq!(s.world.food.revision, s.world.journal_revision);
            assert_eq!(s.world.residents[&3].items.len(), before);
            assert_eq!(menu(&s, 3)["hunger"], 0);
            assert_eq!(sale(&s)[1], 12345);
            assert_eq!(buyer - cash(&s, 3), 12345 + cash(&s, 4) - driver);
            assert_eq!(eaten.charged_minor, 0);
            println!(
                "JOINT159 {}",
                json!({"seed":seed,"method":method,"card":card,"lot":lot,"order":id,
                "payment":paid.event_refs[0],"pack":pack.event_refs[0],"depart":depart.event_refs[0],
                "receive":receive.event_refs[0],"eat":last,"sales":sale(&s)[1],"fee":cash(&s,4)-driver,
                "extra":eaten.charged_minor})
            );
        }
    }
    Ok(())
}
