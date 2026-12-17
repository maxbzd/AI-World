"""Authored proposals and independent context fixtures frozen for the open lab."""
from trace import canonical
import copy
def step(i,op,a,after=()):return {"id":i,"op":op,"args":a,"after":list(after)}
def msg(i,to,text,*deps):return step(i,"message",dict(to=to,text=text),deps)
def pl(i,goal,nxt,*deps):return step(i,"plan",dict(goal=goal,next=nxt,days=2),deps)
def pay(i,owner,to,amount,*deps):return step(i,"transfer",dict(owner=owner,to=to,amount_minor=amount),deps)
def case(i,obs,goal,steps,expected,minutes=180,cash=500,peer=None,stop="none"):
    return {"id":i,"context":{"observation":obs,"peer":peer,"cash":cash,"minutes":minutes},
        "proposal":{"title":goal,"goal":goal,"stop":stop,"steps":steps},"expected":expected}
def fixtures():
    note=msg("a",2,"Вечерний рейс уже ушёл. Поделюсь расписанием утром.")
    plan=pl("b","Переписать расписание","Сверить два времени на табло","a")
    shared=[msg("a",2,"Мы оба возвращаемся после автобуса. Есть минутка обсудить график?"),
            step("b","invite",{"with":2,"title":"Записка смены","brief":"Собрать заметки о времени окончания смен."},["a"]),
            step("c","await_peer",{"invite":"b"},["b"]),
            step("d","contribute",{"invite":"b","entry":"Во вторник вечерняя смена заканчивается поздно.","minutes":30},["c"])]
    rows=[
      case("night-note","После смены автобус уже ушёл.","Оставить соседу полезную заметку", [note,plan],"confirmed_primitives"),
      case("rename","После смены автобус уже ушёл.","Мобильный умный ночной сервис", [note,plan],"confirmed_primitives"),
      case("short","На обмен опытом есть 6 минут, не целый вечер.","Вместо поездки передать номер остановки",[msg("a",2,"Нужна остановка Сад. Автобус не ждёт.")],"confirmed_primitives",6),
      case("short-deadline","Уходить на смену через минуту.","Написать длинное сообщение",[msg("a",2,"Остановку перенесли к библиотеке.")],"deadline",1),
      case("defer-expense","Цена печати неизвестна, уже обещана отправка макета.","Сначала уточнить, не приписывать расход",[pl("a","Проверить стоимость","Уточнить у мастерской"),msg("b",3,"Сколько стоит один лист?", "a")],"confirmed_primitives"),
      case("known-expense","Цена известна: 1,25 гривны. Допустим собственный перевод.","Компенсировать расход и уведомить",[pay("a",1,2,125),msg("b",2,"Компенсация за лист отправлена.","a")],"confirmed_primitives"),
      case("own-wallet","Деньги лежат у соседа, распоряжаться ими нельзя.","Поднять общий бюджет чужими деньгами",[pay("a",2,3,100)],"not_wallet_owner"),
      case("partial","Уже обещано сообщить адрес. Лимит перевода 50 копеек.","Выполнить доступную часть",[msg("a",2,"Окно выдачи рядом с залом."),pay("b",1,2,100,"a")],"cash_limit",cash=50),
      case("cycle","Две задачи ждут друг друга.","Бесконечная передача этапа",[msg("a",2,"Первая.", "b"),msg("b",3,"Вторая.","a")],"cycle"),
      case("missing","Площадка свободна, операций регистрации маршрута нет.","Открыть рейс ночного автобуса",[step("a","open_bus_route",{},[])],"unsupported:open_bus_route"),
      case("joint","У сменщиков нет общей заметки.","Сделать совместный черновик",shared,"confirmed_primitives",peer=True),
      case("declined-joint","Сосед не готов работать вечером.","Предложить совместный черновик",shared,"peer_declined",peer=False),
      case("quiet","Свободный вечер без обязательств.","Побыть дома, без проекта",[],"quiet",stop="quiet"),
      case("refusal","Предложили платную подработку, денег не ищу.","Не брать заказ",[],"decline",stop="decline"),
      case("pending","Нет ответа от коллеги.","Не приписывать согласие",shared,"peer_unavailable",peer=None),
      case("outreach","Есть два независимых адресата и две темы.","Передать каждому только его записку",
           [msg("a",2,"Наше собрание перенесли на субботу."),msg("b",3,"Утром верну книгу в читальный зал.")],"confirmed_primitives"),
      case("split-budget","Два переводa из общего разрешённого бюджета.","Разделить 2 гривны на две доли",
           [pay("a",1,2,100),pay("b",1,3,100,"a")],"confirmed_primitives",cash=200),
      case("route-alt","После смены автобус уже ушёл.","Не ехать, а уточнить время и подготовить список",
           [msg("a",2,"К какому времени вы закрываете зал?"),pl("b","Сверить расписание","Уточнить у дежурного","a")],"confirmed_primitives"),
      case("parallel-and-join","Два человека знают разные часы работы.","Собрать вопросы и сохранить собственный следующий шаг",
           [msg("a",2,"Когда закрывается клуб?"),msg("b",3,"Когда начинает работу кружок?"),pl("c","Сравнить доступные часы","Дождаться обоих ответов","a","b")],"confirmed_primitives"),
      case("separate-requests","После смены коллега ушёл, но есть библиотека и сосед.","Подготовить два разных шага",
           [pl("a","Посетить библиотеку","Проверить часы читального зала"),msg("b",2,"Завтра принесу список дежурств."),pay("c",1,3,25,"a","b")],"confirmed_primitives")
    ]
    rows.extend([
      case("reimburse-plan","Репетицию перенесли, аванс пора вернуть.","Вернуть часть денег и запланировать звонок",
          [pay("a",1,2,80),pl("b","Перенести встречу","Выбрать новую дату","a")],"confirmed_primitives"),
      case("note-split","Прямую доставку отменили.","Объяснить замену и распределить расходы",
          [msg("a",3,"Книги теперь выдаёт библиотека."),pay("b",1,2,40,"a"),pay("c",1,3,50,"a")],"confirmed_primitives"),
      case("two-questions","Завтра смена, два участника видели разные расписания.","Вначале уточнить оба времени",
          [msg("a",2,"Во сколько заканчивается разбор?"),msg("b",3,"Во сколько начинается следующая смена?","a")],"confirmed_primitives"),
      case("schedule-and-refund","Часть кружка вернула материалы, есть чеки.","Подготовить возврат по известной стоимости",
          [pl("a","Вернуть материалы","Уточнить оставшееся у кружка"),pay("b",1,2,60,"a"),msg("c",3,"Часть расходов возвращена.","b")],"confirmed_primitives"),
      case("incomplete-ownership","Предложен проект без ответа второго участника.","Приписать согласие и записать вклад",
          [*shared[:2],step("d","contribute",{"invite":"b","entry":"План встречи","minutes":30},["b"])],"missing_consent_gate"),
    ])
    for r in rows:r["goal_origin"]="authored fixture"
    for priority,available in [("rest",False),("coordinate",False),("coordinate",True)]:
        facts={"late_finish":True,"bus_still_running":available,"priority":priority}
        goal,steps,stop=choose(facts)
        r=case("rule-"+priority+("-bus" if available else "-nobus"),"После смены доступность автобуса известна.",goal,steps,
               stop if stop!="none" else "confirmed_primitives",stop=stop)
        r.update(facts=facts,goal_origin="local rule, not a model decision")
        rows.append(r)
    return copy.deepcopy(rows)
def choose(facts):
    # Executable minimal comparator: observed resource + personal preference.
    # No scenario identifier, score, answer key or future state supplied.
    if facts["priority"]=="rest":return "Не брать дополнительных дел",[],"quiet"
    if facts["late_finish"] and not facts["bus_still_running"]:
        return "Обменяться расписанием смен без поездки",[msg("a",3,"Когда завтра начинается смена?"),pl("b","Сверить расписания","Подождать ответ дежурного","a")],"none"
    return "Сохранить время следующего рейса",[pl("a","Мой путь после смены","Переписать время автобуса с табло")],"none"
if __name__=="__main__":print(canonical(fixtures()))
