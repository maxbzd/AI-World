"""Two extra illustrations. Set the fictional profile's prose as well as its job."""
from pathlib import Path
import sys

from browser import QUERY, back, desktop, ids, open_focused, settle, shot, viewer, world


def demo(call):
    def request(path, body=None):
        if path.endswith("/start"):
            person = next(r for r in body["people"] if r["id"] == 137)
            portrait = person["portrait"]
            portrait["headline"] = "По звону колёс отличает Оболонь от Подола."
            portrait["essence"] = (
                "Я Марта Зарічна. Записываю, как звучит Киев в разное время суток. "
                "Вчера в депо дали послушать звонок вагона, которого уже нет на линии."
            )
            portrait["biography"] = (
                "Марте 29 лет. Она живёт на Оболони и ведёт звуковой архив киевских трамваев. "
                "Её дед был настройщиком клавесинов. От него ей достался катушечный магнитофон, "
                "на который она записала первую коллекцию городских звуков."
            )
        return call(path, body)
    return world(request, 150, custom=True)


if __name__ == "__main__":
    out = Path(sys.argv[2])
    with desktop(sys.argv[1]) as (browser, base, call):
        demo(call)
        p, errors, dossiers = viewer(browser, base, 1440)
        p.fill("#pp-q", "настройщиком клавесинов")
        assert 137 not in ids(p)
        p.select_option("#pp-city", "kyiv")
        p.select_option("#pp-age", "25-39")
        p.fill("#pp-q", QUERY)
        assert ids(p) == [137]
        p.press("#pp-save", "Enter")
        p.fill("#pp-label", "Трамваи Киева")
        settle(p)
        shot(p, out, "save")
        p.press("#pp-label", "Enter")
        assert not dossiers and p.input_value("#pp-group") == "Трамваи Киева"
        p.press("#pp-q", "Enter")
        open_focused(p, 137)
        p.locator("#dr-body").get_by_text("настройщиком клавесинов", exact=False).first.wait_for()
        assert "Я Марта Зарічна" in p.inner_text("#dr-body .essence")
        settle(p)
        shot(p, out, "dossier")
        back(p, 137)
        assert not errors and ids(p) == [137] and len(dossiers) == 1
        p.close()
        print("No job inferred from grandfather's occupation; save → dossier → group OK")
