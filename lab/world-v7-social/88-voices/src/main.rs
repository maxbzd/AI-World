//! Synthetic comparison and anonymous cards data. No engine writes.
use serde_json::json;
use std::{hint::black_box, time::Instant};
use voices88::*;

fn person(i: usize) -> Character {
    let (outgoing, open, kind, careful, anxious) = match i % 4 {
        0 => (0.73, 0.47, 0.88, 0.56, 0.3),
        1 => (0.45, 0.89, 0.23, 0.32, 0.43),
        2 => (0.78, 0.81, 0.75, 0.30, 0.4),
        _ => (0.17, 0.60, 0.37, 0.88, 0.9),
    };
    Character {
        outgoing,
        open,
        kind,
        careful,
        anxious,
    }
}
fn account(n: u64, s: Service) -> Account {
    let app_id = match s {
        Service::X => 1,
        Service::Threads => 2,
        Service::Instagram => 3,
        Service::Tiktok => 4,
        Service::Youtube => 5,
        Service::Telegram => 6,
        Service::Discord => 7,
    };
    Account {
        account_id: app_id * 10 + n,
        app_id,
        service: s,
    }
}
fn turn(n: u64, service: Service, audience: Audience, p: usize) -> Turn<'static> {
    Turn {
        actor: account(n, service),
        world_id: "cards88",
        request_id: "sample88",
        expected_revision: 7,
        at_minute: 120,
        minutes_left: 30,
        character: person(p),
        audience,
        recent: &[],
    }
}
fn source<'a>(t: Turn<'_>, text: &'a str) -> Read<'a> {
    Read {
        post_id: 101,
        app_id: t.actor.app_id,
        account_id: account(1, t.actor.service).account_id,
        created_minute: 110,
        expires_minute: None,
        public: true,
        text,
        reader: t.actor,
    }
}
fn sample(t: Turn<'_>, text: &str, m: Strategy<'_>) -> Option<Proposal> {
    decide(
        t,
        Occasion::Discuss {
            source: source(t, text),
            parent: None,
            can_help: true,
        },
        m,
    )
}
fn cards(bench: bool, alt: bool) {
    let cases = include_str!("../cases.tsv");
    let start = Instant::now();
    let classifier = Local::train();
    if bench {
        let _ = black_box(&classifier);
        println!("{}", json!({"fit_ns":start.elapsed().as_nanos()}));
    }
    let mut inputs = vec![];
    for (row, line) in cases.lines().skip(1).enumerate() {
        let fields: Vec<_> = line.split('\t').collect();
        assert_eq!(fields.len(), 5);
        for delta in ["base", "person", "post", "audience"] {
            let text = if delta == "post" {
                fields[4]
            } else {
                fields[3]
            };
            let p = if delta == "person" {
                1
            } else if alt {
                2
            } else {
                0
            };
            let n = if alt { 6 } else { 2 };
            let aud = if delta == "audience" {
                if alt {
                    Audience::Peers
                } else {
                    Audience::Friends
                }
            } else {
                Audience::Public
            };
            let mut t = turn(n, if alt { Service::Threads } else { Service::X }, aud, p);
            if alt {
                t.at_minute = 8450;
                t.expected_revision = 940;
            }
            inputs.push((row + 1, delta, text, p, t));
        }
    }
    assert_eq!(inputs.len(), 120);
    let methods = [
        ("A", Strategy::Generic),
        ("B", Strategy::Subject),
        ("C", Strategy::Personal),
        ("D", Strategy::Learned(&classifier)),
    ];
    for round in 0..if bench { 21 } else { 1 } {
        for i in 0..methods.len() {
            let (method, m) = methods[(round + i) % methods.len()];
            let now = Instant::now();
            for &(row, delta, text, p, t) in &inputs {
                let q = black_box(sample(black_box(t), black_box(text), m));
                if !bench {
                    println!(
                        "{}",
                        json!({"row":row,"delta":delta,"method":method,"person":p,"source":text,
                        "audience":format!("{:?}",t.audience),"service":t.actor.service.key(),
                        "reply":q.as_ref().and_then(|x|x.request.payload.text.as_deref()),
                        "minutes_reserved":q.as_ref().map_or(0,|x|x.reserve_minutes)})
                    );
                }
            }
            if bench {
                println!(
                    "{}",
                    json!({"batch_ns":now.elapsed().as_nanos(),"method":method,"round":round})
                );
            }
        }
    }
}
fn main() {
    match std::env::args().nth(1).as_deref() {
        Some("read") => {
            // Isolated stdin lab: one synthetic public post per line. No changes to a world.
            let t = turn(6, Service::Threads, Audience::Public, 2);
            let m = Local::train();
            for text in std::io::stdin().lines() {
                let text = text.unwrap();
                let line =
                    |strategy| sample(t, &text, strategy).and_then(|p| p.request.payload.text);
                println!(
                    "{}",
                    json!({"C":line(Strategy::Personal),"D":line(Strategy::Learned(&m))})
                );
            }
            return;
        }
        Some("cards") => return cards(false, false),
        Some("alternate") => return cards(false, true),
        Some("bench") => return cards(true, false),
        _ => (),
    }
    let mut seq = 0;
    let mut show = |stage: &str, t: Turn<'_>, o: Occasion<'_>| {
        seq += 1;
        let rid = format!("demo:{seq}");
        let q = decide(
            Turn {
                request_id: &rid,
                ..t
            },
            o,
            Strategy::Personal,
        );
        println!(
            "{}",
            json!({"synthetic":true,"stage":stage,"service":t.actor.service.key(),
            "actor":t.actor.account_id,"intent":q.as_ref().map(|x|&x.request),
            "reserved":q.as_ref().map(|x|x.reserve_minutes)})
        );
    };
    for (s, a) in [
        (Service::X, Audience::Public),
        (Service::Instagram, Audience::Peers),
        (Service::Discord, Audience::Friends),
        (Service::Threads, Audience::Public),
        (Service::Telegram, Audience::Public),
        (Service::Tiktok, Audience::Public),
        (Service::Youtube, Audience::Public),
    ] {
        let t = turn(1, s, a, 2);
        show(
            "same-author",
            t,
            Occasion::Publish {
                next_post_id: 100 + t.actor.app_id as u32,
                idea: Idea {
                    topic: Topic::Choir,
                    from: From::Hobby,
                    seen_minute: 90,
                    public_ok: true,
                },
            },
        );
    }
    let t = turn(2, Service::X, Audience::Public, 2);
    let r = source(t, "Предлагаю сравнить два маршрута автобуса.");
    show("quote", t, Occasion::Quote(r));
    show(
        "cross",
        turn(2, Service::Telegram, Audience::Public, 2),
        Occasion::Elsewhere(r),
    );
    show(
        "forward",
        t,
        Occasion::Forward {
            source: r,
            recipient: account(7, Service::X),
            requested: Topic::Transit,
        },
    );
}
