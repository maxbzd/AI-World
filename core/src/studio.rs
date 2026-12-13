//! Editable initial conditions. Simulation-owned fields are always initialized by Born.
use crate::{events::Event, model::*, sim::Sim, time::SimTime, world::Resident};
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Founder {
    pub id: u32,
    pub name: String,
    pub sex: Sex,
    pub age: u32,
    pub city: String,
    pub district: String,
    pub profession: Option<String>,
    pub wage: f64,
    pub cash: f64,
    pub owns_home: bool,
    pub lifestyle: Tier,
    pub citizenship: String,
    pub languages: BTreeMap<String, f32>,
    pub skill: f32,
    pub traits: Traits,
    pub body: Body,
    pub portrait: Portrait,
    pub real: bool,
}

#[derive(Default, Deserialize)]
#[serde(default)]
pub struct Scenario {
    pub links: Vec<Link>,
    pub firms: Vec<Firm>,
}
#[derive(Deserialize)]
pub struct Link {
    from: u32,
    to: u32,
    kind: String,
    story: String,
    scores: [u8; 6],
}
#[derive(Deserialize)]
pub struct Firm {
    owner: u32,
    name: String,
    kind: String,
    capital: u64,
}

impl Scenario {
    fn events(self, sim: &Sim, people: &mut [Founder]) -> Result<Vec<Event>> {
        let mut events = vec![];
        let index: BTreeMap<_, _> = people.iter().enumerate().map(|(i, p)| (p.id, i)).collect();
        let mut pairs = BTreeSet::new();
        let mut parents = BTreeMap::new();
        let mut couples = BTreeMap::new();
        for link in &self.links {
            let (from, to) = (link.from, link.to);
            ensure!(
                index.contains_key(&from) && index.contains_key(&to) && from != to,
                "Укажите разных участников"
            );
            let (a, b) = (&people[index[&from]], &people[index[&to]]);
            match link.kind.trim().to_lowercase().as_str() {
                "родитель" => {
                    ensure!(
                        b.age >= a.age + 16,
                        "Родитель должен быть старше хотя бы на 16 лет"
                    );
                    let mother = matches!(b.sex, Sex::Female);
                    ensure!(
                        parents.insert((from, mother), to).is_none(),
                        "Родитель уже указан"
                    );
                    events.push(Event::Effects {
                        id: from,
                        cause: "family".into(),
                        effects: vec![(from, Delta::Parent { parent: to, mother })],
                    });
                }
                "брак" | "пара" => {
                    ensure!(a.age >= 18 && b.age >= 18, "Проверьте возраст пары");
                    if couples.get(&from) == Some(&to) {
                        continue;
                    }
                    ensure!(
                        couples.insert(from, to).is_none() && couples.insert(to, from).is_none(),
                        "Уже есть партнёр"
                    );
                    let status = if link.kind.trim().to_lowercase() == "брак" {
                        Marital::Married
                    } else {
                        Marital::Dating
                    };
                    events.push(Event::Effects {
                        id: from,
                        cause: "family".into(),
                        effects: vec![(from, Delta::Couple { with: to, status })],
                    });
                }
                _ => {}
            }
        }
        let ancestors = |id: u32| {
            let mut stack = vec![id];
            let mut seen = BTreeSet::new();
            while let Some(i) = stack.pop() {
                if seen.insert(i) {
                    for m in [true, false] {
                        if let Some(parent) = parents.get(&(i, m)) {
                            stack.push(*parent)
                        }
                    }
                }
            }
            seen
        };
        for (a, b) in couples {
            ensure!(
                ancestors(a).is_disjoint(&ancestors(b)),
                "Проверьте родство пары"
            );
        }
        for link in self.links {
            let Link {
                from,
                to,
                kind,
                story,
                scores,
            } = link;
            ensure!(
                index.contains_key(&from)
                    && index.contains_key(&to)
                    && from != to
                    && pairs.insert((from, to)),
                "Проверьте участников связи"
            );
            ensure!(
                scores.iter().all(|n| *n <= 100)
                    && !kind.trim().is_empty()
                    && kind.len() < 160
                    && story.len() <= 5000,
                "Проверьте историю и шкалы связи"
            );
            let [like, trust, respect, jealousy, attachment, hurt] = scores.map(f32::from);
            let d = ((like + trust + respect + attachment - 200. - jealousy - hurt) / 200.)
                .clamp(-1., 1.);
            let memory = format!(
                "{} (#{to}) · {kind}. {story} Симпатия {like}, доверие {trust}, уважение {respect}, ревность {jealousy}, привязанность {attachment}, обида {hurt}.",
                people[index[&to]].name
            );
            people[index[&from]].portrait.memories.push(memory.clone());
            events.push(Event::Effects {
                id: from,
                cause: "history".into(),
                effects: vec![
                    (from, Delta::Relation { with: to, d }),
                    (from, Delta::Remember { text: memory }),
                    (from, crate::life::delta(crate::life::Change::Tie{
                        other:to,trust:trust/50.-1.,affection:(like+attachment)/100.-1.,
                        respect:respect/50.-1.,hurt:hurt/100.
                    })),
                ],
            });
        }
        let mut funds: BTreeMap<_, _> = people
            .iter()
            .map(|p| (p.id, (p.cash * 100.).round() as i64))
            .collect();
        for (
            n,
            Firm {
                owner,
                name,
                kind,
                capital,
            },
        ) in self.firms.into_iter().enumerate()
        {
            let arch = sim
                .pack
                .archetype(&kind)
                .ok_or_else(|| anyhow::anyhow!("Выберите сферу бизнеса"))?;
            ensure!(
                index.contains_key(&owner)
                    && !name.trim().is_empty()
                    && name.len() <= 240
                    && capital > 0
                    && capital <= 1_000_000_000,
                "Проверьте компанию"
            );
            let p = &people[index[&owner]];
            let amount = capital as i64 * 100;
            ensure!(
                p.age >= 18 && capital as f64 >= arch.min_capital_uah && funds[&owner] >= amount,
                "{} · нужен взрослый владелец с достаточным капиталом (минимум {} ₴)",
                name,
                arch.min_capital_uah
            );
            *funds.get_mut(&owner).unwrap() -= amount;
            let id = n as u32 + 1;
            let mut effects = vec![
                (owner, Delta::Cash { amount: -amount }),
                (
                    owner,
                    Delta::FoundBusiness {
                        id,
                        name,
                        archetype: arch.id.clone(),
                        pitch: arch.title.clone(),
                        fit: 0.5,
                        capital_minor: amount,
                        city: p.city.clone(),
                        district: p.district.clone(),
                        target_staff: arch.target_staff,
                        wage_minor: (arch.wage_uah * 100.).round() as i64,
                    },
                ),
            ];
            let mut rng = crate::rng::Rng::keyed(sim.world.seed, &[0xFE17, id as u64]);
            for (i, item) in sim
                .pack
                .default_offerings(&kind, &p.district, &mut rng)
                .into_iter()
                .enumerate()
            {
                effects.push((
                    owner,
                    Delta::AddProduct {
                        business: id,
                        id: i as u32 + 1,
                        name: item.name,
                        category: item.category,
                        price_minor: item.price_minor,
                        quality: item.quality,
                    },
                ));
            }
            events.push(Event::Effects {
                id: owner,
                cause: "startup".into(),
                effects,
            });
        }
        Ok(events)
    }
}

