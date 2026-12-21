//! Single-owner offline avatar. Opening a projection never enrolls a resident or advances time.
//! Events, balance and clock belong to R6. Only the link, private text and retry receipts are metadata.
use super::*;
use serde::{Deserialize,Serialize};
use serde_json::{json,Value};
use anyhow::{ensure,Context};

const LINK:&str="player178:link:v1";
const SITE:&str="Личный сайт";
const PRIVATE:&str="Личная переписка · текст доступен участникам";

#[derive(Debug,Clone,PartialEq,Serialize,Deserialize)]
#[serde(tag="kind",rename_all="snake_case",deny_unknown_fields)]
pub enum Action { Enroll, Post{text:String}, Message{to:u32,text:String}, Order{category:String,tier:Tier}, PublishSite{text:String} }
#[derive(Serialize,Deserialize,Clone)]
struct Mail { at:i64, to:u32, text:String }
#[derive(Default,Serialize,Deserialize)]
struct Link { actor:Option<u32>, busy_until:i64, recent:Vec<Mail> }
#[derive(Serialize,Deserialize)]
struct Receipt { action:Action, result:Value }
fn content(text:&str,max:usize)->Result<()> {
    ensure!(!text.trim().is_empty() && text.trim()==text && text.chars().count()<=max && !text.chars().any(|c|c.is_control() && c!='\n'),"Проверьте длину и текст");
    Ok(())
}
impl Sim {
    fn player_link(&self)->Result<Link> {
        self.store.meta_get(LINK)?.map(|s|serde_json::from_str(&s)).transpose().context("Повреждён профиль игрока").map(Option::unwrap_or_default)
    }
    pub fn player_view(&self,private:bool)->Result<Value>{
        let link=self.player_link()?;
        let hero=link.actor.and_then(|id|self.world.residents.get(&id));
        ensure!(link.actor.is_none() || hero.is_some_and(|r|!r.real),"Нарушена привязка героя");
        let latest=self.world.posts.iter().rev().take(32).map(|p|json!({"id":p.id,"author":p.author,"text":p.text,"site":p.topic==SITE})).collect::<Vec<_>>();
        let mut v=json!({"revision":self.store.player_head()?,"minute":self.world.now.0,"profile":hero.map(|r|json!({"id":r.id,"name":r.name,"alive":r.alive})),"publications":latest});
        if private {
            v["wallet_minor"]=json!(hero.map(|r|r.cash_minor));v["busy_until"]=json!(link.busy_until);
            v["outbox"]=json!(link.recent);
            v["contacts"]=json!(self.world.residents.values().filter(|r|Some(r.id)!=link.actor && !r.real && r.alive && r.age(self.world.now)>=18).take(256).map(|r|json!({"id":r.id,"name":r.name})).collect::<Vec<_>>());
            v["catalog"]=json!(self.pack.items.iter().filter(|i|i.tier==Tier::Standard).map(|i|&i.category).collect::<BTreeSet<_>>());
        }
        Ok(v)
    }
    /// Chunk-independent local page. Route IDs refer to actual public R6 posts; no URL is followed.
    pub fn player_site(&self,id:u32)->Option<Value>{
        self.world.posts.iter().find(|p|p.id==id && p.topic==SITE).map(|p|json!({"id":p.id,"author":p.author,"text":p.text,"at":p.at.0}))
    }
    pub fn player_apply(&mut self,request:&str,expected:i64,minute:i64,action:Action)->Result<Value>{
        ensure!((12..=80).contains(&request.len()) && request.bytes().all(|b|b.is_ascii_alphanumeric()||b==b'-'),"Некорректный request_id");
        ensure!(self.store.meta_get("studio")?.as_deref()!=Some("pending"),"Сначала запустите мир из студии");
        match &action { Action::Message{text,..}=>content(text,400)?,Action::Post{text}|Action::PublishSite{text}=>content(text,500)?,Action::Order{category,..}=>content(category,100)?,_=>{} }
        let key=format!("player178:req:{request}");
        if let Some(raw)=self.store.meta_get(&key)? {
            let r:Receipt=serde_json::from_str(&raw)?;
            ensure!(action==r.action,"Идентификатор уже использован с другими параметрами");
            return Ok(r.result);
        }
        let now=self.world.now;
        ensure!(expected==self.store.player_head()? && minute==now.0,"Мир изменился: обновите данные");
        let mut link=self.player_link()?;
        let mut event=None; let mut accepted=true; let mut amount=0; let mut minutes=0; let mut reason=String::new(); let mut wake=None;
        if matches!(&action,Action::Enroll) {
            ensure!(link.actor.is_none(),"Герой уже создан");
            // Use the world's ordinary seeded adult generation, without importing a named person,
            // overriding their balance, selecting an existing resident, or paying for a cast call.
            let first=self.world.residents.keys().next_back().copied().unwrap_or(0).checked_add(1).context("Нет свободного номера")?;
            for id in (first..=u32::MAX).take(256) {
                let mut ev=self.generate_resident_in(id,false);
                if let Event::Born{born,real,..}=&mut ev {
                    let age=self.pack.start.years_since(*born);
                    if !*real && (18.0..65.0).contains(&age) {
                        // Generation is relative to pack start, not the year of enrollment.
                        *born=SimTime(now.0-(self.pack.start.0-born.0));
                        link.actor=Some(id);event=Some(ev);break
                    }
                }
            }
            ensure!(event.is_some(),"Не удалось создать вымышленного взрослого");
        } else {
            let id=link.actor.context("Сначала явно создайте героя")?;
            let me=self.world.residents.get(&id).filter(|r|!r.real && r.alive).context("Герой недоступен")?;
            ensure!(now.0>=link.busy_until,"Герой ещё занят предыдущим действием");
            let prim=match &action {
                Action::Enroll=>unreachable!(),
                Action::Order{category,tier}=>{
                    ensure!(self.pack.items.iter().any(|i|i.category==*category && i.tier==*tier),"Нет такого предложения");
                    Primitive::Buy{category:category.clone(),tier:*tier,seller:None}
                },
                Action::Post{text}|Action::PublishSite{text}=>Primitive::Post{text:text.clone(),topic:if matches!(action,Action::PublishSite{..}){SITE}else{"Публикация"}.into()},
                Action::Message{to,..}=>{
                    let peer=self.world.residents.get(to).filter(|r|r.id!=id && !r.real && r.age(now)>=18 && r.alive).context("Нет подходящего адресата")?;
                    // A clear refusal is not overridden even if the player can see this resident.
                    if peer.deployed || peer.jail_until.is_some_and(|end|end>now) || peer.relations.get(&id).copied().unwrap_or(0.) < -0.15 || peer.body.mood<25. {
                        accepted=false;reason="Житель сейчас не принимает сообщения".into();
                    }
                    Primitive::Message{to:*to,text:PRIVATE.into()}
                },
            };
            if accepted {
                let judge=Judge{pack:&self.pack,brain:&self.brain,store:&self.store};
                let mut acts=judge.resolve(&self.world,id,"Действие вымышленного героя",&[prim],now,&DecisionContext::default())?;
                let a=acts.first_mut().context("Нет решения движка")?;
                accepted=a.ok;reason=a.note.clone();
                if accepted {
                    minutes=a.minutes; amount=a.cash_delta_for(id); link.busy_until=now.0.checked_add(minutes).context("Некорректное время")?;
                    if let Action::Message{to,text}=&action {
                        link.recent.push(Mail{at:now.0,to:*to,text:text.clone()});
                        if link.recent.len()>32 {link.recent.remove(0);}
                        wake=Some(*to);
                    }
                    event=Some(Event::ActionResolved{id,intent:"Действие вымышленного героя".into(),actions:acts});
                }
            }
        }
        // Persist before exposing any change to the live world; crashes cannot split a receipt and its charge.
        self.store.begin()?;
        let disk=(||->Result<Value>{
            let seq=event.as_ref().map(|e|self.store.append(now,e)).transpose()?;
            let out=json!({"accepted":accepted,"reason":reason,"actor":link.actor,"event_refs":seq.into_iter().collect::<Vec<_>>(),"revision":seq.unwrap_or(expected),"cost_minutes":minutes,"delta_minor":amount});
            if accepted { self.store.meta_set(LINK,&serde_json::to_string(&link)?)?; }
            self.store.meta_set(&key,&serde_json::to_string(&Receipt{action:action.clone(),result:out.clone()})?)?;
            self.store.commit()?; Ok(out)
        })();
        let result=match disk {Ok(v)=>v,Err(e)=>{self.store.rollback()?;return Err(e)}};
        if let Some(ev)=event {
            self.world.apply(now,&ev); self.stats.events+=1;
            if matches!(ev,Event::Born{..}){self.schedule_new_teens(now);}
            if let Some(id)=wake{self.sync_wake(id);}
        }
        Ok(result)
    }
}
