"""Generate plan-mapped MediaWiki results from current pytest JUnit XML.
Never treats skipped/xfail as passed or marks UI scenarios successful.
"""
import argparse
import collections
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

BASE=Path(__file__).resolve().parent


def classify(tc):
    if tc.find("failure") is not None or tc.find("error") is not None:
        return "FAIL"
    sk=tc.find("skipped")
    if sk is not None:
        return "XFAIL" if sk.get("type")=="pytest.xfail" else "SKIP"
    return "PASS"


def esc(s):
    return str(s).replace("&","&amp;").replace("<","&lt;").replace(">","&gt;").replace("|","&#124;").replace("\n"," ")


def render(xml,label):
    root=ET.parse(xml).getroot()
    cases=json.loads((BASE/"case_index.json").read_text(encoding="utf-8"))
    counts=collections.Counter()
    by_id=collections.defaultdict(collections.Counter)
    regressions=collections.Counter()
    by_group=collections.defaultdict(collections.Counter)
    for tc in root.iter("testcase"):
        status=classify(tc)
        counts[status]+=1
        m=re.match(r"test_([BI])_(\d\d)_([PN])(?:_|$)",tc.get("name",""))
        if m:
            ident="-".join(m.groups())
            by_id[ident][status]+=1
            by_group[m[1]][status]+=1
        else:
            regressions[status]+=1
    def nums(c):
        return " || ".join(str(c[k]) for k in ("PASS","FAIL","XFAIL","SKIP"))
    out=["[[Gocase|На страницу проекта]]","","== Результаты автоматизированного тестирования ==",
         "",f"'''Окружение:''' {esc(label)}.","",
         "Прогоны выполнены с тестовой БД и тестовыми вложениями. Число проверок pytest не равно числу сценариев: один сценарий может содержать несколько параметризованных проверок. PASS означает успешную автоматизированную проверку; XFAIL — выявленное известное несоответствие; SKIP — проверка не выполнялась. Ни XFAIL, ни SKIP не считаются успешным выполнением требования.",
         "",'{| class="wikitable"',"! Набор !! PASS !! FAIL/ERROR !! XFAIL !! SKIP",
         "|-","| Существующая регрессия || "+nums(regressions),
         "|-","| Блочные (привязаны к Б-XX) || "+nums(by_group["B"]),
         "|-","| Интеграционные (привязаны к И-XX) || "+nums(by_group["I"]),
         "|-","! Итого || "+nums(counts), "|}",""]
    for group,title in [("A","Аттестационные тесты"),("B","Блочные тесты"),("I","Интеграционные тесты")]:
        out += [f"=== {title} ===","",'{| class="wikitable"']
        if group=="A":
            out += ["! Тест !! ФТ !! Состояние !! Комментарий"]
        else:
            out += ["! Тест !! ФТ !! PASS !! FAIL !! XFAIL !! SKIP !! Комментарий"]
        for c in cases:
            if c["id"][0]!=group: continue
            ft=esc(c["fields"].get("ФТ",""))
            name=c["title"].split(" — ")[0]
            ident=c["id"]
            out.append("|-")
            if group=="A":
                status="Не выполнено"
                if ident[2:4] in ("15","16"): status="Не реализовано (не запускался)"
                out.append(f"| {name} || {ft} || {status} || {esc(c['note'])}")
            else:
                r=by_id[ident]
                note=c["note"]
                if not r: note="Нет результата в этом прогоне. "+note
                out.append(f"| {name} || {ft} || {nums(r)} || {esc(note)}")
        out += ["|}",""]
    out += ["=== Незавершённые функциональные проверки ===","",
            "* ФТ-7.4–7.7: доставка изменений, разрешение конфликтов и офлайн-синхронизация не реализованы в проверенном архиве. Сценарии сохранены в плане.",
            "* ФТ-8.5: SVG, JSON, HTML, ZIP, RAR, FLAC и MOV — ожидаемые несоответствия в проверенном архиве; остальные форматы проверяются отдельно.",
            "* Аттестационные сценарии заполняются по реальному прогону Flutter Web. Проверки серверного API не заменяют проверки клиентского интерфейса.",
            "* Границы размера проверяются с уменьшенными лимитами и сверкой настроек. Файлы фактического размера 50, 100 и 500 МиБ остаются отдельным функциональным прогоном.",
            ""]
    return "\n".join(out)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("xml",type=Path)
    p.add_argument("--label",required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    a.out.write_text(render(a.xml,a.label),encoding="utf-8")
    print(a.out)
