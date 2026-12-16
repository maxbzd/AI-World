//! Policy-independent admission plus one experimental replanner. A quote is
//! not a receipt. No preview of answers, invitations or trial outcomes.
use crate::{
    Config, Goal, Mode, P, Sim,
    account::{Account, MAIL, MEETING},
    engine::{self, MARK, WEEKS},
    goal::FEE,
    planner::{self, Decision},
    run::Trace,
};
use aiworld_core::{
    initiatives::{Action, Track},
    intent_planner::IntentPlan,
    judge::Judge,
    life::{self, Choice},
    mind::DecisionContext,
    model::Tier,
    time::SimTime,
};
use anyhow::{Context, Result, ensure};

struct Window<'a> {
    cfg: &'a Config,
    g: &'a Goal,
    cost: &'a Account,
    s: &'a Sim,
    t: SimTime,
}
impl Window<'_> {
    fn commands(&self) -> usize {
        let e = &self.cost.ledger;
        (self.cfg.commands - e.attempts).min((WEEKS - e.slots) as usize)
    }
    fn minutes(&self) -> i64 {
        self.cfg.minutes - self.cost.minutes - self.cost.reserved
    }
    fn cash(&self) -> i64 {
        self.cfg.kopecks - self.cost.ledger.paid
    }
    fn cancelled(&self) -> bool {
        self.cfg
            .cancel
            .is_some_and(|n| self.cost.ledger.slots >= n - 1)
    }
    fn wait(&self, reason: impl Into<String>) -> Trace {
        Trace {
            week: self.cost.ledger.slots + 1,
            at: self.t.0,
            choice: None,
            reason: reason.into(),
            minutes: self.cost.minutes,
            paid: self.cost.ledger.paid,
            attempts: self.cost.ledger.attempts,
            reserve: self.cost.reserved,
            allow_minutes: 0,
            allow_cash: 0,
        }
    }
    // Same actor, intent and current slot as R6. Only money and time leave
    // this read-only path. A second check in the INSERT trigger protects
    // against changed quotes. Without an exact price, do not send a buy.
    fn buy_quote(&self, p: &P) -> Result<Option<(i64, i64)>> {
        ensure!(matches!(
            p,
            P::Buy {
                tier: Tier::Standard,
                seller: None,
                ..
            }
        ));
        let judge = Judge {
            pack: &self.s.pack,
            brain: &engine::brain(None),
            store: &self.s.store,
        };
        let actions = judge.resolve(
            &self.s.world,
            1,
            MARK,
            std::slice::from_ref(p),
            self.t,
            &DecisionContext::default(),
        )?;
        Ok(actions
            .first()
            .filter(|a| a.primitive == *p)
            .and_then(|a| a.price.as_ref().map(|q| (a.minutes, q.minor)))
            .filter(|&(m, c)| m >= 0 && c > 0))
    }
    fn owner_free(&self, minutes: i64) -> bool {
        self.s
            .world
            .paths
            .get(&1)
            .and_then(|p| p.booking.as_ref())
            .is_none_or(|b| {
                b.when >= self.t.plus_minutes(minutes) || b.when.plus_minutes(45) <= self.t
            })
    }
    // Reserve a future answer and contribution at invitation, not only after
    // they occur. Keep a command for closing an open project unless the
    // owner's contribution would itself finish it.
    fn admit(&self, Decision(choice, why): Decision) -> Result<Trace> {
        let Some(p) = choice else {
            return Ok(self.wait(why));
        };
        let e = &self.cost.ledger;
        let open = e.draft.as_ref().filter(|_| !e.has("joint"));
        let exit = matches!(p, P::Collaborate { .. })
            || open.is_some_and(|d| {
                !matches!(p, P::StopProject { .. })
                    && !(d.guest && matches!(p, P::Contribute { .. }))
            });
        if self.commands() < 1 + usize::from(exit) {
            return Ok(self.wait("Для следующего шага не хватит команд с учётом возможной отмены"));
        }
        let (owner, cash, future) = match &p {
            P::Leisure { choice: c } if c.activity == "invite" => (10, 0, MEETING),
            P::Leisure { choice: c } if c.activity == "practice" => (90, 0, 0),
            P::Collaborate { .. } => (MAIL, 0, MAIL + 120),
            P::StopProject { .. } => (MAIL, 0, 0),
            P::Contribute { minutes: 120, .. } => (120, 0, 0),
            P::Post { text, .. } => ((15 + text.chars().count() as i64 / 12).min(90), 0, 0),
            P::Buy { .. } => {
                let Some((m, c)) = self.buy_quote(&p)? else {
                    return Ok(self.wait("Судья не подтвердил цену покупки"));
                };
                (m, c, 0)
            }
            P::Transfer { to, amount_minor } => {
                ensure!(
                    self.g.fee
                        && e.has("joint")
                        && !e.has("fee")
                        && e.draft.as_ref().is_some_and(|d| d.peer == *to)
                        && *amount_minor > 0
                        && *amount_minor == self.cost.next_amount(self.cfg.split)
                );
                (10, *amount_minor, 0)
            }
            P::SpendTime { minutes, .. } => ((*minutes).clamp(15, 720), 0, 0),
            P::Plan { to: None, .. } | P::Review { .. } => (5, 0, 0),
            P::Initiative {
                action: Action::Propose { invite: None, .. } | Action::Publish { .. },
            } => (30, 0, 0),
            P::Initiative {
                action: Action::Work { id, .. },
            } => {
                let card = &self
                    .s
                    .world
                    .initiatives
                    .items
                    .get(id)
                    .context("missing idea")?
                    .card;
                ensure!(card.owner == 1 && card.partner.is_none() && card.invite.is_none());
                let (m, uah) = match card.track {
                    Track::Research => (120, 120),
                    Track::Venture => (90, 80),
                    Track::Art => (75, 20),
                    Track::Civic => (60, 0),
                };
                (
                    m,
                    (f64::from(uah) * 100. * self.s.pack.inflation_at(self.t).max(1.)).round()
                        as i64,
                    0,
                )
            }
            _ => return Ok(self.wait("Нет проверяемой сметы для этой команды")),
        };
        let reserve = future + if exit { MAIL } else { 0 };
        if owner + reserve > self.minutes() {
            return Ok(self.wait(format!(
                "Нужно ещё {} чел.-мин. с резервом, свободно {}",
                owner + reserve,
                self.minutes()
            )));
        }
        if cash > self.cash() {
            return Ok(self.wait(format!(
                "Нужно {cash} коп., в лимите осталось {}",
                self.cash()
            )));
        }
        if cash > 0 && cash > self.s.world.residents[&1].cash_minor {
            return Ok(self.wait("Денег у жителя меньше разрешённой суммы"));
        }
        if !self.owner_free(owner) {
            return Ok(self.wait("Занято другой встречей"));
        }
        let mut row = self.wait(why);
        row.choice = Some(p);
        row.reserve += reserve;
        row.allow_minutes = owner;
        row.allow_cash = cash;
        Ok(row)
    }

    fn closure(&self) -> Option<Decision> {
        self.cost
            .ledger
            .draft
            .as_ref()
            .filter(|_| !self.cost.ledger.has("joint"))
            .map(|d| {
                Decision(
                    Some(P::StopProject { project: d.id }),
                    "Закрыть незавершённый черновик, сохранить сделанное".into(),
                )
            })
    }
    fn installment(&self) -> Option<Decision> {
        let e = &self.cost.ledger;
        if !self.cfg.split || !e.has("joint") || e.has("fee") {
            return None;
        }
        let to = e.draft.as_ref()?.peer;
        let amount_minor = self.cost.next_amount(true);
        Some(Decision(
            Some(P::Transfer { to, amount_minor }),
            format!("Внести {amount_minor} коп. из согласованных {FEE}; остаток по квитанциям"),
        ))
    }
    fn practice(&self, why: &str) -> Option<Decision> {
        let k = self.g.practice.iter().find(|k| !self.cost.ledger.has(k))?;
        Some(Decision(
            Some(
                Choice {
                    activity: "practice".into(),
                    subject: k.clone(),
                    ..Default::default()
                }
                .primitive(),
            ),
            format!("{why}. Остаётся независимая практика: {k}"),
        ))
    }

    // Estimated shortest path, recomputed from receipts every week.
    // It is not a guarantee: the next price can change, or a peer may decline.
    fn obstacle(&self) -> Result<Option<&'static str>> {
        let g = self.g;
        let e = &self.cost.ledger;
        let mut commands = g.practice.iter().filter(|k| !e.has(k)).count();
        let mut time = commands as i64 * 90;
        let mut money = 0;
        if g.fee && !e.has("fee") {
            money += FEE - self.cost.fee_paid;
            let parts = 1 + usize::from(self.cfg.split && self.cost.fee_paid == 0);
            commands += parts;
            time += 10 * parts as i64;
        }
        if g.post && !e.has("post") {
            commands += 1;
            time += 15 + g.announcement().chars().count() as i64 / 12;
        }
        if let Some(k) = g.gear.as_ref().filter(|k| !e.has(k)) {
            let p = P::Buy {
                category: k.clone(),
                tier: Tier::Standard,
                seller: None,
            };
            let Some((m, c)) = self.buy_quote(&p)? else {
                return Ok(Some("Цена не подтверждена"));
            };
            commands += 1;
            time += m;
            money += c;
        }
        if g.joint && !e.has("joint") {
            if e.draft.is_none() {
                // Allow for both project messages and the peer's effort.
                commands += 1;
                time += 2 * MAIL + 120;
                if g.place.is_some()
                    && e.booking.is_none()
                    && !e.met.iter().any(|peer| !e.refused.contains(peer))
                {
                    commands += 1;
                    time += 10 + MEETING;
                }
            }
            if !e.draft.as_ref().is_some_and(|d| d.owner) {
                commands += 1;
                time += 120;
            }
        }
        Ok(if money > self.cash() {
            Some("По текущей цене весь план выходит за денежный лимит")
        } else if commands > self.commands() {
            Some("Для всего плана мало команд или недель")
        } else if time > self.minutes() {
            Some("Для всего плана мало человеко-минут")
        } else {
            None
        })
    }
    fn adapt(&self, first: Decision) -> Result<Trace> {
        let e = &self.cost.ledger;
        if let Some(why) = self.obstacle()? {
            if let Some(practice) = self.practice(why) {
                let row = self.admit(practice)?;
                if row.choice.is_some() {
                    return Ok(row);
                }
            }
            // Do not enlist someone or buy material in a dead end; an
            // explicitly requested meeting or finished work still counts.
            if matches!(first.0, Some(P::Collaborate { .. } | P::Buy { .. })) {
                return Ok(self.wait(format!(
                    "{why}. Сохранить подтверждённое, не брать новые обязательства"
                )));
            }
        }
        let row = self.admit(first)?;
        if row.choice.is_none()
            && !e.full(self.g)
            && let Some(p) = self.practice(&row.reason)
        {
            let alternate = self.admit(p)?;
            if alternate.choice.is_some() {
                return Ok(alternate);
            }
        }
        Ok(row)
    }
}

