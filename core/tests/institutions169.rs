//! Real Sim, Judge, SQLite and saved replay. The scenario supplies intentions, not outcomes.
use aiworld_core::{
    mind::{Brain, CacheMode, Mind, ReflectRequest, ReflectResponse},
    model::{GodOp, Primitive},
    pack::Pack,
    sim::Sim,
    society::{
        Action,
        institutions::{Choice::*, Floor, Move, Phase, Target, View},
    },
    time::SimTime,
};
use std::{
    path::{Path, PathBuf},
    process::Command,
};
struct Quiet;
impl Mind for Quiet {
    fn decompose(
        &self,
        _: &aiworld_core::mind::DecomposeRequest,
    ) -> anyhow::Result<Vec<Primitive>> {
        Ok(vec![])
    }
    fn social(&self, _: &aiworld_core::mind::SocialRequest) -> anyhow::Result<f64> {
        Ok(0.8)
    }
    fn name(&self) -> &str {
        "offline-scenario-169"
    }
    fn reflect(&self, _: &ReflectRequest) -> anyhow::Result<ReflectResponse> {
        Ok(ReflectResponse {
            lookup: None,
            thought: "Тихий день".into(),
            intents: vec![],
            actions: vec![],
        })
    }
}
fn brain() -> Brain {
    Brain::new(Box::new(Quiet), CacheMode::Record)
}
fn pack() -> Pack {
    Pack::load(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../data/world/kyiv-2019")).unwrap()
}
struct Case {
    sim: Sim,
    path: PathBuf,
    root: PathBuf,
}
impl Drop for Case {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.root);
    }
}
impl Case {
    fn new(name: &str) -> Self {
        let root = std::env::temp_dir().join(format!("aiworld169-{}-{name}", std::process::id()));
        std::fs::create_dir(&root).unwrap();
        let path = root.join("world.db");
        let seed = std::env::var("AIWORLD_169_TEST_SEED")
            .ok()
            .and_then(|s| s.parse().ok())
            .unwrap_or(169);
        let mut sim = Sim::create(&path, pack(), seed, 8, brain()).unwrap();
        sim.god(
            (1..=8).collect(),
            vec![GodOp::SetAge { years: 30 }],
            "Контрольный состав",
        )
        .unwrap();
        Self { sim, path, root }
    }
    fn reload(&mut self) {
        self.sim = Sim::open_saved(&self.path, pack(), brain()).unwrap();
    }
    fn act(&mut self, id: u32, p: Primitive, ok: bool) {
        assert_eq!(
            aiworld_core::llm::parse_action(&serde_json::to_value(&p).unwrap()),
            p
        );
        let a = self
            .sim
            .act_now(id, "Проверка намерения", vec![p], self.sim.world.now)
            .unwrap()
            .remove(0);
        assert_eq!(a.ok, ok, "{a:?}");
        if !ok {
            assert!(a.effects.is_empty());
            assert_eq!(a.minutes, 0);
        }
    }
    fn club(&mut self, name: &str, ids: &[u32]) -> u32 {
        let owner = ids[0];
        self.act(
            owner,
            Primitive::CreateGroup {
                name: name.into(),
                topic: "досуг".into(),
            },
            true,
        );
        let g = self.sim.world.last_group;
        for &i in &ids[1..] {
            self.act(i, Primitive::JoinGroup { group: g }, true);
        }
        g
    }
    fn view(&self, g: u32, id: u32) -> Option<View> {
        let w = &self.sim.world;
        w.society
            .institutions
            .view(&w.residents, &w.groups[&g], id, w.now)
    }
    fn run(&mut self, t: SimTime) {
        self.sim.run_until(t).unwrap();
        assert_eq!(self.sim.world.now, t)
    }
    fn cmd(&mut self, g: u32, id: u32, change: Move, ok: bool) {
        let serial = self.view(g, id).map_or(0, |v| v.serial);
        self.act(
            id,
            Primitive::Society {
                action: Action::Charter {
                    group: g,
                    serial,
                    change,
                },
            },
            ok,
        );
    }
    fn draft(&mut self, g: u32, id: u32, target: Target, quorum: u8) -> u32 {
        self.cmd(
            g,
            id,
            Move::Propose {
                target,
                reason: "Изменить право вносить предложения".into(),
                quorum,
                days: 1,
            },
            true,
        );
        self.view(g, id).unwrap().proposal.unwrap()
    }
    fn floor(&self, g: u32, id: u32) -> bool {
        let w = &self.sim.world;
        w.society
            .validate(
                w,
                id,
                w.now,
                w.residents[&id].cash_minor,
                &Action::Motion {
                    group: g,
                    text: "Проведём воскресную встречу".into(),
                },
            )
            .is_ok()
    }
}
// Keep the environment switch scoped to a separate process, never mutate global state in parallel tests.
fn opt_in(test: &str) -> bool {
    if std::env::var("AIWORLD_169_CASE").as_deref() == Ok(test) {
        return true;
    }
    let s = Command::new(std::env::current_exe().unwrap())
        .args(["--exact", test, "--nocapture"])
        .env("AIWORLD_169_CASE", test)
        .env("AIWORLD_INSTITUTIONS", "open")
        .status()
        .unwrap();
    assert!(s.success());
    false
}
#[test]
fn dated_rights_restore_and_saved_game() {
    if !opt_in("dated_rights_restore_and_saved_game") {
        return;
    }
    let mut c = Case::new("date");
    let g = c.club("Литературный клуб", &[1, 2, 3, 4]);
    let other = c.club("Второй клуб", &[2, 4, 5]);
    let start = c.sim.world.now;
    let p = c.draft(g, 2, Target::Set(Floor::Chair), 100);
    c.cmd(
        g,
        3,
        Move::Discuss {
            proposal: p,
            text: "Разные смены: предлагаю 50%.".into(),
        },
        true,
    );
    c.cmd(
        g,
        2,
        Move::Amend {
            proposal: p,
            quorum: 50,
            days: 1,
        },
        true,
    );
    c.cmd(g, 2, Move::Open { proposal: p }, true);
    c.cmd(
        g,
        2,
        Move::Amend {
            proposal: p,
            quorum: 1,
            days: 1,
        },
        false,
    );
    assert_eq!(c.view(g, 2).unwrap().yes, 0);
    c.cmd(
        g,
        1,
        Move::Cast {
            proposal: p,
            choice: Yes,
        },
        true,
    );
    c.cmd(
        g,
        2,
        Move::Cast {
            proposal: p,
            choice: Yes,
        },
        true,
    );
    c.cmd(
        g,
        3,
        Move::Cast {
            proposal: p,
            choice: No,
        },
        true,
    );
    c.cmd(
        g,
        4,
        Move::Cast {
            proposal: p,
            choice: Abstain,
        },
        true,
    );
    c.cmd(
        g,
        4,
        Move::Cast {
            proposal: p,
            choice: Yes,
        },
        false,
    );
    c.run(start.plus_days(1));
    let v = c.view(g, 2).unwrap();
    assert_eq!(
        (v.phase, v.yes, v.no, v.abstained),
        (Some(Phase::Scheduled), 2, 1, 1)
    );
    assert!(c.floor(g, 2));
    c.cmd(
        g,
        2,
        Move::Cast {
            proposal: p,
            choice: Yes,
        },
        false,
    );
    c.reload();
    assert_eq!(c.view(g, 2).unwrap(), v);
    c.run(start.plus_days(2));
    assert!(!c.floor(g, 2));
    assert!(c.floor(g, 1));
    assert!(c.floor(other, 4));
    c.act(
        2,
        Primitive::Society {
            action: Action::Motion {
                group: g,
                text: "Обычное предложение".into(),
            },
        },
        false,
    );
    c.cmd(g, 1, Move::Transfer { to: 3 }, true);
    assert!(c.floor(g, 3));
    assert!(!c.floor(g, 1));
    assert_eq!(c.sim.world.groups[&g].founder, 1);
    assert_eq!(
        c.sim.world.groups[&g].chair(),
        Some(3),
        "all native consumers must see the delegated organizer"
    );
    let restore = c.draft(g, 2, Target::Restore(0), 50);
    c.cmd(g, 2, Move::Open { proposal: restore }, true);
    for i in [2, 3] {
        c.cmd(
            g,
            i,
            Move::Cast {
                proposal: restore,
                choice: Yes,
            },
            true,
        );
    }
    c.run(start.plus_days(4));
    c.reload();
    let v = c.view(g, 2).unwrap();
    assert_eq!((v.current.number, v.current.floor), (2, Floor::Members));
    assert_eq!(v.versions.len(), 3);
    assert!(c.floor(g, 2));
    println!(
        "TRACE group={g} effective_minute={} versions={} other_floor_unchanged=true",
        v.current.since.0,
        v.versions.len()
    );
}
#[test]
fn tie_quorum_electorate_and_isolation() {
    if !opt_in("tie_quorum_electorate_and_isolation") {
        return;
    }
    let mut c = Case::new("tie");
    let a = c.club("Соседи", &[1, 2, 3]);
    let b = c.club("Вечерний клуб", &[2, 3, 4]);
    let now = c.sim.world.now;
    let pa = c.draft(a, 1, Target::Set(Floor::Chair), 50);
    let pb = c.draft(b, 2, Target::Set(Floor::Chair), 100);
    c.cmd(a, 1, Move::Open { proposal: pa }, true);
    c.cmd(b, 2, Move::Open { proposal: pb }, true);
    c.cmd(
        a,
        1,
        Move::Cast {
            proposal: pa,
            choice: Yes,
        },
        true,
    );
    c.cmd(
        a,
        2,
        Move::Cast {
            proposal: pa,
            choice: No,
        },
        true,
    );
    c.cmd(
        b,
        3,
        Move::Cast {
            proposal: pb,
            choice: Yes,
        },
        true,
    );
    assert!(c.view(a, 4).is_none());
    c.act(4, Primitive::JoinGroup { group: a }, true);
    c.cmd(
        a,
        4,
        Move::Cast {
            proposal: pa,
            choice: Yes,
        },
        false,
    );
    c.act(2, Primitive::LeaveGroup { group: a }, true);
    assert!(c.view(a, 2).is_none());
    c.act(2, Primitive::JoinGroup { group: a }, true);
    c.cmd(
        a,
        2,
        Move::Cast {
            proposal: pa,
            choice: Yes,
        },
        false,
    );
    c.run(now.plus_days(1));
    c.reload();
    assert_eq!(c.view(a, 1).unwrap().phase, Some(Phase::Tie));
    assert_eq!(c.view(b, 3).unwrap().phase, Some(Phase::NoQuorum));
    assert_eq!(c.view(b, 3).unwrap().current.number, 0);
    assert!(c.floor(a, 3));
}
#[test]
fn withdrawal_alternative_transfer_and_stale_revision() {
    if !opt_in("withdrawal_alternative_transfer_and_stale_revision") {
        return;
    }
    let mut c = Case::new("fork");
    let g = c.club("Озеленение", &[1, 2, 3]);
    let p = c.draft(g, 2, Target::Set(Floor::Chair), 60);
    let stale = Primitive::Society {
        action: Action::Charter {
            group: g,
            serial: 0,
            change: Move::Withdraw { proposal: p },
        },
    };
    c.act(2, stale, false);
    c.cmd(g, 3, Move::Withdraw { proposal: p }, false);
    c.cmd(g, 2, Move::Withdraw { proposal: p }, true);
    let p = c.draft(g, 2, Target::Set(Floor::Chair), 50);
    c.act(2, Primitive::LeaveGroup { group: g }, true);
    assert_eq!(c.view(g, 1).unwrap().proposal, None);
    c.cmd(g, 1, Move::Open { proposal: p }, false);
    c.cmd(g, 3, Move::Transfer { to: 1 }, false);
    c.cmd(g, 1, Move::Transfer { to: 8 }, false);
    c.cmd(
        g,
        3,
        Move::Alternative {
            name: "Независимые садоводы".into(),
            mission: "Выбирать другой порядок обсуждения".into(),
        },
        true,
    );
    let fork = c.sim.world.last_group;
    assert!(fork != g);
    assert_eq!(
        c.sim.world.groups[&fork]
            .members
            .iter()
            .copied()
            .collect::<Vec<_>>(),
        vec![3]
    );
    assert!(c.sim.world.groups[&g].members.contains(&3));
    assert!(c.view(fork, 1).is_none());
    c.act(3, Primitive::LeaveGroup { group: g }, true);
    c.reload();
    assert!(c.view(g, 3).is_none());
    assert!(c.view(fork, 3).is_some());
}

