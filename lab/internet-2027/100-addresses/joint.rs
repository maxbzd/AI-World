//! Run only inside the disposable build made by prepare_joint.py.
use super::*;
use Reason::{Applied, Conflict, Unavailable};
use aiworld_core::registry as reg;
use reg::{Action as R, Reason as Why, Visibility::*};

fn issue(
    s: &mut Sim,
    scope: &str,
    id: u32,
    target: Option<&reg::ObjectRef>,
    action: R,
) -> Result<reg::Outcome> {
    let req = reg::Request {
        request_id: format!("reg:{}", s.world.journal_revision),
        world_id: scope.into(),
        actor: id,
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        target: target.cloned(),
        action,
    };
    s.registry_command(
        reg::Access::Enabled {
            world_id: scope,
            actor: Some(id),
        },
        req,
    )
}
fn change(
    s: &mut Sim,
    scope: &str,
    id: u32,
    target: Option<&reg::ObjectRef>,
    action: R,
) -> Result<reg::ObjectRef> {
    let result = issue(s, scope, id, target, action)?;
    ensure!(result.reason == Why::Applied && result.accepted);
    result
        .result
        .ok_or_else(|| anyhow::anyhow!("registry object missing"))
}
fn root(site: &reg::ObjectRef) -> ObjectRef {
    ObjectRef {
        world_id: site.world_id.clone(),
        kind: Kind::Site,
        id: site.id,
        version: site.version.unwrap(),
        site_id: None,
    }
}
fn page(site: &reg::ObjectRef, id: u64) -> ObjectRef {
    ObjectRef {
        kind: Kind::Page,
        id,
        site_id: Some(site.id),
        ..root(site)
    }
}
fn site() -> R {
    R::CreateSite {
        name: "Кружок".into(),
        app: None,
        business_id: None,
        visibility: Public,
    }
}
fn permanent(name: &str) -> R {
    R::BindDomain { name: name.into() }
}
fn bind_to(page: ObjectRef) -> Action {
    Action::Bind { page }
}

