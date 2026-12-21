//! Fictional club personas. Never use resident/account IDs as public role IDs.
//! The actor and viewer are supplied by a trusted local engine, not post content.
//! This is not an external identity resolver or an account registry.
use crate::world::World;
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[path = "aliases/local.rs"]
pub mod local;
type Person = u32;
type Club = u32;
pub type Role = u64;
const MAX_REF: u64 = (1 << 53) - 1;

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag="kind", rename_all="snake_case", deny_unknown_fields)]
pub enum Change {
    Adopt { club: Club, nick: String },
    Rename { role: Role, nick: String },
    Endorse { from: Role, to: Role, on: bool },
    Disclose { left: Role, right: Role, on: bool },
}

/// Stored only in the private replay journal; never serialize this as a web response.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Fact {
    pub(crate) actor: Person,
    pub(crate) request: String,
    pub(crate) change: Change,
    pub(crate) new_role: Option<Role>,
}
#[derive(Clone, Debug)]
struct Persona { actor: Person, club: Club, nick: String }
#[derive(Clone, Debug, Default)]
pub struct Aliases {
    personas: BTreeMap<Role, Persona>,
    retired_or_active: BTreeSet<Role>,
    local: BTreeMap<(Person, Club), Role>,
    // Unordered explicit pair only. Do NOT take a transitive closure.
    links: BTreeSet<(Role, Role)>,
    // The endorsement is local, distinct and withdrawable.
    trust: BTreeSet<(Role, Role)>,
    // Idempotency index derived from the existing native journal.
    receipts: BTreeMap<(Person, String), (Change, Option<Role>)>,
}
#[derive(Debug, Serialize, PartialEq)]
pub struct PublicRole {
    pub role: Role,
    pub nick: String,
    pub endorsements: usize,
    #[serde(skip_serializing_if="Vec::is_empty")]
    pub linked_roles: Vec<Role>,
}
#[derive(Debug, Serialize)]
pub struct OwnRole { pub club: Club, pub card: PublicRole }