#[test]
fn corrupted_receipt_is_not_a_valid_save() {
    if !opt_in("corrupted_receipt_is_not_a_valid_save") {
        return;
    }
    let mut c = Case::new("receipt");
    let g = c.club("Архив", &[1, 2, 3]);
    let p = c.draft(g, 2, Target::Set(Floor::Chair), 50);
    c.cmd(g, 2, Move::Open { proposal: p }, true);
    c.cmd(
        g,
        1,
        Move::Cast {
            proposal: p,
            choice: Yes,
        },
        true,
    );
    let db = rusqlite::Connection::open(&c.path).unwrap();
    let (seq, txt): (i64, String) = db
        .query_row(
            "SELECT seq,payload FROM events WHERE kind='action_resolved' ORDER BY seq DESC LIMIT 1",
            [],
            |r| Ok((r.get(0)?, r.get(1)?)),
        )
        .unwrap();
    let mut v: serde_json::Value = serde_json::from_str(&txt).unwrap();
    v["actions"][0]["minutes"] = 0.into();
    db.execute(
        "UPDATE events SET payload=? WHERE seq=?",
        rusqlite::params![v.to_string(), seq],
    )
    .unwrap();
    drop(db);
    let result = Sim::open_saved(&c.path, pack(), brain());
    assert!(result.is_err(), "corrupted receipt accepted");
    println!("corrupt saved receipt correctly rejected at journal seq {seq}");
}