pub fn run() -> Result<()> {
    let mut args = std::env::args().skip(1);
    let src = args.next().expect("base profile");
    let out = args.next().expect("new db");
    let path = Path::new(&out);
    let raw = open(&Path::new(&src).join("a.db"))?;
    raw.fork(path, None)?;
    let mut s = open(path)?;
    let seed = s.world.seed;
    let scope = &format!("joint-{seed}");
    let a = s.world.posts[0].author;
    let b = s.world.posts[1].author;
    let n = s.world.businesses.len();
    let first = change(&mut s, scope, a, None, site())?;
    let second = change(&mut s, scope, b, None, site())?;
    ensure!(first.id != second.id && s.world.businesses.len() == n);
    let retained = change(&mut s, scope, b, Some(&second), permanent("archive.sim"))?;
    apply(&mut s, scope, a, "ARCHIVE.sim", register(1), Conflict)?;
    let site_b = link(&s, scope, "archive.sim")?;
    ensure!(site_b.hops[0].domain_id as u64 == retained.id && site_b.destination.id == second.id);
    let id = apply(&mut s, scope, a, "club.sim", register(1), Applied)?;
    ensure!(issue(&mut s, scope, a, Some(&first), permanent("CLUB.sim"))?.reason == Why::Conflict);
    apply(&mut s, scope, a, "club.sim", bind_to(root(&first)), Applied)?;
    apply(
        &mut s,
        scope,
        a,
        "club.sim/meet",
        bind_to(page(&first, 2)),
        Unavailable,
    )?;
    apply(
        &mut s,
        scope,
        a,
        "club.sim/meet",
        bind_to(page(&first, 1)),
        Applied,
    )?;
    let old = link(&s, scope, "club.sim/meet")?;
    let site_a = link(&s, scope, "club.sim")?;
    ensure!(old.destination == page(&first, 1));
    s = restart(path, s)?;
    ensure!(link(&s, scope, "club.sim/meet")? == old);
    let renamed = change(
        &mut s,
        scope,
        a,
        Some(&first),
        R::Rename {
            name: "Кружок и мастерская".into(),
        },
    )?;
    ensure!(follow(&s, scope, &old)? == Resolution::Archived);
    apply(
        &mut s,
        scope,
        a,
        "club.sim/meet",
        bind_to(page(&renamed, 1)),
        Applied,
    )?;
    let updated = link(&s, scope, "club.sim/meet")?;
    let hidden = change(
        &mut s,
        scope,
        a,
        Some(&renamed),
        R::Visibility {
            visibility: Private,
        },
    )?;
    ensure!(follow(&s, scope, &updated)? == Resolution::Archived);
    ensure!(lookup(&s, scope, "club.sim/meet")? == Resolution::Unavailable);
    apply(
        &mut s,
        scope,
        a,
        "club.sim/meet",
        bind_to(page(&hidden, 1)),
        Unavailable,
    )?;
    let public = change(
        &mut s,
        scope,
        a,
        Some(&hidden),
        R::Visibility { visibility: Public },
    )?;
    let offer = change(
        &mut s,
        scope,
        a,
        Some(&public),
        R::Offer {
            buyer: b,
            amount_minor: 10,
        },
    )?;
    let acquired = change(
        &mut s,
        scope,
        b,
        Some(&offer),
        R::Buy {
            amount_minor: 10,
            visibility: Public,
        },
    )?;
    apply(
        &mut s,
        scope,
        b,
        "club.sim/meet",
        bind_to(page(&acquired, 2)),
        Unavailable,
    )?;
    let transfer = apply(
        &mut s,
        scope,
        a,
        "club.sim",
        Action::Offer { recipient: b },
        Applied,
    )?;
    apply(
        &mut s,
        scope,
        b,
        "club.sim",
        Action::Accept {
            offer_seq: transfer,
        },
        Applied,
    )?;
    apply(
        &mut s,
        scope,
        b,
        "club.sim/meet",
        bind_to(page(&acquired, 1)),
        Unavailable,
    )?;
    apply(
        &mut s,
        scope,
        b,
        "club.sim/meet",
        bind_to(page(&acquired, 2)),
        Applied,
    )?;
    let transferred = link(&s, scope, "club.sim/meet")?;
    ensure!(follow(&s, scope, &old)? == Resolution::Archived);
    // Actual paid handover of a second name after expiry to the other site.
    let sale = apply(&mut s, scope, a, "solo.sim", register(1), Applied)?;
    apply(
        &mut s,
        scope,
        a,
        "solo.sim",
        bind_to(post(scope, 1)),
        Applied,
    )?;
    let before = link(&s, scope, "solo.sim")?;
    s.run_until(s.world.now.plus_days(1))?;
    ensure!(lookup(&s, scope, "solo.sim")? == Resolution::Expired);
    let paid = apply(&mut s, scope, b, "solo.sim", register(1), Applied)?;
    apply(
        &mut s,
        scope,
        b,
        "solo.sim",
        bind_to(site_b.destination.clone()),
        Applied,
    )?;
    let extra = link(&s, scope, "solo.sim")?;
    ensure!(
        extra.destination.id == second.id && follow(&s, scope, &before)? == Resolution::Archived
    );
    let permanent = change(&mut s, scope, b, Some(&acquired), permanent("club.sim"))?;
    s = restart(path, s)?;
    let current = link(&s, scope, "club.sim")?;
    ensure!(current.hops[0].domain_id as u64 == permanent.id && current.destination.id == first.id);
    ensure!(follow(&s, scope, &site_a)? == Resolution::Archived);
    ensure!(follow(&s, scope, &transferred)? == Resolution::Archived);
    ensure!(follow(&s, scope, &before)? == Resolution::Archived);
    apply(&mut s, scope, a, "club.sim", register(1), Conflict)?;
    ensure!(link(&s, scope, "solo.sim")? == extra);
    println!(
        "{}",
        json!({"seed":seed,"world":scope,"sites":[first.id,second.id],"actors":[a,b],"lease":id,"transfer_offer":transfer,"permanent_after_expiry":permanent.id,"paid_reuse":[sale,paid],"old_page":old.destination,"new_page":transferred.destination,"last":s.world.journal_revision,"digest":format!("{:016x}",s.world.digest())})
    );
    Ok(())
}