fn pair(a:Role,b:Role)->(Role,Role) { if a < b {(a,b)} else {(b,a)} }
fn member(w:&World, actor:Person, club:Club)->bool {
    w.residents.get(&actor).is_some_and(|p| p.alive && !p.real)
        && w.groups.get(&club).is_some_and(|g|g.members.contains(&actor))
}
fn nick_ok(s:&str)->bool {
    !s.is_empty() && s.trim()==s && s.chars().count()<=40
        && !s.chars().any(|c| c.is_control()||matches!(c,'\u{061c}'|'\u{200b}'..='\u{200f}'|'\u{202a}'..='\u{202e}'|'\u{2060}'..='\u{206f}'))
}
impl Aliases {
    fn mine(&self,w:&World, actor:Person, role:Role)->Result<&Persona> {
        let p=self.personas.get(&role).filter(|p|p.actor==actor && member(w,actor,p.club));
        p.ok_or_else(||anyhow::anyhow!("unavailable"))
    }
    pub(crate) fn check(&self,w:&World,f:&Fact)->Result<()> {
        ensure!(!f.request.is_empty() && f.request.len()<=64 && f.request.bytes().all(|b|b.is_ascii_alphanumeric() || b"_-".contains(&b)), "invalid request");
        ensure!(!self.receipts.contains_key(&(f.actor,f.request.clone())), "duplicate fact");
        ensure!(matches!(f.change, Change::Adopt{..})==f.new_role.is_some(),"invalid allocation");
        match &f.change {
            Change::Adopt{club,nick}=>{
                ensure!(member(w,f.actor,*club),"unavailable");
                ensure!(nick_ok(nick),"invalid display name");
                ensure!(!self.local.contains_key(&(f.actor,*club)),"role already exists");
                let r=f.new_role.unwrap_or(0);
                ensure!((1..=MAX_REF).contains(&r) && !self.ever_allocated(r),"invalid role");
            }
            Change::Rename{role,nick}=>{ self.mine(w,f.actor,*role)?; ensure!(nick_ok(nick),"invalid display name"); }
            Change::Endorse{from,to,..}=>{
                let a=self.mine(w,f.actor,*from)?;
                ensure!(self.personas.get(to).is_some_and(|b| b.club==a.club && b.actor!=f.actor && member(w,b.actor,b.club)), "unavailable");
            }
            Change::Disclose{left,right,..}=>{
                let a=self.mine(w,f.actor,*left)?;
                let b=self.mine(w,f.actor,*right)?;
                ensure!(a.club!=b.club, "distinct roles required");
            }
        }
        Ok(())
    }
    fn ever_allocated(&self,r:Role)->bool { self.retired_or_active.contains(&r) }
    fn repeated(&self,actor:Person, request:&str, change:&Change)->Result<Option<Option<Role>>> {
        match self.receipts.get(&(actor,request.into())) {
            None=>Ok(None), Some((old,role))=>{ensure!(old==change,"request conflict"); Ok(Some(*role))}
        }
    }
    pub(crate) fn apply(&mut self,f:&Fact) {
        match &f.change {
            Change::Adopt{club,nick}=>{ if let Some(r)=f.new_role {
                self.retired_or_active.insert(r);
                self.personas.insert(r,Persona{actor:f.actor,club:*club,nick:nick.clone()});
                self.local.insert((f.actor,*club),r);
            }}
            Change::Rename{role,nick}=>{ if let Some(p)=self.personas.get_mut(role) { p.nick=nick.clone(); }}
            Change::Endorse{from,to,on}=>{if *on {self.trust.insert((*from,*to));} else {self.trust.remove(&(*from,*to));}}
            Change::Disclose{left,right,on}=>{let k=pair(*left,*right); if *on {self.links.insert(k);} else {self.links.remove(&k);}}
        }
        self.receipts.insert((f.actor,f.request.clone()),(f.change.clone(),f.new_role));
    }
    pub(crate) fn depart(&mut self, actor:Person, club:Club) {
        if let Some(r)=self.local.remove(&(actor,club)) {
            self.personas.remove(&r); self.links.retain(|(a,b)|*a!=r && *b!=r);
            self.trust.retain(|(a,b)|*a!=r && *b!=r);
        }
    }
    fn card(&self,w:&World, viewer:Person, role:Role,p:&Persona)->PublicRole {
        let visible = |r:&Role|self.personas.get(r).is_some_and(|v|member(w,v.actor,v.club) && member(w,viewer,v.club));
        let linked_roles=self.links.iter().filter_map(|(a,b)| if *a==role {Some(*b)}else if *b==role{Some(*a)}else{None})
            .filter(visible).collect();
        let endorsements=self.trust.iter().filter(|(a,b)| *b==role && visible(a)).count();
        PublicRole{role,nick:p.nick.clone(),endorsements,linked_roles}
    }
    /// In-game audience: no world/resident/account ID, club roster, timestamp, snapshot,
    /// private links, vote sources or hidden count. Re-check both endpoints at read time.
    pub fn audience(&self,w:&World,viewer:Person,club:Club)->Result<Vec<PublicRole>> {
        ensure!(member(w,viewer,club), "unavailable");
        Ok(self.personas.iter().filter(|(_,p)|p.club==club && member(w,p.actor,p.club))
            .map(|(r,p)|self.card(w,viewer,*r,p)).collect())
    }
    /// Resident model: their roles only, never a snapshot of any other resident.
    pub fn own(&self,w:&World,actor:Person)->Result<Vec<OwnRole>> {
        ensure!(w.residents.get(&actor).is_some_and(|p|p.alive && !p.real),"unavailable");
        Ok(self.personas.iter().filter(|(_,p)|p.actor==actor && member(w,actor,p.club))
          .map(|(r,p)|OwnRole{club:p.club,card:self.card(w,actor,*r,p)}).collect())
    }
    /// Operator status (not an audience endpoint): counts only, never a hidden map.
    pub fn counts(&self)->(usize,usize) { (self.personas.len(),self.receipts.len()) }
}
