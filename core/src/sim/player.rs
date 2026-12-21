//! Single-owner offline avatar. Opening a projection never enrolls a resident or advances time.
//! Events, balance and clock belong to R6. Only the link, private text and retry receipts are metadata.
use super::*;
use anyhow::{Context, ensure};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};

const LINK: &str = "player178:link:v1";
const SITE: &str = "Личный сайт";
pub(crate) const PRIVATE: &str = "Личная переписка · текст доступен участникам";

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Action {
    Enroll,
    Post { text: String },
    Message { to: u32, text: String },
    Order { category: String, tier: Tier },
    PublishSite { text: String },
}
#[derive(Serialize, Deserialize, Clone)]
struct Mail {
    at: i64,
    to: u32,
    text: String,
}
#[derive(Serialize, Deserialize, Clone)]
struct Received {
    at: i64,
    from: u32,
    text: String,
}
#[derive(Default, Serialize, Deserialize)]
struct Link {
    actor: Option<u32>,
    busy_until: i64,
    recent: Vec<Mail>,
    #[serde(default)]
    incoming: Vec<Received>,
    #[serde(default)]
    private_format: u8,
}
#[derive(Serialize, Deserialize)]
struct Receipt {
    action: Action,
    result: Value,
}
fn content(text: &str, max: usize) -> Result<()> {
    ensure!(
        !text.trim().is_empty()
            && text.trim() == text
            && text.chars().count() <= max
            && !text.chars().any(|c| c.is_control() && c != '\n'),
        "Проверьте длину и текст"
    );
    Ok(())
}
/// The judge compares to the last actual letter, not the public notification;
/// this prevents private storage from weakening the native repeated-chat rule.
pub(crate) fn previous_direct_body(
    store: &Store,
    from: u32,
    to: u32,
    at: i64,
) -> Result<Option<String>> {
    let Some(raw) = store.meta_get(LINK)? else {
        return Ok(None);
    };
    let link: Link = serde_json::from_str(&raw)?;
    Ok(if link.actor == Some(to) {
        link.incoming
            .into_iter()
            .rev()
            .find(|m| m.from == from && m.at == at)
            .map(|m| m.text)
    } else if link.actor == Some(from) {
        link.recent
            .into_iter()
            .rev()
            .find(|m| m.to == to && m.at == at)
            .map(|m| m.text)
    } else {
        None
    })
}
impl Sim {
    pub(super) fn player_drafted_chat(&self, id: u32, planned: &[Primitive]) -> bool {
        self.player_actor.is_some_and(|hero| {
            planned
                .iter()
                .any(|p| matches!(p,Primitive::Message{to,..} if *to==hero || id==hero))
        })
    }

    pub(super) fn player_prepare_open(&mut self) -> Result<()> {
        let link = self.player_link()?;
        self.player_actor = link.actor;
        let Some(hero) = link.actor else {
            return Ok(());
        };
        ensure!(
            link.private_format <= 2,
            "Неизвестная версия личной переписки"
        );
        // Old base saves have no link. Early unmerged #178 draft saves never had a
        // private incoming store. Do not expose or silently rewrite their existing
        // history: a reflection may already have incorporated the original text.
        if link.private_format < 2 {
            let mut enrolled = false;
            self.store.visit_events(|_,_,ev|{
                if matches!(&ev,Event::Born{id,..} if *id==hero) {enrolled=true;}
                if !enrolled {return Ok(())}
                let uncertain=match ev {
                    Event::Reflected{..}=>true,
                    Event::ActionResolved{id,actions,..}=>actions.iter().any(|a|
                        matches!(&a.primitive,Primitive::Message{to,text} if (id==hero || *to==hero) && text!=PRIVATE)),
                    _=>false,
                };
                ensure!(!uncertain,"Раннее экспериментальное сохранение №178: старая история переписки не гарантирует приватность. Оригинал не изменён. Откройте резервную копию до включения героя либо сохраните этот мир для локального просмотра старой версией без сетевого доступа.");
                Ok(())
            })?;
        }
        Ok(())
    }

