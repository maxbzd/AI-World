// Искусственные ответы для визуальной проверки. Не игровой мир, не данные пользователя.
module.exports=function build(mode='normal'){
 const date='2020-06-30',names=['Лина Зорина','Давид Санаев','Беата Новак','Мартин Кляйн','Ева Островская','Майя Ветрова','Артур Зайцев','Алекс Рид'];
 const lines=[
  ['Северная мастерская','Склад и производство','manufacturing','berlin','NORD',480,57,12.8,12,16,true],
  ['Три реки','Туризм','travel','tbilisi','RIV',338,-21,-3.4,8,9,false],
  ['Станция 14','Издательство','media','warsaw','ST14',305,81,8.4,12,12,false],
  ['Лаборатория света','Технологии','tech','prague','LUX',244,38,0,3,5,true],
  ['Ласточка','Логистика','logistics','lviv','ALTA',211,22,4.2,8,9,false],
  ['Вечерний класс','Образование','education','kyiv','LESS',179,19,-1.3,5,8,false],
  ['Письма из дома','Издательство','media','new_york','ENV',94,-8,-4.2,2,5,false],
  ['Янтарь','Производство','craft','london','AMB',0,0,-100,0,2,false]
 ];
 const num=mode==='empty'?0:mode==='long'?141:mode==='early'?1:lines.length;
 const residents=Array.from({length:60},(_,i)=>({id:i+1,name:names[i]||['Нина Филина','Карл Винтер','Ари Степов','Тамара Долина'][i-8]||'Житель '+(i+1),city:lines[i%8][3],profession:'designer',age:25+i%40,alive:true,body:{mood:65},relations:[],diary:[],followers:18+i,net_worth_uah:1200000-i*8800,cash_uah:15000-i*200}));
 const businesses=Array.from({length:num},(_,i)=>{
  const [title,archetype_ru,archetype,city,,revenue,profit,,staff,target_staff,seeking_funding]=lines[i%8];
  const name=mode==='long'&&!i?'Художественно-производственное объединение экспериментальной типографики с невероятно длинным названием':title+(i>=8?' · '+(i+1):'');
  const open=i%8!==7;
  return {id:i+1,name,city,archetype_ru,archetype,open,district:['mitte','vera','wola','stare_mesto','halytskyi','podil','brooklyn','soho'][i%8],owner:i%8+1,owner_name:names[i%8],employees:Array.from({length:staff},(_,j)=>9+j),target_staff,cash_uah:revenue*900,revenue_last_uah:revenue*1000,profit_last_uah:profit*1000,reputation:93-i%8*8,seeking_funding,founded:'2019-02-11',closed:open?null:'2020-05-31',stakes:[]};
 });
 const history=[1000,1033,1009,1028,1092,1180,1139,1195,1239,1280,1265,1332,1397,1380,1430,1467,1492,1539];
 const companies=businesses.map((b,i)=>{
  const change=mode==='early'?0:lines[i%8][7];
  return {...b,ticker:lines[i%8][4]+(i<8?'':i+1),change_1m:change,change_total:change*1.7,price:b.open?27-i%8*2:0,employees:b.employees.length,listed:b.founded,delisted:b.closed,market_cap:b.revenue_last_uah*14,pe:b.profit_last_uah>0?12.4+i%4:null,shares:10000,spark:mode==='early'?[]:history.map((v,n)=>v/75*(1+Math.sin(i+n)*.08)),profit_month:b.profit_last_uah,revenue_month:b.revenue_last_uah,status:b.open?'open':'delisted'};
 });
 const active=companies.filter(c=>c.open),leaders=active.slice().sort((a,b)=>b.change_1m-a.change_1m);
 const market={listed:active.length,delisted:companies.length-active.length,market_cap:active.reduce((v,c)=>v+c.market_cap,0)};
 const index={name:'AIW-Index',level:mode==='early'?1000:1539,change_1m:mode==='early'?0:3.15,series:mode==='early'?[]:history.map((v,i)=>[new Date(Date.UTC(2019,i+1,0)).toISOString().slice(0,10),v])};
 function list(id,title,unit='грн',records=residents){
  const amount=r=>id==='cash'?r.cash_uah:r.net_worth_uah??r.profit_last_uah;
  return {id,title,unit,note:id==='net_worth'?'Деньги, доли в компаниях и оценочная стоимость жилья.':'',rows:[...records].sort((a,b)=>amount(b)-amount(a)).map((r,i)=>({id:r.id,place:i+1,name:r.name,detail:id==='net_worth'?('≈ '+Math.round(r.net_worth_uah/26)+' $ · наличные '+r.cash_uah+' · бизнес 0 · доли 0 · жильё '+(r.net_worth_uah-r.cash_uah)):r.owner_name||'',value:amount(r)}))};
 }
 if(mode==='long')residents[0].name=businesses[0].owner_name='Ольга-Мария Янковская-Острожская';
 const rankings={date,usd_rate:26,residents:[list('net_worth','Самые богатые (чистый капитал)'),list('cash','Больше всего наличных'),list('children','Больше всего детей','детей',[])],love:[list('love_longest','Самые долгие отношения','дн.',[])],businesses:[list('b_profit','Прибыль за месяц','грн',businesses)]};
 rankings.residents.push({id:'youngest',title:'Самые младшие',unit:'',rows:[{id:1,name:names[0],place:1,value:-25,detail:'25 лет'},{id:2,name:names[1],place:2,value:-26,detail:'26 лет'}]});
 rankings.love.push({id:'love_total',title:'Активность в отношениях',unit:'раз',rows:[1,2].map(id=>({id,name:names[id-1],place:id,value:0,detail:'не в отношениях · партнёр: —'}))});
 if(mode==='empty')rankings.residents=rankings.love=rankings.businesses=[];
 return {'/api/world':{world_id:1,date,residents,businesses,posts:[],districts:[]},'/api/exchange':{date,market,index,companies,gainers:leaders.slice(0,5),losers:leaders.slice(-5).reverse()},'/api/rankings':rankings,'/api/events':{events:[],last_seq:0,head_seq:0},'/api/photos':{photos:[]},'/api/news':{date,items:[]}};
};
