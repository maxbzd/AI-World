//! Local, deterministic vacancies. The board keeps references to the real R6 employers;
//! it never credits money or keeps a second payroll or personnel roster.
use crate::{time::SimTime,world::World};
use anyhow::{ensure,Context,Result};
use std::collections::{BTreeMap as Map,BTreeSet as Set};
use serde::{Serialize,Deserialize};
#[derive(Debug,Clone,Copy,Serialize,Deserialize,PartialEq,Eq)]
#[serde(rename_all="snake_case")]
pub enum Site { LinkedIn, Indeed }
#[derive(Debug,Clone,Copy,Serialize,Deserialize,PartialEq,Eq)]
#[serde(rename_all="snake_case")]
pub enum Mode { Onsite, Remote }
#[derive(Debug,Clone,Serialize,Deserialize,PartialEq,Eq)]
#[serde(deny_unknown_fields)]
pub struct Terms { pub site:Site,pub company:u32,pub title:String,pub duties:String,pub mode:Mode,pub city:String,pub wage_minor:i64 }
#[derive(Debug,Clone,Serialize,Deserialize,PartialEq,Eq)]
#[serde(tag="type",rename_all="snake_case",deny_unknown_fields)]
pub enum Op {
 Resume { summary:String, #[serde(default)] automatic:bool }, Post { terms:Terms }, Withdraw { vacancy:i64 },
 Apply { vacancy:i64 }, Interview { application:i64 }, Offer { application:i64 },
 Decline { application:i64 }, Reject { application:i64 }, Sign { application:i64 },
}
#[derive(Debug,Clone,Serialize,Deserialize,PartialEq,Eq)]
#[serde(deny_unknown_fields)]
pub struct Request { pub scope:String,pub revision:i64,pub id:String,pub actor:u32,pub op:Op }
#[derive(Clone,Copy,Debug,Serialize,Deserialize,PartialEq,Eq)]
#[serde(rename_all="snake_case")]
pub enum Stage { Applied, Interviewed, Offered, Declined, Rejected, Withdrawn, Signed, Lapsed }
impl Stage {pub fn pending(self)->bool{matches!(self,Self::Applied|Self::Interviewed|Self::Offered)}}
#[derive(Clone,Debug,Serialize)]
pub struct Vacancy { pub id:i64,pub owner:u32,pub terms:Terms,pub open:bool }
#[derive(Clone,Debug,Serialize)]
pub struct Application { pub id:i64,pub vacancy:i64,pub candidate:u32,pub cv:String,pub stage:Stage,pub interview_until:Option<SimTime> }
#[derive(Clone,Debug,Serialize,Deserialize,PartialEq,Eq)]
#[serde(deny_unknown_fields)]
pub struct Hire { pub candidate:u32,pub company:u32,pub previous:Option<u32>,pub wage_minor:i64 }
#[derive(Clone,Debug,Serialize,Deserialize,PartialEq,Eq)]
#[serde(deny_unknown_fields)]
pub struct Record { pub version:u8,pub req:Request,pub hire:Option<Hire> }
#[derive(Clone,Debug,Default)]
pub struct Board {
 pub resumes:Map<u32,(String,bool)>,pub jobs:Map<i64,Vacancy>, pub apps:Map<i64,Application>,
 pub seen:Map<(String,String),i64>, pub signed:Set<u32>, pub paid:Map<u32,(i32,u32)>,
 pub last_seq:i64, pub busy:Map<u32,SimTime>,
}
fn clean(s:&str,n:usize)->bool{!s.trim().is_empty()&&s==s.trim()&&s.chars().count()<=n&&!s.chars().any(char::is_control)}
pub fn validate(w:&World,t:SimTime,seq:i64,r:&Request)->Result<Option<Hire>>{
 let b=&w.vacancies;
 ensure!(r.revision.checked_add(1)==Some(seq)&&seq>0,"устаревшая ревизия");
 ensure!(r.scope.len()==49&&r.scope.as_bytes()[32]==b'.'&&r.scope.bytes().enumerate().all(|(i,x)|i==32||x.is_ascii_hexdigit()),"неверная область мира");
 ensure!((1..=80).contains(&r.id.len())&&r.id.bytes().all(|c|c.is_ascii_alphanumeric()||matches!(c,b'.'|b'_'|b'-')),"неверный ключ запроса");
 ensure!(!b.seen.contains_key(&(r.scope.clone(),r.id.clone())),"повторная квитанция");
 let p=w.residents.get(&r.actor).filter(|p|p.alive&&!p.real&&p.age(t)>=18).context("доступно только совершеннолетним вымышленным жителям")?;
 let job=|id:&i64| b.jobs.get(id).context("вакансия не найдена");
 let owner=|j:&Vacancy|->Result<()>{ensure!(j.owner==r.actor&&w.businesses.get(&j.terms.company).is_some_and(|x|x.open&&x.owner==r.actor),"нет полномочий компании");Ok(())};
 let viable=|j:&Vacancy,candidate:u32|->Result<()>{let x=w.businesses.get(&j.terms.company).filter(|x|x.open).context("предприятие закрыто")?;
 let c=w.residents.get(&candidate).filter(|c|c.alive&&!c.real&&c.age(t)>=18).context("кандидат недоступен")?;
 ensure!(candidate!=x.owner&&c.employer!=Some(x.id),"уже работает в этой компании");
 ensure!(j.terms.mode==Mode::Remote||j.terms.city==c.city,"для очной работы требуется город вакансии");
 ensure!(j.open&&x.employees.len()<(x.target_staff as usize).saturating_mul(2),"вакансия закрыта или штат заполнен");Ok(())};
 match &r.op{
 Op::Resume{summary,..}=>ensure!(clean(summary,500),"резюме должно содержать 1–500 символов"),
 Op::Post{terms:s}=>{
 let x=w.businesses.get(&s.company).filter(|x|x.open&&x.owner==p.id).context("нет открытой компании этого владельца")?;
 ensure!(clean(&s.title,90)&&clean(&s.duties,350)&&s.city==x.city,"проверьте город, название и обязанности");
 ensure!((10_000..=100_000_000).contains(&s.wage_minor)&&s.wage_minor<=x.cash_minor/3,"проверьте ставку и резерв трёх окладов");
 ensure!(b.jobs.values().filter(|j|j.open&&j.terms.company==x.id).count()<16,"слишком много открытых вакансий");}
 Op::Withdraw{vacancy}=>{let j=job(vacancy)?;owner(j)?;ensure!(j.open,"вакансия закрыта");}
 Op::Apply{vacancy}=>{let j=job(vacancy)?;viable(j,p.id)?;ensure!(b.resumes.contains_key(&p.id),"сначала создайте резюме");ensure!(!b.apps.values().any(|a|a.vacancy==*vacancy&&a.candidate==p.id),"отклик уже существует");}
 Op::Interview{application}|Op::Offer{application}|Op::Decline{application}|Op::Reject{application}|Op::Sign{application}=>{
 let a=b.apps.get(application).context("отклик недоступен")?;let j=job(&a.vacancy)?;
 ensure!(j.open&&a.stage.pending(),"отклик уже закрыт");
 match r.op{
 Op::Decline{..}=>ensure!(r.actor==a.candidate,"чужой отклик"),
 Op::Reject{..}=>owner(j)?,
 Op::Interview{..}=>{owner(j)?;viable(j,a.candidate)?;ensure!(a.stage==Stage::Applied,"ожидается новый отклик");ensure!([r.actor,a.candidate].iter().all(|who|b.busy.get(who).is_none_or(|end|*end<=t)),"у участника уже назначена встреча");}
 Op::Offer{..}=>{owner(j)?;viable(j,a.candidate)?;ensure!(a.stage==Stage::Interviewed&&a.interview_until.is_some_and(|end|end<=t),"сначала завершите 45-минутное собеседование");ensure!(w.businesses[&j.terms.company].cash_minor/3>=j.terms.wage_minor,"компания не может оплатить договор");}
 Op::Sign{..}=>{ensure!(r.actor==a.candidate&&a.stage==Stage::Offered,"нет адресного оффера");viable(j,p.id)?;
 ensure!(w.businesses[&j.terms.company].cash_minor/3>=j.terms.wage_minor,"компания больше не может оплатить договор");
 return Ok(Some(Hire{candidate:p.id,company:j.terms.company,previous:p.employer,wage_minor:j.terms.wage_minor}));}
 _=>unreachable!(),}}}
 Ok(None)
}
impl Board {
 pub(crate) fn apply(&mut self, seq:i64,t:SimTime,r:&Record){
 let req=&r.req;self.seen.insert((req.scope.clone(),req.id.clone()),seq);self.last_seq=seq;
 match &req.op {
 Op::Resume{summary,automatic}=>{self.resumes.insert(req.actor,(summary.clone(),*automatic));}
 Op::Post{terms}=>{self.jobs.insert(seq,Vacancy{id:seq,owner:req.actor,terms:terms.clone(),open:true});}
 Op::Apply{vacancy}=>{if let Some((cv,_))=self.resumes.get(&req.actor){self.apps.insert(seq,Application{id:seq,vacancy:*vacancy,candidate:req.actor,cv:cv.clone(),stage:Stage::Applied,interview_until:None});}}
 Op::Withdraw{vacancy}=>{if let Some(j)=self.jobs.get_mut(vacancy){j.open=false;}for a in self.apps.values_mut().filter(|a|a.vacancy==*vacancy&&a.stage.pending()){a.stage=Stage::Withdrawn;}}
 Op::Sign{application}=>{if let Some(a)=self.apps.get_mut(application){a.stage=Stage::Signed;let(v,p)=(a.vacancy,a.candidate);self.signed.insert(p);if let Some(j)=self.jobs.get_mut(&v){j.open=false;}
 for other in self.apps.values_mut().filter(|x|x.stage.pending()&&(x.vacancy==v||x.candidate==p)){other.stage=Stage::Lapsed;}}}
 Op::Interview{application}|Op::Offer{application}|Op::Decline{application}|Op::Reject{application}=>{
 if let Some(a)=self.apps.get_mut(application){a.stage=match req.op{Op::Interview{..}=>{let end=t.plus_minutes(45);a.interview_until=Some(end);self.busy.insert(req.actor,end);self.busy.insert(a.candidate,end);Stage::Interviewed},Op::Offer{..}=>Stage::Offered,Op::Decline{..}=>Stage::Declined,_=>Stage::Rejected};}}}
 }
 pub fn note_pay(&mut self,id:u32,amount:i64,t:SimTime){if amount>0{let(y,m,_)=t.ymd();self.paid.insert(id,(y,m));}}
 pub fn already_paid(&self,id:u32,t:SimTime)->bool{let(y,m,_)=t.ymd();self.signed.contains(&id)&&self.paid.get(&id)==Some(&(y,m))}
}
