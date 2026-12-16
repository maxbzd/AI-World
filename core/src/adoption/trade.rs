use super::*;
use Command::*;
use Price::*;
use Principal::*;

pub const CAP: u8 = 24;
const MAX_MINOR: i64 = 100_000_000;
fn label(s: &str, n: usize) -> bool {
    !s.trim().is_empty() && s.len() <= n && !s.chars().any(char::is_control)
}
pub(super) fn valid_owner(w: &World, owner: Owner) -> bool {
    match owner {
        Owner::Resident(id) => w.residents.get(&id).is_some_and(|r| r.alive && !r.real),
        Owner::Business(id) => w.businesses.get(&id).is_some_and(|b| b.open),
        Owner::System => false,
    }
}
fn validate_team(w: &World, team: &[Share]) -> Result<()> {
    ensure!((1..=16).contains(&team.len()), "invalid team");
    let mut owners = BTreeSet::new();
    ensure!(
        team.iter()
            .all(|s| s.bps > 0 && valid_owner(w, s.owner) && owners.insert(s.owner))
            && team.iter().map(|s| s.bps as u32).sum::<u32>() == 10_000,
        "invalid shares"
    );
    Ok(())
}
fn validate_edition(w: &World, e: &Edition) -> Result<()> {
    ensure!(
        (1..=18).contains(&e.minutes)
            && e.reserve_pct <= 95
            && (1..=180).contains(&e.horizon_days)
            && label(&e.note, 600),
        "invalid edition"
    );
    match e.price {
        Free => {}
        Subscription { amount_minor } => {
            ensure!((1..=MAX_MINOR).contains(&amount_minor), "invalid price")
        }
        Commission {
            amount_minor,
            provider,
            rate_bps,
        } => {
            ensure!(
                (1..=MAX_MINOR).contains(&amount_minor)
                    && valid_owner(w, Owner::Resident(provider))
                    && (1..10_000).contains(&rate_bps)
                    && amount_minor * rate_bps as i64 >= 10_000,
                "invalid commission"
            );
        }
    }
    Ok(())
}

// Integer allocation; residual kopecks go by largest remainder, then stable payee ID.
fn split(team: &[Share], total: i64) -> Vec<Line> {
    let sign = total.signum();
    let mut parts = team
        .iter()
        .map(|s| {
            let n = total.abs() * s.bps as i64;
            (std::cmp::Reverse(n % 10_000), s.owner, n / 10_000)
        })
        .collect::<Vec<_>>();
    parts.sort_unstable();
    let left = total.abs() - parts.iter().map(|p| p.2).sum::<i64>();
    parts
        .into_iter()
        .enumerate()
        .filter_map(|(i, (_, account, n))| {
            let amount_minor = sign * (n + i64::from((i as i64) < left));
            (amount_minor != 0).then_some(Line {
                account,
                amount_minor,
            })
        })
        .collect()
}
fn balance(w: &World, a: Owner) -> Option<i64> {
    match a {
        Owner::Resident(id) => Some(w.residents.get(&id)?.cash_minor),
        Owner::Business(id) => Some(w.businesses.get(&id)?.cash_minor),
        Owner::System => Some(w.market.infrastructure_minor),
    }
}

fn verify_postings(w: &World, e: &mut Entry) -> Result<()> {
    let mut net = BTreeMap::new();
    for p in &e.postings {
        ensure!(
            p.account == Owner::System || valid_owner(w, p.account),
            "inactive payee"
        );
        *net.entry(p.account).or_insert(0i64) += p.amount_minor;
    }
    ensure!(net.values().sum::<i64>() == 0, "unbalanced");
    e.postings.clear();
    for (account, amount_minor) in net {
        let Some(after) = balance(w, account).and_then(|x| x.checked_add(amount_minor)) else {
            bail!("balance overflow")
        };
        ensure!(amount_minor >= 0 || after >= 0, "insufficient cash");
        if amount_minor != 0 {
            e.postings.push(Line {
                account,
                amount_minor,
            });
        }
    }
    Ok(())
}

