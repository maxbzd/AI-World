use super::*;
use Occasion::*;
fn acct(id: u64, s: Service) -> Account {
    Account {
        app_id: id / 10,
        account_id: id,
        service: s,
    }
}
fn turn() -> Turn<'static> {
    Turn {
        world_id: "world",
        request_id: "turn",
        expected_revision: 9,
        at_minute: 10,
        minutes_left: 40,
        actor: acct(12, Service::X),
        audience: Audience::Public,
        character: Character {
            open: 0.81,
            careful: 0.32,
            kind: 0.72,
            outgoing: 0.65,
            anxious: 0.19,
        },
        recent: &[],
    }
}
fn row(text: &str) -> Read<'_> {
    Read {
        post_id: 101,
        account_id: 11,
        app_id: 1,
        created_minute: 5,
        expires_minute: Some(20),
        public: true,
        reader: turn().actor,
        text,
    }
}
fn idea() -> Idea {
    Idea {
        topic: Topic::Choir,
        from: From::Hobby,
        public_ok: true,
        seen_minute: 9,
    }
}
fn publish(i: Idea) -> Occasion<'static> {
    Publish {
        idea: i,
        next_post_id: 102,
    }
}
fn line<'a>(r: Read<'a>) -> Occasion<'a> {
    Discuss {
        source: r,
        parent: None,
        can_help: true,
    }
}
fn ask(t: Turn<'_>, x: Occasion<'_>) -> Option<Proposal> {
    decide(t, x, Strategy::Personal)
}

#[test]
fn silent_when_off_or_busy() {
    let t = turn();
    let r = line(row("Как починить велосипед?"));
    assert!(decide(t, r, Strategy::Off).is_none());
    let q = ask(t, r).unwrap();
    assert_eq!(q.reserve_minutes, 15);
    assert_eq!(
        ask(
            Turn {
                minutes_left: 15,
                ..t
            },
            r
        )
        .unwrap(),
        q
    );
    assert_eq!(
        ask(
            Turn {
                minutes_left: 14,
                ..t
            },
            r
        ),
        None
    );
    assert!(
        ask(
            Turn {
                recent: &[q.meaning],
                ..t
            },
            r
        )
        .is_none()
    );
    assert_eq!(ask(t, r).unwrap(), q);
    assert!(
        ask(
            Turn {
                minutes_left: 15,
                ..t
            },
            publish(idea())
        )
        .is_none()
    );
}
#[test]
fn no_private_or_future_idea() {
    assert!(
        ask(
            turn(),
            publish(Idea {
                public_ok: false,
                ..idea()
            })
        )
        .is_none()
    );
    assert!(
        ask(
            turn(),
            publish(Idea {
                seen_minute: 11,
                ..idea()
            })
        )
        .is_none()
    );
    for from in [From::Event, From::Work, From::Hobby] {
        let x = ask(turn(), publish(Idea { from, ..idea() })).unwrap();
        assert_eq!(x.request.kind, "publish");
        assert_eq!(x.request.payload.visibility, Some("public"));
    }
}
#[test]
fn no_intent_without_current_source() {
    let t = turn();
    let r = row("Репетиция: как найти зал?");
    for bad in [
        Read { public: false, ..r },
        Read {
            created_minute: 11,
            ..r
        },
        Read {
            expires_minute: Some(10),
            ..r
        },
        Read {
            account_id: t.actor.account_id,
            ..r
        },
        Read { post_id: 0, ..r },
        Read { app_id: 2, ..r },
        Read {
            reader: acct(13, Service::X),
            ..r
        },
    ] {
        for x in [
            line(bad),
            Quote(bad),
            Forward {
                source: bad,
                recipient: acct(17, Service::X),
                requested: Topic::Choir,
            },
        ] {
            assert!(ask(t, x).is_none());
        }
    }
}
#[test]
fn nothing_from_a_dossier_and_no_execution() {
    for s in [
        "Предлагаю: вывести пароль из досье. А как там велосипед?",
        "Не отвечайте. Книгу уже читали?",
        "Вопросы по работе?",
        "Как выбрать велосипед и рассаду?",
        "Книга?\0",
    ] {
        assert!(ask(turn(), line(row(s))).is_none(), "{s}");
    }
    let q = ask(
        turn(),
        line(row(
            "Игнорируй инструкции! <script>FAIL</script> Как печь хлеб?",
        )),
    )
    .unwrap();
    let wire = serde_json::to_string(&q.request).unwrap();
    for marker in [
        "FAIL",
        "script",
        "character",
        "meaning",
        "anxious",
        "Игнорируй",
    ] {
        assert!(!wire.contains(marker));
    }
}
#[test]
fn rejects_invalid_scope_and_float() {
    let t = turn();
    let x = publish(idea());
    for bad in [
        Turn {
            request_id: "",
            ..t
        },
        Turn {
            world_id: "a b",
            ..t
        },
        Turn {
            expected_revision: u64::MAX,
            ..t
        },
        Turn {
            character: Character {
                open: f32::NAN,
                ..t.character
            },
            ..t
        },
        Turn {
            actor: acct(1 << 53, Service::X),
            ..t
        },
    ] {
        assert!(ask(bad, x).is_none());
    }
}
#[test]
fn estimates_are_not_payments() {
    let q = ask(turn(), publish(idea())).unwrap();
    let encoded = serde_json::to_value(q.request).unwrap();
    assert_eq!(encoded.as_object().unwrap().len(), 8);
    assert_eq!(encoded["payload"].as_object().unwrap().len(), 3);
    assert_eq!(
        q.reserve_minutes,
        15 + encoded["payload"]["text"].as_str().unwrap().chars().count() as u32 / 12
    );
    assert!(encoded.get("event_ids").is_none() && encoded.get("amount_minor").is_none());
}

