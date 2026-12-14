const residents=Array.from({length:500},(_,i)=>{
  const id=i+1;
  return {id,name:({1:'Алина Черненко',2:'Нина Дворжак',3:'Ганна Левченко',4:'Эмиль Майер',5:'Юлия Хан',6:'Виктор Нгуен',7:'Лаура Новак',8:'Игорь Вальтер'})[id] || 'Житель '+id,
   city:['kyiv','prague','warsaw','berlin','tokyo','london','lisbon','new_york'][i%8],
   alive:id!==9, observed:[1,8].includes(id), has_promises:[1,6,9].includes(id),has_projects:[2,3,4,5,7].includes(id),has_drafts:id===10,
   has_plans:[1,6,8,9].includes(id), diary:[],residence:{},relations:[],age:(i%41)+21, cash_uah:5400+i, net_worth_uah:5400+i,body:{mood:68,energy:88,health:80},traits:{},profession:'designer'};
});
const promises={
  1:{id:11,goal:'Передать эскизы мастерской',next:'Отправить Эмилю два эскиза керамики',to:4,due:0,date:'2019-10-02',steps:1},
  6:{id:11,goal:'Проверить вывеску',next:'Попросить снимок фасада',to:2,due:0,date:'2019-09-19',steps:0},
  8:{id:13,goal:'Купить велосипед',next:'Найти мастерскую',to:null,due:0,date:'2019-09-22',steps:0},
  9:{id:11,goal:'Невидимое обещание',next:'Сверить записку',to:4,due:0,date:'2019-10-01',steps:0},
};
const active={id:41,title:'Каталог городских мастерских',brief:'Собрать перечень открытых мастерских',team:[2,3],status:'active',updated:'2019-09-26',effort:[60,30],entries:[
  {author:2,date:'2019-09-24',minutes:60,text:'Составила список мастерских в Праге.'},
  {author:3,date:'2019-09-26',minutes:30,text:'Добавила адреса в Варшаве и время открытых встреч.'},
]};
const invited={id:42,title:'Приглашение не значит согласие',brief:'Записать интервью',team:[4,5],status:'invited',updated:'2019-09-27',effort:[0,0],entries:[]};
const stopped={id:43,title:'Старый закрытый проект',brief:'Выпустить сборник',team:[7,8],status:'finished',updated:'2019-09-26',effort:[120,120],entries:[]};
const start='2019-09-27', next='2019-10-27';
const dateMin=d=>(Date.parse(d)-Date.UTC(2019,0,1))/60000;
const events=[
  [1,1,'2019-09-24',{kind:'plan',to:4,goal:promises[1].goal,next:'Набросать два эскиза',days:8}],
  [2,3,'2019-09-26',{kind:'contribute',project:41,minutes:30,entry:active.entries[1].text}],
  [3,1,'2019-09-26',{kind:'review',id:11,next:promises[1].next,update:'Оба эскиза готовы',days:6}],
  [4,4,'2019-09-27',{kind:'collaborate',with:5,title:invited.title,brief:invited.brief}],
  [5,1,'2019-09-27',{kind:'review',id:11,next:'Этот шаг отклонён',update:'Заметка об отказе',days:4},false],
  [6,6,'2019-09-27',{kind:'plan',to:2,goal:'Снятое обещание',next:'Не выводить',days:4}],
  [7,9,'2019-09-27',{kind:'plan',to:4,goal:promises[9].goal,next:promises[9].next,days:4}],
].map(([seq,id,date,primitive,ok=true])=>({seq,kind:'action_resolved',subject:id,date:date+' 14:00',t:dateMin(date)+840,payload:{id,intent:'fixture',actions:[{primitive,ok,effects:[]}]}}));
const news=[
 {id:'last',date:'2019-09-26',kind:'culture',importance:3,headline:'Архив: закончен сентябрьский сборник',body:'Датированная заметка, не продолжающееся дело.',people:[7,8],businesses:[],icon:'✎'},
 {id:'routine',date:'2019-09-27',kind:'move',importance:1,headline:'Артём отклонил один заказ',body:'Перевода не было.',people:[6],businesses:[],icon:'•'},
];
const aggregates={population:{mean_age:35},wealth:{total_uah:500000,median_uah:12000,gini:.33},business:{staff:0},wellbeing:{mood:68},income:{jobless_share:.03}};
module.exports={residents,promises,active,invited,stopped,news,events,start,next,dateMin,aggregates};

