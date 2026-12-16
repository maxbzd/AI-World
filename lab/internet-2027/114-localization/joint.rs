//! Compiled only in a disposable tree containing dependency modules 97 + 108.
use aiworld_core::{
    catalog::{Language as Ui, Mode, Scope, Start},
    index::{Index, Viewer, r6::Archive},
    localization::{Language, Translation, analyze},
    mind::{Brain, CacheMode},
    mock::MockMind,
    model::Primitive,
    pack::Pack,
    sim::Sim,
};
use anyhow::{Context, Result, ensure};
use serde_json::json;
use std::path::{Path, PathBuf};

fn pack() -> Result<Pack> {
    Pack::load(Path::new("data/world/kyiv-2019"))
}
fn brain() -> Brain {
    Brain::new(Box::new(MockMind), CacheMode::Record)
}

fn verify(s: &Sim, id: &str, controlled: bool) -> Result<()> {
    let old = s.store.load_events()?;
    let scope = Scope::current(s, id)?;
    let rev = s
        .store
        .localization_revision(s.world.now.0)
        .context("unavailable")?;
    ensure!(scope.revision() as u64 == rev && scope.now() == s.world.now);
    for (a, b, key) in [
        ("Twitter", "Твіттер", "x"),
        ("Telegram", "Телеграм", "telegram"),
        ("Discord", "Діскорд", "discord"),
    ] {
        let ru = scope.inspect(Ui::Ru, Some(a))?;
        let uk = scope.inspect(Ui::Uk, Some(b))?;
        ensure!(ru.len() == 1 && uk.len() == 1);
        ensure!(
            ru[0].service_key == key && uk[0].service_key == key && ru[0].purpose != uk[0].purpose
        );
    }
    let archive = Archive::new(s, id, rev).context("incomplete R6 archive")?;
    let mut idx = Index::enabled(id);
    idx.sync(&archive)?;
    let viewer = Viewer::Resident(2);
    let found = idx.page(&archive, viewer, None, None, 512)?;
    ensure!(
        !found.is_empty()
            && found.len() == s.world.posts.iter().filter(|p| p.at <= s.world.now).count()
    );
    let mut translated = 0;
    let mut relevant = Vec::new();
    for candidate in &found {
        let hit = idx
            .resolve(&archive, viewer, &candidate.target)
            .context("not current")?;
        ensure!(hit.target.app_id == Some(8) && hit.target.version == 1 && hit.language.is_none());
        let post = s
            .world
            .posts
            .iter()
            .find(|p| p.id as u64 == hit.target.id)
            .context("wrong post")?;
        ensure!(post.text == hit.text && post.at.0 == hit.published_minute);
        let (time, ev) = &old[hit.source_seq as usize - 1];
        ensure!(
            *time == post.at
                && matches!(ev,aiworld_core::events::Event::ActionResolved{id,..} if *id==post.author)
        );
        let mut stale = hit.target.clone();
        stale.version += 1;
        ensure!(idx.resolve(&archive, viewer, &stale).is_none());
        let mut wrong = hit.target.clone();
        wrong.world_id = "another-copy".into();
        ensure!(idx.resolve(&archive, viewer, &wrong).is_none());
        // No client-provided post data, no access through another viewer.
        let info = analyze(hit.text);
        if let Translation::Translated { text, .. } = info.translate(Language::Uk, true) {
            translated += 1;
            if controlled && info.languages().len() == 2 {
                ensure!(text == "Київ · Новина: Майстерня не відкрита. Ціна: 41,50 ₴");
                relevant.push(json!({"target":hit.target,"source_seq":hit.source_seq,
                    "author":post.author,"minute":hit.published_minute,"original":hit.text,"uk":text}));
            }
        }
    }
    if controlled {
        ensure!(scope.mode() == Mode::Modern && relevant.len() == 1);
        ensure!(idx.page(&archive, viewer, Some("Новина"), None, 10)?.len() == 1);
        ensure!(
            idx.page(&archive, viewer, Some("Секретка"), None, 10)?
                .is_empty()
        );
    }
    idx.disable();
    ensure!(idx.page(&archive, viewer, None, None, 1).is_err() && old == s.store.load_events()?);
    println!(
        "{}",
        json!({"world":id,"seed":s.world.seed,"revision":rev,"mode":scope.mode(),"catalog_checks":3,
        "public":found.len(),"translated":translated,"stale_and_wrong_world_rejected":found.len()*2,"evidence":relevant})
    );
    Ok(())
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    let db = PathBuf::from(&args[1]);
    let seed = args[2].parse()?;
    let mut s = Start {
        catalog: Mode::Modern,
        ..Default::default()
    }
    .create(&db, pack()?, seed, 24, brain())?;
    s.run_until(s.world.now.plus_days(14))?;
    s.run_until(s.world.now.plus_days(1))?;
    let author = s
        .world
        .residents
        .values()
        .find(|r| {
            r.alive && r.age(s.world.now) >= 18 && r.id != 2 && r.posts_today(s.world.now) == 0
        })
        .context("no author")?
        .id;
    for action in [
        Primitive::Message {
            to: 2,
            text: "Київ · Секретка: Майстерня відкрита. Ціна: 15 ₴".into(),
        },
        Primitive::Post {
            text: "Київ · Новина: Мастерская не открыта. Ціна: 41,50 ₴".into(),
            topic: "community".into(),
        },
    ] {
        let result = s.act_now(author, "notice", vec![action], s.world.now)?;
        ensure!(result[0].ok && !result[0].effects.is_empty());
    }
    verify(&s, "joint-edition", true)?;
    drop(s);
    verify(
        &Sim::open_saved(&db, pack()?, brain())?,
        "joint-edition",
        true,
    )?;
    for (i, source) in args.iter().skip(3).enumerate() {
        let copy = db.with_extension(format!("old-{i}.db"));
        ensure!(!copy.exists());
        std::fs::copy(source, &copy)?;
        verify(
            &Sim::open_saved(&copy, pack()?, brain())?,
            &format!("legacy-{i}"),
            false,
        )?;
    }
    Ok(())
}
