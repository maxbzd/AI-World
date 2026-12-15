"""Make an unlabelled paired review for another reader. No prefilled votes."""
from argparse import ArgumentParser
from pathlib import Path
import json
from random import SystemRandom

from cases import prompt
from evaluate import rows,check_record
from studio import HERE


def pairs(folder,series):
    left = rows(HERE/"evidence"/series)
    right = rows(HERE/"evidence/selector.jsonl")
    assert len(left)>=20 and len(right)==40
    result=[]
    for i in range(20):
        a,=[r for r in left if r["arm"]=="B" and r["index"]==i]
        b,=[r for r in right if r["arm"]=="C" and r["index"]==i]
        stories = [check_record(r) for r in (a,b)]
        if all(stories):
            result.append((i, [x["portrait"] for x in stories]))
    rand = SystemRandom()
    rand.shuffle(result)
    key = []
    pages = ["Прочитайте описание и две версии. Оцените каждую отдельно от 1 до 5: живость, "
             "логика, узнаваемость героя, сохранность фактов. Укажите конкретную деталь и "
             "выберите Л, П, ничью или «обе не подходят». Не оценивайте только длину."]
    for n,(i,options) in enumerate(result,1):
        order=[0,1]
        rand.shuffle(order)
        pages.extend([f"\n=== {n} ===",prompt(i)])
        for letter,j in zip(("Л","П"),order):
            p=options[j]
            pages.extend(["",letter,p["history"]["childhood"],p["biography"],
                          "Живость: __ Логика: __ Узнаваемость: __ Факты: __"])
        pages.append("Выбор: __ Конкретная деталь: ____________________")
        key.append({"pair":n,"case":i,"left":[series,"selector.jsonl"][order[0]]})
    folder.mkdir(exist_ok=False)
    (folder/"reader.txt").write_text("\n".join(pages)+"\n",encoding="utf8")
    (folder/"organizer.json").write_text(json.dumps(key,indent=2)+"\n",encoding="utf8")
    print(len(key),"пар. Читателю передайте только reader.txt. Ключ держите отдельно.")


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("empty_new_folder",type=Path)
    p.add_argument("--compact",action="store_true")
    args=p.parse_args()
    pairs(args.empty_new_folder, "run05.jsonl" if args.compact else "run3.jsonl")