fn publish(w: &World, at: i64, id: Id, cmd: &Command) -> Result<Product> {
    ensure!(!w.market.products.contains_key(&id), "duplicate app");
    let mut p = Product {
        id,
        key: String::new(),
        name: String::new(),
        founder: None,
        work: None,
        city: None,
        capabilities: vec![],
        team: vec![],
        status: Status::Prototype,
        support_until: 0,
        releases: vec![],
        users: BTreeMap::new(),
        refundable: BTreeMap::new(),
    };
    if let List(o) = cmd {
        ensure!(
            id >= FIRST_LOCAL && o.work_id > 0 && label(&o.name, 180) && label(&o.city, 120),
            "invalid offer"
        );
        validate_team(w, &o.team)?;
        validate_edition(w, &o.edition)?;
        ensure!(
            valid_owner(w, Owner::Resident(o.founder)) && !w.market.managed(o.founder, o.work_id),
            "missing founder or reused work"
        );
        let mut works = w.residents[&o.founder]
            .works
            .iter()
            .filter(|x| x.id == o.work_id);
        let Some(work) = works.next() else {
            bail!("no work")
        };
        ensure!(
            works.next().is_none()
                && work.published.is_some_and(|t| t.0 <= at)
                && crate::works::kind(&work.kind).is_some_and(|k| k.id == "app"),
            "not a released app"
        );
        p.key = format!("resident_app:{id}");
        p.name = o.name.clone();
        p.city = Some(o.city.clone());
        p.founder = Some(o.founder);
        p.work = Some(o.work_id);
        p.team = o.team.clone();
        p.capabilities = vec!["budget"];
        p.status = Status::Live;
        p.releases.push(super::Release {
            version: 1,
            at_minute: at,
            edition: o.edition.clone(),
        });
    } else {
        let Some((key, name, caps)) = showcase(id) else {
            bail!("unknown platform")
        };
        p.key = key.into();
        p.name = name.into();
        p.capabilities = caps;
        p.team = vec![Share {
            owner: Owner::System,
            bps: 10_000,
        }];
    }
    Ok(p)
}

