// Keep the simulator's original strings intact in saves and in the planner.
import { cityName, langName } from './dict.js';
const phrases = new Map(
  Object.entries({
    'study something new': 'изучить что-нибудь новое',
    'go work out': 'сходить на тренировку',
    'rest and sleep': 'отдохнуть и выспаться',
    'see a doctor': 'сходить к врачу',
    'ask my boss for a raise': 'попросить прибавку',
    'get a haircut': 'сходить в парикмахерскую',
    'look for a better paid job': 'найти работу с более высокой зарплатой',
    'pick up extra work': 'найти подработку',
    'follow my move plan': 'продолжить подготовку к переезду',
    'quit my job': 'уволиться',
    'get a gym membership': 'купить абонемент в спортзал',
    'buy a new smartphone': 'купить новый телефон',
    'buy a country cottage': 'купить загородный дом',
    'buy a new car': 'купить новую машину',
    'buy a used car': 'купить подержанную машину',
    'sell my car': 'продать машину',
    'sell my property to cover debts': 'продать недвижимость, чтобы закрыть долги',
    'buy a flat of my own': 'купить свою квартиру',
    'buy another flat to rent out': 'купить ещё одну квартиру для сдачи в аренду',
    'rent out my spare flat': 'сдать свободную квартиру',
    'put savings on a bank deposit': 'открыть вклад',
    'take money from the deposit': 'снять деньги со вклада',
    'repay my loans': 'погасить кредиты',
    'take a bank loan': 'взять кредит в банке',
    'buy shares on the exchange': 'купить акции',
    'sell some shares': 'продать часть акций',
    'take my company public': 'вывести компанию на биржу',
    'ask investors for funding': 'найти инвесторов',
    'advertise my business': 'запустить рекламу компании',
    'add a new product to my business': 'расширить ассортимент',
    'change prices at my business': 'изменить цены в компании',
    'host a party': 'устроить вечеринку',
    'start a hobby club': 'создать клуб по интересам',
    'join a local group': 'вступить в местное сообщество',
    'plan to have a baby': 'запланировать рождение ребёнка',
    'hold off on having children': 'отложить рождение ребёнка',
    'propose to my partner': 'сделать предложение',
    'break up with my partner': 'завершить отношения',
    'enroll in a course': 'записаться на курс',
    'enroll in university': 'поступить в университет',
    'get a nose job (rhinoplasty)': 'сделать ринопластику',
    'write a song': 'написать песню',
    'write a book': 'написать книгу',
    'steal something to get by': 'украсть что-нибудь, чтобы прожить до зарплаты',
  }),
);
const topics = new Map(
  Object.entries({
    'daily life': 'будни',
    fitness: 'фитнес',
    food: 'еда',
    'the city': 'город',
    work: 'работа',
    humor: 'юмор',
  }),
);
const prefixes = [
  ['reply to ', 'ответить'],
  ['meet ', 'встретиться'],
  ['message ', 'написать'],
  ['follow ', 'подписаться'],
  ['invest in ', 'вложить деньги'],
  ['apply to ', 'подать заявку'],
  ['post on social media about ', 'написать пост', (x) => topics.get(x) || x],
  ['move to ', 'переехать', cityName],
  ['research moving to ', 'изучить условия переезда', cityName],
  ['decide to move to ', 'решиться на переезд', cityName],
  ['look for a job in ', 'найти работу', cityName],
  ['apply for a visa to ', 'подать заявление на визу'],
  ['apply for citizenship of ', 'подать заявление на гражданство'],
  ['apply for residence ', 'оформить вид на жительство'],
  ['learn the language ', 'учить язык', langName],
];
export function intentRu(text) {
  if (phrases.has(text)) return phrases.get(text);
  for (const [prefix, label, format] of prefixes)
    if (text.startsWith(prefix)) {
      const value = text.slice(prefix.length);
      return label + ' · ' + (format ? format(value) : value);
    }
  return text
    .replace(/^ask (.+) out$/, 'пригласить на свидание · $1')
    .replace(/^help (.+) with money$/, 'помочь деньгами · $1')
    .replace(/^give (.+) a present$/, 'сделать подарок · $1')
    .replace(/^hire (.+) for my business$/, 'нанять в компанию · $1')
    .replace(/^start a (.+) business called (.+)$/, 'открыть компанию «$2»')
    .replace(/^travel to (.+) for a week$/, (_, city) => 'поехать на неделю · ' + cityName(city));
}
export function thoughtRu(text, intents) {
  if (!text) return '';
  const week = text.match(/^This week I want to (.*)\.$/);
  if (week)
    return (
      'На этой неделе хочу ' +
      (intents?.length ? intents : week[1].split(' and ')).map(intentRu).join(', ') +
      '.'
    );
  return text
    .replace(/^(.+) wrote to me; I should answer\.$/, 'Пришло сообщение от $1. Надо ответить.')
    .replace(/^Money is tight: (.+) UAH. Something has to change\.$/, 'Осталось $1 ₴. Надо что-то менять.');
}
