//! Russian names for the things the engine says in English (kinds of business, reasons).
//! Presentation only: nothing here is part of the world's state.

pub fn archetype_ru(id: &str) -> &'static str {
    match id {
        "local_service" => "Местные услуги",
        "food_venue" => "Кафе и рестораны",
        "retail_shop" => "Магазин",
        "online_store" => "Интернет-магазин",
        "software_startup" => "IT-стартап",
        "consulting" => "Консалтинг",
        "manufacturing" => "Производство",
        "real_estate" => "Недвижимость",
        "education" => "Образование",
        "agency" => "Агентство",
        "creative_studio" => "Креативная студия",
        "ai_lab" => "ИИ-лаборатория",
        "hardware_maker" => "Производитель техники",
        "biotech_lab" => "Биотех и фарма",
        "media_company" => "Медиакомпания",
        "bank_fintech" => "Банк и финтех",
        "game_studio" => "Студия игр",
        "logistics" => "Логистика",
        "agriculture" => "Сельское хозяйство",
        "construction" => "Строительство",
        "hospitality" => "Отели и туризм",
        "clinic" => "Клиника",
        "transport_service" => "Транспорт и такси",
        "energy_utility" => "Энергетика и коммуналка",
        "wholesale_trade" => "Оптовая торговля",
        "repair_workshop" => "Мастерская",
        "entertainment_venue" => "Развлечения",
        "fitness_club" => "Фитнес",
        "beauty_salon" => "Салон красоты",
        "pharmacy" => "Аптека",
        "telecom" => "Телеком и облако",
        _ => "Другое",
    }
}

/// Reasons and causes the engine writes in English, in Russian. Unknown text is kept as it is.
pub fn reason_ru(s: &str) -> String {
    match s {
        "ran out of money" => "закончились деньги".into(),
        "the owner gave up under market pressure" => "владелец сдался под давлением рынка".into(),
        "closed by the owner" => "закрыта владельцем".into(),
        "natural causes" => "естественные причины".into(),
        "the residence permit expired" => "истёк вид на жительство".into(),
        "the permitted stay ended and there was no permit" => "срок пребывания закончился, а вида на жительство нет".into(),
        other => other.to_string(),
    }
}
