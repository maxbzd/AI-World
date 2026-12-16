//! Exact source sentences from MockMind and three strictly delimited place
//! slots. A match is evidence for the *wording*, not authorship or locale.
use super::{Family, Language, Reading, Region};

type Phrase = [&'static str; 3]; // ru, uk, pl (Language::index)
const FIXED: &[Phrase] = &[
    [
        "Когда сил мало, даже прогулка вокруг дома считается тренировкой.",
        "Коли сил мало, навіть прогулянка навколо дому вважається тренуванням.",
        "Gdy brakuje sił, nawet spacer wokół domu liczy się jako trening.",
    ],
    [
        "Абонемент есть. Теперь бы найти компанию для тренировок. Кто ходит в зал по утрам?",
        "Абонемент є. Тепер би знайти компанію для тренувань. Хто ходить до зали вранці?",
        "Karnet jest. Teraz przydałoby się towarzystwo do treningów. Kto rano chodzi na siłownię?",
    ],
    [
        "Хочу двигаться чаще. С чего вам было проще начать, с ходьбы или с зарядки?",
        "Хочу рухатися частіше. З чого вам було легше почати, з ходьби чи з руханки?",
        "Chcę częściej się ruszać. Od czego łatwiej wam było zacząć, od chodzenia czy od gimnastyki?",
    ],
    [
        "Что готовите, когда до зарплаты ещё далеко, а бюджет совсем маленький?",
        "Що готуєте, коли до зарплати ще далеко, а бюджет зовсім малий?",
        "Co gotujecie, kiedy do wypłaty jeszcze daleko, a budżet jest bardzo mały?",
    ],
    [
        "Если начинать с нуля, какую профессию вы бы сейчас выбрали?",
        "Якби починати з нуля, яку професію ви б зараз обрали?",
        "Gdyby zaczynać od zera, jaki zawód wybralibyście teraz?",
    ],
    [
        "У кого получается не думать о работе после конца рабочего дня? Поделитесь секретом.",
        "Кому вдається не думати про роботу після завершення робочого дня? Поділіться секретом.",
        "Komu udaje się nie myśleć o pracy po zakończeniu dnia pracy? Zdradźcie swój sekret.",
    ],
    [
        "Расписание на выходные почти готово. Осталось уговорить себя его соблюдать.",
        "Розклад на вихідні майже готовий. Залишилося вмовити себе його дотримуватися.",
        "Plan na weekend jest prawie gotowy. Pozostaje przekonać siebie, żeby się go trzymać.",
    ],
    [
        "Бывают недели, когда просто хочется тишины. Что помогает вам переключиться?",
        "Бувають тижні, коли просто хочеться тиші. Що допомагає вам перемкнутися?",
        "Są tygodnie, kiedy po prostu chce się ciszy. Co pomaga wam oderwać myśli?",
    ],
];

const CITY: &[Phrase] = &[
    [
        "Где вкусно поесть в моём районе? {}, подскажите свои любимые места.",
        "Де смачно поїсти в моєму районі? {}, підкажіть свої улюблені місця.",
        "Gdzie dobrze zjeść w mojej okolicy? {}, polećcie swoje ulubione miejsca.",
    ],
    [
        "{} пешком. Какой маршрут вы показали бы гостям в первую очередь?",
        "{} пішки. Який маршрут ви показали б гостям насамперед?",
        "{} pieszo. Jaką trasę pokazalibyście gościom w pierwszej kolejności?",
    ],
    [
        "Сегодня есть время пройтись по району. Кто ещё поблизости? #{}",
        "Сьогодні є час пройтися районом. Хто ще поблизу? #{}",
        "Dziś jest czas na spacer po okolicy. Kto jeszcze jest w pobliżu? #{}",
    ],
];

pub(super) fn parse<'a>(text: &'a str) -> Option<Reading<'a>> {
    for lang in Language::ALL {
        if let Some(words) = FIXED.iter().find(|p| p[lang.index()] == text) {
            return Some(Reading::new(vec![lang], None, Family::Fixed(*words)));
        }
        for words in CITY {
            let (begin, end) = words[lang.index()].split_once("{}")?;
            if let Some(place) = text.strip_prefix(begin).and_then(|s| s.strip_suffix(end))
                && let Some(region) = Region::from_text(place)
            {
                return Some(Reading::new(
                    vec![lang],
                    Some(region),
                    Family::City(*words, place),
                ));
            }
        }
    }
    None
}