impl Founder {
    pub fn from_resident(r: &Resident, now: SimTime) -> Self {
        Self {
            id: r.id,
            name: r.name.clone(),
            sex: r.sex,
            age: r.age(now),
            city: r.city.clone(),
            district: r.district.clone(),
            profession: r.profession.clone(),
            wage: r.wage_minor as f64 / 100.,
            cash: r.cash_minor as f64 / 100.,
            owns_home: r.owns_home,
            lifestyle: r.lifestyle,
            citizenship: r.citizenship.clone(),
            languages: r.languages.clone(),
            skill: r.skill,
            traits: r.traits,
            body: r.body,
            portrait: r.portrait.clone().unwrap_or_default(),
            real: r.real,
        }
    }

    pub fn birth(&self, now: SimTime, previous: Option<&Resident>) -> Event {
        let born = previous
            .filter(|r| r.age(now) == self.age)
            .map(|r| r.born)
            .unwrap_or(SimTime(now.0 - i64::from(self.age) * 525960));
        let mut body = self.body;
        body.appearance = self.portrait.appearance.attractiveness;
        Event::Born {
            id: self.id,
            name: self.name.trim().into(),
            sex: self.sex,
            born,
            traits: self.traits,
            body,
            skill: self.skill,
            city: Some(self.city.clone()),
            district: self.district.clone(),
            profession: self.profession.clone(),
            wage_minor: (self.wage * 100.).round() as i64,
            cash_minor: (self.cash * 100.).round() as i64,
            owns_home: self.owns_home,
            lifestyle: self.lifestyle,
            citizenship: self.citizenship.clone(),
            languages: self.languages.clone(),
            mother: None,
            father: None,
            real: self.real,
        }
    }

