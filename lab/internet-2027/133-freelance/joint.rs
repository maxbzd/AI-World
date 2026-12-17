// Appended to the existing R6 integration test helpers only in the disposable build.
#[test]
fn joint_read_actual_routine_and_form_then_settle_once() {
    use aiworld_core::{forms as f, society::routine::Request};
    let logged: Value =
        serde_json::from_str(include_str!("../../lab/world-v6/68-orders/trace.json")).unwrap();
    let reserve = &logged["reserve"];
    let request: Request = serde_json::from_value(reserve["request"].clone()).unwrap();
    let total = reserve["request"]["reserve"].as_u64().unwrap() as u32;
    let label = "По неделям (₴): ";
    let delivery = reserve["events"]
        .as_array()
        .unwrap()
        .iter()
        .find(|ev| ev["op"] == "deliver")
        .unwrap()["result"]
        .as_str()
        .unwrap();
    let amounts: [u32; 4] = delivery
        .strip_prefix(label)
        .unwrap()
        .split("; ")
        .map(|n| n.parse().unwrap())
        .collect::<Vec<_>>()
        .try_into()
        .unwrap();
    let split = if reserve["request"]["behind"] == true {
        Split::DoubleFirst
    } else {
        Split::Equal
    };
    let brief = Brief {
        reserve_uah: total,
        split,
        min_skill: 0,
    };
    brief.validate().unwrap();
    assert!(request.inspect(delivery).is_ok());
    assert_eq!(brief.inspect(amounts), Verdict::Matches);
    let other = [total / 4; 4];
    let swapped = format!("{label}{}", other.map(|n| n.to_string()).join("; "));
    assert!(request.inspect(&swapped).is_err());
    assert_eq!(brief.inspect(other), Verdict::Allocation);
    let d = Db::new();
    let [buyer, seller, _, service] = d.actors();
    let world = d.read(buyer)["world_id"].as_str().unwrap().to_owned();
    let auth = |id| f::Access::Session {
        world_id: &world,
        actor: Some(id),
    };
    let form = |s: &mut Sim, actor, intent| {
        let c = f::Command {
            request_id: format!("form:{}", next()),
            world_id: world.clone(),
            actor,
            expected_revision: s.world.journal_revision,
            expected_minute: s.world.now.0,
            intent,
        };
        s.forms_command(auth(actor), c).unwrap()
    };
    let ids = [buyer, seller, service];
    let before = d.cash(ids);
    let mut sim = d.sim();
    let intro = form(
        &mut sim,
        seller,
        f::Intent::Publish {
            previous: None,
            terms: f::Terms {
                title: "План резерва: четыре недели".into(),
                service: f::Service::Order {},
                unit_minor: PRICE,
                source: None,
            },
        },
    );
    assert_eq!(intro.reason, f::Reason::Applied);
    let target = sim
        .forms_view(auth(buyer), f::Filter::default())
        .unwrap()
        .pages
        .remove(0)
        .page
        .target;
    let submit = |total_minor| f::Intent::Submit {
        target: target.clone(),
        answer: f::Answer::Order { quantity: 1 },
        total_minor,
    };
    assert_eq!(
        form(&mut sim, buyer, submit(PRICE - 1)).reason,
        f::Reason::Price
    );
    let quote = form(&mut sim, buyer, submit(PRICE));
    assert!(quote.accepted && quote.amount_minor == 0 && quote.quoted_minor == Some(PRICE));
    drop(sim);
    let entry = d
        .sim()
        .forms_view(auth(seller), f::Filter::default())
        .unwrap()
        .entries
        .remove(0);
    assert_eq!(entry.submission_id, quote.revision);
    assert_eq!(entry.target, target);
    assert_eq!(entry.actor, buyer);
    assert_eq!(entry.answer, f::Answer::Order { quantity: 1 });
    assert!(entry.cancelled_seq.is_none());
    assert_eq!(d.cash(ids), before);
    // #104 is an inquiry, NOT a purchase. The owner explicitly binds a new
    // listing to the retrieved seller and price, and confirms as the buyer.
    let package = d
        .send(
            entry.target.owner_id,
            List {
                terms: Terms {
                    brief,
                    price_minor: entry.total_minor,
                    days: 20,
                    service,
                },
            },
        )
        .revision;
    let order = d.send(entry.actor, Hire { package }).revision;
    d.preview(buyer, seller, order);
    d.send(
        buyer,
        Approve {
            order,
            advance: false,
        },
    );
    d.tomorrow(seller);
    d.send(
        seller,
        Submit {
            order,
            for_order: order,
            weekly_uah: amounts,
        },
    );
    d.advance(45);
    let [b, w, s] = d.cash(ids);
    let pay = d.req(buyer, Accept { order });
    let result = command(&d.path(), buyer, pay.clone()).unwrap();
    assert_eq!(
        command(&d.path(), buyer, pay).unwrap().event_refs,
        result.event_refs
    );
    assert_eq!(d.cash(ids), [b - PRICE, w + 12000, s + 345]);
    let latest = d
        .sim()
        .forms_view(auth(seller), f::Filter::default())
        .unwrap();
    assert_eq!(latest.entries.len(), 1);
    assert_eq!(latest.revision, result.revision);
    println!(
        "joint #68 total={total} uah; #104 published={} submitted={} 0 minor; #133 listing={package} order={order} paid={} deltas=[-12345,12000,345]",
        intro.revision, quote.revision, result.revision
    );
}
