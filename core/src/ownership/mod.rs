//! Opt-in, local-world ownership. A sale conveys precisely one named right.
//! No inbox, private text, raw account dump or external payment type is accepted.
use crate::{
    time::{MIN_PER_DAY, SimTime},
    world::{Resident, World},
};
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::{BTreeMap as Map, BTreeSet as Set};
pub mod desk;
type Id = i64;
type Who = u32;
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case", deny_unknown_fields)]
pub enum Asset {
    Company { company: u32 },
    App { app: Id },
    Address { address: Id },
    WorkRight { author: Who, work: u32 },
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Op {
    Launch {
        title: String,
        company: Option<u32>,
        work: Option<u32>,
        monthly_fee: i64,
    },
    Address {
        app: Id,
    },
    Offer {
        asset: Asset,
        price: i64,
    },
    Counter {
        offer: Id,
        price: i64,
    },
    Accept {
        offer: Id,
        // Absent only in draft-v1 historical receipts. New decisions must bind the quote.
        #[serde(default, skip_serializing_if = "Option::is_none")]
        approved_price: Option<i64>,
    },
    Cancel {
        offer: Id,
    },
    Invite {
        app: Id,
        member: Who,
    },
    Join {
        app: Id,
    },
    Leave {
        app: Id,
    },
    Dispute {
        app: Id,
    },
    Resolve {
        app: Id,
    },
    License {
        app: Id,
        author: Who,
        work: u32,
    },
    Revoke {
        app: Id,
        author: Who,
        work: u32,
    },
    Feature {
        app: Id,
        public_app: Id,
    },
    PayPeriod {
        app: Id,
    },
    Bookmark {
        app: Id,
        public_app: Id,
    },
    CloseAccount {
        app: Id,
    },
    CloseService {
        app: Id,
    },
}
impl Op {
    fn minutes(&self) -> i64 {
        match self {
            Self::Launch { .. } => 20,
            Self::Accept { .. } => 10,
            Self::Offer { .. } | Self::Counter { .. } => 5,
            _ => 2,
        }
    }
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Receipt {
    pub seq: Id,
    pub key: String,
    pub actor: Who,
    pub op: Op,
    pub payment: Option<Payment>,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Payment {
    pub(crate) from: Who,
    pub(crate) to: Who,
    minor: i64,
}
#[derive(Clone, Debug)]
struct App {
    founder: Who,
    owner: Who,
    title: String,
    company: Option<u32>,
    work: Option<u32>,
    fee: i64,
    closed: bool,
    team: Set<Who>,
    invites: Set<Who>,
    disputes: Set<Who>,
    closed_accounts: Set<Who>,
    paid: Map<Who, (i32, u32)>,
    bookmarks: Map<Who, Set<Id>>,
    licenses: Set<(Who, u32)>,
    featured: Set<Id>,
}
#[derive(Clone, Debug, Serialize)]
struct Offer {
    asset: Asset,
    seller: Who,
    buyer: Who,
    price: i64,
    consent_due: Who,
    expires: SimTime,
}
#[derive(Default, Clone, Debug)]
pub struct Ledger {
    apps: Map<Id, App>,
    addresses: Map<Id, (Id, Who)>,
    rights: Map<(Who, u32), Who>,
    offers: Map<Id, Offer>,
    seen: Map<String, (SimTime, Receipt)>,
    minutes: Map<Who, Map<i64, i64>>,
}
fn person(w: &World, i: Who, t: SimTime) -> Result<&Resident> {
    let r = w.residents.get(&i).context("resident unavailable")?;
    ensure!(
        !r.real
            && r.alive
            && !r.deployed
            && r.age(t) >= 18
            && r.away_now(t).is_none()
            && r.jail_until.is_none_or(|x| x <= t),
        "resident unavailable"
    );
    Ok(r)
}
fn check_price(p: i64) -> Result<()> {
    ensure!((1..=100_000_000).contains(&p), "invalid price");
    Ok(())
}
fn period(t: SimTime) -> (i32, u32) {
    let (y, m, _) = t.ymd();
    (y, m)
}
fn eligible(w: &World, t: SimTime, a: Who, b: Who) -> Result<()> {
    ensure!(
        a != b && person(w, a, t)?.city == person(w, b, t)?.city,
        "same-city distinct residents required"
    );
    Ok(())
}
fn transfer(w: &World, t: SimTime, a: Who, b: Who, p: i64) -> Result<Payment> {
    eligible(w, t, a, b)?;
    check_price(p)?;
    ensure!(
        w.residents[&a].cash_minor >= p && w.residents[&b].cash_minor.checked_add(p).is_some(),
        "insufficient funds or overflow"
    );
    Ok(Payment {
        from: a,
        to: b,
        minor: p,
    })
}
fn published(w: &World, t: SimTime, author: Who, id: u32) -> Result<&crate::model::Work> {
    let author = w
        .residents
        .get(&author)
        .filter(|r| !r.real)
        .context("published work unavailable")?;
    let mut matches = author.works.iter().filter(|x| x.id == id);
    let item = matches
        .next()
        .filter(|x| x.published.is_some_and(|p| p <= t))
        .context("published work unavailable")?;
    ensure!(matches.next().is_none(), "ambiguous work id");
    Ok(item)
}
impl Ledger {
    /// Stable work key is always (original author, work); a sale never renumbers a page.
    pub fn source_operator(&self, author: Who, work: u32) -> Who {
        self.apps
            .values()
            .find(|a| a.founder == author && a.work == Some(work))
            .map_or(author, |a| a.owner)
    }
    pub fn source_recipient(&self, author: Who, work: u32) -> Who {
        self.rights.get(&(author, work)).copied().unwrap_or(author)
    }
    /// Optional upstream adapter: #149/151 retains payment authority for its native work.
    /// An unregistered work is outside this module; managed closure and membership are binding.
    pub fn source_allows(&self, author: Who, work: u32, viewer: Who) -> bool {
        self.apps
            .values()
            .find(|a| a.founder == author && a.work == Some(work))
            .is_none_or(|a| !a.closed && !a.closed_accounts.contains(&viewer))
    }
    fn app(&self, id: Id) -> Result<&App> {
        self.apps.get(&id).context("service unavailable")
    }
    fn live(&self, id: Id, actor: Who) -> Result<&App> {
        let a = self.app(id)?;
        ensure!(
            !a.closed && !a.closed_accounts.contains(&actor),
            "service or membership closed"
        );
        Ok(a)
    }
    fn owner(&self, w: &World, t: SimTime, target: Asset) -> Result<Who> {
        Ok(match target {
            Asset::Company { company } => {
                let b = w
                    .businesses
                    .get(&company)
                    .filter(|b| b.open)
                    .context("company unavailable")?;
                ensure!(
                    b.float_pct == 0.0
                        && b.stakes.values().all(|&v| v == 0.0)
                        && b.funding_ask.is_none(),
                    "disputed or outstanding equity"
                );
                b.owner
            }
            Asset::App { app } => {
                let a = self.app(app)?;
                ensure!(
                    !a.closed && a.disputes.is_empty(),
                    "closed service or disputed share"
                );
                a.owner
            }
            Asset::Address { address } => {
                self.addresses
                    .get(&address)
                    .context("address unavailable")?
                    .1
            }
            Asset::WorkRight { author, work } => {
                published(w, t, author, work)?;
                *self.rights.get(&(author, work)).unwrap_or(&author)
            }
        })
    }
    fn check_parties(
        &self,
        w: &World,
        t: SimTime,
        a: Asset,
        seller: Who,
        buyer: Who,
    ) -> Result<()> {
        ensure!(
            self.owner(w, t, a)? == seller,
            "seller no longer controls asset"
        );
        eligible(w, t, seller, buyer)?;
        if let Asset::App { app } = a {
            self.live(app, buyer)?;
            self.live(app, seller)?;
        }
        Ok(())
    }
    pub(crate) fn reserve(&mut self, t: SimTime, actor: Who, n: i64) {
        if n <= 0 {
            return;
        }
        let days = self.minutes.entry(actor).or_default();
        let v = days.entry(t.0.div_euclid(MIN_PER_DAY)).or_default();
        *v = v.saturating_add(n);
        while days.len() > 3 {
            days.pop_first();
        }
    }
    fn terms(
        &self,
        w: &World,
        t: SimTime,
        seq: Id,
        key: &str,
        actor: Who,
        op: &Op,
    ) -> Result<Option<Payment>> {
        let r = person(w, actor, t)?;
        ensure!(
            seq > 0
                && !self.seen.contains_key(key)
                && (1..=64).contains(&key.len())
                && key
                    .bytes()
                    .all(|c| c.is_ascii_alphanumeric() || b"-_.".contains(&c)),
            "invalid or repeated request"
        );
        let job = r.occupation.as_ref().map_or_else(
            || {
                if t.weekday() < 5 && r.profession.is_some() {
                    480
                } else {
                    0
                }
            },
            |o| o.schedule.minutes(t),
        );
        let study = if t.weekday() < 5 && r.studying.is_some() {
            150
        } else {
            0
        };
        let used = self
            .minutes
            .get(&actor)
            .and_then(|days| days.get(&t.0.div_euclid(MIN_PER_DAY)))
            .copied()
            .unwrap_or(0);
        ensure!(
            used.saturating_add(op.minutes()) <= 960 - job - study
                && r.body.energy >= 15.0 + op.minutes() as f32 / 10.0,
            "no time or energy"
        );
        ensure!(
            !w.paths
                .get(&actor)
                .and_then(|p| p.booking.as_ref())
                .is_some_and(|b| b.when.0 < t.0 + op.minutes() && t.0 < b.when.0 + 90),
            "meeting conflicts"
        );
        let mut payment = None;
        match *op {
            Op::Launch {
                ref title,
                company,
                work,
                monthly_fee,
            } => {
                ensure!(
                    !title.is_empty()
                        && title == title.trim()
                        && title.chars().count() <= 64
                        && !title.chars().any(char::is_control)
                        && (0..=100_000_000).contains(&monthly_fee),
                    "invalid terms"
                );
                if let Some(c) = company {
                    ensure!(
                        w.businesses
                            .get(&c)
                            .is_some_and(|b| b.open && b.owner == actor),
                        "not company owner"
                    );
                }
                if let Some(id) = work {
                    let source = published(w, t, actor, id)?;
                    ensure!(
                        crate::works::kind(&source.kind).is_some_and(|k| k.id == "app")
                            && *self.rights.get(&(actor, id)).unwrap_or(&actor) == actor
                            && !self
                                .apps
                                .values()
                                .any(|a| a.founder == actor && a.work == Some(id)),
                        "not an available published app"
                    );
                }
            }
            Op::Address { app } => ensure!(self.live(app, actor)?.owner == actor, "not operator"),
            Op::Offer { asset, price } => {
                let s = self.owner(w, t, asset)?;
                self.check_parties(w, t, asset, s, actor)?;
                check_price(price)?;
                ensure!(r.cash_minor >= price, "insufficient funds");
                ensure!(
                    !self
                        .offers
                        .values()
                        .any(|o| o.asset == asset && o.buyer == actor && t < o.expires),
                    "pending offer"
                );
            }
            Op::Cancel { offer } => {
                let o = self.offers.get(&offer).context("offer unavailable")?;
                ensure!(actor == o.seller || actor == o.buyer, "not a party");
            }
            Op::Counter { offer, .. } | Op::Accept { offer, .. } => {
                let o = self.offers.get(&offer).context("offer unavailable")?;
                ensure!(
                    o.consent_due == actor && t < o.expires,
                    "not awaiting this consent or expired"
                );
                self.check_parties(w, t, o.asset, o.seller, o.buyer)?;
                if let Op::Counter { price, .. } = *op {
                    check_price(price)?;
                    ensure!(price != o.price, "unchanged price");
                    if actor == o.buyer {
                        ensure!(r.cash_minor >= price, "insufficient funds");
                    }
                } else {
                    if let Op::Accept {
                        approved_price: Some(n),
                        ..
                    } = *op
                    {
                        ensure!(n == o.price, "quoted price changed");
                    }
                    payment = Some(transfer(w, t, o.buyer, o.seller, o.price)?);
                }
            }
            Op::Invite { app, member } => {
                let a = self.live(app, actor)?;
                eligible(w, t, actor, member)?;
                ensure!(
                    a.owner == actor
                        && !a.team.contains(&member)
                        && !a.invites.contains(&member)
                        && !a.closed_accounts.contains(&member),
                    "invitation unavailable"
                );
            }
            Op::Join { app } => ensure!(
                self.live(app, actor)?.invites.contains(&actor),
                "no invitation"
            ),
            Op::Leave { app } => ensure!(self.app(app)?.team.contains(&actor), "not on team"),
            Op::Dispute { app } => {
                let a = self.live(app, actor)?;
                ensure!(
                    a.team.contains(&actor) && !a.disputes.contains(&actor),
                    "no standing or already disputed"
                );
            }
            Op::Resolve { app } => ensure!(
                self.app(app)?.disputes.contains(&actor),
                "not the disputing member"
            ),
            Op::License { app, author, work } | Op::Revoke { app, author, work } => {
                let a = self.app(app)?;
                ensure!(
                    self.owner(w, t, Asset::WorkRight { author, work })? == actor,
                    "not distribution holder"
                );
                if matches!(op, Op::License { .. }) {
                    self.live(app, actor)?;
                    ensure!(!a.licenses.contains(&(author, work)), "already licensed");
                } else {
                    ensure!(a.licenses.contains(&(author, work)), "not licensed");
                }
            }
            Op::Feature { app, public_app } => {
                let a = self.live(app, actor)?;
                ensure!(
                    (a.owner == actor || a.team.contains(&actor))
                        && !self.app(public_app)?.closed
                        && !a.featured.contains(&public_app),
                    "curation unavailable"
                );
            }
            Op::PayPeriod { app } => {
                let a = self.live(app, actor)?;
                ensure!(
                    a.fee > 0 && a.owner != actor && a.paid.get(&actor) != Some(&period(t)),
                    "period already covered"
                );
                payment = Some(transfer(w, t, actor, a.owner, a.fee)?);
            }
            Op::Bookmark { app, public_app } => {
                let a = self.live(app, actor)?;
                ensure!(
                    a.owner == actor || a.fee == 0 || a.paid.get(&actor) == Some(&period(t)),
                    "unpaid period"
                );
                ensure!(
                    !self.app(public_app)?.closed
                        && !a
                            .bookmarks
                            .get(&actor)
                            .is_some_and(|v| v.contains(&public_app)),
                    "unavailable or already saved"
                );
            }
            Op::CloseAccount { app } => {
                let a = self.app(app)?;
                ensure!(
                    actor != a.owner
                        && !a.closed_accounts.contains(&actor)
                        && !a.disputes.contains(&actor),
                    "cannot close membership"
                );
            }
            Op::CloseService { app } => {
                let a = self.live(app, actor)?;
                ensure!(
                    actor == a.owner && a.disputes.is_empty(),
                    "not owner or disputed"
                );
            }
        }
        Ok(payment)
    }
}
pub fn validate(w: &World, t: SimTime, seq: Id, r: &Receipt) -> Result<()> {
    ensure!(
        r.seq == seq && r.payment == w.ownership.terms(w, t, seq, &r.key, r.actor, &r.op)?,
        "ownership receipt mismatch"
    );
    Ok(())
}
/// Called only for a validated receipt. Effects and the receipt are a *single* native event.
pub(crate) fn apply(w: &mut World, t: SimTime, r: &Receipt) {
    let l = &mut w.ownership;
    let a = r.actor;
    let id = r.seq;
    if let Some(p) = r.payment {
        w.residents.get_mut(&p.from).unwrap().cash_minor -= p.minor;
        w.residents.get_mut(&p.to).unwrap().cash_minor += p.minor;
    }
    w.residents.get_mut(&a).unwrap().body.energy -= r.op.minutes() as f32 / 10.0;
    l.reserve(t, a, r.op.minutes());
    match r.op.clone() {
        Op::Launch {
            title,
            company,
            work,
            monthly_fee,
        } => {
            l.apps.insert(
                id,
                App {
                    founder: a,
                    owner: a,
                    title,
                    company,
                    work,
                    fee: monthly_fee,
                    closed: false,
                    team: Set::new(),
                    invites: Set::new(),
                    disputes: Set::new(),
                    closed_accounts: Set::new(),
                    paid: Map::new(),
                    bookmarks: Map::new(),
                    licenses: Set::new(),
                    featured: Set::new(),
                },
            );
        }
        Op::Address { app } => {
            l.addresses.insert(id, (app, a));
        }
        Op::Offer { asset, price } => {
            let seller = match asset {
                Asset::Company { company } => w.businesses[&company].owner,
                Asset::App { app } => l.apps[&app].owner,
                Asset::Address { address } => l.addresses[&address].1,
                Asset::WorkRight { author, work } => {
                    *l.rights.get(&(author, work)).unwrap_or(&author)
                }
            };
            l.offers.retain(|_, o| t < o.expires);
            l.offers.insert(
                id,
                Offer {
                    asset,
                    seller,
                    buyer: a,
                    price,
                    consent_due: seller,
                    expires: t.plus_days(7),
                },
            );
        }
        Op::Cancel { offer } => {
            l.offers.remove(&offer);
        }
        Op::Counter { offer, price } => {
            let o = l.offers.get_mut(&offer).unwrap();
            o.price = price;
            o.consent_due = if a == o.seller { o.buyer } else { o.seller };
        }
        Op::Accept { offer, .. } => {
            let o = l.offers.remove(&offer).unwrap();
            let b = o.buyer;
            match o.asset {
                Asset::Company { company } => {
                    w.businesses.get_mut(&company).unwrap().owner = b;
                }
                Asset::App { app } => {
                    let p = l.apps.get_mut(&app).unwrap();
                    p.owner = b;
                    p.team.remove(&b);
                    p.invites.clear();
                }
                Asset::Address { address } => l.addresses.get_mut(&address).unwrap().1 = b,
                Asset::WorkRight { author, work } => {
                    l.rights.insert((author, work), b);
                }
            };
            l.offers.retain(|_, other| other.asset != o.asset);
        }
        Op::Invite { app, member } => {
            l.apps.get_mut(&app).unwrap().invites.insert(member);
        }
        Op::Join { app } => {
            let p = l.apps.get_mut(&app).unwrap();
            p.invites.remove(&a);
            p.team.insert(a);
        }
        Op::Leave { app } => {
            l.apps.get_mut(&app).unwrap().team.remove(&a);
        }
        Op::Dispute { app } => {
            l.apps.get_mut(&app).unwrap().disputes.insert(a);
            l.offers.retain(|_, o| o.asset != (Asset::App { app }));
        }
        Op::Resolve { app } => {
            l.apps.get_mut(&app).unwrap().disputes.remove(&a);
        }
        Op::License { app, author, work } => {
            l.apps
                .get_mut(&app)
                .unwrap()
                .licenses
                .insert((author, work));
        }
        Op::Revoke { app, author, work } => {
            l.apps
                .get_mut(&app)
                .unwrap()
                .licenses
                .remove(&(author, work));
        }
        Op::Feature { app, public_app } => {
            l.apps.get_mut(&app).unwrap().featured.insert(public_app);
        }
        Op::PayPeriod { app } => {
            l.apps.get_mut(&app).unwrap().paid.insert(a, period(t));
        }
        Op::Bookmark { app, public_app } => {
            l.apps
                .get_mut(&app)
                .unwrap()
                .bookmarks
                .entry(a)
                .or_default()
                .insert(public_app);
        }
        Op::CloseAccount { app } => {
            let p = l.apps.get_mut(&app).unwrap();
            p.closed_accounts.insert(a);
            p.bookmarks.remove(&a);
            p.team.remove(&a);
            p.invites.remove(&a);
            l.offers
                .retain(|_, o| !(o.asset == Asset::App { app } && o.buyer == a));
        }
        Op::CloseService { app } => {
            let p = l.apps.get_mut(&app).unwrap();
            p.closed = true;
            p.invites.clear();
            l.offers.retain(|_, o| o.asset != Asset::App { app });
        }
    }
    l.seen.insert(r.key.clone(), (t, r.clone()));
}
fn view(w: &World, a: Who) -> Result<Value> {
    let me = person(w, a, w.now)?;
    let l = &w.ownership;
    let apps:Vec<_>=l.apps.iter().map(|(&id,p)|{
 let mut v=json!({"app":id,"founder":p.founder,"operator":p.owner,"company_at_launch":p.company,"source_work":p.work,"title":p.title,"closed":p.closed,"monthly_fee":p.fee});
 if !p.closed_accounts.contains(&a){v["my_access"]=json!(!p.closed && (p.fee==0||p.owner==a||p.paid.get(&a)==Some(&period(w.now))));if p.invites.contains(&a){v["invited"]=json!(true);}
 if p.owner==a||p.team.contains(&a){v["team"]=json!(p.team);v["disputed"]=json!(!p.disputes.is_empty());}}
 v}).collect();
    let offers: Vec<_> = l
        .offers
        .iter()
        .filter(|(_, o)| o.seller == a || o.buyer == a)
        .map(|(id, o)| json!({"offer":id,"terms":o,"expired":w.now>=o.expires}))
        .collect();
    let companies: Vec<_> = w
        .businesses
        .values()
        .filter(|b| b.open)
        .map(|b| json!({"company":b.id,"owner":b.owner}))
        .collect();
    let works:Vec<_>=w.residents.values().filter(|p|!p.real).flat_map(|p|p.works.iter().filter(|v|v.published.is_some_and(|d|d<=w.now)).map(move |v|json!({"author":p.id,"work":v.id,"kind":v.kind,"distribution_holder":l.rights.get(&(p.id,v.id)).unwrap_or(&p.id)}))).collect();
    let addresses:Vec<_>=l.addresses.iter().map(|(id,(app,owner))|json!({"address":id,"app":app,"holder":owner,"active":!l.apps[app].closed})).collect();
    Ok(
        json!({"simulation":true,"actor":a,"cash_minor":me.cash_minor,"apps":apps,"addresses":addresses,"companies":companies,"published_works":works,"my_offers":offers,"minute":w.now.0}),
    )
}
fn open_address(w: &World, a: Who, address: Id) -> Result<Value> {
    person(w, a, w.now)?;
    let (id, _) = w
        .ownership
        .addresses
        .get(&address)
        .context("unknown address")?;
    let app = w.ownership.live(*id, a)?;
    ensure!(
        app.owner == a || app.fee == 0 || app.paid.get(&a) == Some(&period(w.now)),
        "unpaid period"
    );
    let works: Vec<_> = app
        .licenses
        .iter()
        .filter_map(|&(author, work)| {
            published(w, w.now, author, work)
                .ok()
                .map(|v| json!({"author":author,"work":work,"title":v.title,"format":v.kind}))
        })
        .collect();
    let featured: Vec<_> = app
        .featured
        .iter()
        .filter(|id| w.ownership.apps.get(id).is_some_and(|p| !p.closed))
        .collect();
    Ok(json!({"app":id,"featured_public_apps":featured,"licensed_public_works":works}))
}
fn export(w: &World, a: Who, app: Id) -> Result<Value> {
    person(w, a, w.now)?;
    let p = w.ownership.app(app)?;
    ensure!(!p.closed_accounts.contains(&a), "membership closed");
    // A closed service or lapsed subscription may not hold one's own references hostage.
    // Export is an allowlist: not a serialization of a Resident, mailbox or the App.
    Ok(
        json!({"version":1,"actor":a,"app":app,"my_public_bookmarks":p.bookmarks.get(&a).cloned().unwrap_or_default()}),
    )
}