pub(super) fn prepare(
    w: &World,
    at: i64,
    actor: Principal,
    req: &Request,
) -> Result<(Entry, Product)> {
    let m = &w.market;
    ensure!(
        at >= w.start.0 && at >= m.last_minute && at <= SimTime::from_ymd(9999, 12, 31).0,
        "invalid time"
    );
    ensure!(
        label(&req.world_id, 120)
            && m.world_id.as_ref().is_none_or(|v| *v == req.world_id)
            && label(&req.request_id, 160)
            && !m.requests.contains(&req.request_id),
        "request or world"
    );
    ensure!(
        req.expected_revision == m.revision
            && m.revision < MAX_ID
            && req.actor_account_id.is_none(),
        "stale or unsupported actor"
    );
    let id = req.target_id;
    ensure!((1..=MAX_ID).contains(&id), "invalid app id");
    let cmd = &req.command;
    let mut e = Entry {
        principal: actor,
        request: req.clone(),
        at_minute: at,
        revision: m.revision + 1,
        cost_minutes: 0,
        amount_minor: 0,
        postings: vec![],
    };
    if matches!(cmd, List(_) | Showcase) {
        ensure!(actor == Publisher, "publisher only");
        return Ok((e, publish(w, at, id, cmd)?));
    }
    let Some(mut p) = m.products.get(&id).cloned() else {
        bail!("unknown app")
    };
    ensure!(p.status != Status::Prototype, "registry only");
    if actor == Publisher {
        match cmd {
            Refund { payment } => {
                let Some(old) = p.refundable.remove(payment) else {
                    bail!("unknown or refunded")
                };
                e.amount_minor = -old.amount;
                e.postings = old
                    .lines
                    .into_iter()
                    .map(|l| Line {
                        account: l.account,
                        amount_minor: -l.amount_minor,
                    })
                    .collect();
                let user = p.users.get_mut(&old.payer).unwrap();
                if user.subscription == Some(*payment) {
                    user.subscription = None;
                    user.recurring = false;
                    user.paid_through = at;
                }
            }
            _ if p.status == Status::Closed => bail!("closed"),
            Support => {
                ensure!(
                    p.status == Status::Live && at >= p.support_until,
                    "support not due"
                );
                validate_team(w, &p.team)?;
                let active = p.users.values().filter(|u| u.active(at, 30)).count() as i64;
                e.amount_minor = 50 + 5 * active + 10 * (p.team.len() as i64 - 1);
                e.postings = split(&p.team, -e.amount_minor);
                e.postings.push(Line {
                    account: Owner::System,
                    amount_minor: e.amount_minor,
                });
                p.support_until = at + PERIOD;
            }
            SetStatus { status } => {
                ensure!(
                    *status != Status::Prototype && *status != p.status,
                    "invalid status"
                );
                p.status = *status;
                if *status != Status::Live {
                    for u in p.users.values_mut() {
                        u.recurring = false;
                    }
                }
            }
            Command::Release(next) => {
                validate_edition(w, next)?;
                if p.edition().unwrap().price != next.price {
                    for u in p.users.values_mut() {
                        u.recurring = false;
                    }
                }
                let version = u32::try_from(p.releases.len() + 1)?;
                p.releases.push(super::Release {
                    version,
                    at_minute: at,
                    edition: next.clone(),
                });
            }
            Transfer { team } => {
                validate_team(w, team)?;
                p.team = team.clone();
            }
            _ => bail!("resident only"),
        }
    } else if let Resident(rid) = actor {
        let Some(r) = w.residents.get(&rid) else {
            bail!("unknown actor")
        };
        ensure!(r.alive && !r.real, "not a simulated resident");
        if !matches!(cmd, Cancel | Uninstall | Decline) {
            ensure!(
                crate::life::available(r, SimTime(at)) && p.status(w, at) == Status::Live,
                "service unavailable"
            );
        }
        let edition = p.edition().unwrap().clone();
        let u = p.users.entry(rid).or_default();
        let mut charge = None;
        match cmd {
            Install => {
                ensure!(!u.installed, "already installed");
                u.installed = true;
                u.dismissed = None;
                e.cost_minutes = 2;
            }
            Uninstall | Decline => {
                ensure!(
                    u.installed && (matches!(cmd, Uninstall) || !u.registered),
                    "not a trial"
                );
                u.installed = false;
                if matches!(cmd, Decline) {
                    u.dismissed = Some(p.releases.len());
                }
                u.recurring = false;
                if matches!(cmd, Uninstall) {
                    u.removed = Some(at);
                }
            }
            Register => {
                ensure!(u.installed && !u.registered, "registration unavailable");
                u.registered = true;
                e.cost_minutes = 3;
            }
            Cancel => {
                ensure!(u.recurring, "no renewal");
                u.recurring = false;
            }
            Subscribe | Renew => {
                let Subscription { amount_minor } = edition.price else {
                    bail!("not subscription")
                };
                ensure!(
                    u.installed
                        && u.registered
                        && at >= u.paid_through
                        && u.recurring == matches!(cmd, Renew),
                    "subscription state"
                );
                u.paid_through = at + PERIOD;
                u.recurring = true;
                u.subscription = Some(e.revision);
                charge = Some((amount_minor, amount_minor));
            }
            Rate { stars } => {
                ensure!(
                    u.installed && u.first.is_some() && (1..=5).contains(stars),
                    "not a user"
                );
                u.stars = Some(*stars);
                e.cost_minutes = 1;
            }
            Visit => {
                ensure!(
                    u.registered && u.installed && u.last().is_none_or(|m| m / DAY < at / DAY),
                    "visit unavailable"
                );
                if at >= u.paid_through {
                    match edition.price {
                        Free => {}
                        Subscription { .. } => bail!("subscription required"),
                        Commission {
                            amount_minor,
                            provider,
                            rate_bps,
                        } => {
                            ensure!(
                                rid != provider && valid_owner(w, Owner::Resident(provider)),
                                "provider unavailable"
                            );
                            let fee = amount_minor * rate_bps as i64 / 10_000;
                            charge = Some((amount_minor, fee));
                            e.postings.push(Line {
                                account: Owner::Resident(provider),
                                amount_minor: amount_minor - fee,
                            });
                        }
                    }
                }
                e.cost_minutes = edition.minutes;
                u.first.get_or_insert(at);
                u.visits.retain(|t| window(*t, at, 14));
                u.visits.push_back(at);
                // A real private result, not a click counter. Never exported to the catalog.
                let left = (r.cash_minor as i128 - charge.map_or(0, |x| x.0) as i128).max(0);
                let reserve = left * edition.reserve_pct as i128 / 100;
                u.plan = Some(Plan {
                    at_minute: at,
                    daily_limit_minor: ((left - reserve) / edition.horizon_days as i128) as i64,
                    reserve_minor: reserve as i64,
                });
            }
            _ => bail!("publisher only"),
        }
        if let Some((total, net)) = charge {
            ensure!(
                p.team.iter().all(|s| s.owner != Owner::Resident(rid)),
                "self-purchase"
            );
            e.amount_minor = total;
            e.postings.push(Line {
                account: Owner::Resident(rid),
                amount_minor: -total,
            });
            e.postings.extend(split(&p.team, net));
        }
        ensure!(
            m.spent(rid, at) + e.cost_minutes <= CAP,
            "daily time exhausted"
        );
    }
    verify_postings(w, &mut e)?;
    if let Resident(payer) = actor
        && e.amount_minor > 0
    {
        p.refundable.insert(
            e.revision,
            Payment {
                payer,
                amount: e.amount_minor,
                lines: e.postings.clone(),
            },
        );
    }
    Ok((e, p))
}