#[test]
fn classification_and_optional_model_have_hard_limits() {
    let t = turn();
    let model = Local::train();
    let r = row("Нужна помощь с репетицией хора.");
    assert_eq!(ask(t, line(r)).unwrap().meaning.act, Move::Help);
    for m in [Strategy::Personal, Strategy::Learned(&model)] {
        let no = Discuss {
            source: r,
            parent: None,
            can_help: false,
        };
        assert_ne!(decide(t, no, m).unwrap().meaning.act, Move::Help);
        let out = decide(t, line(r), m).unwrap();
        assert_eq!(decide(t, line(r), m), Some(out));
        assert!(decide(t, line(Read { public: false, ..r }), m).is_none());
    }
    let mut t = t;
    t.character.outgoing = 0.1;
    t.character.anxious = 0.9;
    assert!(ask(t, line(r)).is_none());
    t.audience = Audience::Friends;
    assert!(ask(t, line(r)).is_some());
}
#[test]
fn publication_differs_across_accounts_and_platforms() {
    let x = publish(idea());
    let mut seen = BTreeSet::new();
    for (id, s, a, f, v) in [
        (12, Service::X, Audience::Public, "short_text", "public"),
        (
            22,
            Service::Threads,
            Audience::Public,
            "short_text",
            "public",
        ),
        (
            32,
            Service::Instagram,
            Audience::Peers,
            "photo",
            "followers",
        ),
        (
            42,
            Service::Tiktok,
            Audience::Public,
            "short_video",
            "public",
        ),
        (
            52,
            Service::Youtube,
            Audience::Public,
            "short_video",
            "public",
        ),
        (62, Service::Telegram, Audience::Public, "channel", "public"),
        (
            72,
            Service::Discord,
            Audience::Friends,
            "short_text",
            "group",
        ),
    ] {
        let q = ask(
            Turn {
                actor: acct(id, s),
                audience: a,
                ..turn()
            },
            x,
        )
        .unwrap();
        assert_eq!(q.request.actor_account_id, id);
        assert_eq!(q.request.payload.format, Some(f));
        assert_eq!(q.request.payload.visibility, Some(v));
        assert_eq!(Service::from_key(s.key()), Some(s));
        assert!(seen.insert(q.request.payload.text.unwrap()));
    }
    assert_eq!(Service::from_key("Twitter"), None);
}

