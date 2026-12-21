#[cfg(test)]
mod player178_joint {
    use super::*;
    use aiworld_core::{
        mind::{Brain, CacheMode},
        mock::MockMind,
        pack::Pack,
        sim::player::Action as PlayerAction,
    };
    use std::path::Path;
    fn submit(s: &mut Sim, key: &str, op: PlayerAction) -> Value {
        let v = s.player_view(true).unwrap();
        s.player_apply(
            key,
            v["revision"].as_i64().unwrap(),
            v["minute"].as_i64().unwrap(),
            op,
        )
        .unwrap()
    }
    #[test]
    fn browser_exposes_hero_publication_but_not_private_text_or_a_second_event() {
        let path = std::env::temp_dir().join(format!("join101-178-{}.db", std::process::id()));
        let pack =
            Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019"))
                .unwrap();
        let mut s = Sim::create(
            &path,
            pack,
            17901,
            16,
            Brain::new(Box::new(MockMind), CacheMode::Record),
        )
        .unwrap();
        let actor = submit(&mut s, "enroll-join-101", PlayerAction::Enroll)["actor"]
            .as_u64()
            .unwrap() as u32;
        let private = "Закрытая синтетическая реплика для проверки №101";
        let peer = s
            .world
            .residents
            .values()
            .find(|r| {
                r.id != actor
                    && r.alive
                    && r.age(s.world.now) >= 18
                    && !r.real
                    && !r.deployed
                    && r.body.mood >= 25.
            })
            .unwrap()
            .id;
        assert_eq!(
            submit(
                &mut s,
                "message-join-101",
                PlayerAction::Message {
                    to: peer,
                    text: private.into()
                }
            )["accepted"],
            true
        );
        s.run_until(s.world.now.plus_days(1)).unwrap();
        let text = "Локальная страница вымышленного мастера";
        let r = submit(
            &mut s,
            "publish-join-101",
            PlayerAction::PublishSite { text: text.into() },
        );
        assert_eq!(r["accepted"], true);
        let revision = s.player_view(true).unwrap()["revision"].clone();
        let scope = "joint178";
        let projected = project(&s, scope, None);
        assert_eq!(projected["world_id"], scope);
        assert!(!projected.to_string().contains(private));
        let found = projected["posts"]
            .as_array()
            .unwrap()
            .iter()
            .find(|p| p["text"] == text)
            .unwrap();
        assert_eq!(found["author"], actor);
        assert_eq!(found["visibility"], "public");
        assert_eq!(
            s.player_site(found["id"].as_u64().unwrap() as u32)
                .unwrap()
                .unwrap()["event_ref"],
            r["event_refs"][0]
        );
        assert!(projected.get("wallet_minor").is_none());
        assert_eq!(revision, s.player_view(true).unwrap()["revision"]);
        drop(s);
        let _ = std::fs::remove_file(path);
    }
}
