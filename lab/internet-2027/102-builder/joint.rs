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
fn site_reference(ref1: &PageRef) -> reg::ObjectRef {
    reg::ObjectRef {
        world_id: ref1.world_id.clone(),
        kind: reg::Kind::Site,
        id: ref1.site_id,
        version: None,
    }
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
    let mut site = registry(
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
    ensure!(first.content == without_contacts(&content));
    ensure!(first.page.owner_id.is_none() && first.author.is_none());
    let r = request(
        &s,
        w,
        owner,
        Some(id),
        Action::DiscloseOwner { allow: true },
    );
    ensure!(s.builder_command(access(w, Some(owner)), r)?.reason == Reason::Unavailable);
    let shared = |s: &Sim, visible: bool| -> Result<()> {
        let publication = open_page(s, &reference)?;
        let public_cards = s.read_builder(access(w, Some(reader)), |d| d.list(0, false))?;
        let card = public_cards.iter().find(|c| c.key.page_id == id).unwrap();
        ensure!(card.owner_id == visible.then_some(owner));
        ensure!(publication.page.owner_id == card.owner_id && publication.author == card.owner_id);
        let full = if visible {
            content.clone()
        } else {
            without_contacts(&content)
        };
        ensure!(publication.content == full && publication.published_seq == first.published_seq);
        let registered = s.read_registry(
            reg::Access::Enabled {
                world_id: w,
                actor: Some(reader),
            },
            |d| d.resolve(&site_reference(&reference)),
        )?;
        let reg::Resolution::Open { card } = registered else {
            anyhow::bail!("registry is not readable")
        };
        ensure!(card.owner == visible.then_some(reg::Owner::Resident(owner)));
        Ok(())
    };
    shared(&s, false)?;
    site = registry(
        &mut s,
        owner,
        w,
        Some(site),
        reg::Action::Visibility {
            visibility: reg::Visibility::PublicWithOwner,
        },
    )?;
    let grant_seq = s.world.journal_revision;
    shared(&s, true)?;
    let head = s.world.journal_revision;
    drop(s);
    let mut s = open(path)?;
    ensure!(s.world.journal_revision == head);
    shared(&s, true)?;
    site = registry(
        &mut s,
        owner,
        w,
        Some(site),
        reg::Action::Visibility {
            visibility: reg::Visibility::Public,
        },
    )?;
    let redact_seq = s.world.journal_revision;
    shared(&s, false)?;
    ensure!(
        s.read_addresses(visit, |d| d.follow(&old))? == a::Resolution::Open { link: old.clone() }
    );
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
    site = registry(
        &mut s,
        owner,
        w,
        Some(site),
        reg::Action::Visibility {
            visibility: reg::Visibility::Private,
        },
    )?;
    let private_seq = s.world.journal_revision;
    for k in [
        reference.clone(),
        PageRef {
            version: None,
            ..reference.clone()
        },
    ] {
        ensure!(s.read_builder(access(w, None), |d| d.open(&k))?.is_none());
    }
    ensure!(
        s.read_builder(access(w, None), |d| d.list(0, false))?
            .is_empty()
    );
    let site_id = site.id;
    registry(&mut s, owner, w, Some(site), reg::Action::Close)?;
    let closed_seq = s.world.journal_revision;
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

    // A company's identity grant is not its controller's identity grant.
    use aiworld_core::model::GodOp;
    let mut s = s;
    s.god(
        vec![owner],
        vec![GodOp::SetCash { uah: 120_000.0 }],
        "Синтетическая студия",
    )?;
    let at = s.world.now;
    let actions = s.act_now(
        owner,
        "Открыть мастерскую",
        vec![Primitive::StartBusiness {
            name: "Ремонт и цвет".into(),
            archetype: "local_service".into(),
            pitch: "Мастерская рам для рисунков".into(),
            capital_uah: 60_000.0,
        }],
        at,
    )?;
    ensure!(actions.iter().any(|a| a.ok));
    let business = s
        .world
        .businesses
        .values()
        .find(|b| b.owner == owner && b.open)
        .unwrap()
        .id;
    let company = registry(
        &mut s,
        owner,
        w,
        None,
        reg::Action::CreateSite {
            name: "Сайт мастерской".into(),
            app: None,
            business_id: Some(business),
            visibility: reg::Visibility::PublicWithOwner,
        },
    )?;
    let company_page = perform(
        &mut s,
        w,
        owner,
        None,
        Action::Create {
            site_id: Some(company.id),
            route: "/start".into(),
            content: content.clone(),
        },
    )?;
    perform(&mut s, w, owner, Some(company_page), Action::Publish)?;
    drop(s);
    let s = open(path)?;
    let company_ref = PageRef {
        site_id: company.id,
        page_id: company_page,
        ..reference
    };
    let reader_view = s.read_registry(
        reg::Access::Enabled {
            world_id: w,
            actor: Some(reader),
        },
        |d| d.resolve(&company),
    )?;
    let reg::Resolution::Open { card } = reader_view else {
        anyhow::bail!("company closed")
    };
    ensure!(card.owner == Some(reg::Owner::Business(business)));
    let company_view = open_page(&s, &company_ref)?;
    ensure!(company_view.page.owner_id.is_none() && company_view.author.is_none());
    ensure!(company_view.content == without_contacts(&content));
    println!(
        "{}",
        json!({"seed":seed,"world_id":w,"owner":owner,"reader":reader,"site_id":site_id,"page_id":id,"old":old,"new":new,"published":[first.published_seq,second.published_seq],"grant_seq":grant_seq,"redact_seq":redact_seq,"private_seq":private_seq,"closed_seq":closed_seq,"public_reads_redacted":true,"no_edition_rewritten":true,"firm_controller_redacted":true,"domain_fee_minor":fee,"builder_fee_minor":0})
    );
    Ok(())
}
