// Temporary integration example. Build ONLY in join.py output.
use aiworld_core::{
    disputes as d,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    moderation as m,
    pack::Pack,
    reputation as r,
    sim::Sim,
    sources as z,
};
use anyhow::{Result, ensure};
use serde_json::json;
use std::path::Path;
fn pack() -> Result<Pack> {
    Pack::load(Path::new("data/world/kyiv-2019"))
}
fn open(p: &Path) -> Result<Sim> {
    Sim::open_saved(
        p,
        pack()?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
}
fn req(h: &d::Host, actor: u32, action: d::Op) -> Result<d::Request> {
    let v = h.status()?;
    let rev = v["revision"].as_i64().unwrap();
    Ok(d::Request {
        world: v["world"].as_str().unwrap().into(),
        actor,
        minute: v["minute"].as_i64().unwrap(),
        revision: rev,
        nonce: 100 + rev as u64,
        action,
    })
}
fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    let p = Path::new(&args[1]);
    let mut s = open(p)?;
    let h = d::Host::open(p, &s.pack)?;
    let key = h.status()?["world"].as_str().unwrap().to_owned();
    let shop = r::Access::God {
        world_id: &key,
        actor: 3,
    };
    let sale = s
        .review_sales(shop, None)?
        .unwrap()
        .items
        .into_iter()
        .find(|i| i.seller == 1)
        .unwrap();
    let r::Purchase::Direct { seq: other, action } = sale.purchase else {
        unreachable!()
    };
    let real: d::Purchase =
        serde_json::from_value(h.purchases(3)?["sales"][0]["purchase"].clone())?;
    ensure!(real.seq == other && real.action == action);
    let rev = s.world.journal_revision;
    let rating = s.review_command(
        shop,
        None,
        r::Command {
            world_id: key.clone(),
            actor: 3,
            expected_minute: s.world.now.0,
            expected_revision: rev,
            request_id: format!("rating.{rev}"),
            action: r::Action::Publish {
                purchase: sale.purchase,
                feedback: r::Feedback {
                    seller_stars: 5,
                    product_stars: 5,
                    topic: r::Topic::Service,
                },
            },
        },
    )?;
    ensure!(rating.accepted, "#144: {:?}", rating.reason);
    let rseq = rating.event_refs[0];
    let post = s.act_now(
        7,
        "Публичное мнение",
        vec![Primitive::Post {
            text: "Вымышленное мнение о лавке".into(),
            topic: "лавка".into(),
        }],
        s.world.now,
    )?;
    ensure!(post[0].ok);
    let publ = s.own_publication(&key, 7, s.world.post_count).unwrap();
    let prev = s.world.sources.revision();
    let ac = z::Admission {
        viewer: z::Access {
            active_world: &key,
            actor: 7,
            public: &|_| true,
        },
        approves: &|_| true,
        free_minutes: 30,
    };
    let zed = s.confirm_source(
        &ac,
        z::Command {
            world_id: key.clone(),
            actor: 7,
            expected_minute: s.world.now.0,
            expected_revision: prev,
            request_id: format!("post:{prev}"),
            target: publ.clone(),
            payload: z::Operation::Attribute {
                origin: z::Origin::Primary {
                    subject: 1,
                    supports: true,
                },
            },
        },
    )?;
    ensure!(zed.accepted, "#112: {zed:?}");
    let group = s.act_now(
        8,
        "Вымышленный закрытый кружок",
        vec![Primitive::CreateGroup {
            name: "Клуб хозяина".into(),
            topic: "кино".into(),
        }],
        s.world.now,
    )?;
    ensure!(group[0].ok);
    let g = s.world.last_group;
    let gseq = s.world.journal_revision;
    drop(s);
    let mh = m::Host::open(p, &pack()?, true)?;
    let mk = mh.status()?["world_id"].as_str().unwrap().to_owned();
    ensure!(
        mh.read(&mk, 8, m::View::Wall { group: g, after: 0 })
            .is_ok()
            && mh
                .read(&mk, 9, m::View::Wall { group: g, after: 0 })
                .is_err()
    );
    let mine = h.purchases(2)?["sales"][0].clone();
    let pres: d::Purchase = serde_json::from_value(mine["purchase"].clone())?;
    let k = h.submit(
        true,
        2,
        &req(
            &h,
            2,
            d::Op::Claim {
                purchase: pres,
                threshold_minor: 10,
            },
        )?,
    )?["seq"]
        .as_i64()
        .unwrap();
    let rev = h.status()?["revision"].clone();
    // None of these REAL seqs is a second purchase, even if a post/review names the seller.
    for wrong in [rseq, publ.source_seq, gseq] {
        ensure!(
            h.submit(
                true,
                3,
                &req(
                    &h,
                    3,
                    d::Op::Witness {
                        case: k,
                        own: d::Purchase { seq: wrong, ..real }
                    }
                )?
            )
            .is_err()
        );
    }
    ensure!(h.status()?["revision"] == rev);
    let witness = h.submit(true, 3, &req(&h, 3, d::Op::Witness { case: k, own: real })?)?["seq"]
        .as_i64()
        .unwrap();
    h.submit(
        true,
        9,
        &req(
            &h,
            9,
            d::Op::Read {
                case: k,
                source: witness,
            },
        )?,
    )?;
    ensure!(
        mh.read(&mk, 9, m::View::Wall { group: g, after: 0 })
            .is_err()
    );
    let opened = open(p)?;
    ensure!(opened.world.journal_revision == h.status()?["revision"].as_i64().unwrap());
    println!(
        "{}",
        json!({"real_review":rseq,"same_sale_witness":witness,"public_post":publ.source_seq,"distinct_invalid_sequences":3,"private_wall_outsider_denied_before_after":true,"restart_revision":opened.world.journal_revision,"case":k})
    );
    Ok(())
}
