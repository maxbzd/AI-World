// Synthetic comparison only; never a save. No profile data or paid service.
const residents=[
 ['Лина Зорина','berlin','designer',830],['Олег Янков','tbilisi','engineer',320],['Ева Островская','prague','student',150],['Тео Грин','new_york','developer',60],['Арсен Белый','warsaw','doctor',25],['Соня Бель','lviv','teacher',0],
].map(([name,city,profession,followers],i)=>({id:i+1,name,city,profession,followers,age:25+i,alive:true,body:{mood:60},relations:[],diary:[],net_worth_uah:100*(i+1),cash_uah:100*(i+1)}));
const events=[];
const posts=[];
function add(when,id,ef){
 const seq=events.length+1;
 events.push({seq,t:Math.floor(Date.parse(when.replace(' ','T')+'Z')/60000),date:when,kind:'action_resolved',subject:id,payload:{id,actions:[{ok:true,effects:[[id,ef]]}]}});
}
function post(when,id,topic,text,likes,comments){
 const f={id:posts.length+1,type:'post',text,topic,likes,comments};
 posts.push({...f,author:id,date:when.substring(0,10)});add(when,id,f);
}
function msg(when,id,to,text){add(when,id,{type:'message',to,text});}
post('2019-04-16 11:23',1,'Студия','Нашла помещение, в котором хватает света даже под вечер. Через неделю узнаю, сможем ли мы его снять.',8,2);
post('2019-04-17 11:35',1,'Печать','Собираем небольшой тираж. Один экземпляр останется у каждого из шести авторов.',12,1);
msg('2019-04-17 12:00',2,3,'Если будешь в Праге в субботу, я передам тебе работы.');
msg('2019-04-17 15:35',4,3,'Можно оставить один экземпляр до встречи?');
msg('2019-04-17 18:15',5,1,'Кто будет встречать гостей у входа?');
msg('2019-04-17 19:55',2,1,'Ты успела узнать про зал?');
post('2019-04-18 08:25',3,'Прага','На набережной уже развешивают первые работы. Привезла с собой ещё три гравюры.',5,1);
post('2019-04-18 09:10',2,'Печать','Передал последний тираж в переплётную. Забрать можно завтра после полудня.',15,3);
msg('2019-04-18 10:28',1,2,'Нам подтвердили аренду. Показ можно проводить здесь.');
msg('2019-04-18 10:31',2,1,'Отлично! Тогда я привезу тираж в пятницу.');
post('2019-04-18 10:44',1,'Студия','В субботу впервые открываем двери мастерской. Будут листы, которые не вошли в тираж, и большой стол, где можно будет попробовать печатать самому.',69,13);
const date='2019-04-18';
const news=[
 [5,date,'company',3,'Авторы получили постоянное место для мастерской','Лина Зорина и Олег Янков арендовали зал в Берлине. До этого для каждого показа им приходилось искать новое помещение.',[1,2],[1]],
 [4,date,'culture',2,'На набережной Праги открылась выставка гравюр','Ева Островская привезла на показ ещё три работы.',[3],[]],
 [3,date,'social',1,'Лина опубликовала приглашение на субботу','У приглашения уже 69 отметок и 13 комментариев.',[1],[]],
 [2,'2019-04-17','move',2,'Тео вернулся в Нью-Йорк','Встречу с Евой он перенёс на следующую неделю.',[4,3],[]],
 [1,'2019-04-16','company',1,'Владелица мастерской выбрала помещение','Для заключения договора не хватало подписи арендодателя.',[1],[1]]
].map(([id,date,kind,importance,headline,body,people,businesses])=>({id,date,kind,importance,headline,body,people,businesses}));
module.exports={
 '/api/world':{seed:42,date,residents,posts,businesses:[{id:1,name:'Мастерская «Штрих»',open:true}],districts:[]},
 '/api/news':{date,items:news},
 '/api/events':{events,head_seq:events.length,last_seq:events.length},
 '/api/exchange':{date,companies:[]},
 '/api/photos':{photos:[]},
};
