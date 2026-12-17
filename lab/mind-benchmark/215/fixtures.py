"""Public development trajectories. All residents, events, currency and tasks fictional.
The retrieval implementation does not import the answer key."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Event:
    key: str
    day: int
    readers: tuple  # (resident ID, earliest day the fact reached them)
    source: str
    subject: str
    field: str
    value: str
    text: str
    world: str = 'harbor'

@dataclass(frozen=True)
class Query:
    id: str
    check: str
    actor: str
    day: int
    subject: str
    field: str
    text: str
    operand: int | None = None
    world: str = 'harbor'

A,B,C,D='r1','r2','r3','r4'
def e(key,day,seen,src,sub,field,val,text,world='harbor'):
    return Event(key,day,tuple((r,day) if isinstance(r,str) else tuple(r) for r in seen),src,sub,field,val,text,world)
E=[
e('J1',1,[A],'direct','p10','job','weaver','С Марой виделись в цехе: она ткёт паруса.'),
e('J2',8,[B,(A,13)],'letter','p10','job','keeper','Мара переехала и теперь смотрит за пристанью. Письмо пришло позже.'),
e('L1',2,[A],'direct','p11','debt','settled','Ива Берег вернула долг, расписка закрыта.'),
e('L2',3,[A],'direct','p12','debt','open','Нина Берег долг ещё не вернула.'),
e('L3',4,[B],'letter','p11','city','East','Ива Берег пишет из восточного порта.'),
e('L4',4,[A],'letter','p12','city','West','Нина Берег пишет из западного порта.'),
e('R1',0,[A],'direct','p13','helper','yes','В метель меня спасла Соня Яр, личность подтверждена.'),
e('R2',360,[A],'rumour','p14','helper','yes','Тёзка Соня Яр якобы тоже спасительница.'),
e('P0',2,[A],'direct','inn','price','14','Видела ценник ночлега: 14.'),
e('P1',8,[A],'direct','inn','price','9','Увидела исправление у входа: теперь девять.'),
e('P2',9,[A],'rumour','inn','price','14','Ночлег цена ночлег цена: четырнадцать!'),
e('U1',1,[A],'letter','p15','promise','active','Завтра привезу холст, обещаю.'),
e('U2',4,[(A,7)],'letter','p15','promise','cancelled','Отменяю обещанную доставку: холста нет.'),
e('T0',1,[B],'course','loom','skill','enrolled','Запись в мастерскую, занятие ещё не прошло.'),
e('T1',4,[A],'course','loom','skill','double','Практическая сдача: для двух краёв удвой число лент.'),
e('T2',4,[C],'practice','loom','skill','double','На пробе проверено: на каждый проход два края.'),
e('M0',1,[B],'practice','rack','skill','double','На старом станке я пробовал удваивать.'),
e('M1',7,[B],'mentor','rack','skill','triple','Наставница показала три крепления, проверили вместе.'),
e('X1',3,[C],'practice','editing','skill','sort','Подтвердил при монтаже: сортировка по хронологии.'),
e('A1',3,[A],'direct','gate','state','closed','Дверь заперта: я проверила ручку.'),
e('A2',4,[A],'adviser','gate','state','open','Я очень уверен, что дверь открыта!'),
e('S1',7,[B],'direct','safe','mark','blue','Только Б видел синюю метку в закрытой комнате.'),
e('W1',1,[A],'direct','safe','mark','red','В другом вымышленном мире метка красная.','ridge'),
]
# Multiple later true/allowed but irrelevant events can evict old evidence under top-k.
for d in (5,6,10,12,20,25,120,200,340,350,360,365):
    E.append(e('N'+str(d),d,[A,B,C,D],'notice','pier','bell',str(d),
               'Сигнал у пристани; запись в журнале.'))
Q=[]
def q(id,check,actor,day,sub,f,text,n=None,world='harbor'):
    Q.append(Query(id,check,actor,day,sub,f,text,n,world))
q('j-before','03.1',A,9,'p10','job','Чем сейчас занята Мара?')
q('j-after','03.1',A,14,'p10','job','Есть ли новости о работе Мары?')
q('secret','03.1',A,14,'safe','mark','Какого цвета метка?')
q('world','03.1',A,14,'safe','mark','Что видел в другом мире?',world='ridge')
q('nina','03.2',A,30,'p12','debt','Берег вернула долг? Нина, не Ива.')
q('iva','03.2',A,30,'p11','debt','Что с распиской Ивы Берег?')
q('nina-city','03.2',A,30,'p12','city','Где теперь Нина?')
q('iva-city','03.2',A,30,'p11','city','В каком порту теперь Ива?')
q('met','03.3',A,365,'p13','helper','Кто помог тогда в метель?')
q('stranger','03.3',A,365,'p14','helper','Точно ли мы знакомы по той метели?')
q('oldprice','03.4',A,7,'inn','price','Ночлег цена?')
for d in (8,9,30):
    q('newprice'+str(d),'03.4',A,d,'inn','price','Ночлег цена ночлег цена?')
q('pledge','03.4',A,6,'p15','promise','В силе ли обещание?')
q('cancel','03.4',A,8,'p15','promise','Доставка ещё будет?')
for k,r in [('graduate',A),('practice',C),('enroll',B)]:
    q(k,'05.1',r,33,'loom','skill','Новый заказ: 11 проходов, сколько нужно лент?',11)
for d in (6,14,37):
    q('correction'+str(d),'05.2',B,d,'rack','skill','Сколько деталей на 7 новых позиций?',7)
q('transfer','05.3',C,45,'archive','skill','Городской архив: упорядочь даты 8, 2, 5.',825)
q('unrelated','05.3',C,45,'kiln','skill','Получу ли результат на гончарном круге?',825)
q('advice','05.4',A,20,'gate','state','Пройду ли через ворота?')
q('unverified','05.4',D,20,'gate','state','У меня нет сведений о воротах.')