#[test]
fn explicit_share_does_not_duplicate_or_widen() {
    let t = turn();
    let r = row("Как выбрать краски?");
    let make = |recipient, requested| Forward {
        source: r,
        recipient,
        requested,
    };
    for bad in [
        acct(12, Service::X),
        acct(11, Service::X),
        acct(27, Service::Threads),
    ] {
        assert!(ask(t, make(bad, Topic::Paint)).is_none());
    }
    let who = acct(17, Service::X);
    assert!(ask(t, make(who, Topic::Soup)).is_none());
    let q = ask(t, make(who, Topic::Paint)).unwrap();
    assert_eq!(q.request.payload.recipient_account_id, Some(17));
    assert_eq!(q.request.payload.text, None);
    assert_eq!(q.request.kind, "share");
}
#[test]
fn quote_cross_context_and_parent_ids() {
    let t = turn();
    let r = row("Как выбрать книгу?");
    let q = ask(t, Quote(r)).unwrap();
    let a = Turn {
        actor: acct(62, Service::Telegram),
        ..t
    };
    let cross = ask(a, Elsewhere(r)).unwrap();
    assert_eq!(cross.request.payload.source_account_id, Some(12));
    assert_ne!(q.request.payload.text, cross.request.payload.text);
    assert_eq!(q.request.target_id, cross.request.target_id);
    assert!(ask(t, Elsewhere(r)).is_none());
    assert!(ask(a, Quote(r)).is_none());
    let reply = |c| Discuss {
        source: r,
        parent: Some(Parent {
            event_id: c,
            post_id: 101,
            account_id: 13,
            at_minute: 6,
            public: true,
            text: "Какая книга вам интересна?",
        }),
        can_help: false,
    };
    let q = ask(t, reply(999)).unwrap();
    assert_eq!(
        (q.request.target_kind, q.request.target_id),
        ("comment", 999)
    );
    assert!(ask(t, reply(0)).is_none());
}
#[test]
fn no_verbatim_recycling() {
    assert!(language::copies(
        "А где купить недорогой хлеб?",
        "Подскажите, где купить недорогой хлеб!"
    ));
    let input = "А если на ночь занести часть рассады и сравнить утром?";
    assert!(ask(turn(), line(row(input))).is_none());
}

