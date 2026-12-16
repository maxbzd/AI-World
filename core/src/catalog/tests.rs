use super::*;
use std::collections::BTreeSet;

fn scope(mode: Mode, day: &str) -> Scope<'static> {
    Scope {
        world_id: "sample",
        revision: 11,
        now_minute: SimTime::parse(day).unwrap(),
        mode,
    }
}

fn app(id: u64, key: &'static str, checked: &'static [&'static str]) -> AllowedApp<'static> {
    AllowedApp {
        app_id: id,
        service_key: key,
        version: 1,
        status: "live",
        name: "Not a trusted label",
        capabilities: &["short_text", "short_video"],
        checked,
    }
}

fn account(app_id: u64, account_id: u64) -> AllowedAccount {
    AllowedAccount { app_id, account_id }
}

#[test]
fn all_names_and_aliases_are_exact_and_own_a_single_key() {
    let s = scope(Mode::Modern, "2019-01-01");
    assert_eq!(ENTRIES.len(), 79);
    let mut keys = BTreeSet::new();
    for entry in ENTRIES.iter() {
        assert!(keys.insert(&entry.key));
        assert_ne!(entry.ru, entry.uk);
        for name in [&entry.name, &entry.key]
            .into_iter()
            .chain(&entry.aliases)
            .chain(&entry.formats)
        {
            let upper = format!(" \t{}  ", name.to_uppercase().replace(' ', "\u{a0}  "));
            for query in [name, &upper] {
                let found = s.inspect(Language::Uk, Some(query)).unwrap();
                assert_eq!(found.len(), 1, "{query}");
                assert_eq!(found[0].service_key, entry.key);
                assert_eq!(found[0].purpose, entry.uk);
                assert_eq!(found[0].eligibility, Eligibility::Candidate);
            }
        }
    }
    for query in [
        "Х",
        "Тwіtter",
        "X Corp",
        "X\u{200b}",
        "fooX",
        "@Twitter",
        "YoutubeShort",
        "Discord2",
        "<script>",
    ] {
        assert!(s.inspect(Language::Ru, Some(query)).unwrap().is_empty());
    }
    for query in ["", "   ", "x\0", &"a".repeat(257)] {
        assert!(s.inspect(Language::Ru, Some(query)).is_err());
    }
}

#[test]
fn calendar_gates_every_day_boundary_and_keeps_unknown_unknown() {
    let s = scope(Mode::Calendar, "2019-01-01");
    let mut known = 0;
    for e in ENTRIES.iter() {
        if let Some(d) = &e.since {
            known += 1;
            let mut at = scope(Mode::Calendar, d);
            assert_eq!(
                at.inspect(Language::Ru, Some(&e.key)).unwrap()[0].eligibility,
                Eligibility::Candidate
            );
            at.now_minute.0 -= 1;
            assert_eq!(
                at.inspect(Language::Ru, Some(&e.key)).unwrap()[0].eligibility,
                Eligibility::TooEarly
            );
        } else {
            assert_eq!(
                e.plan(s.mode, s.now_minute, Language::Uk, false)
                    .eligibility,
                Eligibility::UnknownDate
            );
            assert_eq!(
                e.plan(s.mode, SimTime::from_ymd(9999, 1, 1), Language::Ru, false)
                    .eligibility,
                Eligibility::UnknownDate
            );
        }
    }
    assert_eq!(known, 7);
    let titles = s
        .inspect(Language::Ru, None)
        .unwrap()
        .into_iter()
        .filter(|p| p.eligibility == Eligibility::Candidate)
        .map(|p| p.name)
        .collect::<Vec<_>>();
    assert_eq!(
        titles,
        [
            "Twitter",
            "Instagram",
            "TikTok",
            "YouTube",
            "Telegram",
            "Discord"
        ]
    );
    let now = scope(Mode::Calendar, "2023-07-24");
    assert_eq!(
        now.inspect(Language::Ru, Some("Twitter")).unwrap()[0].name,
        "X (Twitter)"
    );
    let early = scope(Mode::Calendar, "2023-07-23");
    assert_eq!(
        early.inspect(Language::Ru, Some("X")).unwrap()[0].name,
        "Twitter"
    );
}

#[test]
fn same_account_across_aliases_not_across_platforms() {
    let s = scope(Mode::Modern, "2019-01-01");
    let p = Projection {
        scope: s.clone(),
        apps: &[
            app(1, "x", &["quote_origin"]),
            app(2, "threads", &["conversation"]),
            app(3, "instagram", &[]),
            app(5, "youtube", &["channel_archive", "channel_shorts"]),
            app(6, "telegram", &[]),
            app(7, "discord", &[]),
        ],
        accounts: &[
            account(1, 11),
            account(1, 12),
            account(2, 21),
            account(3, 31),
            account(5, 51),
            account(6, 61),
            account(7, 71),
        ],
    };
    for (query, id, app) in [
        ("X", 11, 1),
        ("Twitter", 11, 1),
        ("Твіттер", 12, 1),
        ("YouTube", 51, 5),
        ("YouTube Shorts", 51, 5),
        ("Shorts", 51, 5),
    ] {
        assert_eq!(p.account_for(&s, query, id).unwrap(), Some((app, id)));
    }
    for (query, id) in [
        ("Instagram", 21),
        ("Threads", 31),
        ("Telegram", 71),
        ("Discord", 61),
        ("X", 13),
        ("X", 0),
    ] {
        assert_eq!(p.account_for(&s, query, id).unwrap(), None);
    }
    let yt = p.shelf(&s, Language::Uk, Some("Ютуб Шортс")).unwrap();
    assert_eq!(yt.apps[0].format, Some("short_video"));
    assert_eq!(yt.apps[0].name, "YouTube");
    assert_eq!(yt.apps[0].actions, ["open"]);
    assert!(!serde_json::to_string(&yt).unwrap().contains("account"));
    assert_eq!(p.shelf(&s, Language::Ru, None).unwrap().apps.len(), 3);
}

#[test]
fn shorts_is_a_format_not_a_channel_or_an_alias_before_release() {
    for (day, allowed) in [("2020-09-30", false), ("2020-10-01", true)] {
        let s = scope(Mode::Calendar, day);
        let p = Projection {
            scope: s.clone(),
            apps: &[app(5, "youtube", &["channel_archive"])],
            accounts: &[account(5, 51)],
        };
        assert_eq!(p.account_for(&s, "Shorts", 51).unwrap().is_some(), allowed);
        assert!(p.account_for(&s, "YouTube", 51).unwrap().is_some());
        assert!(
            p.shelf(&s, Language::Ru, Some("Shorts"))
                .unwrap()
                .apps
                .is_empty()
        );
        assert_eq!(
            p.shelf(&s, Language::Ru, Some("YouTube"))
                .unwrap()
                .apps
                .len(),
            1
        );
    }
}

#[test]
fn fail_closed_when_source_is_stale_ambiguous_or_corrupted() {
    let s = scope(Mode::Modern, "2019-01-01");
    let x = app(1, "x", &["quote_origin"]);
    let p = Projection {
        scope: s.clone(),
        apps: &[x.clone()],
        accounts: &[account(1, 11)],
    };
    for changed in [
        Scope {
            revision: 12,
            ..s.clone()
        },
        Scope {
            world_id: "copy",
            ..s.clone()
        },
        Scope {
            mode: Mode::Empty,
            ..s.clone()
        },
        Scope {
            now_minute: SimTime(1),
            ..s.clone()
        },
    ] {
        assert!(p.account_for(&changed, "X", 11).is_err());
        assert!(p.shelf(&changed, Language::Ru, None).is_err());
    }
    for apps in [
        vec![x.clone(), x.clone()],
        vec![app(1, "threads", &[])],
        vec![app(3, "work_3", &[])],
        vec![app(0, "x", &[])],
        vec![app(8, "reddit", &[])],
        vec![app(MAX_ID + 1, "custom", &[])],
        vec![app(1 << 52, "reddit", &[])],
    ] {
        let p = Projection {
            scope: s.clone(),
            apps: &apps,
            accounts: &[],
        };
        assert!(p.shelf(&s, Language::Uk, None).is_err(), "{apps:?}");
    }
    for accounts in [
        vec![account(1, 11), account(1, 11)],
        vec![account(1, 0)],
        vec![account(1, MAX_ID + 1)],
        vec![account(2, 11)],
    ] {
        let p = Projection {
            scope: s.clone(),
            apps: &[x.clone()],
            accounts: &accounts,
        };
        assert!(p.account_for(&s, "X", 11).is_err());
    }
}

#[test]
fn missing_rights_or_live_mechanic_never_becomes_a_launch_link() {
    let s = scope(Mode::Modern, "2019-01-01");
    for status in ["prototype", "closed", "paused", "unknown"] {
        let p = Projection {
            scope: s.clone(),
            apps: &[AllowedApp {
                status,
                ..app(1, "x", &["quote_origin"])
            }],
            accounts: &[account(1, 11)],
        };
        assert!(p.shelf(&s, Language::Uk, None).unwrap().apps.is_empty());
        assert!(p.account_for(&s, "Twitter", 11).unwrap().is_none());
    }
    let p = Projection {
        scope: s.clone(),
        apps: &[app(1, "x", &[])],
        accounts: &[],
    };
    assert!(p.shelf(&s, Language::Ru, None).unwrap().apps.is_empty());
    assert!(p.account_for(&s, "Twitter", 11).unwrap().is_none());
}

#[test]
fn no_builtin_on_empty_and_two_same_title_resident_products_are_not_coalesced() {
    let one = AllowedApp {
        name: "Twitter",
        ..app(
            (1 << 52) + 1,
            "work_4503599627370497",
            &["resident_product"],
        )
    };
    let two = AllowedApp {
        name: "Twitter",
        ..app(
            (1 << 52) + 2,
            "work_4503599627370498",
            &["resident_product"],
        )
    };
    for (mode, count) in [(Mode::Off, 0), (Mode::Empty, 2), (Mode::Modern, 3)] {
        let s = scope(mode, "2019-01-01");
        let p = Projection {
            scope: s.clone(),
            apps: &[two.clone(), one.clone(), app(1, "x", &["quote_origin"])],
            accounts: &[account(1, 11)],
        };
        let shelf = p.shelf(&s, Language::Uk, Some("Twitter")).unwrap();
        assert_eq!(shelf.apps.len(), count);
        assert_eq!(
            shelf
                .apps
                .iter()
                .map(|a| a.app_id)
                .collect::<BTreeSet<_>>()
                .len(),
            count
        );
        assert_eq!(
            p.account_for(&s, "Twitter", 11).unwrap().is_some(),
            mode == Mode::Modern
        );
    }
}

#[test]
fn bad_settings_do_not_silently_select_a_mode() {
    assert_eq!(settings_mode(None).unwrap(), Mode::Off);
    for raw in [
        "",
        "{}",
        r#"{"version":2,"mode":"modern"}"#,
        r#"{"version":1,"mode":"modern","extra":true}"#,
        r#"{"version":1,"mode":"modern","mode":"empty"}"#,
    ] {
        assert!(settings_mode(Some(raw)).is_err());
    }
}
