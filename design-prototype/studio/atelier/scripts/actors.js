/* Same synthetic starting people as the previously shown Studio example. */
const fullName=[
  ['Марта','Вероника','София','Эмма','Ирина','Майя','Лина','Дарья','Катерина','Лора'],
  ['Лев','Пётр','Марек','Никита','Виктор','Георгий','Борис','Марк','Леон','Феликс']
];
const family=['Лис','Даль','Фишер','Левин','Франк','Вольф','Шульц','Мельник','Коваль','Шнайдер'];
const places=['berlin','warsaw','kyiv','london','lviv'];
const jobIds=['artist_designer','teacher','software_developer','nurse','journalist'];
function person(id, offset=0) {
  const n=id-1+offset;
  const city=places[n%places.length],profession=jobIds[(n+Math.floor(n/5))%jobIds.length];
  const first=fullName[n%2][Math.floor(n/2)%10],surname=family[(Math.floor(n/20)+n)%10];
  const name=first+' '+surname+(id>200?' '+id:'');
  const age=29+n*7%33;
  const bio=(n%2===0?'Однажды сменила профессию и начала всё с нуля.':'После переезда в новый город ищет друзей.')+' По субботам помогает в маленькой мастерской на соседней улице.';
  return { id, name,age,sex:n%2?'male':'female',city,district:'center',citizenship:['DE','PL','UA','GB','UA'][n%5],
    profession,occupation:null,wage:35000,cash:9500+n*100,owns_home:false,lifestyle:'standard',real:false,
    skill:65,languages:{en:.8,de:.55},traits:{openness:.82,conscientiousness:.66,extraversion:.48,agreeableness:.71,neuroticism:.27},
    body:{health:98,mood:70,energy:78,appearance:50,fitness:56},
    portrait:{headline:['Хочет открыть мастерскую для соседей','Ищет команду для своего дела','Мечтает о большом путешествии'][n%3],
      biography:bio, essence:'В работе мне важнее доверие, чем известность.',
      appearance:{height_cm:169+n%13,build:'Среднее',hair:'Каштановые',eyes:'Карие',attractiveness:50},
      personality:{summary:'Ценит самостоятельность. Не любит, когда решают за других.',values:['Честность','Свобода'],temperament:'Спокойный'},
      history:{childhood:'Большая семья, частые переезды.',career:'Сейчас: '+profession+'.',turning_points:['Переезд в другой город']},
      goals:{long_term:['Открыть общую мастерскую во дворе дома.'],short_term:['Собрать команду']},
      mind:{intelligence:77,talents:['Внимание к деталям'],education:'Высшее'},
      daily_life:{habits:['Ранние подъёмы'],hobbies:['Керамика']},relationships:{friends:['Друг детства в другом городе']},
      secrets:[],memories:[]}
  };
}
function makeDraft(w,admit) {
  const count=admit?1:w.residents;
  const people=Array.from({length:count},(_,i)=>person(i+1));
  return {people,revision:'session-1',jobs:Object.fromEntries([...jobIds,'engineer'].map(id=>[id,{}])),max_people:1000,next_id:count+1,
    fields:[['service','Услуги'],['creative','Творчество'],['technical','Техника']],industries:[{id:'studio',name:'Студия',label:'Студия',title:'Студия',capital:0,min:100,min_capital:100,roles:[]}],
    name:w.name,date:w.date,cities:Object.fromEntries(places.map(city=>[city,['center']])),editor:null,template:structuredClone(people[0])};
}
