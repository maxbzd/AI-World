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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub occupation: Option<Occupation>,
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
                    (
                        from,
                        crate::life::delta(crate::life::Change::Tie {
                            other: to,
                            trust: trust / 50. - 1.,
                            affection: (like + attachment) / 100. - 1.,
                            respect: respect / 50. - 1.,
                            hurt: hurt / 100.,
                        }),
                    ),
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

mod lives;

pub const MAX_FOUNDERS: usize = 2_000;
pub const MAX_ADMISSIONS: usize = 20;

pub fn valid_work_title(title: &str) -> bool {
    title.trim() == title && (2..=120).contains(&title.chars().count())
        && title.chars().any(char::is_alphabetic)
        && !title.chars().any(|c| c.is_control() || matches!(c, '\u{200b}'..='\u{200f}' | '\u{2028}'..='\u{202e}' | '\u{2066}'..='\u{2069}' | '\u{feff}'))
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
            occupation: r.occupation.clone(),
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
            occupation: self.occupation.clone(),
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
        self.validate_in(sim, &sim.studio_districts())
    }

    fn validate_in(&self, sim: &Sim, districts: &BTreeMap<String, Vec<String>>) -> Result<()> {
        ensure!(
            self.id > 0
                && self.id < 10_000_000
                && !self.name.trim().is_empty()
                && self.name.chars().count() <= 120,
            "Проверьте имя и номер"
        );
        ensure!(
            self.age <= 120
                && districts
                    .get(&self.city)
                    .is_some_and(|ds| ds.contains(&self.district)),
            "Проверьте возраст, город и район"
        );
        match (&self.profession, &self.occupation) {
            (None, None) => {}
            (Some(p), None) => ensure!(
                sim.pack.profession(p).is_some(),
                "Для свободной профессии выберите навык и график"
            ),
            (Some(title), Some(job)) => ensure!(
                self.age >= 18
                    && sim.pack.profession(title).is_none()
                    && valid_work_title(title)
                    && crate::life::SUBJECTS
                        .iter()
                        .any(|(key, _, _)| *key == job.field)
                    && (job.schedule != WorkSchedule::Freelance || self.wage == 0.0),
                "Проверьте название, навык и график; для работы по заказам оклад равен нулю"
            ),
            (None, Some(_)) => anyhow::bail!("Укажите название профессии"),
        }
        ensure!(
            self.languages.len() <= 32
                && self
                    .languages
                    .keys()
                    .all(|k| k.len() == 2 && k.bytes().all(|x| x.is_ascii_lowercase()))
                && self.citizenship.len() == 2
                && self.citizenship.bytes().all(|x| x.is_ascii_uppercase()),
            "Проверьте коды языков и гражданства"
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
    /// Mix specializations into desktop casts without changing old saves or lab scenarios.
    /// Jobs still inherit the local base salary; the specialization sets practice and schedule.
    pub(crate) fn studio_birth(&self, id: u32) -> Event {
        use crate::rng::Rng;
        let mut event = self.generate_resident_in(id, true);
        if let Event::Born { traits, .. } = &mut event {
            lives::contrast(self.world.seed, id, traits);
        }
        if let Event::Born {
            profession: Some(p),
            occupation,
            wage_minor,
            born,
            ..
        } = &mut event
        {
            let mut r = Rng::keyed(self.world.seed, &[0xCA5780, id.into()]);
            if self.world.start.0 - born.0 < 18 * 525960 || !r.chance(0.50) {
                return event;
            }
            let options: &[(&str, &str)] = match p.as_str() {
                "software_developer" => &[
                    ("Инженер тестирования приложений", "coding"),
                    ("Разработчик музыкальных инструментов", "music"),
                    ("Специалист по доступности интерфейсов", "design"),
                    ("Разработчик систем учёта", "automation"),
                    ("Инженер обработки данных", "data"),
                ],
                "it_support" => &[
                    ("Техник компьютерного класса", "repair"),
                    ("Администратор школьной сети", "coding"),
                ],
                "engineer" => &[
                    ("Наладчик вентиляции", "engineering"),
                    ("Инженер по испытаниям материалов", "evidence"),
                    ("Специалист по городской акустике", "engineering"),
                    ("Техник мастерской синтезаторов", "electronics"),
                    ("Проектировщик общественных пространств", "architecture"),
                ],
                "teacher" | "university_lecturer" => &[
                    ("Преподаватель разговорного украинского", "teaching"),
                    ("Наставник технического кружка", "mentoring"),
                    ("Методист вечерней школы", "planning"),
                    ("Руководитель студенческого театра", "acting"),
                ],
                "driver" | "courier" | "taxi_driver" => &[
                    ("Координатор соседских доставок", "logistics"),
                    ("Диспетчер пассажирских рейсов", "transport"),
                    ("Курьер книжных магазинов", "navigation"),
                ],
                "repairman" | "builder" | "factory_worker" => &[
                    ("Мастер реставрации окон", "repair"),
                    ("Техник театральной сцены", "mechanics"),
                    ("Сборщик выставочных стендов", "construction"),
                ],
                "shop_assistant" | "cashier" => &[
                    ("Консультант по настольным играм", "retail"),
                    ("Оценщик подержанных книг", "negotiation"),
                ],
                "cook" | "waiter" => &[
                    ("Пекарь ночной смены", "cooking"),
                    ("Организатор банкетов", "hospitality"),
                    ("Кофейный обжарщик", "cooking"),
                ],
                "office_worker" | "manager" => &[
                    ("Координатор городской библиотеки", "operations"),
                    ("Администратор студии танца", "service"),
                    ("Менеджер музейных выставок", "projects"),
                ],
                "artist_designer" | "journalist" | "marketer" => &[
                    ("Архивист городских звуков", "music"),
                    ("Мастер кукольных декораций", "design"),
                    ("Редактор районного альманаха", "editing"),
                    ("Фотограф научных экспедиций", "photo"),
                    ("Автор документальных подкастов", "journalism"),
                    ("Картограф выставок", "navigation"),
                ],
                "farmer_agri" => &[
                    ("Семеновод городской теплицы", "agriculture"),
                    ("Координатор садового кооператива", "operations"),
                    ("Смотритель ботанического сада", "gardening"),
                ],
                "cleaner" | "security_guard" => &[
                    ("Дежурный читального зала", "service"),
                    ("Администратор ночной смены", "operations"),
                ],
                "kindergarten_worker" => &[
                    ("Педагог игровой мастерской", "teaching"),
                    ("Руководитель детского хора", "singing"),
                ],
                "doctor" | "nurse" | "dentist" | "pharmacist" => &[
                    ("Специалист по реабилитации", "medicine"),
                    ("Координатор выездной клиники", "care"),
                    ("Сотрудник лаборатории сна", "evidence"),
                ],
                "accountant" | "bank_clerk" => &[
                    ("Аудитор благотворительных фондов", "audit"),
                    ("Консультант по жилищным кредитам", "credit"),
                    ("Специалист по налоговым вычетам", "taxes"),
                ],
                "sales_manager" | "entrepreneur" => &[
                    ("Агент независимых издательств", "sales"),
                    ("Организатор ярмарок ремесленников", "networking"),
                    ("Закупщик редких тканей", "procurement"),
                ],
                "civil_servant" | "lawyer" => &[
                    ("Консультант по авторскому праву", "law"),
                    ("Медиатор жилищных споров", "conflict"),
                    ("Специалист по договорам аренды", "contracts"),
                ],
                "freelancer" => &[
                    ("Монтажёр документального кино", "video"),
                    ("Переводчик субтитров", "language"),
                    ("Иллюстратор учебников", "drawing"),
                    ("Специалист по трёхмерным макетам", "modeling"),
                ],
                "hairdresser_beauty" => &[
                    ("Гримёр оперной труппы", "craft"),
                    ("Мастер исторических причёсок", "design"),
                ],
                _ => &[],
            };
            if !options.is_empty() {
                let (title, field) = *r.pick(options);
                let schedule = if title.contains("ночной смены") || r.chance(0.13) {
                    WorkSchedule::Shifts
                } else if r.chance(0.27) {
                    WorkSchedule::PartTime
                } else {
                    WorkSchedule::FullTime
                };
                if schedule == WorkSchedule::PartTime {
                    *wage_minor /= 2;
                }
                *p = title.into();
                *occupation = Some(Occupation {
                    field: field.into(),
                    schedule,
                });
            }
        }
        event
    }

    pub fn studio_random_founder(&self, seed: u32) -> Founder {
        let mut w = crate::world::World::default();
        w.home_city_name = self.pack.world.home_city.clone();
        w.apply(self.world.now, &self.studio_birth(seed));
        let mut person = Founder::from_resident(&w.residents[&seed], self.world.now);
        // Founder birthdays are drawn around the pack start, not the current clock.
        person.age = w.residents[&seed].age(self.world.start);
        let req = crate::casting::CharacterRequest {
            id: seed,
            name: person.name.clone(),
            sex: person.sex,
            age: person.age,
            district: person.district.clone(),
            district_name: self
                .pack
                .district(&person.district)
                .map(|d| d.name.clone())
                .unwrap_or_default(),
            city: person.city.clone(),
            profession: person.profession.clone(),
            wage_uah: person.wage,
            cash_uah: person.cash,
            owns_home: person.owns_home,
            traits: person.traits,
            languages: person.languages.clone().into_iter().collect(),
            date: self.world.now.date_string(),
            brief: crate::casting::CastBrief::Realistic,
            about: String::new(),
        };
        person.portrait = if self.store.meta_get("studio_lives").ok().flatten().as_deref() == Some("1") {
            self.studio_portrait(&req, person.occupation.as_ref())
        } else {
            crate::casting::rule_based(&req)
        };
        person.body.appearance = person.portrait.appearance.attractiveness;
        person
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

    pub fn studio_validate(
        &self,
        mut people: Vec<Founder>,
        revision: &str,
        scenario: Scenario,
    ) -> Result<()> {
        self.validate_roster(&people, revision, false)?;
        scenario.events(self, &mut people)?;
        Ok(())
    }

    fn validate_roster(&self, people: &[Founder], revision: &str, admit: bool) -> Result<()> {
        ensure!(
            revision == format!("{:016x}", self.world.digest())
                && if admit {
                    !self.studio_open()
                } else {
                    self.studio_open()
                },
            "Мир изменился. Обновите страницу"
        );
        let limit = if admit { MAX_ADMISSIONS } else { MAX_FOUNDERS };
        ensure!(
            (1..=limit).contains(&people.len()),
            "Нужны 1–{limit} жителей"
        );
        let mut ids = BTreeSet::new();
        let districts = self.studio_districts();
        for p in people {
            p.validate_in(self, &districts)?;
            ensure!(
                ids.insert(p.id) && (!admit || !self.world.residents.contains_key(&p.id)),
                "Повтор номера жителя"
            );
        }
        Ok(())
    }

    /// Adds confirmed fictional residents to a running save without replacing its history.
    pub fn admit_founders(&mut self, people: Vec<Founder>, revision: &str) -> Result<()> {
        self.validate_roster(&people, revision, true)?;
        let t = self.world.now;
        let events: Vec<_> = people
            .into_iter()
            .flat_map(|p| {
                [
                    p.birth(t, None),
                    Event::Portrait {
                        id: p.id,
                        portrait: p.portrait,
                        initial_skill: Some(p.skill),
                    },
                ]
            })
            .collect();
        self.store.begin()?;
        let result = (|| -> Result<()> {
            for event in &events {
                self.store.append(t, event)?;
            }
            self.store.commit()
        })();
        if let Err(e) = result {
            let _ = self.store.rollback();
            return Err(e);
        }
        for event in &events {
            self.world.apply(t, event);
        }
        self.schedule_new_teens(t);
        Ok(())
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
        self.validate_roster(&people, revision, false)?;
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
