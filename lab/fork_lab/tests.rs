use super::*;

fn pack() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")
}

fn create(path: &Path, n: u32) -> Result<Sim> {
    Sim::create(
        path,
        Pack::load(&pack())?,
        u64::MAX - 23,
        n,
        Brain::new(Box::new(MockMind), CacheMode::Record),
    )
}

#[test]
fn disk_full_rolls_back_without_touching_source() -> Result<()> {
    let tmp = Scratch::new()?;
    let path = tmp.0.join("original.db");
    let empty = tmp.0.join("limited.db");
    let s = create(&path, 120)?;
    let before = s.world.digest();
    drop(Store::create(&empty)?);
    let mut limited = Connection::open(empty)?;
    let pages: i64 = limited.query_row("PRAGMA page_count", [], |r| r.get(0))?;
    limited.execute_batch(&format!("PRAGMA max_page_count={pages}"))?;
    let tx = limited.transaction()?;
    let failure = snapshot(&reader(&path)?, s.world.now, Some(&tx), &Stop::default())
        .err()
        .expect("copy exceeded page quota");
    let sqlite = failure.downcast_ref::<rusqlite::Error>().unwrap();
    assert_eq!(
        sqlite.sqlite_error_code(),
        Some(rusqlite::ErrorCode::DiskFull)
    );
    drop(tx);
    assert_eq!(
        limited.query_row("SELECT count(*) FROM events", [], |r| r.get::<_, i64>(0))?,
        0
    );
    assert_eq!(local(&path, &pack())?.world.digest(), before);
    Ok(())
}

#[test]
fn damaged_aa_and_inconsistent_prefix_are_detected() -> Result<()> {
    let tmp = Scratch::new()?;
    let path = tmp.0.join("original.db");
    let copy = tmp.0.join("branch.db");
    let s = create(&path, 5)?;
    let stop = Stop::default();
    s.fork(&copy, None)?;
    assert!(same_log(&path, &copy, &stop)?);
    let db = Connection::open(&copy)?;
    db.execute("UPDATE events SET payload='not-json' WHERE seq=2", [])?;
    assert!(!same_log(&path, &copy, &stop)?);
    assert!(local(&copy, &pack()).is_err());
    assert!(snapshot(&db, s.world.now, None, &stop).is_err());
    db.execute("DELETE FROM events WHERE seq=2", [])?;
    assert!(snapshot(&db, s.world.now, None, &stop).is_err());
    assert_eq!(local(&path, &pack())?.world.digest(), s.world.digest());
    Ok(())
}

#[test]
fn interrupted_replay_and_changed_evidence() -> Result<()> {
    let tmp = Scratch::new()?;
    let path = tmp.0.join("original.db");
    let s = create(&path, 5)?;
    let stop = Stop::default();
    let at = s.world.now;
    let source = run(reader(&path)?, at, &pack(), json!({}), &stop)?;
    assert_eq!(source["source"]["seed"], (u64::MAX - 23).to_string());
    let req = json!({"source":source["source"],"hero":1,"days":7,"action":"grant"});
    let flag = Arc::new(Stop::default());
    drop(Cancel(flag.clone()));
    assert!(run(reader(&path)?, at, &pack(), req.clone(), &flag).is_err());
    let result = run(reader(&path)?, at, &pack(), req, &stop)?;
    let mut receipt = result["recipe"].clone();
    // Browser JSON round trip turns 5000.0 into 5000.
    receipt["verify"]["event"]["ops"][0]["uah"] = json!(5000);
    assert_eq!(
        result,
        run(reader(&path)?, at, &pack(), receipt.clone(), &stop)?
    );
    receipt["verify"]["b"]["log"] = json!("mismatch");
    assert!(run(reader(&path)?, at, &pack(), receipt, &stop).is_err());
    assert_eq!(source, run(reader(&path)?, at, &pack(), json!({}), &stop)?);
    Ok(())
}