    /// Persist only actual delivered direct chat, in the same SQLite transaction as
    /// the canonical notification. Normal NPC/NPC mail and public calendar actions
    /// keep their original contracts. Refused attempts never enter a private inbox.
    pub(super) fn player_project_event(&self, at: SimTime, ev: &mut Event) -> Result<()> {
        let Event::ActionResolved {
            id,
            intent,
            actions,
        } = ev
        else {
            return Ok(());
        };
        if !actions
            .iter()
            .any(|a| matches!(a.primitive, Primitive::Message { .. }))
        {
            return Ok(());
        }
        if self.player_open_version != Some(self.store.player_data_version()?) {
            // An external save may have enrolled a hero since startup. Do not write an
            // unscoped event from stale state; untouched non-player saves retain R6 behaviour.
            ensure!(
                self.player_actor.is_none() && self.player_link()?.actor.is_none(),
                "Мир изменён другим процессом: откройте его заново"
            );
        }
        let Some(hero) = self.player_actor else {
            return Ok(());
        };
        let mut link = None;
        for a in actions {
            let Primitive::Message { to, text } = &mut a.primitive else {
                continue;
            };
            if *id != hero && *to != hero {
                continue;
            }
            *intent = PRIVATE.into();
            *text = PRIVATE.into();
            for (sender, effect) in &mut a.effects {
                if let Delta::Message {
                    to: recipient,
                    text: body,
                } = effect
                {
                    ensure!(
                        *sender == *id && *recipient == *to,
                        "Некорректное направление личного письма"
                    );
                    if a.ok
                        && self.world.residents.get(sender).is_some_and(|r| !r.real)
                        && self.world.residents.get(recipient).is_some_and(|r| !r.real)
                    {
                        if link.is_none() {
                            link = Some(self.player_link()?);
                        }
                        let record = link.as_mut().expect("initialized private link");
                        if *recipient == hero {
                            record.incoming.push(Received {
                                at: at.0,
                                from: *sender,
                                text: body.clone(),
                            });
                            if record.incoming.len() > 256 {
                                record.incoming.remove(0);
                            }
                        } else {
                            record.recent.push(Mail {
                                at: at.0,
                                to: *recipient,
                                text: body.clone(),
                            });
                            if record.recent.len() > 32 {
                                record.recent.remove(0);
                            }
                        }
                    }
                    *body = PRIVATE.into();
                }
            }
            if a.ok {
                a.note = PRIVATE.into();
            }
        }
        if let Some(mut l) = link {
            l.private_format = 2;
            self.store.meta_set(LINK, &serde_json::to_string(&l)?)?;
        }
        Ok(())
    }
    fn player_scope(&self) -> Result<()> {
        ensure!(
            self.player_open_version == Some(self.store.player_data_version()?),
            "Сохранение изменено другим процессом: откройте мир заново"
        );

        ensure!(
            self.store.player_scope_ready(self.world.now.0)?,
            "Для этого мира нет разрешённого адаптера героя"
        );
        Ok(())
    }
    fn player_link(&self) -> Result<Link> {
        self.store
            .meta_get(LINK)?
            .map(|s| serde_json::from_str(&s))
            .transpose()
            .context("Повреждён профиль игрока")
            .map(Option::unwrap_or_default)
    }
    /// The client may recover a lost reply after restart without replaying the original private text.
    pub fn player_receipt(&self, request: &str) -> Result<Option<Value>> {
        ensure!(
            (12..=80).contains(&request.len())
                && request
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b == b'-'),
            "Некорректный request_id"
        );
        self.player_scope()?;
        let Some(raw) = self.store.meta_get(&format!("player178:req:{request}"))? else {
            return Ok(None);
        };
        Ok(Some(serde_json::from_str::<Receipt>(&raw)?.result))
    }
    /// Trusted simulation adapter, never an HTTP endpoint accepting a viewer id. A future
    /// local inbox can read the actual private body only as one of the two fictional participants.
    /// The legacy public diary deliberately receives only a notification.
    pub fn player_private_conversation(&self, viewer: u32, peer: u32) -> Result<Value> {
        self.player_scope()?;
        let link = self.player_link()?;
        let hero = link.actor.context("Нет героя")?;
        ensure!(
            viewer != peer
                && [viewer, peer].iter().all(|i| self
                    .world
                    .residents
                    .get(i)
                    .is_some_and(|r| !r.real)),
            "Нет такого вымышленного диалога"
        );
        ensure!(
            viewer == hero || peer == hero,
            "Нет доступа к чужому диалогу"
        );
        let other = if viewer == hero { peer } else { viewer };
        let mut rows: Vec<_> = link
            .recent
            .iter()
            .filter(|m| m.to == other && m.at <= self.world.now.0)
            .map(|m| {
                (
                    m.at,
                    json!({"from":hero,"to":other,"at":m.at,"text":m.text}),
                )
            })
            .chain(
                link.incoming
                    .iter()
                    .filter(|m| m.from == other && m.at <= self.world.now.0)
                    .map(|m| {
                        (
                            m.at,
                            json!({"from":other,"to":hero,"at":m.at,"text":m.text}),
                        )
                    }),
            )
            .collect();
        rows.sort_by_key(|(at, _)| *at);
        Ok(json!(rows.into_iter().map(|(_, m)| m).collect::<Vec<_>>()))
    }
    pub fn player_view(&self, private: bool) -> Result<Value> {
        self.player_scope()?;
        let link = self.player_link()?;
        let hero = link.actor.and_then(|id| self.world.residents.get(&id));
        ensure!(
            link.actor.is_none() || hero.is_some_and(|r| !r.real),
            "Нарушена привязка героя"
        );
        let mut latest = Vec::new();
        for p in self
            .world
            .posts
            .iter()
            .rev()
            .filter(|p| {
                p.at <= self.world.now
                    && self.world.residents.get(&p.author).is_some_and(|r| !r.real)
            })
            .take(32)
        {
            let site = p.topic == SITE && self.player_site(p.id)?.is_some();
            latest.push(json!({"id":p.id,"author":p.author,"text":p.text,"site":site}));
        }
        let mut v = json!({"revision":self.store.player_head()?,"minute":self.world.now.0,"profile":hero.map(|r|json!({"id":r.id,"name":r.name,"alive":r.alive})),"publications":latest});
        if private {
            v["wallet_minor"] = json!(hero.map(|r| r.cash_minor));
            v["busy_until"] = json!(link.busy_until);
            v["outbox"] = json!(
                link.recent
                    .iter()
                    .filter(|m| m.at <= self.world.now.0)
                    .collect::<Vec<_>>()
            );
            v["inbox"] = json!(
                link.incoming
                    .iter()
                    .filter(|m| m.at <= self.world.now.0
                        && self.world.residents.get(&m.from).is_some_and(|r| !r.real))
                    .collect::<Vec<_>>()
            );
            v["contacts"] = json!(
                self.world
                    .residents
                    .values()
                    .filter(|r| Some(r.id) != link.actor
                        && !r.real
                        && r.alive
                        && r.age(self.world.now) >= 18)
                    .take(256)
                    .map(|r| json!({"id":r.id,"name":r.name}))
                    .collect::<Vec<_>>()
            );
            v["catalog"] = json!(
                self.pack
                    .items
                    .iter()
                    .filter(|i| i.tier == Tier::Standard)
                    .map(|i| &i.category)
                    .collect::<BTreeSet<_>>()
            );
        }
        self.player_scope()?;
        Ok(v)
    }
    /// Chunk-independent local page. Route IDs refer to actual public R6 posts; no URL is followed.
    pub fn player_site(&self, id: u32) -> Result<Option<Value>> {
        self.player_scope()?;
        self.store
            .meta_get(&format!("player178:site:{id}"))?
            .map(|s| serde_json::from_str(&s))
            .transpose()
            .context("Повреждён указатель страницы")
    }
    pub fn player_apply(
        &mut self,
        request: &str,
        expected: i64,
        minute: i64,
        action: Action,
    ) -> Result<Value> {
        ensure!(
            (12..=80).contains(&request.len())
                && request
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b == b'-'),
            "Некорректный request_id"
        );
        self.player_scope()?;
        match &action {
            Action::Message { text, .. } => content(text, 400)?,
            Action::Post { text } | Action::PublishSite { text } => content(text, 500)?,
            Action::Order { category, .. } => content(category, 100)?,
            _ => {}
        }
        let key = format!("player178:req:{request}");
        if let Some(raw) = self.store.meta_get(&key)? {
            let r: Receipt = serde_json::from_str(&raw)?;
            ensure!(
                action == r.action,
                "Идентификатор уже использован с другими параметрами"
            );
            return Ok(r.result);
        }
        let now = self.world.now;
        ensure!(
            expected == self.store.player_head()? && minute == now.0,
            "Мир изменился: обновите данные"
        );
        let mut link = self.player_link()?;
        let mut event = None;
        let mut accepted = true;
        let mut amount = 0;
        let mut minutes = 0;
        let mut reason = String::new();
        let mut wake = None;
        if matches!(&action, Action::Enroll) {
            ensure!(link.actor.is_none(), "Герой уже создан");
            // Use the world's ordinary seeded adult generation, without importing a named person,
            // overriding their balance, selecting an existing resident, or paying for a cast call.
            let first = self
                .world
                .residents
                .keys()
                .next_back()
                .copied()
                .unwrap_or(0)
                .checked_add(1)
                .context("Нет свободного номера")?;
            for id in (first..=u32::MAX).take(256) {
                let mut ev = self.generate_resident_in(id, false);
                if let Event::Born { born, real, .. } = &mut ev {
                    let age = self.pack.start.years_since(*born);
                    if !*real && (18.0..65.0).contains(&age) {
                        // Generation is relative to pack start, not the year of enrollment.
                        *born = SimTime(now.0 - (self.pack.start.0 - born.0));
                        link.actor = Some(id);
                        event = Some(ev);
                        break;
                    }
                }
            }
            ensure!(event.is_some(), "Не удалось создать вымышленного взрослого");
        } else {
            let id = link.actor.context("Сначала явно создайте героя")?;
            ensure!(
                self.world
                    .residents
                    .get(&id)
                    .is_some_and(|r| !r.real && r.alive),
                "Герой недоступен"
            );
            ensure!(
                now.0 >= link.busy_until,
                "Герой ещё занят предыдущим действием"
            );
            let prim = match &action {
                Action::Enroll => unreachable!(),
                Action::Order { category, tier } => {
                    ensure!(
                        self.pack
                            .items
                            .iter()
                            .any(|i| i.category == *category && i.tier == *tier),
                        "Нет такого предложения"
                    );
                    Primitive::Buy {
                        category: category.clone(),
                        tier: *tier,
                        seller: None,
                    }
                }
                Action::Post { text } | Action::PublishSite { text } => Primitive::Post {
                    text: text.clone(),
                    topic: if matches!(action, Action::PublishSite { .. }) {
                        SITE
                    } else {
                        "Публикация"
                    }
                    .into(),
                },
                Action::Message { to, text } => {
                    let peer = self
                        .world
                        .residents
                        .get(to)
                        .filter(|r| r.id != id && !r.real && r.age(now) >= 18 && r.alive)
                        .context("Нет подходящего адресата")?;
                    // A clear refusal is not overridden even if the player can see this resident.
                    if peer.deployed
                        || peer.jail_until.is_some_and(|end| end > now)
                        || peer.relations.get(&id).copied().unwrap_or(0.) < -0.15
                        || peer.body.mood < 25.
                    {
                        accepted = false;
                        reason = "Житель сейчас не принимает сообщения".into();
                    }
                    if link
                        .recent
                        .iter()
                        .rev()
                        .find(|m| m.to == *to)
                        .is_some_and(|m| {
                            m.text == *text
                                && m.at.div_euclid(MIN_PER_DAY) == now.0.div_euclid(MIN_PER_DAY)
                        })
                    {
                        accepted = false;
                        reason = "Такое сообщение уже отправлено сегодня".into();
                    }
                    Primitive::Message {
                        to: *to,
                        text: text.clone(),
                    }
                }
            };
            if accepted {
                let judge = Judge {
                    pack: &self.pack,
                    brain: &self.brain,
                    store: &self.store,
                };
                let mut acts = judge.resolve(
                    &self.world,
                    id,
                    "Действие вымышленного героя",
                    &[prim],
                    now,
                    &DecisionContext::default(),
                )?;
                let a = acts.first_mut().context("Нет решения движка")?;
                accepted = a.ok;
                reason = a.note.clone();
                if accepted {
                    minutes = a.minutes;
                    amount = a.cash_delta_for(id);
                    link.busy_until = now.0.checked_add(minutes).context("Некорректное время")?;
                    if let Action::Message { to, text } = &action {
                        // The base observer feed, dossier and WebSocket all expose ordinary event text.
                        // Private bodies never enter a public event, diary, or simulated model prompt.
                        a.primitive = Primitive::Message {
                            to: *to,
                            text: PRIVATE.into(),
                        };
                        for (_, d) in &mut a.effects {
                            if let Delta::Message { text, .. } = d {
                                *text = PRIVATE.into();
                            }
                        }
                        a.note = "Передано личное сообщение; ответа пока нет".into();
                        reason = a.note.clone();
                        link.recent.push(Mail {
                            at: now.0,
                            to: *to,
                            text: text.clone(),
                        });
                        if link.recent.len() > 32 {
                            link.recent.remove(0);
                        }
                        wake = Some(*to);
                    }
                    event = Some(Event::ActionResolved {
                        id,
                        intent: "Действие вымышленного героя".into(),
                        actions: acts,
                    });
                }
            }
        }
        // Persist before exposing any change to the live world; crashes cannot split a receipt and its charge.
        self.store.begin()?;
        let disk = (|| -> Result<Value> {
            // Pin a read snapshot inside BEGIN. A competing writer either changed the
            // scope/head already or SQLite refuses this snapshot's upgrade to a writer.
            self.player_scope()?;
            ensure!(
                expected == self.store.player_head()? && self.store.meta_get(&key)?.is_none(),
                "Состояние изменилось до фиксации: обновите данные"
            );
            let seq = event
                .as_ref()
                .map(|e| self.store.append(now, e))
                .transpose()?;
            let out = json!({"accepted":accepted,"reason":reason,"actor":link.actor,"event_refs":seq.into_iter().collect::<Vec<_>>(),"revision":seq.unwrap_or(expected),"cost_minutes":minutes,"delta_minor":amount});
            if accepted && matches!(action, Action::PublishSite { .. }) {
                if let Some(Event::ActionResolved {
                    id: author,
                    actions,
                    ..
                }) = &event
                {
                    let page = actions
                        .iter()
                        .flat_map(|a| &a.effects)
                        .find_map(|(_, d)| {
                            if let Delta::Post { id, text, .. } = d {
                                Some((*id, text))
                            } else {
                                None
                            }
                        })
                        .context("Нет опубликованной страницы")?;
                    self.store.meta_set(&format!("player178:site:{}",page.0),&json!({"id":page.0,"author":author,"text":page.1,"at":now.0,"event_ref":seq}).to_string())?;
                }
            }
            if accepted {
                link.private_format = 2;
                self.store.meta_set(LINK, &serde_json::to_string(&link)?)?;
            }
            self.store.meta_set(
                &key,
                &serde_json::to_string(&Receipt {
                    action: action.clone(),
                    result: out.clone(),
                })?,
            )?;
            self.store.commit()?;
            Ok(out)
        })();
        let result = match disk {
            Ok(v) => v,
            Err(e) => {
                self.store.rollback()?;
                return Err(e);
            }
        };
        self.player_actor = link.actor;
        if let Some(ev) = event {
            self.world.apply(now, &ev);
            self.stats.events += 1;
            if matches!(ev, Event::Born { .. }) {
                self.schedule_new_teens(now);
            }
            if let Some(id) = wake {
                self.sync_wake(id);
            }
        }
        Ok(result)
    }
}
