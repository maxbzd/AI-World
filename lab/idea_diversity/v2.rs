//! Повторная проверка: равновесие механизмов, видимый опыт, защита авторской ссылки.
use super::*;
use serde::Serialize;

#[derive(Copy, Clone, Debug, PartialEq, Eq, PartialOrd, Ord)]
enum Broad {
    Information,
    Coordination,
    Probe,
    Redesign,
}

fn broad(family: &str) -> Broad {
    match family {
        "Signal" | "Map" | "Archive" => Broad::Information,
        "Match" | "Pool" | "Relay" | "Schedule" | "Contract" => Broad::Coordination,
        "Model" | "Trial" | "Train" => Broad::Probe,
        "Fit" | "Process" => Broad::Redesign,
        _ => panic!("Неизвестная семья способа: {family}"),
    }
}

pub(super) struct Policy {
    refinements: BTreeMap<&'static str, (&'static str, &'static str)>,
}

impl Policy {
    pub(super) fn load(lib: &Library) -> Result<Self> {
        let mut refinements = BTreeMap::new();
        for line in include_str!("refinements.txt")
            .lines()
            .filter(|s| !s.trim().is_empty() && !s.starts_with('#'))
        {
            let mut cols = line.split('|');
            let (Some(title), Some(step), Some(stop), None) =
                (cols.next(), cols.next(), cols.next(), cols.next())
            else {
                anyhow::bail!("Неверное уточнение: {line}");
            };
            ensure!(
                !title.trim().is_empty()
                    && !step.trim().is_empty()
                    && !stop.trim().is_empty()
                    && !step.contains(". ")
                    && refinements.insert(title, (step, stop)).is_none()
            );
        }
        for title in refinements.keys() {
            ensure!(
                lib.city
                    .values()
                    .chain(lib.common.values())
                    .flatten()
                    .filter(|m| m.title == *title)
                    .count()
                    == 1,
                "Уточнение к неизвестному или неоднозначному способу: {title}"
            );
        }
        Ok(Self { refinements })
    }

    fn text(&self, m: &Method) -> (&str, &str) {
        self.refinements
            .get(m.title)
            .copied()
            .unwrap_or((m.step, m.stop))
    }

    fn describe(&self, m: &Method, track: Track, constraints: &str) -> String {
        let (step, stop) = self.text(m);
        let frame = match track {
            Track::Research => "Пилот и контроль.",
            Track::Civic => "Малый пилот: до/после.",
            Track::Venture => "Опыт и обычный порядок.",
            Track::Art => "Показ с пробой и замером.",
        };
        let method = format!("{step}. {frame} Стоп: {stop}.");
        if constraints.is_empty() {
            method
        } else {
            format!("{method} {constraints}")
        }
    }