#[test]
fn distinct_worlds_and_public_projection() {
    if !opt_in("distinct_worlds_and_public_projection") {
        return;
    }
    let mut a = Case::new("north");
    let mut b = Case::new("south");
    let ga = a.club("Чайная", &[1, 2, 3]);
    let gb = b.club("Чайная", &[1, 2, 3]);
    assert_eq!(ga, gb);
    let secret = "Уникальное предложение: черничный пирог";
    a.cmd(
        ga,
        2,
        Move::Propose {
            target: Target::Set(Floor::Chair),
            reason: secret.into(),
            quorum: 50,
            days: 1,
        },
        true,
    );
    let p = a.view(ga, 2).unwrap().proposal.unwrap();
    a.cmd(
        ga,
        1,
        Move::Discuss {
            proposal: p,
            text: "Личные заметки про чернику".into(),
        },
        true,
    );
    a.cmd(ga, 2, Move::Open { proposal: p }, true);
    a.cmd(
        ga,
        1,
        Move::Cast {
            proposal: p,
            choice: No,
        },
        true,
    );
    a.reload();
    b.reload();
    assert!(b.view(gb, 2).unwrap().proposal.is_none());
    let serial = a.view(ga, 2).unwrap().serial;
    let receipt = a
        .sim
        .act_now(
            2,
            "PRIVATE-INTENT-169",
            vec![Primitive::Society {
                action: Action::Charter {
                    group: ga,
                    serial,
                    change: Move::Cast {
                        proposal: p,
                        choice: Yes,
                    },
                },
            }],
            a.sim.world.now,
        )
        .unwrap();
    assert!(receipt[0].ok);
    assert!(
        !a.sim.world.residents[&2]
            .diary
            .iter()
            .any(|line| line.contains("PRIVATE-INTENT-169"))
    );
    let w = &a.sim.world;
    let d = aiworld_core::dossier::dossier(
        w,
        &a.sim.pack,
        2,
        &a.sim.store.events_of(2, true, 120).unwrap(),
    )
    .unwrap();
    assert_eq!(d["club_charters"][0]["no"], 1);
    assert!(d["society"].get("charters").is_none());
    assert!(!d.to_string().contains("черник"));
    for hidden in ["PRIVATE-INTENT-169", "Учтён один голос", "Внутреннее дело игрового клуба"] {
        assert!(!d.to_string().contains(hidden), "private receipt appeared in named dossier: {hidden}");
    }
    assert!(!d.to_string().contains(secret));
    let outsider = aiworld_core::dossier::dossier(w, &a.sim.pack, 8, &[]).unwrap();
    assert_eq!(outsider["club_charters"], serde_json::json!([]));
}