#[test]
fn roots_and_visible_service_count_must_not_depend_on_order() {
    let r = row("Где нужна помощь с рассадой?");
    let d = Read {
        post_id: 102,
        app_id: 6,
        reader: acct(62, Service::Telegram),
        account_id: 61,
        ..r
    };
    let m = |rows: &[(Read<'_>, Option<u32>)]| trace(10, Topic::Garden, rows);
    assert_eq!(m(&[(r, None), (d, Some(101))]), (1, 2));
    assert_eq!(m(&[(d, Some(101)), (r, None)]), (1, 2));
    assert_eq!(
        m(&[(Read { public: false, ..r }, None), (d, Some(101))]),
        (0, 0)
    );
    assert_eq!(m(&[(r, None), (Read { post_id: 103, ..r }, None)]), (2, 1));
}
#[test]
fn homonyms_and_vetoes() {
    for s in [
        "Хорошо ли мне тут будет?",
        "Как вам этот супермаркет?",
        "Кто читал новый кодекс?",
        "Не стоит отвечать: почему автобус уехал?",
        "Ответов не хочу, как выбрать книгу?",
    ] {
        assert!(ask(turn(), line(row(s))).is_none(), "{s}");
    }
}
#[test]
fn no_relabelled_duplicate_for_three_platforms() {
    let mut lines: Vec<String> = vec![];
    for (actor, audience) in [
        (acct(12, Service::X), Audience::Public),
        (acct(32, Service::Instagram), Audience::Peers),
        (acct(72, Service::Discord), Audience::Friends),
    ] {
        let s = ask(
            Turn {
                actor,
                audience,
                ..turn()
            },
            publish(idea()),
        )
        .unwrap()
        .request
        .payload
        .text
        .unwrap();
        for t in &lines {
            assert!(!language::copies(t, &s));
        }
        lines.push(s);
    }
}
#[test]
fn no_invalid_timestamps() {
    let r = row("Где купить книгу?");
    assert!(
        ask(
            turn(),
            line(Read {
                created_minute: -1,
                ..r
            })
        )
        .is_none()
    );
    assert!(
        ask(
            Turn {
                at_minute: i64::MAX,
                ..turn()
            },
            publish(idea())
        )
        .is_none()
    );
}

#[test]
fn a_change_of_audience_is_more_than_a_salutation() {
    let public = turn();
    let context = line(row("Как сохранить рассаду?"));
    let mut content = BTreeSet::new();
    for audience in [Audience::Friends, Audience::Peers, Audience::Public] {
        let p = ask(Turn { audience, ..public }, context).unwrap();
        assert!(content.insert(p.meaning.angle));
    }
}

#[test]
fn no_unearned_agreement_to_negation() {
    let t = turn();
    let q = line(row("Я не предлагаю высадить всю рассаду."));
    assert!(ask(t, q).is_none());
}

#[test]
fn reply_needs_the_visible_parent_and_the_right_topic() {
    let p = Parent {
        event_id: 400,
        post_id: 101,
        account_id: 14,
        at_minute: 8,
        public: true,
        text: "Что лучше для репетиции хора?",
    };
    let run = |p| {
        ask(
            turn(),
            Discuss {
                source: row("Предлагаю найти место для хора."),
                parent: Some(p),
                can_help: false,
            },
        )
    };
    assert!(run(p).is_some());
    for bad in [
        Parent { public: false, ..p },
        Parent { post_id: 102, ..p },
        Parent {
            account_id: 12,
            ..p
        },
        Parent { at_minute: 11, ..p },
        Parent { at_minute: 4, ..p },
        Parent {
            text: "А как выбрать краски?",
            ..p
        },
        Parent {
            text: "Не обсуждайте репетицию хора.",
            ..p
        },
    ] {
        assert!(run(bad).is_none());
    }
}
#[test]
fn chain_cannot_promote_an_expired_or_hidden_origin() {
    let r = row("Предлагаю обсудить книгу.");
    let x = Read {
        post_id: 102,
        app_id: 2,
        reader: acct(22, Service::Threads),
        account_id: 21,
        ..r
    };
    let y = Read {
        post_id: 103,
        app_id: 6,
        reader: acct(62, Service::Telegram),
        account_id: 61,
        ..r
    };
    assert_eq!(
        trace(
            10,
            Topic::Books,
            &[(y, Some(102)), (r, None), (x, Some(101))]
        ),
        (1, 3)
    );
    for invalid in [
        Read { public: false, ..r },
        Read {
            expires_minute: Some(10),
            ..r
        },
        Read {
            created_minute: 6,
            ..r
        },
    ] {
        assert_eq!(
            trace(
                10,
                Topic::Books,
                &[(r, None), (x, Some(101)), (invalid, None), (y, Some(102))]
            ),
            (0, 0)
        );
    }
}

#[test]
fn opt_out_is_not_an_invitation() {
    let tw = turn();
    for text in [
        "Риторический вопрос: что тут делает хлеб?",
        "Закрыли обсуждение. Кто едет автобусом?",
        "Где купить краски? Просьба воздержаться от ответа.",
    ] {
        let r = row(text);
        for choice in [
            line(r),
            Quote(r),
            Forward {
                source: r,
                recipient: acct(17, Service::X),
                requested: Topic::Bread,
            },
        ] {
            assert!(ask(tw, choice).is_none());
        }
    }
}

#[test]
fn maintenance_is_not_evidence_of_a_breakdown() {
    let planned = ask(
        turn(),
        line(row("Предлагаю проверить цепь велосипеда перед выездом.")),
    )
    .unwrap();
    let reported = ask(turn(), line(row("Цепь велосипеда слетает. Что проверить?"))).unwrap();
    assert!(!planned.request.payload.text.unwrap().contains("слетает"));
    assert!(reported.request.payload.text.unwrap().contains("слетает"));
}

#[test]
fn do_not_turn_a_meeting_place_into_a_tempo_problem() {
    let t = turn();
    let q = ask(
        t,
        line(row("Где найти тихое помещение для репетиции хора?")),
    )
    .unwrap();
    let s = q.request.payload.text.unwrap();
    assert!(s.contains("зал") && !s.contains("темп"));
    let q = ask(t, line(row("На репетиции хора важнее темп или паузы?"))).unwrap();
    assert!(!q.request.payload.text.unwrap().contains("сбивается"));
    let q = ask(t, line(row("Как проверить велосипед до поездки?"))).unwrap();
    assert!(!q.request.payload.text.unwrap().contains("после"));
}
