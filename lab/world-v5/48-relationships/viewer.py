"""Render actual rows into one local, self-contained review page."""
import json

TEMPLATE = """<!doctype html>
<html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI World · Второе «да»</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f6f3eb;color:#20372f;font:16px/1.55 system-ui,sans-serif}
main{max-width:980px;margin:auto;padding:5vw 22px}small,label{font-weight:600}header{border-top:3px solid #165e52;padding-top:18px}
h1,h2{font-family:Georgia,serif;line-height:1.15;letter-spacing:-.035em}
h1{font-size:clamp(38px,6vw,72px);margin:12px 0 6px}h2{font-size:30px;margin:0 0 16px}
header p{max-width:68ch}section,fieldset{border:0;border-radius:14px;background:#fff;padding:24px;margin:18px 0}
fieldset{background:#e2eee6}fieldset p{margin:9px 0 0}select{font:inherit;border:1px solid #69877b;border-radius:6px;padding:8px;background:#fff;color:inherit}
input{width:21px;height:21px;accent-color:#175745}label,.tools{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.tools{gap:18px}th,td{text-align:right;padding:9px 4px;border-bottom:1px solid #ddd}
th:first-child{text-align:left}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
tr:last-child>*{border-bottom:none}.cases{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px}
article{border-top:2px solid #178972;padding-top:12px}article p{white-space:pre-line;margin:8px 0}
code{display:block;padding:14px;background:#18372e;color:#f5f6ea;white-space:pre-wrap;overflow-wrap:anywhere;border-radius:8px}
code span{display:inline-block;max-width:100%}@media(max-width:530px){code{font-size:13px}main{padding:22px 12px}fieldset,section{padding:16px}th,td{font-size:14px}}
</style><main>
<header><small>AI WORLD　/　ЛАБОРАТОРИЯ 48</small><h1>Второе «да»</h1>
<p id="world"></p><p>Это сравнение семи готовых прогонов MockMind, а не изменение вашей игры.
Настройки выбираются при создании нового мира. Встречи и дружба доступны независимо от романтического интереса.</p></header>
<fieldset><div class="tools"><label>Частота романов <select id="tempo">
<option value="">Обычная</option><option value="-rare">Реже</option><option value="-off">Выключены</option></select></label>
<label><input id="scope" type="checkbox">Только разнополые пары</label></div>
<p>Только новые романтические связи. Уже сложившиеся пары не меняются, партнёры не назначаются.</p></fieldset>
<div aria-live="polite"><section><h2>Что произошло</h2><table><thead><tr><th>В этом мире</th><th>R6</th><th id="arm">Выбор</th></tr></thead><tbody id="stats"></tbody></table>
<p>Отказ — решение человека в симуляции. Блокировка — запрос не прошёл проверку условий. Один мир не показывает распределение по населению.</p></section>
<section><h2>Записи из журнала</h2><div id="cases" class="cases"></div>
<p>Только синтетические жители. Предпочтения показаны для разбора опыта и не раскрываются соседям. Близость показана в обе стороны, отдельно для каждого. Пример дружбы — удачная встреча при одностороннем романтическом интересе, а не обязательный статус.</p>
<small>Повторить этот вариант из корня проекта</small><code id="command"></code></section></div>
</main><script>
const data=__ROWS__,byId=id=>document.getElementById(id);
const put=(el,tag,text)=>{let node=document.createElement(tag);node.textContent=text;el.append(node);return node};
function draw(){
 const other=byId("scope").checked,mode=(other?"C":"B")+byId("tempo").value;
 const a=data.A,r=data[mode];
 byId("arm").dataset.mode=mode;byId("arm").textContent="Новый мир";
 byId("world").textContent="Мир "+r.seed+" · "+r.n+" жителей на старте · "+r.days+" дней";
 const body=byId("stats");body.replaceChildren();
 const metrics=[
 ["Приглашения",x=>x.asks],["Приняты",x=>x.yes],["Отказы",x=>x.no],["Блокировки",x=>x.blocked],
 ["Пары без повторов",x=>x.pairs],["Одного пола / пары",x=>x.pairs?x.same+" / "+x.pairs:"нет пар"],
 ["Разрывы",x=>x.splits],["В паре / живы",x=>x.paired+" / "+x.alive]];
 for(const [label,get] of metrics){const row=put(body,"tr","");put(row,"th",label);put(row,"td",get(a));put(row,"td",get(r))}
 const likes={Women:"интерес к женщинам",Men:"интерес к мужчинам",Either:"интерес к обоим",Alone:"выбирает одиночество"};
 const cases=byId("cases");cases.replaceChildren();
 for(const [label,e] of [["Пара",r.pair],["Дружеская встреча",r.friend],["Отказ",r.refusal]]){
   let box=put(cases,"article","");put(box,"b",label);
   if(!e){put(box,"p","В этом прогоне примера нет.");continue;}
   put(box,"p",e.date+" · событие №"+e.seq);
   for(const p of e.people)put(box,"p","#"+p.id+" "+p.name+" ("+(p.sex==="female"?"Ж":"М")+", "+p.age+")\\nБлизость: "+p.closeness.toFixed(2)+" · "+likes[p.interest]);
   put(box,"small","Дней с взаимным контактом: "+e.history.dates);
 }
 const command="python3 lab/world-v5/48-relationships/run.py new --seed "+r.seed+" --people "+r.n+" --days "+r.days+" --frequency "+(byId("tempo").value.slice(1)||"regular")+(other?" --different-only":"");
 const box=byId("command");box.replaceChildren();
 for(const word of command.split(" ")){if(box.childNodes.length)box.append(" ");put(box,"span",word)}
}
byId("scope").addEventListener("change",draw);byId("tempo").addEventListener("change",draw);draw();
</script></html>
"""


def render(rows, out):
    parsed = {r["arm"]: r for r in rows}
    if set(parsed) != {"A", "B", "C", "B-rare", "C-rare", "B-off", "C-off"}:
        raise ValueError("missing mode")
    if len({(r["seed"],r["n"],r["days"],r["initial"]) for r in rows}) != 1:
        raise ValueError("different worlds")
    text = json.dumps(parsed, ensure_ascii=False).replace("<", "\\u003c")
    out.mkdir(parents=True)
    target = out / "index.html"
    target.write_text(TEMPLATE.replace("__ROWS__", text), encoding="utf-8")
    print(target.resolve().as_uri())
