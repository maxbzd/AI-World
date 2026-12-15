"use strict";
const $ = (s, root=document) => root.querySelector(s);
const all = (s, root=document) => [...root.querySelectorAll(s)];
function node(tag,text,klass="") {
  const n = document.createElement(tag);
  n.textContent = text;
  n.className = klass;
  return n;
}
function button(title, action, selected) {
  const n = node("button", title);
  n.onclick = action;
  n.type = "button";
  n.setAttribute("aria-pressed", String(selected));
  return n;
}

const cities = {
  kyiv:"Киев", lviv:"Львов", odesa:"Одесса", kharkiv:"Харьков", dnipro:"Днепр",
  warsaw:"Варшава", krakow:"Краков", berlin:"Берлин", munich:"Мюнхен", prague:"Прага",
  london:"Лондон", new_york:"Нью-Йорк", san_francisco:"Сан-Франциско", toronto:"Торонто",
  istanbul:"Стамбул", dubai:"Дубай", tbilisi:"Тбилиси", tel_aviv:"Тель-Авив",
  barcelona:"Барселона", rome:"Рим", paris:"Париж", amsterdam:"Амстердам", stockholm:"Стокгольм",
  vilnius:"Вильнюс", lisbon:"Лиссабон", hurghada:"Хургада", bangkok:"Бангкок", tokyo:"Токио",
  moscow:"Москва", minsk:"Минск", shanghai:"Шанхай", mumbai:"Мумбаи", lagos:"Лагос", sao_paulo:"Сан-Паулу"
};
const names = {energy:"Энергия", rent:"Аренда", transit:"Цена и время между городами"};
const ranges = {energy:[-12,12], rent:[-80,80], transit:[-80,300]};
const days = [1,7,30,90];
const anchor = Date.UTC(2019,0,1);
const cityName = id => cities[id] || id;
const area = ids => ids.length ? ids.map(cityName).join(", ") : "Весь мир";
const fmt = v => v == null ? "—" : v.toLocaleString("ru-RU", {maximumFractionDigits:2});
const money = v => fmt(v/100)+" ₴";
const date = (warm,day=1) => new Date(anchor+(warm+day-1)*86400000).toISOString().slice(0,10);
let city = false;
function rule(kind,amount,scope=[],start=1,days=30,every=1) {
  return {kind, amount, cities:scope, start, days, every, stop:null};
}
function add(item) {
  const row = $("#rule").content.firstElementChild.cloneNode(true);
  const f = k => $("."+k,row);
  for (const key of ["kind","amount","start","days","every","stop"])
    f(key).value = item[key] ?? "";
  f("kind").onchange = () => {
    if (f("kind").value !== "energy") f("every").value = 1;
    preview();
  };
  f("remove").onclick = () => { row.remove(); preview(); };
  for (const [key,title] of Object.entries(cities)) {
    const wrap = node("label","");
    const n = document.createElement("input");
    Object.assign(n,{type:"checkbox",value:key,checked:item.cities.includes(key)});
    wrap.append(n, title);
    f("cities").append(wrap);
  }
  $("#rules").append(row);
  preview();
}
function current() {
  return {
    seed:$("#seed").valueAsNumber, residents:$("#size").valueAsNumber,
    warm:($("#when").valueAsNumber-anchor)/86400000,
    rules:all(".rule").map(row => {
      const n = k => $("."+k,row).valueAsNumber;
      return {kind:$(".kind",row).value, amount:n("amount"), start:n("start"),
        days:n("days"), every:n("every"), stop:Number.isNaN(n("stop"))?null:n("stop"),
        cities:all(":checked",row).filter(e=>e.type==="checkbox").map(e=>e.value)};
    })
  };
}
function describe(r) {
  const quantity = (r.amount>0?"+":"")+r.amount+(r.kind==="energy" ? " ед." : "%");
  const last = Math.min(r.stop??90, r.start+r.days-1);
  const timing = last<r.start ? "отменено" : "дни "+r.start+"–"+last+
    (r.every>1 ? " · шаг "+r.every+" дн." : "");
  return names[r.kind]+" "+quantity+" · "+area(r.cities)+" · "+timing;
}
function preview() {
  const cfg = current();
  const box = $("#preview");
  box.replaceChildren();
  $("#add").disabled = cfg.rules.length >= 6;
  if (!cfg.rules.length) box.append(node("p","Без новых правил: обе истории должны совпасть."));
  all(".rule").forEach((row,i)=>{
    const r = cfg.rules[i];
    const amount = $(".amount",row);
    [amount.min,amount.max] = ranges[r.kind];
    amount.setCustomValidity(r.amount===0 ? "Введите ненулевую поправку" : "");
    $(".days",row).max = 91-r.start;
    $(".every",row).parentElement.hidden = r.kind!=="energy";
    $("summary",row).textContent = area(r.cities);
    for (const n of all("input[type=checkbox]",row)) n.disabled = !n.checked && r.cities.length>=8;
    const ok = all("input",row).every(x=>x.validity.valid);
    const p = node("p", ok?describe(r):"Проверьте силу и срок закона №"+(i+1),ok?"law":"bad");
    box.append(p);
  });
}
function preset(type) {
  $("#rules").replaceChildren();
  const here = city ? ["kyiv"] : [];
  if (type!=="clear") {
    const crisis = type==="storm";
    add(rule("rent",crisis?60:-40,["kyiv"]));
    add(rule("energy",crisis?-7:5,crisis?["kyiv"]:here,2,21,2));
    add(rule("transit",crisis?120:-50,here));
  }
  preview();
}
$("#god").onclick = () => {
  $("#entrance").hidden = !$("#entrance").hidden;
  $("#god").setAttribute("aria-expanded",String(!$("#entrance").hidden));
};
for (const id of ["city","world"]) $("#"+id).onclick = () => {
  city = id==="city";
  for (const key of ["city","world"]) $("#"+key).setAttribute("aria-pressed",String(key===id));
  for (const n of all(".cities input")) n.checked = city && n.value==="kyiv";
  if (!all(".rule").length) add(rule("energy",5,city?["kyiv"]:[]));
  preview();
};
for (const id of ["clear","storm","spring"]) $("#"+id).onclick = () => preset(id);
$("#inputs").oninput = preview;
$("#add").onclick = () => add(rule("energy",5,city?["kyiv"]:[],1,7));
preset("storm");

