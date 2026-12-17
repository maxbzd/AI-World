//! Test-only, explicit simulated host. Not an HTTP endpoint or app entitlement.
use aiworld_core::{
    history::digital as hist,
    mind::{Brain, CacheMode},
    mock::MockMind,
    pack::Pack,
    registry as reg,
    sim::Sim,
};
use anyhow::{Context, Result, bail, ensure};
use rusqlite::{Connection, OpenFlags};
use serde_json::json;
use std::path::{Path, PathBuf};
fn db(p: &Path) -> Result<Sim> {
    Sim::open_saved(
        p,
        Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))?,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
}
fn rows(p: &Path) -> Result<i64> {
    Ok(
        Connection::open_with_flags(p, OpenFlags::SQLITE_OPEN_READ_ONLY)?.query_row(
            "SELECT COUNT(*) FROM events",
            [],
            |r| r.get(0),
        )?,
    )
}
fn access(scope: &str, actor: Option<u32>) -> reg::Access<'_> {
    reg::Access::Enabled {
        world_id: scope,
        actor,
    }
}
struct Host<'a> {
    scope: &'a str,
    actor: u32,
}
impl Host<'_> {
    fn card(&self, s: &Sim, key: &reg::ObjectRef) -> Result<reg::Card> {
        match s.read_registry(access(self.scope, Some(self.actor)), |d| d.resolve(key))? {
            reg::Resolution::Open { card } if card.target.kind == reg::Kind::App => Ok(card),
            _ => bail!("registry reference not available in active world"),
        }
    }
    fn send(&self, s: &mut Sim, key: &reg::ObjectRef, c: &hist::Command) -> Result<hist::Reply> {
        let card = self.card(s, key)?;
        ensure!(
            card.target.world_id == self.scope
                && card.target.id == c.target.id
                && card.target.version == Some(c.target.version),
            "registry/version mismatch"
        );
        // This fixture explicitly permits a voluntary transfer only TO the resolved owner.
        // A #92 prototype has no service capabilities; no automatic billing or hosting.
        let allowed = match c.payload {
            hist::Payload::Action {
                action: hist::Action::Transfer { to, .. },
            } => card.owner == Some(reg::Owner::Resident(to)),
            _ => true,
        };
        s.confirm_digital(
            &hist::Admission {
                active_world: self.scope,
                actor: self.actor,
                app_id: card.target.id,
                version: card.target.version.context("version")?,
                allowed,
                free_minutes: 60,
            },
            c.clone(),
        )
    }
    fn command(
        &self,
        s: &Sim,
        key: &reg::ObjectRef,
        request: &str,
        kind: hist::Kind,
        payload: hist::Payload,
    ) -> Result<hist::Command> {
        let k = self.card(s, key)?.target;
        Ok(hist::Command {
            request_id: request.into(),
            actor: self.actor,
            world_id: self.scope.into(),
            expected_revision: s.world.journal_revision,
            expected_minute: s.world.now.0,
            kind,
            payload,
            target: hist::AppRef {
                kind: hist::TargetKind::App,
                world_id: k.world_id,
                id: k.id,
                version: k.version.context("version")?,
            },
        })
    }
}
fn main() -> Result<()> {
    let mut args = std::env::args().skip(1);
    let src = PathBuf::from(args.next().context("synthetic off198 save")?);
    let dir = PathBuf::from(args.next().context("new output dir")?);
    let foreign = PathBuf::from(args.next().context("second synthetic world")?);
    std::fs::create_dir(&dir)?;
    let p = dir.join("world.db");
    let f = dir.join("other.db");
    std::fs::copy(src, &p)?;
    std::fs::copy(foreign, &f)?;
    let mut s = db(&p)?;
    let mut other = db(&f)?;
    // Trusted lab host binds these isolated files to different slots, not to their seeds.
    let scope = String::from("slot-one");
    let other_scope = String::from("slot-two");
    let (owner, work) = s
        .world
        .residents
        .values()
        .filter(|r| r.alive)
        .find_map(|r| {
            r.works
                .iter()
                .find(|w| w.kind == "app" && w.published.is_some())
                .map(|w| (r.id, w.id))
        })
        .context("published work")?;
    let payer = s
        .world
        .residents
        .values()
        .filter(|r| r.id != owner && r.alive && r.age(s.world.now) >= 18 && r.cash_minor > 12345)
        .max_by_key(|r| r.cash_minor)
        .context("payer")?
        .id;
    let money = |s: &Sim| {
        (
            s.world.residents[&payer].cash_minor,
            s.world.residents[&owner].cash_minor,
        )
    };
    let reg_cmd = reg::Request {
        request_id: "register".into(),
        world_id: scope.clone(),
        actor: owner,
        expected_revision: s.world.journal_revision,
        expected_minute: s.world.now.0,
        target: None,
        action: reg::Action::PublishWork {
            work_id: work,
            business_id: None,
            visibility: reg::Visibility::PublicWithOwner,
        },
    };
    let start = rows(&p)?;
    let disabled = s.registry_command(reg::Access::Disabled, reg_cmd.clone())?;
    ensure!(disabled.reason == reg::Reason::Disabled && start == rows(&p)?);
    let entry = s.registry_command(access(&scope, Some(owner)), reg_cmd.clone())?;
    ensure!(entry.accepted && entry.event_ids == [start + 1]);
    let key = entry.result.context("registered")?.latest();
    let host = Host {
        scope: &scope,
        actor: payer,
    };
    let seen = rows(&p)?;
    for _ in 0..3 {
        ensure!(host.card(&s, &key)?.owner == Some(reg::Owner::Resident(owner)));
    }
    ensure!(seen == rows(&p)?);
    let other_host = Host {
        scope: &other_scope,
        actor: payer,
    };
    let installs = host.command(
        &s,
        &key,
        "install",
        hist::Kind::Install,
        hist::Payload::Install { installed: true },
    )?;
    let (other_owner, other_work) = other
        .world
        .residents
        .values()
        .filter(|r| r.alive)
        .find_map(|r| {
            r.works
                .iter()
                .find(|w| w.kind == "app" && w.published.is_some())
                .map(|w| (r.id, w.id))
        })
        .context("second published app")?;
    let mut other_reg = reg_cmd.clone();
    other_reg.world_id = other_scope.clone();
    other_reg.actor = other_owner;
    other_reg.expected_revision = other.world.journal_revision;
    other_reg.expected_minute = other.world.now.0;
    other_reg.action = reg::Action::PublishWork {
        work_id: other_work,
        business_id: None,
        visibility: reg::Visibility::PublicWithOwner,
    };
    let other_key = other
        .registry_command(access(&other_scope, Some(other_owner)), other_reg)?
        .result
        .context("other registration")?
        .latest();
    ensure!(other_host.card(&other, &other_key)?.owner == Some(reg::Owner::Resident(other_owner)));
    let collision = key.id == other_key.id;
    if s.world.seed == other.world.seed {
        ensure!(
            collision,
            "same-seed copied fixture should deliberately collide"
        );
    }
    let ocount = rows(&f)?;
    ensure!(other_host.send(&mut other, &key, &installs).is_err() && rows(&f)? == ocount);
    if collision {
        ensure!(
            other_host.send(&mut other, &other_key, &installs)?.reason == hist::Reason::WrongScope
                && rows(&f)? == ocount
        );
    }
    ensure!(host.send(&mut s, &key, &installs)?.event_refs == [start + 2]);
    let grant = host.command(
        &s,
        &key,
        "grant",
        hist::Kind::Permission,
        hist::Payload::Permission { allowed: true },
    )?;
    ensure!(host.send(&mut s, &key, &grant)?.event_refs == [start + 3]);
    let before = money(&s);
    let pay = host.command(
        &s,
        &key,
        "transfer",
        hist::Kind::Action,
        hist::Payload::Action {
            action: hist::Action::Transfer {
                to: owner,
                amount_minor: 12345,
            },
        },
    )?;
    let mut bad = pay.clone();
    bad.payload = hist::Payload::Action {
        action: hist::Action::Transfer {
            to: payer,
            amount_minor: 12345,
        },
    };
    ensure!(
        host.send(&mut s, &key, &bad)?.reason == hist::Reason::PermissionDenied
            && money(&s) == before
    );
    let first = host.send(&mut s, &key, &pay)?;
    ensure!(
        first.accepted && first.event_refs == [start + 4],
        "paid action failed: {first:?}"
    );
    let after = money(&s);
    ensure!(after == (before.0 - 12345, before.1 + 12345) && first.amount_minor == 12345);
    ensure!(
        first == host.send(&mut s, &key, &pay)? && money(&s) == after && rows(&p)? == start + 4
    );
    let digest = s.world.digest();
    drop(s);
    let mut s = db(&p)?;
    ensure!(s.world.digest() == digest);
    ensure!(
        first == host.send(&mut s, &key, &pay)? && money(&s) == after && rows(&p)? == start + 4
    );
    ensure!(
        s.registry_command(access(&scope, Some(owner)), reg_cmd)?
            .event_ids
            == [start + 1]
    );
    let e = s
        .digital_evidence(&scope, payer, "transfer")?
        .context("receipt")?;
    ensure!(
        e.source_refs == [start + 2, start + 3]
            && e.target == pay.target
            && e.seq == start + 4
            && host.card(&s, &key)?.owner == Some(reg::Owner::Resident(owner))
            && rows(&p)? == start + 4
    );
    println!(
        "{}",
        json!({"seed":s.world.seed,"owner":owner,"payer":payer,"target":key,"registry_seq":entry.event_ids,"digital_receipt":e,"before":before,"after":after,"prefix":start,"rows_after":rows(&p)?,"repeat_writes":0,"foreign_writes":0,"same_id_control":collision,"read_writes":0,"restart_digest":format!("{digest:016x}")})
    );
    Ok(())
}
