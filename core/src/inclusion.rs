//! Optional alternatives in ONE free weekly slot. Native actions, clocks and money;
//! no accounts or parallel order ledger. Observed quiet is a proxy, not a preference.
use crate::{
    judge::Judge, life::{self, Choice}, mind::DecisionContext, model::{Delta, Primitive, ResolvedAction, Tier},
    rng::mix, time::{SimTime, MIN_PER_DAY}, world::{Resident, World},
};
use anyhow::Result;

pub(crate) const INTENT: &str = "Без сети · ";
pub(crate) fn enabled() -> bool { std::env::var("AIWORLD_NET_INCLUSION").as_deref() == Ok("1") }

fn has(r: &Resident, key: &str, t: SimTime) -> bool {
    r.items.iter().any(|x| x.category == key && x.bought_at <= t &&
        (x.valid_days == 0 || (x.valid_days > 0 && t.0.saturating_sub(x.bought_at.0) < x.valid_days.saturating_mul(MIN_PER_DAY))))
}
fn connected(r: &Resident, t: SimTime) -> bool {
    (has(r,"smartphone",t) && has(r,"mobile_plan_month",t)) ||
    (r.away_now(t).is_none() && (has(r,"laptop",t) || has(r,"desktop_pc",t)) && has(r,"internet_home_month",t))
}
fn quiet(r: &Resident) -> bool {
    r.life.reflections >= 2 && u64::from(r.life.posts) + u64::from(r.life.messages_sent) <= u64::from(r.life.reflections)/4
}
fn fits(t: SimTime, n: i64, work: i64, study: bool) -> bool {
    let start=t.minute_of_day(); let end=start.saturating_add(n);
    let bound=540+work+if study {150}else{0};
    n>0 && start>=420 && end<=1380 && (bound==540 || end<=540 || start>=bound)
}
fn free(w: &World, r: &Resident, t: SimTime, n: i64) -> bool {
    let work=r.occupation.as_ref().map_or_else(||if r.profession.is_some() && t.weekday()<5 {480}else{0}, |o|o.schedule.minutes(t));
    life::available(r,t) && !r.real && r.away_now(t).is_none() && r.body.energy>=25.0 &&
    fits(t,n,work,r.studying.is_some() && t.weekday()<5) &&
    !w.paths.get(&r.id).is_some_and(|p|p.fatigue>80.0 || p.last_session.is_some_and(|last| t.0.saturating_sub(last.0) < MIN_PER_DAY) ||
        p.booking.as_ref().is_some_and(|b| t.0 < b.when.0.saturating_add(120) && b.when.0 < t.0.saturating_add(n)))
}
/// Replaces, never adds to, a free slot. A missed meeting can cost time without a
/// friendship effect. Judge chooses the actual price/permission/results.
pub(crate) fn offer(w:&World, id:u32, t:SimTime, end:SimTime, judge:&Judge<'_>, ctx:&DecisionContext) -> Result<Option<(String,ResolvedAction)>> {
    let Some(r)=w.residents.get(&id) else{return Ok(None)};
    if (connected(r,t) && !quiet(r)) || !free(w,r,t,1) {return Ok(None)}
    let week=t.0.div_euclid(10080) as u64;
    let key=mix(w.seed,mix(id.into(),week));
    for j in 0..3 {
        let (label, primitive, peer, n)=match (key%3+j)%3 {
            0 => ("Книга в читальном зале", Choice {activity:"book".into(), subject:life::field(r).into(),..Default::default()}.primitive(), None,75),
            1 => {
                // Ordinary, nonromantic introductions; no access to private conversations.
                let peer=w.residents.values().filter(|p| r.can_talk_here(p,t) && p.age(t)>=18 && r.age(t)>=18 && free(w,p,t,120))
                    .min_by_key(|p|mix(key,p.id.into()));
                let Some(p)=peer else{continue};
                ("Знакомство в районном сквере",Primitive::Meet{who:p.id,place:"районный сквер".into()},Some(p.id),120)
            },
            _ => {
                if has(r,"transit_pass_month",t) || r.cash_minor<=0 {continue}
                let Some(item)=judge.pack.item_or_standard("transit_pass_month",Tier::Budget) else{continue};
                ("Проездной в кассе",Primitive::Buy{category:"transit_pass_month".into(),tier:Tier::Budget,seller:None},None,item.minutes)
            },
        };
        if !free(w,r,t,n) || t.0.saturating_add(n)>end.0 {continue}
        let intent=format!("{INTENT}{label}");
        let mut actions=judge.resolve(w,id,&intent,&[primitive],t,ctx)?;
        if actions.len()!=1 {continue}
        let mut a=actions.pop().unwrap();
        if a.minutes<0 || a.minutes>n {continue}
        // Do not claim the right to a second leisure slot on the same date.
        if a.ok && a.minutes>0 && !matches!(a.primitive,Primitive::Leisure{..}) {
            a.effects.push((id,life::delta(life::Change::Busy)));
        }
        if let Some(peer)=peer.filter(|&p|a.ok && a.effects.iter().any(|(actor,d)|*actor==p && matches!(d,Delta::Relation{with,..} if *with==id))) {
            a.effects.push((peer,life::delta(life::Change::Busy)));
        }
        return Ok(Some((intent,a)))
    }
    Ok(None)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test] fn protected_intervals_are_half_open() {
        assert!(fits(SimTime(480),60,660,false));
        assert!(!fits(SimTime(480),61,660,false));
        assert!(!fits(SimTime(1199),2,660,false));
        assert!(fits(SimTime(1200),120,660,false));
        assert!(!fits(SimTime(1200),120,660,true));
        assert!(fits(SimTime(1300),80,0,false));
        assert!(!fits(SimTime(1300),81,0,false));
        assert!(!fits(SimTime(419),60,0,false));
        assert!(!fits(SimTime(800),0,0,false));
    }
}