pub fn select(
    mode: Mode,
    cfg: &Config,
    g: &Goal,
    a: &Account,
    s: &Sim,
    t: SimTime,
    native: &mut IntentPlan,
) -> Result<Trace> {
    let w = Window {
        cfg,
        g,
        cost: a,
        s,
        t,
    };
    let e = &a.ledger;
    if e.full(g) {
        return Ok(w.wait("Все условия подтверждены"));
    }
    if w.commands() == 0 {
        return Ok(w.wait("Лимит команд исчерпан; остаётся подтверждённая часть"));
    }
    if w.cancelled() {
        return match w.closure() {
            Some(step) => w.admit(step),
            None => Ok(w.wait("Отменено. Прежние переводы и записи сохранены")),
        };
    }
    let me = &s.world.residents[&1];
    if !life::available(me, t) || me.real || me.age(t) < 18 {
        return Ok(w.wait("Недоступен"));
    }
    let previous = if mode == Mode::D { Mode::C } else { mode };
    let decision = if mode != Mode::A
        && let Some(part) = w.installment()
    {
        part
    } else {
        planner::next(previous, cfg, g, e, &s.world, t, native)
    };
    let row = if mode == Mode::D && g.missing.is_none() && g.native.is_none() && !g.prototype {
        w.adapt(decision)?
    } else {
        w.admit(decision)?
    };
    if row.choice.is_none()
        && e.slots == WEEKS - 1
        && let Some(stop) = w.closure()
    {
        return w.admit(stop);
    }
    Ok(row)
}