async function api(path,payload) {
  const r = await fetch(path, payload ? {method:"POST",headers:{"Content-Type":"application/json"},
                                        body:JSON.stringify(payload)} : {});
  const value = await r.json();
  if (!r.ok) throw Error(value.error || "Сервер отклонил запрос");
  return value;
}
let busy = false, remoteId, report, pos = 3, lane = "", timer, request = 0, viewId = 0;
function message(text, failed=false) {
  $("#notice").className = failed?"bad":"";
  $("#notice").textContent = text || "";
}
const warn = err => message(err.message,true);
function lock(state) {
  busy = state;
  $("#inputs").disabled = state;
  $("#cancel").hidden = !state;
  $("#city").disabled = $("#world").disabled = state;
}
async function poll() {
  try {
    const s = await api("state");
    const pick = $("#archive"), prev = pick.value;
    pick.replaceChildren(...s.archive.map(id=>new Option(id,id)));
    if (s.archive.includes(prev)) pick.value = prev;
    if (!pick.length) pick.add(new Option("Пока пусто",""));
    $("#open").disabled = !pick.value;
    const finished = busy && !s.busy;
    lock(s.busy);
    if (s.busy || finished || s.error) message(s.error || s.step,!!s.error);
    if (s.busy) setTimeout(poll,500);
    else if (s.id && s.id!==remoteId) {
      remoteId = pick.value = s.id;
      await openRun(s.id,finished);
    }
  } catch(err) {
    warn(err);
    if (busy) setTimeout(poll,2000);
  }
}
$("form").onsubmit = async e => {
  e.preventDefault();
  if (busy) return;
  const cfg = current();
  stop();
  lock(true);
  message("Сверяем условия…");
  try {
    await api("run",cfg);
    await poll();
  } catch(err) { lock(false); warn(err); }
};
$("#cancel").onclick = async () => {
  try { await api("cancel",{}); message("Останавливаем…"); } catch(err) { warn(err); }
};
$("#open").onclick = () => openRun($("#archive").value,true).catch(warn);
async function openRun(id,focus) {
  const token = ++viewId;
  const r = await api("view?id="+encodeURIComponent(id));
  if (token!==viewId) return;
  stop();
  report = r;
  pos = 3;
  lane = "";
  $("#results").hidden = false;
  $("#empty").hidden = true;
  $("#caption").textContent = r.id+" · А/А совпало · "+r.seconds+" с";
  $("#who").replaceChildren(...Object.entries(r.seed.people).map(([id,x])=>new Option(x.name+" №"+id,id)));
  $("#who").value = r.stories[0] || $("#who").value;
  render();
  if (focus) $("#results").focus();
}
function stop() {
  clearTimeout(timer);
  timer = null;
  $("#play").textContent = "▷ Смотреть";
}
function play() {
  render();
  if (pos===3) return stop();
  $("#play").textContent = "Ⅱ Пауза";
  timer = setTimeout(()=>{ pos++; play(); },4500/Number($("#speed").value));
}
$("#play").onclick = () => { if (timer) return stop(); if (pos===3) pos=0; play(); };
$("#speed").onchange = () => { if (timer) { stop(); play(); } };
const selected = () => lane?[lane]:["a","b"];
const branch = key => key==="a"?"А":"Б";
const sample = key => report[key].samples[pos];
function render() {
  const r = report, cfg = r.config;
  $("#date").textContent = "День "+days[pos]+" · "+date(cfg.warm,days[pos]);
  $("#days").replaceChildren(...days.map((d,i)=>button("+"+d,()=>{
    stop(); pos=i; render();
  },i===pos)));
  $("#lanes").replaceChildren(...["","a","b"].map((k,i)=>button(
    ["Сравнить","Открыть А","Открыть Б"][i],()=>{ lane=k; render(); },k===lane
  )));
  const proof = $("#proof");
  const evidence = sample("a");
  proof.replaceChildren(node("p","Мир №"+cfg.seed+" · "+cfg.residents+" чел. · "+date(cfg.warm)),
    ...cfg.rules.map(x=>node("p",describe(x))));
  proof.append(node("p",cfg.rules.length?"Поправок энергии за 90 дней: "+r.b.pulses:"Без вмешательства"),
    node("p","Снимок SHA-256: "+r.source_sha),node("p","А/А · на выбранный день: "+
      evidence.seq+" событий · SHA-256 "+evidence.journal),
    node("p","Состояние "+evidence.state+" · деньги "+evidence.money+" · обязательства "+evidence.commitments));
  const table = node("table","");
  function row(title,read,tag="td") {
    const tr = node("tr","");
    tr.append(node("th",title));
    for (const k of selected()) tr.append(node(tag,read(sample(k).stats,k),k));
    table.append(tr);
  }
  row("На конец дня",(_,k)=>branch(k),"th");
  for (const [title,key] of [["Живы","alive"],["С окладом","jobs"],["Фирмы","supply"],
      ["Охват услуг","access"],["Пары","pairs"],["Применения идей","uses"],["Средняя энергия","energy"]])
    row(title,s=>fmt(s[key]));
  row("Наличные",s=>money(s.cash));
  row("По городам",s=>Object.entries(s.cities).map(([c,n])=>cityName(c)+" "+n).join(" · "));
  const habits = new Set(selected().flatMap(k=>Object.keys(sample(k).stats.habits)));
  if (!habits.size) row("Привычки",()=>"Нет сводки");
  for (const h of habits) row("Неделя · "+h,s=>fmt(s.habits[h]||0));
  $("#numbers").replaceChildren(table);
  $("#stories").replaceChildren(...r.stories.map(id=>{
    const who = r.seed.people[id];
    const box = button(who.name,()=>{ $("#who").value=id; render(); },id===Number($("#who").value));
    box.append(node("small",cityName(who.city)+" · "+who.age+" лет"));
    for (const k of selected()) {
      const now = sample(k).people[id];
      box.append(node("span",branch(k)+" · "+(now.alive?money(now.cash):"не в живых"),k));
    }
    return box;
  }));
  events().catch(warn);
}
$("#who").onchange = render;
async function events() {
  const token = ++request, person = $("#who").value;
  const box = $("#events");
  box.replaceChildren(node("p","Читаем журналы…"));
  const contents = await api("events?"+new URLSearchParams({who:person,id:report.id,sample:pos}));
  if (token!==request) return;
  box.replaceChildren();
  for (const k of selected()) {
    const x = sample(k).people[person], stream = node("div","");
    stream.append(node("h3",branch(k)+" · "+x.name,k),
      node("p",cityName(x.city)+" · "+x.age+" лет · "+(x.job||"без профессии")),
      node("p",money(x.cash)+" · энергия "+fmt(x.energy)+" · "+(x.partner?"партнёр №"+x.partner:"без пары")));
    if (!contents[k].length) stream.append(node("p","Нет записей выбранных видов."));
    for (const event of contents[k]) {
      stream.append(node("small",event.at+" · №"+event.seq),node("p",event.text));
    }
    box.append(stream);
  }
}
poll();