#[test]
fn original_motion_only_publishes_text() {
    if !opt_in("original_motion_only_publishes_text") {
        return;
    }
    let mut c = Case::new("basepath");
    let g = c.club("Базовый совет", &[1, 2, 3]);
    let text = "Только организатор должен вносить предложения".to_owned();
    c.act(
        2,
        Primitive::Society {
            action: Action::Motion {
                group: g,
                text: text.clone(),
            },
        },
        true,
    );
    let at = c.view(g, 2).unwrap();
    assert_eq!(at.current.number, 0);
    let w = &c.sim.world;
    let old = &w.society.view(w, 2, w.now, true).councils[0];
    assert_eq!(old.yes, 1);
    c.act(
        1,
        Primitive::Society {
            action: Action::Vote {
                group: g,
                yes: true,
            },
        },
        true,
    );
    c.act(
        3,
        Primitive::Society {
            action: Action::Publish { group: g },
        },
        true,
    );
    assert!(
        c.sim
            .world
            .posts
            .iter()
            .any(|post| post.text.contains(&text))
    );
    assert!(
        c.floor(g, 2),
        "publication must not acquire or revoke rights"
    );
    assert_eq!(c.view(g, 2).unwrap().current.number, 0);
}

#[test]
fn quorum_excludes_members_who_cannot_cast() {
    if !opt_in("quorum_excludes_members_who_cannot_cast") {
        return;
    }
    let mut c = Case::new("age");
    let g = c.club("Книжное собрание", &[1, 2, 3]);
    c.sim
        .god(
            vec![3],
            vec![GodOp::SetAge { years: 12 }],
            "Отложенный случай",
        )
        .unwrap();
    let p = c.draft(g, 1, Target::Set(Floor::Chair), 100);
    c.cmd(g, 1, Move::Open { proposal: p }, true);
    assert_eq!(c.view(g, 1).unwrap().required, Some(2));
    c.sim
        .god(
            vec![2],
            vec![GodOp::SetAge { years: 13 }],
            "Временная недоступность",
        )
        .unwrap();
    assert!(!c.view(g, 2).unwrap().may_vote);
    c.cmd(
        g,
        2,
        Move::Cast {
            proposal: p,
            choice: Yes,
        },
        false,
    );
    c.sim
        .god(vec![2], vec![GodOp::SetAge { years: 30 }], "Восстановление")
        .unwrap();
    assert!(!c.view(g, 3).unwrap().may_vote);
    c.cmd(
        g,
        3,
        Move::Cast {
            proposal: p,
            choice: Yes,
        },
        false,
    );
    c.cmd(g, 1, Move::Transfer { to: 3 }, false);
    c.cmd(
        g,
        1,
        Move::Cast {
            proposal: p,
            choice: Yes,
        },
        true,
    );
    c.cmd(
        g,
        2,
        Move::Cast {
            proposal: p,
            choice: Yes,
        },
        true,
    );
    let now = c.sim.world.now;
    c.run(now.plus_days(2));
    c.reload();
    assert_eq!(c.view(g, 2).unwrap().current.number, 1);
}