    pub fn validate(&self, sim: &Sim) -> Result<()> {
        ensure!(
            self.id > 0
                && self.id < 10_000_000
                && !self.name.trim().is_empty()
                && self.name.chars().count() <= 120,
            "Проверьте имя и номер"
        );
        ensure!(
            self.age <= 120
                && sim
                    .studio_districts()
                    .get(&self.city)
                    .is_some_and(|ds| ds.contains(&self.district))
                && self
                    .profession
                    .as_ref()
                    .is_none_or(|p| sim.pack.profession(p).is_some()),
            "Проверьте возраст, район и профессию"
        );
        ensure!(
            [self.cash, self.wage]
                .iter()
                .all(|x| (0.0..=1e10).contains(x)),
            "Проверьте суммы"
        );
        let t = self.traits;
        let b = self.body;
        ensure!(
            [
                t.openness,
                t.conscientiousness,
                t.extraversion,
                t.agreeableness,
                t.neuroticism
            ]
            .iter()
            .chain(self.languages.values())
            .all(|x| (0.0..=1.).contains(x)),
            "Черты и языки от 0 до 1"
        );
        ensure!(
            [
                b.health,
                b.mood,
                b.energy,
                b.fitness,
                self.skill,
                self.portrait.appearance.attractiveness,
                self.portrait.mind.intelligence
            ]
            .iter()
            .all(|x| (0.0..=100.).contains(x))
                && (0.0..=300.).contains(&self.portrait.appearance.height_cm),
            "Проверьте рост и характеристики"
        );
        Ok(())
    }
}

impl Sim {
    pub fn studio_districts(&self) -> BTreeMap<String, Vec<String>> {
        let base: Vec<_> = self
            .pack
            .world
            .district
            .iter()
            .map(|d| d.id.clone())
            .collect();
        let mut cities: BTreeMap<_, _> = self
            .pack
            .migration
            .cities
            .iter()
            .map(|c| {
                (
                    c.id.clone(),
                    if c.districts.is_empty() {
                        base.clone()
                    } else {
                        c.districts.clone()
                    },
                )
            })
            .collect();
        cities.insert(self.pack.world.home_city.clone(), base);
        cities
    }
    pub fn blank_founder(&self) -> Founder {
        let mut w = crate::world::World::default();
        w.home_city_name = self.pack.world.home_city.clone();
        w.apply(self.world.now, &self.generate_resident_in(1, false));
        Founder::from_resident(&w.residents[&1], self.world.now)
    }
    pub fn studio_open(&self) -> bool {
        self.world.now == self.world.start
            && self.store.meta_get("studio").ok().flatten().as_deref() == Some("pending")
            && self
                .world
                .residents
                .values()
                .all(|r| r.alive && r.diary.is_empty() && r.mother.is_none() && r.father.is_none())
    }

    pub fn start_cast(&mut self, people: Vec<Founder>, revision: &str) -> Result<()> {
        self.start_scenario(people, revision, Scenario::default())
    }
    pub fn start_scenario(
        &mut self,
        mut people: Vec<Founder>,
        revision: &str,
        scenario: Scenario,
    ) -> Result<()> {
        ensure!(
            self.studio_open() && revision == format!("{:016x}", self.world.digest()),
            "Мир изменился. Обновите страницу"
        );
        ensure!(!people.is_empty(), "Добавьте хотя бы одного жителя");
        let mut ids = BTreeSet::new();
        for p in &people {
            p.validate(self)?;
            ensure!(ids.insert(p.id), "Повтор номера жителя");
        }
        // Until confirmation the generated population is a draft. Record standard
        // birth and portrait events so history, exports and the save browser agree.
        let mut roster = Vec::with_capacity(2 * people.len());
        let t = self.world.now;
        let initial = scenario.events(self, &mut people)?;
        for p in people {
            roster.push(p.birth(t, self.world.residents.get(&p.id)));
            roster.push(Event::Portrait {
                id: p.id,
                portrait: p.portrait,
                initial_skill: Some(p.skill),
            });
        }
        roster.extend(initial);
        self.store.begin()?;
        let result = (|| -> Result<()> {
            self.store.replace_draft(t, &roster)?;
            self.store.meta_set("studio", "started")?;
            self.store.commit()
        })();
        if let Err(e) = result {
            let _ = self.store.rollback();
            return Err(e);
        }
        self.world.residents.clear();
        for event in &roster {
            self.world.apply(t, event);
        }
        self.rebuild_queue();
        Ok(())
    }
}