#[test]
fn shared_names_post_fork_numbers_and_death_are_not_paired() -> Result<()> {
    let tmp = Scratch::new()?;
    let path = tmp.0.join("original.db");
    let s = create(&path, 5)?;
    let stop = Stop::default();
    let src = snapshot(&reader(&path)?, s.world.now, None, &stop)?;
    let g = Cohorts::new(&src.world, 1);
    // Projection fixture: same ID belongs to different people; same name
    // reappears at yet another ID in B. The original hero died only in A.
    let mut a = src.world.clone();
    let mut b = src.world.clone();
    let mut new = b.residents[&1].clone();
    new.id = 6;
    a.residents.insert(6, new.clone());
    new.name = b.residents[&2].name.clone();
    b.residents.insert(6, new.clone());
    new.id = 7;
    b.residents.insert(7, new);
    a.residents.get_mut(&1).unwrap().alive = false;
    let read = |w: &World| Outcome::read(&path, w, &src, vec![], &stop, 1, false);
    let result = outcomes(&src.world, &g, &read(&a)?, &read(&b)?);
    assert_eq!(result["gains"], json!([0, 0, 4, 1]));
    assert!(result["hero"][0]["cash"].is_null());
    assert_eq!(result["new"][0].as_array().unwrap().len(), 1);
    assert_eq!(result["new"][1].as_array().unwrap().len(), 2);
    assert_eq!(result["world"][0]["n"], 5);
    Ok(())
}

#[test]
fn empty_history_and_scratch_cleanup_are_isolated() -> Result<()> {
    let tmp = Scratch::new()?;
    let path = tmp.0.join("empty.db");
    drop(Store::create(&path)?);
    assert!(snapshot(&reader(&path)?, SimTime(0), None, &Stop::default()).is_err());
    let other = tmp.0.join("outside.db");
    fs::write(&other, "other")?;
    let child = Scratch::new()?;
    let dir = child.0.clone();
    fs::write(dir.join("partial.db"), "partial")?;
    drop(child);
    assert!(!dir.exists() && fs::read_to_string(&other)? == "other");
    Ok(())
}

#[test]
fn forks_pin_the_effective_personality_but_never_copy_arbitrary_metadata() -> Result<()> {
    use aiworld_core::identity::{self, Mode};
    let tmp = Scratch::new()?;
    let path = tmp.0.join("original.db");
    let s = create(&path, 5)?;
    identity::set_mode(&s.store, Mode::Focus)?;
    s.store.meta_set("private", "do not copy")?;
    let dest = tmp.0.join("copy.db");
    drop(Store::create(&dest)?);
    let db = Connection::open(&dest)?;
    let before = snapshot(&reader(&path)?, s.world.now, Some(&db), &Stop::default())?;
    let copy = Store::open(&dest)?;
    assert_eq!(identity::mode(&copy)?, Mode::Focus);
    assert_eq!(copy.meta_get("private")?, None);
    assert_eq!(before.identity["modes"]["identity"], "focus");
    identity::set_mode(&s.store, Mode::Off)?;
    let after = snapshot(&reader(&path)?, s.world.now, None, &Stop::default())?;
    assert_ne!(before.identity, after.identity);
    assert_eq!(before.world.digest(), after.world.digest());
    Ok(())
}

#[test]
fn community_replicas_match_but_playable_forks_do_not_share_identity() -> Result<()> {
    use aiworld_core::communities::Command;

    let tmp = Scratch::new()?;
    let path = tmp.0.join("original.db");
    let mut s = create(&path, 12)?;
    let stop = Stop::default();
    let at = s.world.now;
    s.enable_communities(true)?;
    let hero = s.world.residents.values()
        .find(|r| r.alive && !r.real && r.age(at) >= 18).unwrap().id;
    let before = s.community_board(Some(hero))?.unwrap();
    let req = before.intent(
        hero,
        "club:owner".into(),
        None,
        Command::Found {
            channel: "Встречи в парке".into(),
            local: false,
        },
    );
    assert!(s.community_change(hero, req)?.accepted);
    let board = s.community_board(Some(hero))?.unwrap();
    let a = tmp.0.join("playable-a.db");
    let b = tmp.0.join("playable-b.db");
    s.fork(&a, None)?;
    s.fork(&b, None)?;
    // Negative control: ordinary fork intentionally creates two different logs.
    assert!(!same_log(&a, &b, &stop)?);
    let source = run(reader(&path)?, at, &pack(), json!({}), &stop)?;
    let req = json!({"source":source["source"],"hero":hero,"days":2,"action":"grant"});
    let result = run(reader(&path)?, at, &pack(), req, &stop)?;
    let proof = &result["recipe"]["verify"];
    assert_eq!(proof["a"], proof["aa"]);
    assert_eq!(proof["seq"], board.revision + 1);
    let receipt = result["recipe"].clone();
    assert_eq!(result, run(reader(&path)?, at, &pack(), receipt, &stop)?);
    assert_eq!(board, local(&path, &pack())?.community_board(Some(hero))?.unwrap());
    Ok(())
}
