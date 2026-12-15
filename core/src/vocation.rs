//! Duties derive from a typed field and schedule, not substring matches on a free name.
//! No new save events or migration: use Born, Portrait, Session and settled pay records.
use crate::{model::*, rng::Rng, time::SimTime, world::Resident};

/// This is a conditional choice after drawing an adult working in the pack. In particular
/// no career replaces school, retirement, unemployment, founder or independent work.
pub(crate) fn specialize(
    seed: u64,
    id: u32,
    title: &mut String,
    job: &mut Option<Occupation>,
    wage: &mut i64,
) -> bool {
    if *wage <= 0
        || matches!(
            title.as_str(),
            "student" | "pensioner" | "unemployed" | "freelancer" | "entrepreneur"
        )
    {
        return false;
    }
    let mut rng = Rng::keyed(seed, &[0x445354, id.into()]);
    let options: &[(&str, &str)] = match title.as_str() {
        "factory_worker" | "builder" | "repairman" if rng.chance(0.46) => &[
            ("Оператор линии", "mechanics"),
            ("Сборщик электроприборов", "electronics"),
            ("Контролёр качества на заводе", "testing"),
            ("Мастер смены", "operations"),
        ],
        "office_worker" | "manager" | "accountant" | "it_support" if rng.chance(0.28) => &[
            ("Табельщик на предприятии", "spreadsheets"),
            ("Специалист отдела закупок", "procurement"),
            ("Расчётчик зарплаты", "accounting"),
            ("Аналитик службы поддержки", "data"),
        ],
        _ if rng.chance(
            if matches!(
                title.as_str(),
                "artist_designer" | "journalist" | "marketer"
            ) {
                0.4
            } else {
                0.08
            },
        ) =>
        {
            &[
                ("Фотомодель", "photo"),
                ("Подиумная модель", "dance"),
                ("Автор канала", "writing"),
                ("Стример", "video"),
                ("Актёр", "acting"),
                ("Певец", "singing"),
                ("Музыкант", "music"),
                ("Режиссёр сцены", "acting"),
                ("Художник по свету", "electronics"),
                ("Звукорежиссёр", "music"),
            ]
        }
        _ => return false,
    };
    let (name, field) = *rng.pick(options);
    let schedule = match field {
        "mechanics" | "electronics" | "testing" | "operations" if rng.chance(0.72) => {
            WorkSchedule::Shifts
        }
        "writing" | "photo" | "dance" | "video" | "singing" | "music" | "acting"
            if rng.chance(0.20) =>
        {
            WorkSchedule::Freelance
        }
        _ if rng.chance(0.35) => WorkSchedule::PartTime,
        _ => WorkSchedule::FullTime,
    };
    match schedule {
        WorkSchedule::Freelance => *wage = 0,
        WorkSchedule::PartTime => *wage /= 2,
        _ => {}
    }
    *title = name.into();
    *job = Some(Occupation {
        field: field.into(),
        schedule,
    });
    true
}

pub(crate) fn schedule(r: &Resident) -> Option<WorkSchedule> {
    if let Some(o) = &r.occupation {
        return Some(o.schedule);
    }
    match r.profession.as_deref()? {
        "unemployed" | "student" | "pensioner" => None,
        "freelancer" if r.wage_minor <= 0 => Some(WorkSchedule::Freelance),
        _ => Some(WorkSchedule::FullTime),
    }
}

pub fn work_minutes(r: &Resident, day: SimTime) -> i64 {
    schedule(r).map_or(0, |s| s.minutes(day))
}

// The cast sees pack identifiers, while hand-entered names should pass through verbatim.
pub(crate) fn title(key: &str) -> &str {
    match key {
        "software_developer" => "Разработчик ПО",
        "it_support" => "ИТ-поддержка",
        "engineer" => "Инженер",
        "teacher" => "Учитель",
        "university_lecturer" => "Преподаватель вуза",
        "kindergarten_worker" => "Воспитатель",
        "nurse" => "Медсестра",
        "doctor" => "Врач",
        "dentist" => "Стоматолог",
        "pharmacist" => "Фармацевт",
        "driver" => "Водитель",
        "taxi_driver" => "Таксист",
        "courier" => "Курьер",
        "shop_assistant" => "Продавец",
        "cashier" => "Кассир",
        "waiter" => "Официант",
        "cook" => "Повар",
        "office_worker" => "Офисный работник",
        "accountant" => "Бухгалтер",
        "manager" => "Менеджер",
        "sales_manager" => "Менеджер по продажам",
        "marketer" => "Маркетолог",
        "lawyer" => "Юрист",
        "bank_clerk" => "Банковский служащий",
        "civil_servant" => "Госслужащий",
        "police_officer" => "Полицейский",
        "military" => "Военный",
        "builder" => "Строитель",
        "repairman" => "Мастер по ремонту",
        "factory_worker" => "Рабочий на заводе",
        "security_guard" => "Охранник",
        "cleaner" => "Уборщик",
        "hairdresser_beauty" => "Парикмахер",
        "artist_designer" => "Дизайнер",
        "journalist" => "Журналист",
        "entrepreneur" => "Предприниматель",
        "freelancer" => "Фрилансер",
        "farmer_agri" => "Фермер",
        "student" => "Студент",
        "unemployed" => "Безработный",
        "pensioner" => "Пенсионер",
        other => other,
    }
}

pub(crate) const CHANNEL: &str = "личный канал о городе";
pub(crate) const FAMILY: &str = "оставляет вечера для близких";
pub(crate) const CRAFT: &str = "после дела разбирает ошибки";
pub(crate) const QUIET: &str = "не берёт работу на дом";