// A real, local mind deliberately asks the native active-lookup pipeline about
// the same word in ordinary and private receipts, then produces a public reflection.
struct ArchiveReader;
impl Mind for ArchiveReader {
    fn name(&self)->&str { "169-archive-reader" }
    fn allows_lookup(&self)->bool { true }
    fn reflect(&self,r:&ReflectRequest)->anyhow::Result<ReflectResponse>{
        Ok(ReflectResponse{thought:"Обычный день читателя".into(),intents:vec![],actions:vec![],
            lookup:if r.view.lookup.as_deref()==Some("") && r.view.id==2 {Some("архивмаркер".into())}else{None}})
    }
    fn decompose(&self,_:&aiworld_core::mind::DecomposeRequest)->anyhow::Result<Vec<Primitive>> {Ok(vec![])}
    fn social(&self,_:&aiworld_core::mind::SocialRequest)->anyhow::Result<f64> {Ok(0.5)}
}

#[test]
fn active_archive_lookup_cannot_republish_private_or_mixed_intentions() {
    if !opt_in("active_archive_lookup_cannot_republish_private_or_mixed_intentions") {return;}
    let mut c=Case::new("active-archive");let g=c.club("Читальня",&[1,2,3]);
    let opentext="архивмаркер ОТКРЫТО: собрание о выборах";
    let secret="архивмаркер ТОЛЬКО-ВЛАДЕЛЬЦУ";
    let mixed="архивмаркер СМЕШАННАЯ-КВИТАНЦИЯ";
    let now=c.sim.world.now;
    let ordinary=c.sim.act_now(2,opentext,vec![Primitive::CreateGroup{name:"Второй клуб".into(),topic:"выборы".into()}],now).unwrap();
    assert!(ordinary[0].ok);
    let serial=c.view(g,2).unwrap().serial;
    let prop=Primitive::Society{action:Action::Charter{group:g,serial,change:Move::Propose{target:Target::Set(Floor::Chair),reason:"Срок вопроса".into(),quorum:50,days:2}}};
    assert!(c.sim.act_now(2,secret,vec![prop.clone()],now).unwrap()[0].ok);
    // Judge intentionally drops explicit Noop plans. Use a genuine ordinary action:
    // the mixed receipt must contain an accepted non-charter and a denied stale charter.
    let ordinary_step=Primitive::SpendTime{activity:aiworld_core::model::Activity::Relax,minutes:15};
    let receipt=c.sim.act_now(2,mixed,vec![ordinary_step,prop],now).unwrap();
    assert_eq!(receipt.len(),2);
    assert!(matches!(receipt[0].primitive,Primitive::SpendTime{..}) && receipt[0].ok);
    assert!(matches!(receipt[1].primitive,Primitive::Society{action:Action::Charter{..}}) && !receipt[1].ok);
    let rows=c.sim.store.events_of(2,false,512).unwrap();let raw=serde_json::to_string(&rows).unwrap();
    assert!(raw.contains(secret)&&raw.contains(mixed)); // owner's original record is untouched
    c.sim=Sim::open_saved(&c.path,pack(),Brain::new(Box::new(ArchiveReader),CacheMode::Record)).unwrap();
    c.run(now.plus_days(10));
    c.reload();
    let events=c.sim.store.events_of(2,true,512).unwrap();
    let seen=events.iter().filter_map(|(_,e)|match e{
        aiworld_core::events::Event::Reflected{id:2,lookup:Some(q),recalled,..} if q=="архивмаркер"=>Some(recalled),
        _=>None
    }).collect::<Vec<_>>();
    assert!(!seen.is_empty(),"real actor never completed two-stage archive lookup");
    for recalled in seen {assert!(recalled.iter().any(|x|x.contains(opentext)));assert!(!recalled.iter().any(|x|x.contains(secret)||x.contains(mixed)));}
    let d=aiworld_core::dossier::dossier(&c.sim.world,&c.sim.pack,2,&events).unwrap();
    let out=d.to_string();assert!(!out.contains(secret)&&!out.contains(mixed));assert!(out.contains(opentext));
}
