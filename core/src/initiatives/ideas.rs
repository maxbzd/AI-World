//! Offline hypotheses, not measured city facts. A motif can travel between
//! problems. Each use has its own concrete intervention and outcome measure.
use super::{Action, Card, Stage, Track, life};
use crate::{mind::ResidentView, rng::Rng};

#[path = "workshop.rs"]
pub mod workshop;

#[derive(Clone, Copy, PartialEq)]
enum Motif {
    Map,
    Pool,
    Match,
    Relay,
    Model,
    Signal,
    Trial,
    Archive,
}
use Motif::*;

impl Motif {
    fn label(self) -> &'static str {
        match self {
            Map => "карта",
            Pool => "общий запас",
            Match => "подбор пар",
            Relay => "эстафета",
            Model => "модель",
            Signal => "сигнал",
            Trial => "проба",
            Archive => "архив",
        }
    }
}

struct Problem {
    name: &'static str,
    need: &'static str,
    measure: &'static str,
    skills: [&'static str; 2],
    approaches: [(Motif, &'static str); 3],
}

const PROBLEMS: &[Problem] = &[
    Problem {
        name: "Ночная смена",
        need: "Сменная работа мешает закончить курс",
        measure: "долю законченных курсов",
        skills: ["teaching", "hospitality"],
        approaches: [
            (Relay, "Передавать задание от утренней группы вечерней"),
            (Match, "Соединять учеников с наставниками по свободным часам"),
            (Archive, "Собрать разборы пропущенных занятий по темам"),
        ],
    },
    Problem {
        name: "Соседний язык",
        need: "После переезда трудно объясняться в магазинах",
        measure: "долю покупок без помощи переводчика",
        skills: ["language", "retail"],
        approaches: [
            (Trial, "Разыгрывать короткие сценки у учебной кассы"),
            (Match, "Искать напарника для взаимной языковой практики"),
            (Archive, "Собрать аудиословарь по отделам магазина"),
        ],
    },
    Problem {
        name: "Первый заказ",
        need: "Мастерам без отзывов трудно получить первый заказ",
        measure: "срок до первого заказа",
        skills: ["marketing", "sales"],
        approaches: [
            (Trial, "Показать анонимные образцы работ до выбора мастера"),
            (Relay, "Передавать небольшие заказы от занятых мастеров новичкам"),
            (Match, "Сводить начинающих мастеров с заказчиками по сложности задачи"),
        ],
    },
    Problem {
        name: "Память улиц",
        need: "Истории о снесённых домах исчезают вместе с ними",
        measure: "число историй с двумя независимыми источниками",
        skills: ["journalism", "writing"],
        approaches: [
            (Map, "Наложить воспоминания соседей на старые планы улиц"),
            (Archive, "Собрать открытый альбом с комментариями очевидцев"),
            (Relay, "Передавать рассказ следующему поколению для сверки деталей"),
        ],
    },
    Problem {
        name: "Пересадка",
        need: "Пассажиры теряют время на несогласованных пересадках",
        measure: "минуты ожидания на пересадке",
        skills: ["driving", "transport"],
        approaches: [
            (Model, "Смоделировать сдвиг рейсов на несколько минут"),
            (Map, "Отметить короткие переходы между остановками"),
            (Signal, "Предупреждать о риске пропустить следующий рейс"),
        ],
    },
    Problem {
        name: "Один на двор",
        need: "Редко нужные инструменты дорого покупать в одиночку",
        measure: "расходы на инструмент за год",
        skills: ["construction", "craft"],
        approaches: [
            (Pool, "Собрать библиотеку инструментов с залогом"),
            (Map, "Отметить точки проката в пешей доступности"),
            (Match, "Сводить владельцев и соседей по сроку аренды"),
        ],
    },
    Problem {
        name: "Вторая жизнь",
        need: "Из-за одной сломанной детали выбрасывают целую вещь",
        measure: "долю вещей, вернувшихся в работу",
        skills: ["mechanics", "repair"],
        approaches: [
            (Pool, "Собрать обменный фонд совместимых деталей"),
            (Archive, "Составить каталог заменяемых частей старых моделей"),
            (Model, "Сделать виртуальную примерку деталей по размерам"),
        ],
    },
    Problem {
        name: "Тихий час",
        need: "Для сосредоточенной работы трудно найти тихое место",
        measure: "минуты работы без отвлечений",
        skills: ["coding", "focus"],
        approaches: [
            (Map, "Отметить тихие места с разбивкой по часам"),
            (Signal, "Показывать шумность читального зала у входа"),
            (Trial, "Испытать складные перегородки в общей комнате"),
        ],
    },
    Problem {
        name: "Свободная сцена",
        need: "Молодым группам не хватает помещений для репетиций",
        measure: "часы репетиций на группу",
        skills: ["music", "acting"],
        approaches: [
            (Pool, "Объединить свободные часы школьных и клубных залов"),
            (Signal, "Оповещать о внезапно освободившейся студии"),
            (Match, "Подбирать зал по составу группы и акустике"),
        ],
    },
    Problem {
        name: "Последняя порция",
        need: "К вечеру в кафе остаётся непроданная еда",
        measure: "массу списаний на сто порций",
        skills: ["cooking", "procurement"],
        approaches: [
            (Model, "Оценивать спрос по времени и погоде"),
            (Signal, "Объявлять об остатках перед закрытием"),
            (Trial, "Проверить готовку меньшими партиями в тихие часы"),
        ],
    },
    Problem {
        name: "Тёплый дом",
        need: "В одних комнатах жарко, пока другие остывают",
        measure: "разброс температур между комнатами",
        skills: ["engineering", "architecture"],
        approaches: [
            (Map, "Рисовать тепловую карту этажа по замерам жильцов"),
            (Model, "Сравнить распределение тепла в цифровом макете дома"),
            (Signal, "Отмечать перепады температуры на общем табло"),
        ],
    },
    Problem {
        name: "Без ступеней",
        need: "Часть пеших маршрутов непроходима с коляской",
        measure: "долю маршрутов без вынужденного обхода",
        skills: ["navigation", "design"],
        approaches: [
            (Map, "Нанести доступные входы и съезды на план квартала"),
            (Relay, "Проверять длинный путь по участкам силами соседей"),
            (Signal, "Сообщать о временно перекрытых пандусах"),
        ],
    },
    Problem {
        name: "Неровный месяц",
        need: "Нерегулярные выплаты мешают планировать расходы",
        measure: "число дней с нехваткой средств",
        skills: ["accounting", "finance"],
        approaches: [
            (Model, "Проигрывать задержку оплаты в календаре расходов"),
            (Signal, "Подсвечивать дни пересечения крупных платежей"),
            (Trial, "Сравнить недельный и месячный лимиты трат"),
        ],
    },
    Problem {
        name: "Первые недели",
        need: "Новичкам долго ждать ответов на рабочие вопросы",
        measure: "время до первого полезного ответа",
        skills: ["management", "mentoring"],
        approaches: [
            (Archive, "Собрать ответы по типам рабочих задач"),
            (Relay, "Передавать открытые вопросы между сменами наставников"),
            (Match, "Направлять вопрос свободному коллеге с нужным опытом"),
        ],
    },
    Problem {
        name: "Круг общения",
        need: "Людям без компании трудно решиться на первую встречу",
        measure: "долю участников, вернувшихся на вторую встречу",
        skills: ["teamwork", "networking"],
        approaches: [
            (Match, "Знакомить участников по редким общим интересам"),
            (Trial, "Начинать встречи с короткого совместного дела"),
            (Relay, "Предлагать вчерашнему новичку встретить следующего"),
        ],
    },
    Problem {
        name: "Свободное окно",
        need: "После отмены записи люди продолжают ждать в очереди",
        measure: "дни ожидания свободной записи",
        skills: ["medicine", "service"],
        approaches: [
            (Signal, "Предлагать освободившееся время очереди по порядку"),
            (Match, "Сопоставлять свободный час с удобным временем посетителя"),
            (Model, "Оценить длину очереди при разных интервалах записи"),
        ],
    },
    Problem {
        name: "Дождевая пауза",
        need: "В жару дворовым садам не хватает воды",
        measure: "расход водопроводной воды на грядку",
        skills: ["gardening", "agriculture"],
        approaches: [
            (Pool, "Объединить запасы дождевой воды соседних садов"),
            (Model, "Рассчитать график полива по тени и осадкам"),
            (Trial, "Сравнить укрытия почвы на соседних грядках"),
        ],
    },
    Problem {
        name: "Город на слух",
        need: "На выставках без описаний теряются детали экспонатов",
        measure: "число деталей, которые запомнили посетители",
        skills: ["story", "photo"],
        approaches: [
            (Archive, "Собрать звуковые портреты предметов"),
            (Relay, "Дополнять описание каждой следующей группой посетителей"),
            (Trial, "Сравнить рассказы от лица автора и самого предмета"),
        ],
    },
    Problem {
        name: "Обратный рейс",
        need: "Машины возвращаются после доставки пустыми",
        measure: "долю пробега без груза",
        skills: ["logistics", "operations"],
        approaches: [
            (Match, "Подбирать обратный заказ рядом с точкой разгрузки"),
            (Pool, "Собирать малые заказы нескольких магазинов в один рейс"),
            (Map, "Нанести места обратной загрузки на карту маршрутов"),
        ],
    },
    Problem {
        name: "Читаемый договор",
        need: "В длинных договорах легко пропустить важные сроки",
        measure: "число пропущенных сроков на договор",
        skills: ["law", "contracts"],
        approaches: [
            (Signal, "Помечать сроки на полях документа"),
            (Trial, "Сравнить обычный текст с календарём обязательств"),
            (Archive, "Собрать примеры неоднозначных формулировок о сроках"),
        ],
    },
];

impl Problem {
    fn weight(&self, v: &ResidentView) -> f64 {
        let job = life::profession_field(v.job.as_deref().unwrap_or(""));
        let personal = match self.skills[0] {
            "language" => v.languages.len() > 1 || v.move_plan.is_some(),
            "marketing" => v.job.is_none(),
            "accounting" => v.cash_uah < 1500.,
            "management" => v.my_business.as_ref().is_some_and(|b| b.employees > 0),
            "music" | "story" => !v.works.is_empty(),
            "teamwork" => !v.people.iter().any(|p| p.closeness >= 0.25),
            "navigation" => !v.family.is_empty(),
            "logistics" => v.my_business.is_some(),
            _ => false,
        };
        let known = v.initiatives.iter().any(|c| c.stage == Stage::Published
            && (c.team(v.id) || v.sources.contains(&c.id)) && self.skills.contains(&c.field.as_str()));
        let fit = (if self.skills.contains(&job) { 6. } else { 0. })
            + (if personal { 4. } else { 0. }) + (if known { 2. } else { 0. });
        let mut w = 1. + fit * (1. - 0.65 * v.traits.openness as f64);
        for c in v.initiatives.iter().filter(|c| c.need == self.need) {
            w *= if c.team(v.id) { 0.2 } else { 0.45 };
        }
        w
    }

    fn method(&self, action: &str, track: Track) -> String {
        let measure = self.measure;
        match track {
            Track::Research => format!("{action}. Сравнить {measure} в пробной и контрольной группах."),
            Track::Venture => format!("{action}. Предложить платную пробу. Сопоставить {measure} до и после неё и спросить о повторном заказе."),
            Track::Civic => format!("{action}. Вместе с соседями проверить {measure} до и после запуска."),
            Track::Art => format!("{action}. Превратить опыт участников в интерактивную выставку. Предложить зрителям угадать {measure} до показа данных."),
        }
    }
}

// Recognise only a known intervention, not a title, field or random past use.
// An arbitrary LLM proposal remains usable in-world without inventing a link.
fn origin(c: &Card) -> Option<Motif> {
    let problem = PROBLEMS.iter().find(|p| p.need == c.need)?;
    problem.approaches.iter().find_map(|&(motif, step)| {
        (problem.method(step, c.track) == c.method).then_some(motif)
    })
}

pub(super) fn choose(v: &ResidentView, rng: &mut Rng, track: Track) -> Action {
    let sources: Vec<_> = v.initiatives.iter()
        .filter(|c| c.stage == Stage::Published && (v.sources.contains(&c.id) || c.team(v.id)))
        .filter_map(|c| origin(c).map(|m| (c, m)))
        .collect();
    let source = if !sources.is_empty() && rng.chance(0.35 + 0.3 * v.traits.openness as f64) {
        Some(*rng.pick(&sources))
    } else {
        None
    };
    // Transfer a known principle to a different need, or try an alternative
    // for the original need. Never claim credit for an unrelated source.
    let transfer = rng.chance(0.4 + 0.45 * v.traits.openness as f64);
    let mut candidates = Vec::new();
    let mut weights = Vec::new();
    for problem in PROBLEMS {
        let base = problem.weight(v);
        for (motif, step) in problem.approaches {
            if v.initiatives.iter().any(|c| c.need == problem.need && c.method.starts_with(step)) {
                continue;
            }
            let parent = source.and_then(|(c, old)| {
                let compatible = if transfer {
                    c.need != problem.need && motif == old
                } else {
                    c.need == problem.need && motif != old
                };
                compatible.then_some(c.id)
            });
            candidates.push((problem, motif, step, parent));
            weights.push(base);
        }
    }
    // A weekly view has at most eight cards, far below the catalogue size.
    // Defend against externally constructed views that exhaust all options.
    if candidates.is_empty() {
        let p = rng.pick(PROBLEMS);
        let (motif, step) = *rng.pick(&p.approaches);
        candidates.push((p, motif, step, None));
        weights.push(1.);
    }
    if candidates.iter().any(|x| x.3.is_some()) {
        for (x, weight) in candidates.iter().zip(&mut weights) {
            if x.3.is_none() {
                *weight = 0.;
            }
        }
    }
    let (problem, motif, step, parent) = candidates[rng.weighted(&weights)];
    let field = match track {
        Track::Research if rng.chance(0.45) => "statistics",
        Track::Art if rng.chance(0.45) => "design",
        _ => *rng.pick(&problem.skills),
    };
    let invite = if rng.chance(0.16 + 0.48 * v.traits.extraversion as f64) {
        v.people.iter().filter(|p| {
            p.id != v.id && p.age >= 18 && p.closeness >= 0.
                && (p.closeness >= 0.10 || v.threads.iter().any(|t| t.with_id == p.id))
        }).max_by_key(|p| {
            let related = p.job.as_deref().is_some_and(|j| life::profession_field(j) == field);
            (p.closeness * 100.) as i32 + if related { 30 } else { 0 }
        }).map(|p| p.id)
    } else {
        None
    };
    Action::Propose {
        title: format!("{} · {}", problem.name, motif.label()),
        need: problem.need.into(),
        method: problem.method(step, track),
        field: field.into(),
        track,
        parent,
        invite,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{mind::sample_view, time::SimTime};
    use std::collections::BTreeSet;

    #[test]
    fn every_approach_has_a_skill_and_a_specific_measure() {
        let mut titles = BTreeSet::new();
        let mut measures = BTreeSet::new();
        for p in PROBLEMS {
            assert!(measures.insert(p.measure));
            assert!(p.need.chars().count() <= 180);
            for key in p.skills {
                assert!(life::SUBJECTS.iter().any(|s| s.0 == key));
            }
            for (motif, step) in p.approaches {
                let title = format!("{} · {}", p.name, motif.label());
                assert!(title.chars().count() <= 64 && titles.insert(title));
                for track in [Track::Venture, Track::Civic, Track::Research, Track::Art] {
                    let method = p.method(step, track);
                    assert!(method.chars().count() <= 240 && method.contains(p.measure));
                }
            }
        }
    }

    fn example() -> Card {
        let p = &PROBLEMS[0];
        let (motif, step) = p.approaches[0];
        let t = SimTime::from_ymd(2019, 1, 1);
        Card {
            id: 31, owner: 7, partner: None, invite: None,
            title: format!("{} · {}", p.name, motif.label()),
            need: p.need.into(), method: p.method(step, Track::Civic),
            field: p.skills[0].into(), track: Track::Civic, parent: None,
            stage: Stage::Published, created: t, updated: t, attempts: 3,
            fee_uah: 0, users: 0, owner_work: true, partner_work: false,
        }
    }

    #[test]
    fn transfer_requires_experience_and_reuses_an_actual_principle() {
        let mut v = sample_view();
        v.initiatives.push(example());
        for seed in 0..100 {
            let action = choose(&v, &mut Rng::keyed(seed, &[]), Track::Research);
            assert!(matches!(action, Action::Propose { parent: None, .. }));
        }
        v.sources.push(31);
        let mut transfer = 0;
        let mut alternative = 0;
        let mut independent = 0;
        for seed in 0..256 {
            let action = choose(&v, &mut Rng::keyed(seed, &[]), Track::Research);
            let Action::Propose { parent, need, title, method, .. } = action else { panic!() };
            let src = &v.initiatives[0];
            assert_ne!(title, src.title);
            if parent.is_none() {
                independent += 1;
                continue;
            }
            assert_eq!(parent, Some(src.id));
            let test = Card { need, method, track: Track::Research, ..src.clone() };
            let motif = origin(&test).unwrap();
            if src.need == test.need {
                assert!(motif != Relay);
                alternative += 1;
            } else {
                assert!(motif == Relay);
                transfer += 1;
            }
        }
        assert!(transfer > 0 && alternative > 0 && independent > 0);
        v.initiatives[0].method = "Совсем другая работа".into();
        for seed in 0..64 {
            assert!(matches!(choose(&v, &mut Rng::keyed(seed, &[]), Track::Civic),
                Action::Propose { parent: None, .. }));
        }
    }

    #[test]
    fn planning_memory_is_private_bounded_and_time_filtered() {
        use crate::initiatives::{Record, Registry};
        let mut v = sample_view();
        let mut book = Registry::default();
        let now = SimTime::from_ymd(2019, 3, 12);
        for id in 1..=5 {
            let owner = if id == 4 { 7 } else { v.id };
            let updated = if id == 5 { now.plus_days(1) } else { now };
            let card = Card { id, owner, updated, stage: Stage::Stopped, ..example() };
            book.apply(owner, updated, &Record::Save { card, step: None });
        }
        assert!(book.view(v.id, now).is_empty());
        book.recall_work(&mut v, now);
        assert_eq!(v.initiatives.iter().map(|c| c.id).collect::<Vec<_>>(), vec![3, 2]);
        for seed in 0..64 {
            let action = choose(&v, &mut Rng::keyed(seed, &[]), Track::Civic);
            let Action::Propose { title, parent, .. } = action else { panic!() };
            assert_ne!(title, example().title);
            assert_eq!(parent, None);
        }
    }

    #[test]
    fn profession_and_budget_change_relevance_without_locking_a_role() {
        let mut v = sample_view();
        let teacher = PROBLEMS[0].weight(&v);
        let budget = PROBLEMS[12].weight(&v);
        v.job = Some("driver".into());
        v.cash_uah = 300.;
        assert!(PROBLEMS[0].weight(&v) < teacher);
        assert!(PROBLEMS[12].weight(&v) > budget);
        assert!(PROBLEMS.iter().all(|p| p.weight(&v) > 0.));
    }
}
