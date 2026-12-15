//! Dispatch one step, not a list of claimed effects.
use crate::{
    Config, Mode,
    engine::CONTACTS,
    evidence::Ledger,
    goal::{FEE, Goal},
};
use aiworld_core::{
    initiatives::Action,
    intent_planner::IntentPlan,
    life::{self, Choice},
    model::{Primitive as P, Tier},
    time::SimTime,
    world::World,
};

pub struct Decision(pub Option<P>, pub String);
fn wait(why: &str) -> Decision {
    Decision(None, why.into())
}
fn do_it(p: P, why: &str) -> Decision {
    Decision(Some(p), why.into())
}

fn free(w: &World, id: u32, t: SimTime, minutes: i64) -> bool {
    w.paths
        .get(&id)
        .and_then(|p| p.booking.as_ref())
        .is_none_or(|b| b.when >= t.plus_minutes(minutes) || b.when.plus_minutes(45) <= t)
}
fn open(w: &World, id: u32) -> bool {
    w.paths.get(&id).is_none_or(|p| p.booking.is_none())
}
fn prepare(
    g: &Goal,
    e: &Ledger,
    w: &World,
    t: SimTime,
    spend: bool,
    flex: bool,
) -> Option<Decision> {
    // No material expense while asking around or after all partners
    // declined. A separate requested practice remains feasible.
    let mut blocked = None;
    if let Some(category) = &g.gear
        && !e.has(category)
    {
        if !spend {
            blocked = Some(wait("Нет разрешения на покупку"));
        } else if flex && g.joint && !e.draft.as_ref().is_some_and(|d| d.consent) {
            // contact() will explain why we cannot buy yet.
        } else if flex && e.failed_buy && g.practice.iter().any(|k| !e.has(k)) {
            // Do useful free work before asking the judge to re-price.
        } else if free(w, 1, t, 90) {
            return Some(do_it(
                P::Buy {
                    category: category.clone(),
                    tier: Tier::Standard,
                    seller: None,
                },
                "Нужен материал из каталога",
            ));
        }
    }
    if let Some(k) = g.practice.iter().find(|k| !e.has(k))
        && free(w, 1, t, 90)
    {
        return Some(do_it(
            Choice {
                activity: "practice".into(),
                subject: k.clone(),
                ..Default::default()
            }
            .primitive(),
            "Практика навыка, не гарантия прогресса",
        ));
    }
    blocked
}
fn contact(g: &Goal, e: &Ledger, w: &World, t: SimTime, flex: bool) -> Decision {
    if e.booking.is_some() {
        return wait("Уже договорились, ждём явки");
    }
    let me = &w.residents[&1];
    let mut conflict = false;
    for peer in CONTACTS.into_iter().take(if flex { 2 } else { 1 }) {
        if e.refused.contains(&peer) || e.missed.contains(&peer) {
            continue;
        }
        let other = &w.residents[&peer];
        if !life::available(other, t)
            || other.age(t) < 18
            || other.real
            || !me.threads.contains_key(&peer)
            || w.projects
                .for_member(1)
                .any(|d| d.team.contains(&peer) && d.open())
        {
            continue;
        }
        if let Some(place) = &g.place
            && !e.met.contains(&peer)
        {
            if e.attempted.contains(&peer) {
                continue;
            }
            if !open(w, 1) || !open(w, peer) {
                conflict = true;
                continue;
            }
            return do_it(
                Choice {
                    who: peer,
                    activity: "invite".into(),
                    text: place.clone(),
                    ..Default::default()
                }
                .primitive(),
                "Спросить о встрече, не считать ответ явкой",
            );
        }
        if !free(w, 1, t, 25) {
            return wait("Занято встречей");
        }
        return do_it(
            P::Collaborate {
                with: peer,
                title: g.title.clone(),
                brief: g.brief(),
            },
            "Предложить общий черновик",
        );
    }
    if conflict {
        wait("Конфликт календарей")
    } else {
        wait("Нет доступного согласного контакта")
    }
}
pub fn next(
    mode: Mode,
    cfg: &Config,
    g: &Goal,
    e: &Ledger,
    w: &World,
    t: SimTime,
    native: &mut IntentPlan,
) -> Decision {
    if e.full(g) {
        return wait("Все условия подтверждены");
    }
    let cancelled = cfg.cancel.is_some_and(|n| e.slots + 1 >= n);
    if cancelled {
        if let Some(d) = &e.draft
            && !e.has("joint")
            && free(w, 1, t, 25)
        {
            return do_it(
                P::StopProject { project: d.id },
                "Отменено: закрыть незавершённый проект",
            );
        }
        return wait("Отменено: никаких новых расходов");
    }
    let me = &w.residents[&1];
    if !life::available(me, t) || me.age(t) < 18 || me.real {
        return wait("Недоступен");
    }
    if mode == Mode::A || g.native.is_some() || g.prototype {
        let d = native.next(&w.view(1, t), t, None);
        let Some(s) = d.suggestion else {
            return wait(&d.reason);
        };
        if !cfg.spend
            && matches!(
                s.primitive,
                P::Initiative {
                    action: Action::Work { .. }
                }
            )
            && s.resources.min_uah > 0
        {
            return wait("Нет разрешения на расходы пробы");
        }
        if !free(w, 1, t, i64::from(s.resources.minutes)) {
            return wait("Занято встречей");
        }
        return do_it(s.primitive, &d.reason);
    }
    if let Some(why) = &g.missing {
        return wait(why);
    }
    let flex = mode == Mode::C;
    let prep = prepare(g, e, w, t, cfg.spend, flex);
    if g.joint && !e.has("joint") {
        if !flex && !e.ready(g) {
            return prep.unwrap_or_else(|| wait("Занято встречей"));
        }
        if let Some(d) = &e.draft {
            if let Some(job) = prep {
                return job;
            }
            if !d.consent {
                return wait("Нет ответа");
            }
            if d.owner {
                return wait("Нет встречного вклада");
            }
            if !e.ready(g) || !free(w, 1, t, 120) {
                return wait("Занято встречей");
            }
            if g.gear.as_ref().is_some_and(|key| !me.has_active(key, t)) {
                return wait("Материал больше не доступен");
            }
            return do_it(
                P::Contribute {
                    project: d.id,
                    minutes: 120,
                    entry: format!(
                        "План «{}»: {} Сначала сравним пробу с исходником, затем запросим отзыв.",
                        g.title,
                        g.brief()
                    ),
                },
                "Моя доля работы",
            );
        }
        let call = contact(g, e, w, t, flex);
        if flex
            && call.0.is_none()
            && let Some(job) = prep
        {
            return job;
        }
        return call;
    }
    if let Some(job) = prep {
        return job;
    }
    if !e.ready(g) || !free(w, 1, t, 90) {
        return wait("Дождаться свободного времени");
    }
    if g.fee && !e.has("fee") {
        if !cfg.spend {
            return wait("Нет разрешения на гонорар");
        }
        if me.cash_minor < FEE {
            return wait("Не хватает средств на гонорар");
        }
        if let Some(d) = &e.draft {
            return do_it(
                P::Transfer {
                    to: d.peer,
                    amount_minor: FEE,
                },
                "Оплатить вклад ровно один раз",
            );
        }
    }
    if g.post && !e.has("post") {
        return do_it(
            P::Post {
                text: g.announcement(),
                topic: "мастерская".into(),
            },
            "Анонс после выполнения условий",
        );
    }
    wait("Нет подтверждённого следующего шага")
}
