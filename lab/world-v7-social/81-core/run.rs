//! Run only against synthetic scratch saves. Does not load a player-provided database.
use Command::*;
use Visibility::*;
use aiworld_core::{
    events::Event,
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Delta,
    pack::Pack,
    sim::Sim,
    social::accounts::*,
};
use anyhow::{Result, ensure};
use serde_json::json;
use std::{
    collections::BTreeSet,
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
    time::Instant,
};

const SAVE: &str = "synthetic-81";
static NEXT: AtomicU64 = AtomicU64::new(1);

struct Scratch(PathBuf);
impl Scratch {
    fn new() -> Self {
        let dir = std::env::temp_dir().join(format!(
            "aiworld-social81-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::create_dir(&dir).unwrap();
        Self(dir.join("world.db"))
    }
}
impl Drop for Scratch {
    fn drop(&mut self) {
        // Only the new, private scratch directory created above.
        if let Some(path) = self.0.parent() {
            let _ = std::fs::remove_dir_all(path);
        }
    }
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn create(db: &Scratch, seed: Id, n: u32) -> Sim {
    Sim::create(&db.0, pack(), seed, n, brain()).unwrap()
}
fn reopen(db: &Scratch) -> Sim {
    let mut sim = Sim::open_saved(&db.0, pack(), brain()).unwrap();
    assert!(sim.world.social_view(Viewer::Observer).is_none());
    sim.configure_social(Some(SAVE)).unwrap();
    sim
}
fn visitor(sim: &Sim) -> View<'_> {
    sim.world.social_view(Viewer::Observer).unwrap()
}
fn as_view(sim: &Sim, resident: u32, account: Id) -> View<'_> {
    sim.world
        .social_view(Viewer::As { resident, account })
        .unwrap()
}
fn details(handle: &str, visibility: Visibility, public: bool) -> Details {
    Details {
        handle: handle.into(),
        display_name: format!("Автор {handle}"),
        bio: "Фото и зарисовки из мастерской".into(),
        visibility,
        disclose_owner: public,
    }
}
fn registration(owner_id: u32, app_id: Id, handle: &str, visibility: Visibility) -> Command {
    CreateAccount {
        app_id,
        owner_kind: Owner::Resident,
        owner_id,
        details: details(handle, visibility, false),
    }
}
fn request(sim: &Sim, actor: Id, target: Id, command: Command) -> Request {
    let revision = visitor(sim).revision();
    let target_kind = match command {
        GrantEditor {} | RevokeEditor {} => Target::Resident,
        Publish { .. } => Target::Post,
        _ => Target::Account,
    };
    Request {
        request_id: format!("q-{revision}"),
        world_id: SAVE.into(),
        expected_revision: revision,
        actor_account_id: (actor > 0).then_some(actor),
        target_kind,
        target_id: target,
        command,
    }
}
fn execute(sim: &mut Sim, who: u32, actor: Id, target: Id, cmd: Command) -> Receipt {
    let q = request(sim, actor, target, cmd);
    let receipt = sim.social_change(who, q).unwrap();
    assert!(
        receipt.accepted,
        "{who}/{actor}→{target}: {:?}",
        receipt.reason
    );
    assert_eq!((receipt.cost_minutes, receipt.amount_minor), (0, 0));
    receipt
}
fn enroll(sim: &mut Sim, who: u32, id: Id, app: Id, name: &str, vis: Visibility) {
    execute(sim, who, 0, id, registration(who, app, name, vis));
}
fn post(text: &str, format: Format, visibility: Visibility) -> Command {
    Publish {
        format,
        visibility,
        text: text.into(),
    }
}

fn scripted_history(sim: &Sim) {
    // Preoccupy R6 post numbers. Scripted effects are fixtures, not autonomous decisions.
    let mut effects = vec![(5, Delta::Follow { target: 7 })];
    for id in 1..=100 {
        effects.push((
            7,
            Delta::Post {
                id,
                text: format!("Зарисовка №{id}"),
                topic: "art".into(),
                likes: 31,
                comments: 9,
                new_followers: 2,
            },
        ));
    }
    sim.store
        .append(
            sim.world.now,
            &Event::Effects {
                id: 7,
                cause: "script: old journal".into(),
                effects,
            },
        )
        .unwrap();
}

fn control(seed: u64) -> Result<serde_json::Value> {
    let db = Scratch::new();
    let s = create(&db, seed, 7);
    scripted_history(&s);
    drop(s);
    let mut sim = reopen(&db);
    let archive = visitor(&sim)
        .profile(historical_id(7), Tab::Posts, None, 1)
        .unwrap();
    let old = archive.counters.as_ref().unwrap();
    assert_eq!(
        (old.followers_known, old.followers_external_estimate),
        (1, Some(200))
    );
    assert_eq!(archive.posts[0].estimated_likes, Some(31));
    assert_eq!(visitor(&sim).apps().len(), 8);
    assert!(
        visitor(&sim)
            .disclosed(Owner::Resident, 1, None, 50)
            .is_empty()
    );
    let r = request(&sim, 0, 11, registration(1, 1, " @Atelier ", Public));
    let initial = sim.world.digest();
    assert_eq!(sim.world.validate_social(1, &r), Ok(1));
    assert_eq!(sim.world.digest(), initial);
    let first = sim.social_change(1, r.clone())?;
    assert!(first.accepted);
    assert_eq!(sim.social_change(1, r.clone())?, first);
    enroll(&mut sim, 1, 21, 2, "atelier", Followers);
    for id in [2, 3, 4, 7] {
        enroll(
            &mut sim,
            id,
            10 + Id::from(id),
            1,
            &format!("p{id}"),
            Public,
        );
    }
    for id in 3..=6 {
        enroll(
            &mut sim,
            id,
            20 + Id::from(id),
            2,
            &format!("p{id}"),
            Public,
        );
    }
    let f = request(&sim, 12, 11, Follow {});
    let linked = sim.social_change(2, f.clone())?;
    assert!(linked.accepted);
    for id in [3, 4] {
        execute(&mut sim, id, 10 + Id::from(id), 11, Follow {});
    }
    assert_eq!(as_view(&sim, 1, 11).audience(&[21]).unwrap().links, 0);
    for id in 3..=6 {
        let reader = 20 + Id::from(id);
        execute(&mut sim, id, reader, 21, FollowRequest {});
        execute(&mut sim, 1, 21, reader, Approve {});
    }
    let published = execute(
        &mut sim,
        1,
        11,
        101,
        post("Открытая мастерская", Format::ShortText, Public),
    );
    execute(
        &mut sim,
        1,
        11,
        102,
        post(
            "Код мастерской: только для подписчиков",
            Format::ShortText,
            Followers,
        ),
    );
    let summary = as_view(&sim, 1, 11).audience(&[11, 21, 11]).unwrap();
    assert_eq!(
        (summary.links, summary.unique_known, summary.unique_total),
        (7, 5, None)
    );
    let public = visitor(&sim).profile(11, Tab::Posts, None, 5).unwrap();
    let gated = visitor(&sim).profile(21, Tab::Posts, None, 5).unwrap();
    let authorized = as_view(&sim, 2, 12)
        .profile(11, Tab::Posts, None, 5)
        .unwrap();
    let ids = |p: &Page| p.posts.iter().map(|x| x.post_id).collect::<Vec<_>>();
    assert_eq!(ids(&public), vec![101]);
    assert_eq!(ids(&authorized), vec![102, 101]);
    assert_eq!(public.account.handle, gated.account.handle);
    assert!(gated.counters.is_none() && public.account.owner_id.is_none());
    assert!(as_view(&sim, 7, 17).material(1, 11, 102).is_none());
    assert!(as_view(&sim, 3, 23).material(1, 11, 102).is_none());
    sim.world.audit_social()?;
    // A temporary interaction fixture supplying only IDs. The registry, not the
    // fixture, decides whether any post or old link can be read.
    let mut likes = BTreeSet::new();
    let like_attempts = [likes.insert((13, 101)), likes.insert((13, 101))];
    assert!(as_view(&sim, 3, 13).material(1, 11, 101).is_some());
    assert_eq!(like_attempts, [true, false]);
    assert!(likes.remove(&(13, 101)));
    let comments = std::collections::BTreeMap::from([(501, (13, None)), (502, (14, Some(501)))]);
    assert!(as_view(&sim, 4, 14).material(1, 11, 101).is_some());
    assert_eq!(comments[&502].1, Some(501));
    let link = (1, 11, 102);
    assert!(
        as_view(&sim, 2, 12)
            .material(link.0, link.1, link.2)
            .is_some()
    );
    let received = as_view(&sim, 7, 17).material(link.0, link.1, link.2);
    assert!(received.is_none());
    let fixture = json!({"fixture_only":true,"like_13":like_attempts,"likes_after_unlike":likes.len(),
        "comment_501":comments[&501],"reply_502":comments[&502],
        "share":{"from":12,"to":17,"link":link,"received_text":received}});
    let digest = sim.world.digest();
    let before = visitor(&sim).revision();
    drop(sim);
    let mut sim = reopen(&db);
    assert_eq!(sim.world.digest(), digest);
    assert_eq!(
        visitor(&sim).profile(11, Tab::Posts, None, 5).unwrap(),
        public
    );
    assert_eq!(
        visitor(&sim).profile(21, Tab::Posts, None, 5).unwrap(),
        gated
    );
    assert_eq!(
        as_view(&sim, 2, 12)
            .profile(11, Tab::Posts, None, 5)
            .unwrap(),
        authorized
    );
    assert_eq!(as_view(&sim, 1, 11).audience(&[11, 21]).unwrap(), summary);
    assert_eq!(sim.social_change(2, f.clone())?, linked);
    assert_eq!(visitor(&sim).revision(), before);
    let removed = execute(&mut sim, 1, 11, 12, Revoke {});
    assert!(as_view(&sim, 2, 12).material(1, 11, 102).is_none());
    // Re-sending an old accepted request cannot restore the revoked edge.
    assert_eq!(sim.social_change(2, f.clone())?, linked);
    assert!(as_view(&sim, 2, 12).material(1, 11, 102).is_none());
    let after_revoke = as_view(&sim, 1, 11).audience(&[11, 21]).unwrap();
    assert_eq!((after_revoke.links, after_revoke.unique_known), (6, 4));
    let visible = visitor(&sim).profile(11, Tab::Followers, None, 1).unwrap();
    let next = visitor(&sim)
        .profile(11, Tab::Followers, visible.next_cursor.as_deref(), 1)
        .unwrap();
    assert_eq!(
        (visible.accounts[0].account_id, next.accounts[0].account_id),
        (14, 13)
    );
    let revoked_link = as_view(&sim, 2, 12).material(1, 11, 102);
    sim.world.audit_social()?;
    let actions: Vec<_> = sim
        .store
        .load_events()?
        .into_iter()
        .filter_map(|(_, ev)| {
            if let Event::SocialV7 { record } = ev {
                let a = record.action();
                if linked.event_ids.contains(&a.event_id)
                    || published.event_ids.contains(&a.event_id)
                {
                    return Some(serde_json::to_value(a).unwrap());
                }
            }
            None
        })
        .collect();
    assert_eq!(actions.len(), 2);
    let snapshot = json!({"seed":seed,"world_id":SAVE,"apps":visitor(&sim).apps(),
        "registration":{"request":r,"receipt":first},"follow":{"request":f,"receipt":linked},
        "public":public,"approved":authorized,"locked":gated,"audience":summary,"archived":archive,
        "reopened_revision":before,"after_revocation":{"receipt":removed,"audience":after_revoke,"link":revoked_link},
        "chain":[first.event_ids[0],linked.event_ids[0],published.event_ids[0],removed.event_ids[0]],
        "list_pages":[visible,next],"confirmed_actions":actions,"fixture_83_89":fixture});
    Ok(snapshot)
}

fn rss_bytes() -> Option<u64> {
    std::fs::read_to_string("/proc/self/status")
        .ok()?
        .lines()
        .find(|l| l.starts_with("VmHWM:"))?
        .split_whitespace()
        .nth(1)?
        .parse::<u64>()
        .ok()?
        .checked_mul(1024)
}

fn bench(seed: Id, n: u32, enabled: bool) -> Result<serde_json::Value> {
    ensure!((7..=3000).contains(&n));
    let db = Scratch::new();
    let start = Instant::now();
    let mut s = create(&db, seed, n);
    let create_us = start.elapsed().as_micros();
    let start = Instant::now();
    if enabled {
        s.configure_social(Some(SAVE))?;
        for person in 1..=n {
            for app in 1..=2 {
                enroll(
                    &mut s,
                    person,
                    app * 10000 + Id::from(person),
                    app,
                    &format!("p{person}"),
                    Public,
                );
            }
        }
        for person in 1..=n {
            for app in 1..=2 {
                for target in [1, person % n + 1, (person + 6) % n + 1]
                    .into_iter()
                    .collect::<BTreeSet<_>>()
                {
                    if person != target {
                        execute(
                            &mut s,
                            person,
                            app * 10000 + Id::from(person),
                            app * 10000 + Id::from(target),
                            Follow {},
                        );
                    }
                }
            }
        }
    }
    let commands_us = start.elapsed().as_micros();
    s.world.audit_social()?;
    let hash = s.world.digest();
    let size = s.store.event_counts()?.iter().map(|(_, n)| n).sum::<i64>();
    drop(s);
    let start = Instant::now();
    let s = if enabled {
        reopen(&db)
    } else {
        Sim::open_saved(&db.0, pack(), brain())?
    };
    let reopen_us = start.elapsed().as_micros();
    ensure!(hash == s.world.digest());
    s.world.audit_social()?;
    let mut pages = 0;
    let mut reads = Vec::new();
    let mut summary = None;
    if enabled {
        let owner = as_view(&s, 1, 10001);
        let a = owner.audience(&[10001, 20001]).unwrap();
        ensure!(a.unique_known == n as usize - 1 && a.links == a.unique_known * 2);
        summary = Some(a);
        let v = visitor(&s);
        for _ in 0..5 {
            let mut cursor = None;
            let mut seen = BTreeSet::new();
            loop {
                let start = Instant::now();
                let p = v
                    .profile(10001, Tab::Followers, cursor.as_deref(), 25)
                    .unwrap();
                reads.push(start.elapsed().as_nanos());
                pages += 1;
                for a in p.accounts {
                    ensure!(seen.insert(a.account_id));
                }
                cursor = p.next_cursor;
                if cursor.is_none() {
                    break;
                }
            }
            ensure!(seen.len() == n as usize - 1);
        }
    }
    ensure!(
        s.store.llm_call_count()? == 0 && s.world.digest() == hash && s.world.now == s.world.start
    );
    reads.sort_unstable();
    Ok(
        json!({"seed":seed,"n":n,"enabled":enabled,"create_us":create_us,"commands_us":commands_us,
        "reopen_us":reopen_us,"rows":size,"pages":pages,"p50_page_ns":reads.get(reads.len()/2),
        "p95_page_ns":reads.get(reads.len()*95/100),"peak_rss_bytes":rss_bytes(),
        "db_bytes":std::fs::metadata(&db.0)?.len(),"audience":summary,"digest":format!("{hash:016x}")}),
    )
}

// Only intentionally disclosed links from a real host-driven simulation.
fn catalog() -> Result<serde_json::Value> {
    let db = Scratch::new();
    let mut sim = create(&db, 81001, 7);
    sim.configure_social(Some(SAVE))?;
    for (id, app_id, public) in [(11, 1, true), (19, 1, false), (51, 5, true)] {
        execute(
            &mut sim,
            1,
            0,
            id,
            CreateAccount {
                app_id,
                owner_kind: Owner::Resident,
                owner_id: 1,
                details: details(if id == 19 { "ink" } else { "atelier" }, Public, public),
            },
        );
    }
    let frame = |s: &Sim| {
        let v = visitor(s);
        json!({"world_id":SAVE,"revision":v.revision(),"now_minute":s.world.now.0,
         "apps":v.apps(),"accounts":v.disclosed(Owner::Resident,1,None,50)})
    };
    let open = frame(&sim);
    assert_eq!(open["accounts"].as_array().unwrap().len(), 2);
    drop(sim);
    let mut sim = reopen(&db);
    let again = frame(&sim);
    assert_eq!(open, again);
    execute(&mut sim, 1, 51, 51, Close {});
    let closed = frame(&sim);
    assert_eq!(closed["accounts"].as_array().unwrap().len(), 1);
    execute(
        &mut sim,
        1,
        11,
        11,
        EditAccount {
            details: details("atelier", Public, false),
        },
    );
    let withdrawn = frame(&sim);
    assert!(withdrawn["accounts"].as_array().unwrap().is_empty());
    Ok(json!({"open":open,"reopened":again,"closed":closed,"withdrawn":withdrawn}))
}

fn main() -> Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    let report = match args.as_slice() {
        [] => control(81001)?,
        [mode] if mode == "catalog" => catalog()?,
        [mode, seed] if mode == "control" => control(seed.parse()?)?,
        [mode, seed, n, setting] if mode == "bench" && matches!(setting.as_str(), "off" | "on") => {
            bench(seed.parse()?, n.parse()?, setting == "on")?
        }
        _ => anyhow::bail!("catalog | control SEED | bench SEED N off|on"),
    };
    println!("{}", serde_json::to_string_pretty(&report)?);
    Ok(())
}

#[cfg(test)]
mod tests;

// Isolate the actual server feed on a scratch database, not a test double for redaction.
#[cfg(test)]
#[path = "../../../server/src/events_db.rs"]
mod events_db;
#[cfg(test)]
mod adapter {
    pub fn format_time(t: i64) -> String {
        aiworld_core::time::SimTime(t).to_string()
    }
}
