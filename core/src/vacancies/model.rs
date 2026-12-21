//! Local, deterministic vacancies. The board keeps references to the real R6 employers;
//! it never credits money or keeps a second payroll or personnel roster.
use crate::{time::SimTime, world::World};
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap as Map, BTreeSet as Set};
#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Site {
    LinkedIn,
    Indeed,
}
#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Mode {
    Onsite,
    Remote,
}
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Terms {
    pub site: Site,
    pub company: u32,
    pub title: String,
    pub duties: String,
    pub mode: Mode,
    pub city: String,
    pub wage_minor: i64,
}
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(tag = "type", rename_all = "snake_case", deny_unknown_fields)]
pub enum Op {
    Resume {
        summary: String,
        #[serde(default)]
        automatic: bool,
    },
    Post {
        terms: Terms,
    },
    Withdraw {
        vacancy: i64,
    },
    Apply {
        vacancy: i64,
    },
    Interview {
        application: i64,
    },
    Offer {
        application: i64,
    },
    Decline {
        application: i64,
    },
    Reject {
        application: i64,
    },
    Sign {
        application: i64,
    },
}
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub scope: String,
    pub revision: i64,
    pub id: String,
    pub actor: u32,
    pub op: Op,
}
#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Stage {
    Applied,
    Interviewed,
    Offered,
    Declined,
    Rejected,
    Withdrawn,
    Signed,
    Lapsed,
}
impl Stage {
    pub fn pending(self) -> bool {
        matches!(self, Self::Applied | Self::Interviewed | Self::Offered)
    }
}
#[derive(Clone, Debug, Serialize)]
pub struct Vacancy {
    pub id: i64,
    pub owner: u32,
    pub terms: Terms,
    pub open: bool,
}
#[derive(Clone, Debug, Serialize)]
pub struct Application {
    pub id: i64,
    pub vacancy: i64,
    pub candidate: u32,
    pub cv: String,
    pub stage: Stage,
    pub interview_until: Option<SimTime>,
}
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Hire {
    pub candidate: u32,
    pub company: u32,
    pub previous: Option<u32>,
    pub wage_minor: i64,
}
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub version: u8,
    pub req: Request,
    pub hire: Option<Hire>,
}
#[derive(Clone, Debug, Default)]
pub struct Board {
    pub resumes: Map<u32, (String, bool)>,
    pub jobs: Map<i64, Vacancy>,
    pub apps: Map<i64, Application>,
    pub seen: Map<(String, String), i64>,
    pub signed: Set<u32>,
    pub paid: Map<u32, (i32, u32)>,
    pub last_seq: i64,
    pub busy: Map<u32, SimTime>,
}
fn clean_text(s: &str, n: usize, multiline: bool) -> bool {
    !s.trim().is_empty()
        && s == s.trim()
        && s.chars().count() <= n
        && s.chars()
            .all(|c| !c.is_control() || (multiline && c == '\n'))
}
fn clean(s: &str, n: usize) -> bool {
    clean_text(s, n, false)
}
pub fn validate(w: &World, t: SimTime, seq: i64, r: &Request) -> Result<Option<Hire>> {
    let b = &w.vacancies;
    ensure!(
        r.revision.checked_add(1) == Some(seq) && seq > 0,
        "устаревшая ревизия"
    );
    ensure!(
        r.scope.len() == 49
            && r.scope.as_bytes()[32] == b'.'
            && r.scope
                .bytes()
                .enumerate()
                .all(|(i, x)| i == 32 || x.is_ascii_hexdigit()),
        "неверная область мира"
    );
    ensure!(
        (1..=80).contains(&r.id.len())
            && r.id
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'.' | b'_' | b'-')),
        "неверный ключ запроса"
    );
    ensure!(
        !b.seen.contains_key(&(r.scope.clone(), r.id.clone())),
        "повторная квитанция"
    );
    let p = w
        .residents
        .get(&r.actor)
        .filter(|p| p.alive && !p.real && p.age(t) >= 18)
        .context("доступно только совершеннолетним вымышленным жителям")?;
    if matches!(
        r.op,
        Op::Post { .. }
            | Op::Apply { .. }
            | Op::Interview { .. }
            | Op::Offer { .. }
            | Op::Sign { .. }
    ) {
        ensure!(
            crate::life::available(p, t),
            "житель сейчас недоступен для работы"
        );
    }
    let job = |id: &i64| b.jobs.get(id).context("вакансия не найдена");
    let owner = |j: &Vacancy| -> Result<()> {
        ensure!(
            j.owner == r.actor
                && w.businesses
                    .get(&j.terms.company)
                    .is_some_and(|x| x.open && x.owner == r.actor),
            "нет полномочий компании"
        );
        Ok(())
    };
    let viable = |j: &Vacancy, candidate: u32| -> Result<()> {
        let x = w
            .businesses
            .get(&j.terms.company)
            .filter(|x| x.open)
            .context("предприятие закрыто")?;
        let c = w
            .residents
            .get(&candidate)
            .filter(|c| !c.real && c.age(t) >= 18 && crate::life::available(c, t))
            .context("кандидат недоступен")?;
        ensure!(
            candidate != x.owner && c.employer != Some(x.id),
            "уже работает в этой компании"
        );
        ensure!(
            j.terms.mode == Mode::Remote || j.terms.city == c.city,
            "для очной работы требуется город вакансии"
        );
        ensure!(
            j.open && x.employees.len() < (x.target_staff as usize).saturating_mul(2),
            "вакансия закрыта или штат заполнен"
        );
        Ok(())
    };
    match &r.op {
        Op::Resume { summary, .. } => ensure!(
            clean_text(summary, 500, true),
            "резюме должно содержать 1–500 символов"
        ),
        Op::Post { terms: s } => {
            let x = w
                .businesses
                .get(&s.company)
                .filter(|x| x.open && x.owner == p.id)
                .context("нет открытой компании этого владельца")?;
            ensure!(
                clean(&s.title, 90) && clean_text(&s.duties, 350, true) && s.city == x.city,
                "проверьте город, название и обязанности"
            );
            ensure!(
                (10_000..=100_000_000).contains(&s.wage_minor) && s.wage_minor <= x.cash_minor / 3,
                "проверьте ставку и резерв трёх окладов"
            );
            ensure!(
                b.jobs
                    .values()
                    .filter(|j| j.open && j.terms.company == x.id)
                    .count()
                    < 16,
                "слишком много открытых вакансий"
            );
        }
        Op::Withdraw { vacancy } => {
            let j = job(vacancy)?;
            owner(j)?;
            ensure!(j.open, "вакансия закрыта");
        }
        Op::Apply { vacancy } => {
            let j = job(vacancy)?;
            viable(j, p.id)?;
            ensure!(b.resumes.contains_key(&p.id), "сначала создайте резюме");
            ensure!(
                !b.apps
                    .values()
                    .any(|a| a.vacancy == *vacancy && a.candidate == p.id),
                "отклик уже существует"
            );
        }
        Op::Interview { application }
        | Op::Offer { application }
        | Op::Decline { application }
        | Op::Reject { application }
        | Op::Sign { application } => {
            let a = b.apps.get(application).context("отклик недоступен")?;
            let j = job(&a.vacancy)?;
            ensure!(j.open && a.stage.pending(), "отклик уже закрыт");
            match r.op {
                Op::Decline { .. } => ensure!(r.actor == a.candidate, "чужой отклик"),
                Op::Reject { .. } => owner(j)?,
                Op::Interview { .. } => {
                    owner(j)?;
                    viable(j, a.candidate)?;
                    ensure!(a.stage == Stage::Applied, "ожидается новый отклик");
                    ensure!(
                        [r.actor, a.candidate]
                            .iter()
                            .all(|who| b.busy.get(who).is_none_or(|end| *end <= t)),
                        "у участника уже назначена встреча"
                    );
                }
                Op::Offer { .. } => {
                    owner(j)?;
                    viable(j, a.candidate)?;
                    ensure!(
                        a.stage == Stage::Interviewed
                            && a.interview_until.is_some_and(|end| end <= t),
                        "сначала завершите 45-минутное собеседование"
                    );
                    ensure!(
                        w.businesses[&j.terms.company].cash_minor / 3 >= j.terms.wage_minor,
                        "компания не может оплатить договор"
                    );
                }
                Op::Sign { .. } => {
                    ensure!(
                        r.actor == a.candidate && a.stage == Stage::Offered,
                        "нет адресного оффера"
                    );
                    viable(j, p.id)?;
                    ensure!(
                        w.businesses[&j.terms.company].cash_minor / 3 >= j.terms.wage_minor,
                        "компания больше не может оплатить договор"
                    );
                    return Ok(Some(Hire {
                        candidate: p.id,
                        company: j.terms.company,
                        previous: p.employer,
                        wage_minor: j.terms.wage_minor,
                    }));
                }
                _ => unreachable!(),
            }
        }
    }
    Ok(None)
}
impl Board {
    pub(crate) fn apply(&mut self, seq: i64, t: SimTime, r: &Record) {
        let req = &r.req;
        self.seen.insert((req.scope.clone(), req.id.clone()), seq);
        self.last_seq = seq;
        match &req.op {
            Op::Resume { summary, automatic } => {
                self.resumes
                    .insert(req.actor, (summary.clone(), *automatic));
            }
            Op::Post { terms } => {
                self.jobs.insert(
                    seq,
                    Vacancy {
                        id: seq,
                        owner: req.actor,
                        terms: terms.clone(),
                        open: true,
                    },
                );
            }
            Op::Apply { vacancy } => {
                if let Some((cv, _)) = self.resumes.get(&req.actor) {
                    self.apps.insert(
                        seq,
                        Application {
                            id: seq,
                            vacancy: *vacancy,
                            candidate: req.actor,
                            cv: cv.clone(),
                            stage: Stage::Applied,
                            interview_until: None,
                        },
                    );
                }
            }
            Op::Withdraw { vacancy } => {
                if let Some(j) = self.jobs.get_mut(vacancy) {
                    j.open = false;
                }
                for a in self
                    .apps
                    .values_mut()
                    .filter(|a| a.vacancy == *vacancy && a.stage.pending())
                {
                    a.stage = Stage::Withdrawn;
                }
            }
            Op::Sign { application } => {
                if let Some(a) = self.apps.get_mut(application) {
                    a.stage = Stage::Signed;
                    let (v, p) = (a.vacancy, a.candidate);
                    self.signed.insert(p);
                    if let Some(j) = self.jobs.get_mut(&v) {
                        j.open = false;
                    }
                    for other in self
                        .apps
                        .values_mut()
                        .filter(|x| x.stage.pending() && (x.vacancy == v || x.candidate == p))
                    {
                        other.stage = Stage::Lapsed;
                    }
                }
            }
            Op::Interview { application }
            | Op::Offer { application }
            | Op::Decline { application }
            | Op::Reject { application } => {
                if let Some(a) = self.apps.get_mut(application) {
                    a.stage = match req.op {
                        Op::Interview { .. } => {
                            let end = t.plus_minutes(45);
                            a.interview_until = Some(end);
                            self.busy.insert(req.actor, end);
                            self.busy.insert(a.candidate, end);
                            Stage::Interviewed
                        }
                        Op::Offer { .. } => Stage::Offered,
                        Op::Decline { .. } => Stage::Declined,
                        _ => Stage::Rejected,
                    };
                }
            }
        }
    }
    pub fn note_pay(&mut self, id: u32, amount: i64, t: SimTime) {
        if amount > 0 {
            let (y, m, _) = t.ymd();
            self.paid.insert(id, (y, m));
        }
    }
    pub fn already_paid(&self, id: u32, t: SimTime) -> bool {
        let (y, m, _) = t.ymd();
        self.signed.contains(&id) && self.paid.get(&id) == Some(&(y, m))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn record(actor: u32, revision: i64, op: Op) -> Record {
        Record {
            version: 1,
            req: Request {
                scope: "00000000000000000000000000000000.0000000000000001".into(),
                revision,
                id: format!("test-{revision}"),
                actor,
                op,
            },
            hire: None,
        }
    }

    fn terms(company: u32) -> Terms {
        Terms {
            site: Site::Indeed,
            company,
            title: "Инженер".into(),
            duties: "Разработка макетов".into(),
            mode: Mode::Remote,
            city: "lviv".into(),
            wage_minor: 250_000,
        }
    }

    // Exercise just the board projection. Real status/consent/affordability and the
    // native rosters are separately tested through the actual CLI and menu.
    #[test]
    fn signing_closes_both_conflicts_but_leaves_an_unrelated_offer_open() {
        let mut b = Board::default();
        let t = SimTime::from_ymd(2019, 6, 4);
        let ops = vec![
            (1, Op::Post { terms: terms(1) }),
            (2, Op::Post { terms: terms(2) }),
            (3, Op::Post { terms: terms(3) }),
            (
                4,
                Op::Resume {
                    summary: "CV 4".into(),
                    automatic: false,
                },
            ),
            (
                5,
                Op::Resume {
                    summary: "CV 5".into(),
                    automatic: false,
                },
            ),
            (4, Op::Apply { vacancy: 1 }),
            (4, Op::Apply { vacancy: 2 }),
            (5, Op::Apply { vacancy: 1 }),
            (5, Op::Apply { vacancy: 3 }),
            (1, Op::Interview { application: 6 }),
            (1, Op::Offer { application: 6 }),
            (2, Op::Interview { application: 7 }),
            (2, Op::Offer { application: 7 }),
            (3, Op::Interview { application: 9 }),
            (3, Op::Offer { application: 9 }),
            (4, Op::Sign { application: 6 }),
        ];
        for (i, (a, op)) in ops.into_iter().enumerate() {
            b.apply(
                i as i64 + 1,
                t.plus_minutes(i as i64 * 60),
                &record(a, i as i64, op),
            );
        }
        assert_eq!(b.apps[&6].stage, Stage::Signed);
        assert_eq!(b.apps[&7].stage, Stage::Lapsed);
        assert_eq!(b.apps[&8].stage, Stage::Lapsed);
        assert_eq!(b.apps[&9].stage, Stage::Offered);
        assert!(!b.jobs[&1].open && b.jobs[&2].open && b.jobs[&3].open);
        assert_eq!(b.signed, Set::from([4]));
    }

    #[test]
    fn switch_after_native_primary_receipt_does_not_pay_or_debit_sooner_than_next_month() {
        let mut b = Board::default();
        let day = |m, d| SimTime::from_ymd(2019, m, d);
        b.note_pay(7, 123_456, day(4, 3));
        assert!(
            !b.already_paid(7, day(4, 17)),
            "never change unrelated residents"
        );
        b.signed.insert(7);
        assert!(b.already_paid(7, day(4, 30)));
        assert!(!b.already_paid(7, day(5, 1)));
        b.note_pay(7, 0, day(5, 1));
        assert!(
            !b.already_paid(7, day(5, 1)),
            "zero receipt cannot suppress wages"
        );
        b.note_pay(7, 25_100, day(5, 3));
        assert!(b.already_paid(7, day(5, 4)));
    }

    #[test]
    fn absent_resident_cannot_commit_to_work_but_can_decline() {
        let mut w = World::default();
        let t = SimTime::from_ymd(2019, 3, 4);
        let ev:crate::events::Event=serde_json::from_value(serde_json::json!({
            "type":"born","id":3,"name":"Fictional candidate","sex":"male",
            "born":SimTime::from_ymd(1990,1,1),"district":"center","profession":null,
            "skill":20.0,"traits":{"openness":0.5,"conscientiousness":0.5,"extraversion":0.5,"agreeableness":0.5,"neuroticism":0.5},
            "body":{"health":75.0,"energy":75.0,"fitness":75.0,"appearance":75.0,"mood":75.0},
            "wage_minor":0,"cash_minor":0,"owns_home":false,"lifestyle":"budget","real":false,
            "mother":null,"father":null,"city":"kyiv"
        })).unwrap();
        w.apply(t, &ev);
        w.vacancies
            .apply(1, t, &record(1, 0, Op::Post { terms: terms(1) }));
        w.vacancies.apply(
            2,
            t,
            &record(
                3,
                1,
                Op::Resume {
                    summary: "CV".into(),
                    automatic: false,
                },
            ),
        );
        w.vacancies
            .apply(3, t, &record(3, 2, Op::Apply { vacancy: 1 }));
        w.residents.get_mut(&3).unwrap().deployed = true;
        let blocked =
            validate(&w, t, 4, &record(3, 3, Op::Sign { application: 3 }).req).unwrap_err();
        assert!(blocked.to_string().contains("недоступен для работы"));
        let refusal = record(3, 3, Op::Decline { application: 3 });
        assert_eq!(validate(&w, t, 4, &refusal.req).unwrap(), None);
        w.vacancies.apply(4, t, &refusal);
        assert_eq!(w.vacancies.apps[&3].stage, Stage::Declined);
    }

    #[test]
    fn rejects_invalid_payloads_without_silently_reinterpreting_them() {
        for body in [
            r#"{"type":"resume","summary":"x","stage":"signed"}"#,
            r#"{"type":"sign","application":-1,"wage_minor":10}"#,
            r#"{"type":"pay","company":1,"amount":10}"#,
        ] {
            assert!(serde_json::from_str::<Op>(body).is_err());
        }
        assert!(!clean("текст\nс переводом", 500));
        assert!(!clean(" ", 500));
        assert!(clean_text("Опыт\nНавыки", 500, true));
        assert!(!clean_text("Опыт\u{0007}Навыки", 500, true));
        assert!(clean(&"я".repeat(500), 500));
        assert!(!clean(&"я".repeat(501), 500));
    }
}
