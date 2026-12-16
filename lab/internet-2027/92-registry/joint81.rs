//! Temporary compatibility probe: only compile on #92 plus #81's core.
//! Does not install a platform, duplicate accounts or look behind the public view.
use aiworld_core::{
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    registry::{Access, Action, Kind, ObjectRef, Owner, PublicLink, Request, Visibility},
    sim::Sim,
    social::accounts as social,
};
use anyhow::{Result, ensure};
use std::path::Path;
const HOST: &str = "joint-92";

fn view(s: &Sim) -> social::View<'_> {
    s.world.social_view(social::Viewer::Observer).unwrap()
}
fn access() -> Access<'static> {
    Access::Enabled {
        world_id: HOST,
        actor: None,
    }
}
fn public(s: &Sim, id: u64) -> Result<Vec<u64>> {
    let account = ObjectRef {
        world_id: HOST.into(),
        kind: Kind::Account,
        id,
        version: None,
    };
    let observer = view(s);
    ensure!(observer.revision() == s.world.journal_revision as u64);
    s.read_registry(access(), |d| {
        d.by_account(&account, |key| {
            let a = observer.account(key.id)?;
            if a.status != social::Status::Live || a.visibility != social::Visibility::Public {
                return None;
            }
            let app = observer
                .apps()
                .into_iter()
                .find(|p| p.app_id == a.app_id && p.status == social::Status::Live)?;
            let owner = match a.owner_kind? {
                social::Owner::Resident => Owner::Resident(a.owner_id?),
                social::Owner::Business => Owner::Business(a.owner_id?),
                social::Owner::System => return None,
            };
            Some(PublicLink {
                account: key.clone(),
                owner,
                handle: a.handle,
                app: ObjectRef {
                    world_id: HOST.into(),
                    kind: Kind::App,
                    id: app.app_id,
                    version: Some(app.version.into()),
                },
            })
        })
        .map(|r| r.objects.into_iter().map(|c| c.target.id).collect())
        .unwrap_or_default()
    })
}

fn change(s: &mut Sim, id: u64, command: social::Command) -> Result<()> {
    let revision = view(s).revision();
    let r = social::Request {
        world_id: HOST.into(),
        request_id: format!("account-{revision}"),
        actor_account_id: (!matches!(command, social::Command::CreateAccount { .. })).then_some(id),
        expected_revision: revision,
        target_kind: social::Target::Account,
        target_id: id,
        command,
    };
    let receipt = s.social_change(1, r)?;
    ensure!(receipt.accepted, "{:?}", receipt.reason);
    Ok(())
}

fn main() -> Result<()> {
    let out = std::env::args().nth(1).expect("new test database");
    let pack =
        || Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"));
    let brain = || Brain::new(Box::new(MockMind), CacheMode::Record);
    let mut s = Sim::create(Path::new(&out), pack()?, 92001, 12, brain())?;
    s.configure_social(Some(HOST))?;
    let details = |disclose_owner| social::Details {
        handle: "atelier".into(),
        display_name: "Мастер".into(),
        bio: String::new(),
        visibility: social::Visibility::Public,
        disclose_owner,
    };
    let mut sites = vec![];
    for (id, app_id) in [(11, 1), (51, 5)] {
        change(
            &mut s,
            id,
            social::Command::CreateAccount {
                app_id,
                owner_kind: social::Owner::Resident,
                owner_id: 1,
                details: details(true),
            },
        )?;
        let r = Request {
            world_id: HOST.into(),
            request_id: format!("site-{id}"),
            actor: 1,
            expected_revision: s.world.journal_revision,
            expected_minute: s.world.now.0,
            target: None,
            action: Action::CreateSite {
                name: "Мастерская".into(),
                app: None,
                business_id: None,
                visibility: Visibility::PublicWithOwner,
            },
        };
        let receipt = s.registry_command(
            Access::Enabled {
                world_id: HOST,
                actor: Some(1),
            },
            r,
        )?;
        ensure!(receipt.accepted, "{receipt:?}");
        sites.push(receipt.result.unwrap().id);
    }
    ensure!(public(&s, 11)? == sites && public(&s, 51)? == sites);
    let digest = s.world.digest();
    drop(s);
    let mut s = Sim::open_saved(Path::new(&out), pack()?, brain())?;
    s.configure_social(Some(HOST))?;
    ensure!(s.world.digest() == digest && public(&s, 11)? == sites && public(&s, 51)? == sites);
    change(&mut s, 51, social::Command::Close {})?;
    ensure!(public(&s, 11)? == sites && public(&s, 51)?.is_empty());
    change(
        &mut s,
        11,
        social::Command::EditAccount {
            details: details(false),
        },
    )?;
    ensure!(public(&s, 11)?.is_empty() && public(&s, 51)?.is_empty());
    drop(s);
    let mut s = Sim::open_saved(Path::new(&out), pack()?, brain())?;
    s.configure_social(Some(HOST))?;
    ensure!(public(&s, 11)?.is_empty() && public(&s, 51)?.is_empty());
    println!(
        "world={HOST} seed=92001 account_ids=11,51 site_ids={sites:?} grants=2,2,1,0,0 revision={} minute={}",
        s.world.journal_revision, s.world.now.0
    );
    Ok(())
}
