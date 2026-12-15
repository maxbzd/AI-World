"""Windows: interactive fictional character, local narration, manual copy only."""
import argparse
import json
from pathlib import Path
import sys
from urllib.error import HTTPError

from dossier import PATHS, assemble, digest, leaves, plan, revise, trace, supporting
from facts import outline
from runtime import SHA05, SHA3, Local
from scenes import generate
from selector import Selector, select
from studio import compact
from transfer import listing, import_copy


def file_dialog(label, mask):
    try:
        import tkinter as tk
        from tkinter import filedialog
        app = tk.Tk()
    except Exception as exc:
        raise ValueError("Нет выбора файла: установите Tcl/Tk или укажите --exe и --model.") from exc
    try:
        app.withdraw()
        value = filedialog.askopenfilename(parent=app, title=label, filetypes=[(label,mask)])
        if not value:
            raise ValueError("Выбор отменён")
        return Path(value)
    finally:
        app.destroy()


def confirm(message, token):
    return input(f"{message} Введите {token} или Enter для отмены: ").strip()==token


def show_card(f, card, selected, changes, free=False):
    by, missing = trace(f,card,selected,changes,free)
    print("\nДосье. Всё, кроме ваших фактов, это предложения, не биографические сведения.")
    for key,value in leaves(card).items():
        print(f"{key} · {compact(value)}  [{by[key]}]")
    print("Пустые или неприменимые поля:",", ".join(missing) or "нет")
    print("ID назначит копия мира. Ограничения в тексте не меняют движок симуляции.")
    print("Версия",digest(card)[:12])
    portrait = card["portrait"]
    print("\n",portrait["headline"], "\n", portrait["history"]["childhood"],
          "\n",portrait["biography"],"\n",portrait["essence"],sep="")


def main(a):
    text = a.description.read_text(encoding="utf8-sig") if a.description else input(
        "Опишите вымышленного героя одной строкой (пример в README):\n> ")
    f = plan(text)
    print("Факты и ограничения:", compact(f))
    print("Не указаны:", ", ".join(k for k in PATHS if k not in f) or "нет")
    if a.prose:
        print("Опыт B: модель напишет два эпизода через локальный llama-server. "
              "Возможны ошибки и грубые фразы. Только просмотр, без импорта.")
    else:
        print("Модель выбирает две готовые сцены. Остальные пробелы заполняет код как явные предложения.")
    if not confirm("Запустить локальный подбор?", "ДА"):
        return
    tool = "llama-server" if a.prose else "llama-completion"
    exe = a.exe or file_dialog(tool + " из b13331", tool + ".exe")
    weights = a.model or file_dialog("Локальная Qwen2.5 Instruct Q4_K_M", "*.gguf")
    expected = SHA3 if a.large else SHA05
    engine = (Local if a.prose else Selector)(exe,weights,expected,a.tmpfs)
    print(f"Свободно {engine.free} МиБ. Проверен SHA-256:", expected)
    seed = int(digest(f)[:8],16) % 2_000_000_000 if a.seed is None else a.seed
    if not 0<=seed<=2_000_000_000:
        raise ValueError("Seed от 0 до 2000000000")
    if a.prose:
        with engine as model:
            parts, logs = generate(model.ask,outline(f),seed,on_step=lambda x:
                print(x["block"],x["attempt"]+1,x["problem"] or "формат принят",x["ms"],"мс"))
        if len(parts)!=2:
            raise ValueError("Нет полной пары сцен. Не заменяю её готовым текстом")
        print("Только черновик. Перепроверьте хронологию, родство, профессию и место действия.")
        picks = supporting(seed)
        show_card(f,assemble(f,picks,seed,parts),picks,[],free=True)
        print("Свободная проза не прошла допуск к импорту. Игра не изменена.")
        return
    selected, log = select(engine.ask,outline(f),seed,lambda row:
        print(row["block"], row["attempt"]+1, row["problem"] or row.get("text"),row["ms"],"мс"))
    if len(selected)!=2:
        raise ValueError("Остановка без подмены. Не получен блок: " + log[-1]["block"])
    print(f"Seed: {seed}. Выбранные модули: M{selected['memory']+1}, D{selected['choice']+1}.")
    card = assemble(f,selected,seed)
    changes = []
    locked = {PATHS[k] for k in f}
    show_card(f,card,selected,changes)
    while True:
        request = input("\nТочная правка (например «Рост: 168 см») или Enter, чтобы закончить:\n> ").strip()
        if not request:
            break
        try:
            newer,delta = revise(card,request,(),f)
            path,old,new = delta
            print(f"{path}: {compact(old)} → {compact(new)}. Других изменений: 0.")
            protected = path in locked
            if confirm("Разрешить замену указанного факта?" if protected else "Принять эту правку?",
                       "ЗАМЕНА" if protected else "ДА"):
                changes.append(delta)
                locked.add(path)
                card = newer
                show_card(f,card,selected,changes)
            else:
                print("Предложение отброшено.")
        except ValueError as err:
            print("Карточка не изменилась.",err)
    if changes:
        print("Принятые изменения:",compact(changes))
    if a.export and confirm(f"Сохранить локальный отчёт с досье {a.export}?", "ФАЙЛ"):
        by,missing = trace(f,card,selected,changes)
        with a.export.open("x",encoding="utf8") as file:
            json.dump(dict(card=card,origins=by,empty=missing,changes=changes,seed=seed,
                           choices=selected,sha=digest(card)),file,ensure_ascii=False,indent=2)
    if not confirm("Открыть список закрытых миров R6 на этом компьютере?", "МИР"):
        print("Закрыто без записи в игру.")
        return
    worlds = listing(a.port)
    for w in worlds:
        print(w["id"], w["name"], w["date"], w["residents"])
    source = input("ID источника или Enter для выхода: ").strip()
    if not source:
        return
    mode = input("Состав не запущен: СТУДИЯ. Уже играли: ИГРА. Иначе Enter: ").strip()
    if mode in {"СТУДИЯ","ИГРА"}:
        print(import_copy(a.port,source,card,mode=="ИГРА",confirm))


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("exe","model","description","export"):
        p.add_argument("--"+arg,type=Path)
    p.add_argument("--large",action="store_true",help="Qwen2.5 3B, только для исследования по лицензии Qwen")
    p.add_argument("--prose",action="store_true",help="Режим B, только экспериментальный просмотр")
    p.add_argument("--tmpfs",action="store_true",help="Research only: GGUF already in Linux tmpfs")
    p.add_argument("--seed",type=int)
    p.add_argument("--port",type=int,default=8877)
    if sys.version_info < (3,11):
        sys.exit("Нужен Python 3.11 или новее.")
    try:
        args=p.parse_args()
        if args.prose and args.export:
            p.error("В опыте B доступен только просмотр")
        main(args)
    except HTTPError as e:
        sys.exit(f"Остановка: R6 HTTP {e.code}. Проверьте режим Студия/Игра и состояние копии, прежде чем повторять.")
    except MemoryError as e:
        sys.exit(f"Остановка: {e}")
    except (KeyboardInterrupt,EOFError,ValueError,RuntimeError,OSError,KeyError,TypeError) as e:
        sys.exit(f"Остановка: {e}. Если импорт уже начался, проверьте копию; не повторяйте запись вслепую.")
