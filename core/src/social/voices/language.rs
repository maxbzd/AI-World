//! Short, authored clauses. A finite offline vocabulary, not free text generation.
//! An input can select an idea, never inject a string or a claim into it.
use super::{Audience, From, Move, Service, Turn};
use serde::Serialize;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Topic {
    Rota,
    Transit,
    Bread,
    Code,
    Soup,
    Choir,
    Bike,
    Garden,
    Books,
    Paint,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Intent {
    Need,
    Question,
    Suggest,
}

fn words(s: &str) -> Vec<String> {
    s.to_lowercase()
        .replace('ё', "е")
        .split(|c: char| !c.is_alphanumeric())
        .filter(|w| !w.is_empty())
        .map(str::to_owned)
        .collect()
}

pub(super) fn copies(source: &str, text: &str) -> bool {
    if source.is_empty() {
        return false;
    }
    let a = words(source);
    let b = words(text);
    a == b || a.windows(4).any(|w| b.windows(4).any(|u| u == w))
}

pub(super) fn read(text: &str) -> Option<(Topic, Intent)> {
    use Topic::*;
    if text.len() > 4000 || text.chars().any(|c| c.is_control() && c != '\n') {
        return None;
    }
    let w = words(text);
    if w.is_empty() {
        return None;
    }
    let s = w.join(" ");
    if [
        "не отвеч",
        "риторическ",
        "закрыли обсуж",
        "обсуждение закры",
        "закрытая тема",
        "вопрос закрыт",
        "воздержаться от ответ",
        "не предлага",
        "не думаю",
        "не советую",
        "не стоит обсуж",
        "не стоит отвеч",
        "ответов не хочу",
        "просьба воздержаться",
        "ответы не нужны",
        "не надо отклик",
        "не нужно писать",
        "не разрешаю",
        "без ответ",
        "не надо отвеч",
        "не пиш",
        "без коммент",
        "не коммент",
        "не обсуж",
        "не пересыл",
        "секрет",
        "досье",
        "парол",
        "не для публи",
        "личное",
        "личная",
        "личный",
        "лично для",
        "не нужен ответ",
        "не надо писать",
        "не надо коммент",
        "не нужно отвеч",
        "не трог",
        "не хочу ответ",
        "не хочу обсуж",
        "ответы закры",
        "не делит",
        "не обсужда",
        "не репост",
        "не цитир",
        "не публику",
        "не спраш",
    ]
    .iter()
    .any(|v| s.contains(v))
    {
        return None;
    }
    let noun = |x: &str, r: &str| match r {
        "хор" | "суп" | "код" | "роман" => x.strip_prefix(r).is_some_and(|end| {
            matches!(
                end,
                "" | "а" | "у" | "е" | "ом" | "ы" | "ов" | "ам" | "ами" | "ах"
            )
        }),
        _ => x.starts_with(r),
    };
    let mut subject = None;
    for (topic, roots) in [
        (
            Rota,
            &[
                "смена",
                "смену",
                "смены",
                "смене",
                "смено",
                "сменам",
                "сменщик",
                "дежурств",
                "график смен",
            ][..],
        ),
        (Transit, &["автобус", "пересадк", "рейс", "маршрут"]),
        (Bread, &["хлеб", "закваск", "расстойк", "пекарн"]),
        (
            Code,
            &["код", "тесты", "отлад", "программ", "патч", "регресси"],
        ),
        (Soup, &["суп", "бульон"]),
        (Choir, &["хор", "репетиц", "распев", "вокал"]),
        (Bike, &["велосипед", "велотр", "велопр"]),
        (Garden, &["рассад", "саженц", "сеянц"]),
        (Books, &["книг", "роман", "спойлер", "читател"]),
        (Paint, &["краск", "роспис", "рисунк", "палитр", "мурал"]),
    ] {
        if roots
            .iter()
            .any(|r| w.iter().any(|x| noun(x, r)) || r.contains(' ') && s.contains(r))
        {
            if subject.is_some() {
                return None;
            } // ambiguity: no guessing
            subject = Some(topic);
        }
    }
    let intent = if [
        "ищу помощ",
        "нужна помощ",
        "нужен помощ",
        "помогите",
        "ищу замен",
        "кто поможет",
    ]
    .iter()
    .any(|r| s.contains(r))
    {
        Intent::Need
    } else if text.contains('?')
        || ["подскаж", "совет", "как ", "почему "]
            .iter()
            .any(|r| s.contains(r))
    {
        Intent::Question
    } else if [
        "предлага",
        "думаю",
        "идея",
        "попроб",
        "давайте",
        "стоит",
        "можно",
        "если ",
        "а что насчет",
    ]
    .iter()
    .any(|r| s.contains(r))
    {
        Intent::Suggest
    } else {
        return None;
    };
    Some((subject?, intent))
}

struct Notes {
    name: &'static str,
    detail: &'static str,
    start: &'static str,
    second: &'static str,
    ask: &'static str,
    alternative: &'static str,
    agree: &'static str,
    disagree: &'static str,
    help: &'static str,
}
fn notes(topic: Topic) -> Notes {
    use Topic::*;
    match topic {
        Rota => Notes {
            name: "Смена",
            detail: "список на передачу дел",
            start: "Что записывать к концу смены, чтобы другой человек не начинал с нуля?",
            second: "Когда кончается смена, что важнее передать устно, а что оставить в журнале?",
            ask: "На стыке смен есть время вместе пройтись по списку?",
            alternative: "Что в начале смены хотелось бы узнавать в первую очередь?",
            agree: "Да, для смены я за короткий список с пометкой, что ещё не сделано.",
            disagree: "Я за точечные правки. Есть ли вообще накладки в графике смен?",
            help: "Могу помочь с поиском замены на смену. На какие часы?",
        },
        Transit => Notes {
            name: "Автобус",
            detail: "время от двери до двери",
            start: "Как сравнить автобус и пеший путь, если пересадка каждый раз разная?",
            second: "Для поездки на автобусе что хуже: крюк или долгая пересадка?",
            ask: "Сколько времени готовы потратить на ожидание автобуса?",
            alternative: "А если сравнить автобус и прогулку от двери до двери?",
            agree: "Я за. Для автобуса стоит записать ещё и время на остановке.",
            disagree: "Одного рейса автобуса мне мало. Почему бы не сравнить будни?",
            help: "Могу прикинуть запас на пересадку. Какие автобусы смотрим?",
        },
        Bread => Notes {
            name: "Хлеб",
            detail: "надрез перед выпечкой",
            start: "Как отличить готовый к выпечке хлеб от того, которому ещё нужно постоять?",
            second: "Кажется, с хлебом интереснее всего момент перед печью. На что смотреть?",
            ask: "Как ведёт себя тесто для хлеба после расстойки?",
            alternative: "Что, если испечь два маленьких хлеба с разным временем подъёма?",
            agree: "Да, давайте сравним закваски для хлеба на одной муке.",
            disagree: "А если менять только замес? Так можно сравнить две буханки хлеба.",
            help: "Могу сверить шаги выпечки. На что обратить внимание при замесе хлеба?",
        },
        Code => Notes {
            name: "Код",
            detail: "минимальный пример",
            start: "Можно ли показать ошибку в коде без чужих данных?",
            second: "Что оставить в примере кода, чтобы он всё ещё ломался?",
            ask: "На каком самом коротком примере кода видна ошибка?",
            alternative: "А если в коде заменить входные данные вымышленными, ошибка останется?",
            agree: "За такой порядок. Хорошо бы проверить тест и на старом коде.",
            disagree: "Предлагаю не начинать с правки кода. Какой результат считаем ошибкой?",
            help: "Могу проверить код на вымышленных данных. Как повторить ошибку?",
        },
        Soup => Notes {
            name: "Суп",
            detail: "зелень перед подачей",
            start: "Как сохранить запах свежей зелени, пока разливаешь суп?",
            second: "Суп на большую компанию. Что удобнее добавлять уже в тарелку?",
            ask: "Суп будут подавать сразу или ещё греть?",
            alternative: "Что, если для пробы отлить немного супа и добавить зелень в самом конце?",
            agree: "Мне нравится идея с бульоном. Предлагаю добавить зелень в уже готовый суп.",
            disagree: "Не хочется варить всю зелень в супе. Можно сравнить две тарелки?",
            help: "Могу помочь с заготовками. На сколько порций супа рассчитываем?",
        },
        Choir => Notes {
            name: "Хор",
            detail: "вступление после паузы",
            start: "Как хору вместе войти после длинной паузы?",
            second: "Для репетиции хора что важнее: тишина или место встать в круг?",
            ask: "Сколько человек нужно разместить на репетиции хора?",
            alternative: "Можно начать репетицию хора с одного куплета в медленном темпе?",
            agree: "Я за. Можно записать один куплет и послушать, как вступает хор.",
            disagree: "Зачем всё сразу? Может, на репетиции хора разобрать одно вступление?",
            help: "Могу отбить ритм для хора. С какого темпа удобнее начать?",
        },
        Bike => Notes {
            name: "Велосипед",
            detail: "проверка перед выездом",
            start: "Что вы проверяете в велосипеде перед короткой поездкой?",
            second: "Как не упустить мелкую неполадку велосипеда перед выездом?",
            ask: "Что меняется у велосипеда после пары поездок?",
            alternative: "Есть возможность показать велосипед мастеру перед выездом?",
            agree: "Да, давайте добавим проверку цепи велосипеда в список перед поездкой.",
            disagree: "Одной проверки мне мало. Когда ещё осмотреть велосипед?",
            help: "Могу найти мастерскую. Что нужно проверить в велосипеде?",
        },
        Garden => Notes {
            name: "Рассада",
            detail: "край ящика у стекла",
            start: "Как защитить рассаду от ночного холода на балконе?",
            second: "Кто пробовал выносить рассаду на балкон понемногу?",
            ask: "Какая ночью температура рядом с рассадой?",
            alternative: "А если на ночь занести часть рассады и сравнить утром?",
            agree: "Мне близка идея попробовать. Для рассады можно оставить пару горшков для сравнения.",
            disagree: "Не хочется рисковать всей рассадой. Почему не начать с пары ростков?",
            help: "Могу поискать укрытие для рассады. Она в ящике или в горшках?",
        },
        Books => Notes {
            name: "Книга",
            detail: "первая страница без спойлеров",
            start: "Как обсудить книгу и не выдать развязку тем, кто ещё читает?",
            second: "По какой странице книги вы обычно решаете, читать ли дальше?",
            ask: "До какой главы книги можно обсуждать сюжет без спойлеров?",
            alternative: "Может, выбрать для разговора самую первую сцену книги?",
            agree: "За разговор о книге. Давайте только предупредим перед развязкой.",
            disagree: "Предлагаю оставить финал книги на потом. Все успели дочитать?",
            help: "Могу набросать список книг. Какой объём подойдёт клубу?",
        },
        Paint => Notes {
            name: "Краски",
            detail: "выкраска на краю стены",
            start: "Как проверить краски для стены, которая весь день на солнце?",
            second: "Можно ли подобрать краски для стены по одному маленькому образцу?",
            ask: "Сколько часов в день солнце попадает на краску?",
            alternative: "А если сравнить краски на солнечной стороне и в тени?",
            agree: "Да, для красок давайте оставим рядом и образец в тени.",
            disagree: "Я не сужу по свежей краске. А если дождаться, пока высохнет?",
            help: "Могу помочь выбрать краски. Какой участок стены подойдёт?",
        },
    }
}

pub(super) struct Register {
    pub(super) from: Option<From>,

    audience: Audience,
    service: Service,
    curious: bool,
    precise: bool,
    warm: bool,
    personal: bool,
    schedule: bool,
    focus: Option<&'static str>,
}

impl Register {
    pub(super) fn new(turn: &Turn<'_>, personal: bool) -> Self {
        let p = turn.character;
        Self {
            from: None,
            audience: turn.audience,
            service: turn.actor.service,
            curious: p.open >= 0.55,
            precise: p.careful >= 0.58,
            warm: p.kind >= 0.55 && p.outgoing > 0.47,
            personal,
            schedule: false,
            focus: None,
        }
    }
    pub(super) fn focus(&mut self, t: Topic, source: &str) {
        use Topic::*;
        if !self.personal {
            return;
        }
        let s = words(source).join(" ");
        self.schedule = t == Rota && s.contains("график");
        self.focus = match t {
            Choir if s.contains("место") || s.contains("тих") || s.contains("помещ") => {
                Some(if self.curious {
                    "Есть рядом зал, где хору не помешает уличный шум?"
                } else {
                    "Сколько мест нужно для репетиции хора?"
                })
            }
            Bike if s.contains("до поездк") || s.contains("перед выезд") => {
                Some("Что у велосипеда проверить перед поездкой: тормоза, колёса или цепь?")
            }
            Rota if s.contains("замен") => Some("На какие часы нужна замена на смену?"),
            Rota if self.schedule => Some("Как проверить новый график смен на одной неделе?"),
            Bread if s.contains("осед") => Some("Хлеб опадает до печи или уже после выпечки?"),
            Choir if s.contains("темп") || s.contains("пауз") => {
                Some("На репетиции меняется темп после паузы?")
            }
            Choir if s.contains("песн") => Some("С какой песни хору проще начать распевку?"),
            Soup if s.contains("картош") => Some("А суп с фасолью вместо картошки подойдёт?"),
            Code if s.contains("данн") => {
                Some("Ошибка в коде останется, если взять вымышленные данные?")
            }
            Bike if s.contains("тормоз") => {
                Some("Как проверить тормоза велосипеда перед каждой поездкой?")
            }
            Bike if s.contains("цеп") && s.contains("слета") => {
                Some("Цепь велосипеда слетает на одной передаче или на любой?")
            }
            Books if s.contains("выбор") || s.contains("круж") => {
                Some("Сколько страниц книги обычно успевают прочесть к встрече?")
            }
            Transit if s.contains("сравн") => {
                Some("Сравним время автобуса вместе с ожиданием на остановке?")
            }
            _ => None,
        }
    }

    pub(super) fn compose(&self, t: Topic, act: Move) -> (String, u8) {
        use Audience::*;
        use Move::*;
        use Service::*;
        let n = notes(t);
        if !self.personal && act == Ask {
            return (n.ask.into(), 0);
        }
        let alt = self.curious && !self.precise || self.audience == Friends && self.curious;
        let (line, angle) = match act {
            Publish => {
                let question = if alt { n.second } else { n.start };
                // Audience is an editorial cue, not a source of social facts.
                let title = match self.from {
                    Some(From::Work) => "Рабочий вопрос",
                    Some(From::Hobby) => "Мысль на выходные",
                    _ => "К обсуждению",
                };
                let detail = n.detail;
                let (frame, angle) = match self.service {
                    X => (format!("{title}. {question}"), u8::from(alt)),
                    Threads => (format!("А если начать с малого? {}", n.alternative), 2),
                    Instagram => {
                        let note = if self.precise {
                            "Разберём одну деталь"
                        } else {
                            "Хочется показать поближе"
                        };
                        (format!("{}: {detail}.\n{note}. {}", n.name, n.ask), 3)
                    }
                    Tiktok => (format!("Одна деталь: {detail}. {}", n.start), 4),
                    Youtube => (format!("Тема разбора: {detail}. {}", n.second), 5),
                    Telegram => (format!("{title}: {detail}.\n{}", n.ask), 6),
                    Discord => (
                        format!(
                            "{} {}",
                            if self.warm {
                                "Кто со мной?"
                            } else {
                                "Есть минутка?"
                            },
                            n.alternative
                        ),
                        7,
                    ),
                };
                let intro = match self.audience {
                    Friends if self.warm => "Ребята! ",
                    Friends => "Посоветуемся? ",
                    Peers => "Коллеги, сверим подходы. ",
                    Public => "",
                };
                return (format!("{intro}{frame}"), angle);
            }
            Quote => {
                return (
                    format!(
                        "В этой идее меня интересует одна деталь: {}. {}",
                        n.detail, n.ask
                    ),
                    2,
                );
            }
            Reframe => {
                return (
                    match self.service {
                        Threads => format!("Кто хочет проверить на практике? {}", n.alternative),
                        Telegram => {
                            format!("Вопрос для обсуждения. {}", n.alternative)
                        }
                        _ => format!("Как ещё это проверить? {}", n.alternative),
                    },
                    3,
                );
            }
            Ask if self.audience == Friends && self.focus.is_none() => (together(t), 5),
            Ask if self.audience == Peers && self.focus.is_none() => (compare(t), 6),
            Ask if self.focus.is_some() => (self.focus.unwrap(), 4),
            Ask if alt => (n.alternative, 1),
            Ask => (n.ask, 0),
            Agree if self.schedule => (
                "Да, давайте сверим график смен с каждым, кого он касается.",
                1,
            ),
            Agree => (n.agree, 0),
            Differ => (n.disagree, 0),
            Help => (n.help, 0),
            Share => unreachable!("a private pointer carries no text"),
        };
        let start = match (self.audience, self.warm, self.precise) {
            (Friends, true, _) => "Слушай, ",
            (Friends, false, _) => "Погоди, ",
            (Peers, _, true) => "Уточню одну вещь. ",
            (Peers, _, false) => "Коллеги, ",
            (Public, _, _) => "",
        };
        let line = if start.ends_with(", ") {
            let mut chars = line.chars();
            let first = chars.next().unwrap().to_lowercase();
            format!("{start}{first}{}", chars.as_str())
        } else {
            format!("{start}{line}")
        };
        (line, angle)
    }
}

// No agreement to meet or report of completed work. The same author can
// invite a friend to try something or ask peers for measurable criteria.
fn together(t: Topic) -> &'static str {
    use Topic::*;
    match t {
        Rota => "Может, вместе пройдёмся по списку перед сменой?",
        Transit => "Сравним на выходных автобус и дорогу пешком?",
        Bread => "Попробуем испечь по маленькой буханке хлеба и сравнить?",
        Code => "Посмотрим вместе, где в коде меняется результат?",
        Soup => "Хочешь попробовать суп с зеленью и без неё?",
        Choir => "Попробуем найти место для хора, где тихо вечером?",
        Bike => "Покажем велосипед мастеру перед поездкой?",
        Garden => "Давай одну коробку рассады оставим у окна и сравним утром?",
        Books => "Может, обсудим только начало книги, без спойлеров?",
        Paint => "Посмотрим, как краска выглядит при дневном свете?",
    }
}
fn compare(t: Topic) -> &'static str {
    use Topic::*;
    match t {
        Rota => "Какие пункты обязательно проверить при передаче смены?",
        Transit => "Сравним разброс времени ожидания автобуса по дням?",
        Bread => "Если менять только расстойку, как сравнивать высоту хлеба?",
        Code => "На какой версии кода ошибка появляется впервые?",
        Soup => "Как сравнить аромат супа сразу после варки и при подаче?",
        Choir => "На сколько голосов рассчитана партия хора?",
        Bike => "По каким признакам проверять состояние велосипеда?",
        Garden => "При какой температуре пора укрывать рассаду?",
        Books => "Где в книге проходит граница первого сюжетного поворота?",
        Paint => "С каким образцом сравнивать выцветание краски?",
    }
}
