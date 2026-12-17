//! Disposable instance only. #108 native Archive, #109 real ranker, #112 real receipts.
//! All actions are assigned interventions, not autonomous events.
use aiworld_core::{
    index::{Content, Head, Index, Key, Metadata, Source, Target, Viewer, r6::Archive},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
    sources::{Access, Admission, Choice, Command, Operation, Origin, Reference, ResultInfo},
};
use anyhow::{Context, Result, ensure};
use serde_json::{Value, json};
use std::{
    io::Write,
    path::Path,
    process::{Command as Proc, Stdio},
};

fn pack() -> Result<Pack> {
    Pack::load(Path::new("data/world/kyiv-2019"))
}
fn mock() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}
fn open(path: &Path) -> Result<Sim> {
    Sim::open_saved(path, pack()?, mock())
}
fn wallet(s: &Sim) -> Vec<i64> {
    s.world.residents.values().map(|r| r.cash_minor).collect()
}
fn step(s: &mut Sim, minutes: i64) -> Result<()> {
    s.run_until(s.world.now.plus_minutes(minutes))?;
    Ok(())
}

// Re-check the exact current projection, not just a matching id. The
// additional denial simulates a host withdrawing its permission to open.
// Native R6 posts have no closed state; do not treat this as #96.
struct Gate<'a> {
    archive: Archive<'a>,
    closed: Option<u64>,
}
impl Source for Gate<'_> {
    fn head(&self) -> Option<Head<'_>> {
        self.archive.head()
    }
    fn keys(&self) -> Vec<Key> {
        self.archive.keys()
    }
    fn find(&self, v: Viewer, k: Key) -> Option<Metadata> {
        if Some(k.id) == self.closed {
            return None;
        }
        self.archive.find(v, k)
    }
    fn open(&self, v: Viewer, t: &Target) -> Option<Content<'_>> {
        self.find(v, t.key())?;
        self.archive.open(v, t)
    }
}
fn lookup(
    s: &Sim,
    world: &str,
    reader: u32,
    q: &str,
    closed: Option<u64>,
) -> Result<Vec<Reference>> {
    let revision = u64::try_from(s.world.sources.revision())?;
    let a = Archive::new(s, world, revision).context("invalid R6 index source")?;
    let source = Gate { archive: a, closed };
    let viewer = Viewer::Resident(reader);
    let before = s.world.digest();
    let mut index = Index::enabled(world);
    index.sync(&source)?;
    let hits = index.page(&source, viewer, Some(q), None, 400)?;
    let mut docs = vec![];
    for h in hits {
        let p = s
            .world
            .posts
            .iter()
            .find(|p| u64::from(p.id) == h.target.id)
            .context("missing post")?;
        docs.push(json!({
            "target":h.target,"source_seq":h.source_seq,"published_minute":h.published_minute,
            "author":p.author,"name":format!("Участник {}",p.author),"title":h.title,"text":h.text,
            "expires_minute":null,"status":"live","visibility":"public","public_context":true,"listed":true
        }));
    }
    let packet = json!({"snapshot":{"world_id":world,"revision":revision,
        "now_minute":s.world.now.0,"documents":docs},"query":q});
    let mut p = Proc::new("node")
        .args(["--experimental-default-type=module", "rank.mjs"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()?;
    p.stdin
        .take()
        .context("rank input")?
        .write_all(&serde_json::to_vec(&packet)?)?;
    let result = p.wait_with_output()?;
    ensure!(result.status.success());
    let ranked: Vec<Value> = serde_json::from_slice(&result.stdout)?;
    let mut found = vec![];
    for r in ranked {
        let t: Target = serde_json::from_value(r["target"].clone())?;
        let hit = index
            .resolve(&source, viewer, &t)
            .context("stale ranker hit")?;
        let author: u32 = serde_json::from_value(r["author"].clone())?;
        let link = s
            .own_publication(world, author, u32::try_from(t.id)?)
            .ok()
            .context("own publication")?;
        ensure!(
            hit.source_seq == u64::try_from(link.source_seq)?
                && hit.published_minute == link.at_minute
                && t.version == u64::from(link.version)
                && t.app_id == Some(8)
                && r["source_seq"] == link.source_seq
                && r["published_minute"] == link.at_minute
                && Some(t.id) != closed
        );
        let mut future = t.clone();
        future.version += 1;
        ensure!(index.resolve(&source, viewer, &future).is_none());
        found.push(link);
    }
    index.disable();
    ensure!(index.page(&source, viewer, Some(q), None, 1).is_err() && s.world.digest() == before);
    Ok(found)
}
fn access(world: &str, reader: u32) -> Access<'_> {
    Access {
        active_world: world,
        actor: reader,
        public: &|_| true,
    }
}
fn issue(
    s: &mut Sim,
    world: &str,
    actor: u32,
    r: &Reference,
    payload: Operation,
) -> Result<ResultInfo> {
    let rev = s.world.sources.revision();
    let cmd = Command {
        world_id: world.to_owned(),
        request_id: format!("q1:{actor}:{rev}"),
        actor,
        expected_minute: s.world.now.0,
        expected_revision: rev,
        target: r.clone(),
        payload,
    };
    let host = Admission {
        viewer: access(world, actor),
        approves: &|c| c == &cmd,
        free_minutes: 5,
    };
    let res = s.confirm_source(&host, cmd.clone())?;
    ensure!(
        res.accepted && res.revision == rev + 1 && res.amount_minor == 0,
        "{res:?}"
    );
    ensure!(s.confirm_source(&host, cmd.clone())? == res && s.world.sources.revision() == rev + 1);
    Ok(res)
}
fn publish(s: &mut Sim, world: &str, actor: u32, text: &str, origin: Origin) -> Result<Reference> {
    let a = s.act_now(
        actor,
        "Проверка кружка",
        vec![Primitive::Post {
            text: text.into(),
            topic: "Кружок".into(),
        }],
        s.world.now,
    )?;
    ensure!(a.len() == 1 && a[0].ok, "publish: {a:?}");
    let p = s
        .own_publication(world, actor, s.world.post_count)
        .ok()
        .context("reference")?;
    step(s, a[0].minutes)?;
    issue(s, world, actor, &p, Operation::Attribute { origin })?;
    Ok(p)
}

fn run(seed: u64, dir: &Path) -> Result<Value> {
    let db = dir.join("world.db");
    let empty = dir.join("empty.db");
    let other = dir.join("unread.db");
    let world = &format!("march-{seed}-owner");
    let mut s = Sim::create(&db, pack()?, seed, 32, mock())?;
    let cash = wallet(&s);
    let start = s.world.now.0;
    let subject = 20;
    let who = |id: u32| &s.world.residents[&id];
    let reader = (4..20)
        .find(|r| {
            [1, 2, subject].iter().all(|x| {
                !who(*x).relations.contains_key(r)
                    && !who(*r).relations.contains_key(x)
                    && !who(*r).following.contains(x)
                    && !who(*x).following.contains(r)
            })
        })
        .context("stranger")?;
    s.fork(&empty, None)?;
    let (topic, interest) = if seed < 115500 {
        ("Маяк", "гравюре")
    } else {
        [
            ("Комета", "рисованию"),
            ("Мозаика", "лепке"),
            ("Весна", "вышивке"),
        ][seed as usize % 3]
    };
    let first = publish(
        &mut s,
        world,
        1,
        &format!(
            "«{topic}» открывает занятия по {interest}. За расписанием стоит подписаться на №{subject}."
        ),
        Origin::Primary {
            subject,
            supports: true,
        },
    )?;
    let second = publish(
        &mut s,
        world,
        2,
        &format!("У меня другие сведения: кружок «{topic}» пока закрыт. Не подписывайтесь."),
        Origin::Witness {
            claim: first.clone(),
            supports: false,
        },
    )?;
    let prior = open(&empty)?;
    ensure!(lookup(&prior, world, reader, topic, None)?.is_empty());
    let viewer = access(world, reader);
    ensure!(prior.source_path(&viewer, &first).is_err());
    drop(prior);
    let hidden = lookup(&s, world, reader, topic, Some(second.id.into()))?;
    ensure!(hidden == [first.clone()]);
    let hidden_root = |r: &Reference| r.id != first.id;
    let closed = Access {
        public: &hidden_root,
        ..viewer
    };
    ensure!(s.source_path(&closed, &second).is_err());
    let viewer = access(world, reader);
    let found = lookup(&s, world, reader, topic, None)?;
    ensure!(found.len() == 2 && found.contains(&first) && found.contains(&second));
    ensure!(s.source_opinion(&viewer, &first).unwrap().choice == Choice::Unread);
    let mut reads = vec![];
    for p in &found {
        let receipt = issue(&mut s, world, reader, p, Operation::Read)?;
        step(&mut s, receipt.cost_minutes)?;
        reads.push(receipt.revision);
    }
    let split = s.source_opinion(&viewer, &first).unwrap();
    ensure!(split.choice == Choice::Verify && split.index == Some(50));
    let wait = issue(&mut s, world, reader, &first, Operation::Decide)?;
    ensure!(wait.followed.is_none());
    step(&mut s, wait.cost_minutes)?;
    let correction = publish(
        &mut s,
        world,
        2,
        &format!(
            "Поправка: «{topic}» уже работает. Расписание подтвердили, подписка на №{subject} имеет смысл."
        ),
        Origin::Correction {
            parent: second.clone(),
            supports: true,
        },
    )?;
    let after = lookup(&s, world, reader, topic, None)?;
    ensure!(
        after.len() == 3
            && after[0] == correction
            && s.source_opinion(&viewer, &first).unwrap() == split
    );
    let mut bad = first.clone();
    bad.id = second.id;
    let mut future = first.clone();
    future.version += 1;
    let mut stale = first.clone();
    stale.world_id.push('x');
    for forged in [&bad, &future, &stale] {
        ensure!(s.source_path(&viewer, forged).is_err());
    }
    s.fork(&other, None)?;
    let mut alt = open(&other)?;
    let before = s.world.residents[&subject].followers;
    let delivered = issue(&mut s, world, reader, &after[0], Operation::Read)?;
    ensure!(s.source_opinion(&viewer, &first).unwrap() == split);
    step(&mut s, delivered.cost_minutes)?;
    let updated = s.source_opinion(&viewer, &first).unwrap();
    ensure!(updated.choice == Choice::Follow && updated.index == Some(75));
    let follow = issue(&mut s, world, reader, &first, Operation::Decide)?;
    ensure!(follow.followed == Some(subject));
    step(&mut s, follow.cost_minutes)?;
    step(&mut alt, delivered.cost_minutes + follow.cost_minutes)?;
    ensure!(
        alt.world.now == s.world.now
            && alt.source_opinion(&viewer, &first).unwrap() == split
            && !alt.world.residents[&reader].following.contains(&subject)
            && s.world.residents[&reader].following.contains(&subject)
            && s.world.residents[&subject].followers == before + 1
            && alt.world.residents[&subject].followers == before
            && s.source_opinion(&access(world, 21), &first).unwrap().choice == Choice::Unread
    );
    ensure!(wallet(&s) == cash && wallet(&alt) == cash);
    let minutes = s.world.now.0 - start;
    let digest = s.world.digest();
    let final_rev = s.world.sources.revision();
    drop(alt);
    drop(s);
    let s = open(&db)?;
    ensure!(
        s.world.digest() == digest
            && s.source_opinion(&viewer, &first).unwrap() == updated
            && s.world.residents[&reader].following.contains(&subject)
            && s.world.sources.revision() == final_rev
    );
    ensure!(lookup(&s, world, reader, topic, None)? == after);
    Ok(
        json!({"seed":seed,"world_id":world,"reader":reader,"query":topic,"found":found,
        "reads":reads,"first_decision":wait.revision,"before":split,"correction":after[0],
        "corrected_read":delivered.revision,"after":updated,"follow":follow.revision,
        "revision":final_rev,"subject":subject,"followers":[before,before+1],"minutes":minutes,
        "reader_minutes":wait.cost_minutes+4+delivered.cost_minutes+follow.cost_minutes,
        "cash_delta":0,"digest":format!("{digest:016x}")}),
    )
}

fn main() -> Result<()> {
    let args = std::env::args().collect::<Vec<_>>();
    let out = Path::new(&args[2]);
    std::fs::create_dir(out)?;
    println!("{}", run(args[1].parse()?, out)?);
    Ok(())
}