    fn options<'a>(
        &self,
        lib: &'a Library,
        s: &Situation<'_>,
        personal: bool,
    ) -> Result<Vec<Choice<'a>>, &'static str> {
        let v = s.view;
        if v.age < 18
            || v.date != s.at.date_string()
            || !v.energy.is_finite()
            || v.energy < 13.
            || !v.skill.is_finite()
        {
            return Err("нет готовности");
        }
        let reserve = match s.track {
            Track::Venture => 80.,
            Track::Research => 120.,
            Track::Art => 20.,
            Track::Civic => 0.,
        };
        if !v.cash_uah.is_finite() || v.cash_uah < reserve {
            return Err("нет резерва");
        }
        let (pool, constraints) = lib.visible(v, s.at, s.need).ok_or("нет видимой задачи")?;
        let visible = v
            .initiatives
            .iter()
            .filter(|c| c.created <= c.updated && c.updated <= s.at)
            .collect::<Vec<_>>();
        let mut choices = Vec::with_capacity(pool.len());
        let mut by_group = BTreeMap::<Broad, usize>::new();
        let mut oversized = false;
        'variants: for m in pool {
            let (step, _) = self.text(m);
            // Сверяем полное вмешательство, не префикс похожей формулировки.
            for c in &visible {
                let previous = c.method.split_once(". ").map_or(c.method.as_str(), |p| p.0);
                if c.need == s.need && (previous == step || previous == m.step) {
                    continue 'variants;
                }
                // Судья также запрещает прежнее название у того же автора,
                // даже если у видимой карточки другой способ.
                if c.owner == v.id && norm(&c.title) == norm(m.title) {
                    continue 'variants;
                }
            }
            let method = self.describe(m, s.track, constraints);
            if method.chars().count() > 240 {
                oversized = true;
                continue;
            }
            let learned = visible
                .iter()
                .find(|c| {
                    c.stage == Stage::Published
                        && c.field == m.field
                        && (c.owner == v.id || c.partner == Some(v.id) || v.sources.contains(&c.id))
                })
                .map(|c| c.id);
            // Не приписывать общую ловкость конкретной практике. Уровень
            // предмета уже включает базовое умение, поэтому берём прирост.
            let practice = s
                .practice
                .get(m.field)
                .copied()
                .filter(|x| x.is_finite())
                .map_or(0., |x| (x - v.skill).clamp(0., 100.));
            let profession = v
                .job
                .as_deref()
                .is_some_and(|j| life::profession_field(j) == m.field);
            let evidence = Evidence {
                profession,
                practice,
                learned,
            };
            let w = if personal {
                1. + if profession { 0.8 } else { 0. }
                    + f64::from(practice).min(25.) / 25.
                    + if learned.is_some() { 0.8 } else { 0. }
            } else {
                1.
            };
            let category = broad(m.family);
            *by_group.entry(category).or_default() += 1;
            choices.push(Choice {
                method,
                m,
                category,
                w,
                evidence,
            });
        }
        if choices.is_empty() {
            return Err(if oversized {
                "условия не помещаются"
            } else {
                "варианты уже видны"
            });
        }
        // Масса семьи не увеличивается просто от добавления ещё одного её
        // шаблона. Слабый приоритет некоординационных путей — поправка на
        // концентрацию V1; тестируется на ранее не использованных мирах.
        for c in &mut choices {
            let mass = if c.category == Broad::Coordination {
                0.65
            } else {
                1.
            };
            c.w *= mass / by_group[&c.category] as f64;
        }
        Ok(choices)
    }

    pub(super) fn suggest(
        &self,
        lib: &Library,
        s: &Situation<'_>,
        rng: &mut Rng,
        personal: bool,
    ) -> Result<(Action, Evidence), &'static str> {
        let mut choices = self.options(lib, s, personal)?;
        let weights = choices.iter().map(|c| c.w).collect::<Vec<_>>();
        let chosen = choices.swap_remove(rng.weighted(&weights));
        Ok((
            Action::Propose {
                title: chosen.m.title.into(),
                need: s.need.into(),
                method: chosen.method,
                field: chosen.m.field.into(),
                track: s.track,
                parent: None,
                invite: s.invite,
            },
            chosen.evidence,
        ))
    }

    pub(super) fn outcome(
        &self,
        lib: &Library,
        s: &Situation<'_>,
        seed: u64,
        old: &Action,
        error_a: Option<&str>,
        w: &World,
        personal: bool,
    ) -> Result<Value> {
        // Это защитная политика интеграции, не подача текста A генератору.
        if let Action::Propose {
            parent: Some(_), ..
        } = old
        {
            return Ok(
                json!({"mode":"protected","action":old,"error":error_a,"pass":null,"evidence":null}),
            );
        }
        let mut rng = Rng::keyed(
            seed,
            &[s.view.id.into(), s.at.0 as u64, fnv1a(s.need.as_bytes())],
        );
        match self.suggest(lib, s, &mut rng, personal) {
            Ok((action, evidence)) => {
                let error = judge(w, s.view.id, s.at, &action)?;
                Ok(
                    json!({"mode":"candidate","action":action,"error":error,"pass":null,"evidence":evidence}),
                )
            }
            Err(reason) => Ok(
                json!({"mode":"abstain","action":null,"error":null,"pass":reason,"evidence":null}),
            ),
        }
    }
}

#[derive(Debug)]
struct Choice<'a> {
    method: String,
    m: &'a Method,
    category: Broad,
    w: f64,
    evidence: Evidence,
}

#[derive(Clone, Copy, Debug, PartialEq, Serialize)]
pub(super) struct Evidence {
    profession: bool,
    practice: f32,
    learned: Option<u32>,
}

fn norm(s: &str) -> String {
    s.chars()
        .filter(|c| c.is_alphanumeric())
        .flat_map(char::to_lowercase)
        .collect()
}

#[cfg(test)]
#[path = "tests_v2.rs"]
mod tests;
