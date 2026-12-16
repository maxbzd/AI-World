use super::*;
use aiworld_core::{addresses as a, registry as reg};

fn registry(
    s: &mut Sim,
    who: u32,
    w: &str,
    target: Option<reg::ObjectRef>,
    action: reg::Action,
) -> Result<reg::ObjectRef> {
    let r = reg::Request {
        request_id: format!("reg:{}", s.world.journal_revision),
        world_id: w.into(),
        actor: who,
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        target,
        action,
    };
    let out = s.registry_command(
        reg::Access::Enabled {
            world_id: w,
            actor: Some(who),
        },
        r,
    )?;
    ensure!(out.accepted);
    Ok(out.result.unwrap())
}
fn address(s: &mut Sim, who: u32, w: &str, name: &str, action: a::Action) -> Result<a::Outcome> {
    let r = a::Request {
        request_id: format!("addr:{}", s.world.journal_revision),
        world_id: w.into(),
        actor: who,
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        target: name.into(),
        action,
    };
    s.address_command(
        a::Access::Enabled {
            world_id: w,
            actor: Some(who),
        },
        r,
    )
}
pub fn check() -> Result<()> {
    let path = std::env::args().nth(1).expect("new db");
    let path = Path::new(&path);
    ensure!(!path.exists());
    let seed = std::env::args().nth(2).unwrap().parse::<u64>()?;
    let w = &format!("joint102-{seed}");
    let mut s = Sim::create(path, pack()?, seed, 16, brain())?;
    let users = ids(&s);
    let owner = users[0];
    let reader = users[1];
    let start = s.world.residents[&owner].cash_minor;
    let site = registry(
        &mut s,
        owner,
        w,
        None,
        reg::Action::CreateSite {
            name: "Студия".into(),
            app: None,
            business_id: None,
            visibility: reg::Visibility::Public,
        },
    )?;
    let content = initial(owner).remove(0);
    let create = Action::Create {
        site_id: Some(site.id),
        route: "/start".into(),
        content: content.clone(),
    };
    // чужие контакты должны быть отклонены ещё до проверки контроля сайта
    let wrong_contacts = request(&s, w, reader, None, create.clone());
    ensure!(
        s.builder_command(access(w, Some(reader)), wrong_contacts)?
            .reason
            == Reason::Invalid
    );
    let bad = request(
        &s,
        w,
        reader,
        None,
        Action::Create {
            site_id: Some(site.id),
            route: "/start".into(),
            content: initial(reader).remove(0),
        },
    );
    ensure!(s.builder_command(access(w, Some(reader)), bad)?.reason == Reason::Unavailable);
    let id = perform(&mut s, w, owner, None, create)?;
    let addr = "circle.sim/start";
    let target = |version| a::ObjectRef {
        world_id: w.into(),
        kind: a::Kind::Page,
        id,
        site_id: Some(site.id),
        version,
    };
    let bind = |version| a::Action::Bind {
        page: target(version),
    };
    ensure!(
        address(
            &mut s,
            owner,
            w,
            "circle.sim",
            a::Action::Register {
                days: 1,
                amount_minor: 100
            }
        )?
        .accepted
    );
    ensure!(!address(&mut s, owner, w, addr, bind(1))?.accepted);
    perform(&mut s, w, owner, Some(id), Action::Publish)?;
    ensure!(address(&mut s, owner, w, addr, bind(1))?.accepted);
    let visit = a::Access::Enabled {
        world_id: w,
        actor: Some(reader),
    };
    let a::Resolution::Open { link: old } = s.read_addresses(visit, |d| d.lookup(addr, None))?
    else {
        anyhow::bail!("not public")
    };
    ensure!(old.destination == target(1));
    let reference = PageRef {
        site_id: site.id,
        page_id: id,
        world_id: w.into(),
        version: Some(1),
    };
    let first = open_page(&s, &reference)?;
    ensure!(first.content == content);
    perform(
        &mut s,
        w,
        owner,
        Some(id),
        Action::Save {
            content: initial(owner).remove(2),
        },
    )?;
    perform(&mut s, w, owner, Some(id), Action::Publish)?;
    let d = s.world.digest();
    drop(s);
    let mut s = open(path)?;
    ensure!(d == s.world.digest());
    ensure!(
        s.read_addresses(visit, |d| d.follow(&old))? == a::Resolution::Open { link: old.clone() }
    );
    ensure!(address(&mut s, owner, w, addr, bind(2))?.accepted);
    ensure!(s.read_addresses(visit, |d| d.follow(&old))? == a::Resolution::Archived);
    let a::Resolution::Open { link: new } = s.read_addresses(visit, |d| d.lookup(addr, None))?
    else {
        anyhow::bail!("missing v2")
    };
    ensure!(new.destination == target(2));
    ensure!(open_page(&s, &reference)? == first);
    let second = open_page(
        &s,
        &PageRef {
            version: Some(2),
            ..reference.clone()
        },
    )?;
    ensure!(second.content != first.content);
    registry(
        &mut s,
        owner,
        w,
        Some(site.clone()),
        reg::Action::Visibility {
            visibility: reg::Visibility::Private,
        },
    )?;
    drop(s);
    let s = open(path)?;
    ensure!(s.read_addresses(visit, |d| d.follow(&new))? == a::Resolution::Archived);
    ensure!(
        s.read_builder(access(w, None), |d| d.open(&reference))?
            .is_none()
    );
    ensure!(
        s.read_builder(access(w, Some(owner)), |d| d.workspace(id))?
            .is_none()
    );
    let fee = start - s.world.residents[&owner].cash_minor;
    ensure!(fee == 100);
    println!(
        "{}",
        json!({"seed":seed,"world_id":w,"owner":owner,"reader":reader,"site_id":site.id,"page_id":id,"old":old,"new":new,"published":[first.published_seq,second.published_seq],"private_seq":s.world.journal_revision,"domain_fee_minor":fee,"builder_fee_minor":0})
    );
    Ok(())
}
