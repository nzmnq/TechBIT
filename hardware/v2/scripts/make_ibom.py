#!/usr/bin/env python3
"""Складальна карта основного модуля: сторінка HTML, де поруч перелік деталей і плата.

  python scripts/make_ibom.py

Рядок під курсором підсвічує свої деталі на платі. Клацання на деталі знаходить її рядок, Shift і клацання на
площадці чи доріжці - усе її коло. Позначки «Є» і «Запаяно» браузер пам'ятає сам. Те, що не паяємо,
намальовано контуром і в перелік не входить. Сторінка працює без інтернету.

Запускати інтерпретатором Python із KiCad (потрібен pcbnew). Один раз поставити плагін InteractiveHtmlBom:

  python -m pip install --no-deps --target scripts/.pylib InteractiveHtmlBom==2.12.0

Пише kicad/main_module_v2/output/main_module_v2_ibom.html. Після кожної зміни плати запускати знову.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.normpath(os.path.join(HERE, "..", "kicad", "main_module_v2", "main_module_v2.kicad_pcb"))
PAGE = os.path.join(os.path.dirname(PCB), "output", "main_module_v2_ibom.html")

OPTIONS = [
    "--no-browser",
    "--dest-dir", "output", "--name-format", "%f_ibom",
    "--dnp-field", "kicad_dnp",                 # деталей з позначкою DNP у переліку немає
    "--blacklist", "TP*,H*,FID*",               # тест-пади, отвори й реперні знаки не паяємо
    "--sort-order", "R,C,FB,F,D,Q,U,L,SW,~,J",    # від низьких деталей до високих
    "--show-fields", "Value,Footprint,MPN",
    "--group-fields", "Value,Footprint,MPN",
    "--checkboxes", "Є,Запаяно", "--mark-when-checked", "Запаяно",
    "--layer-view", "F", "--bom-view", "left-right",    # усі деталі стоять згори
    "--show-fabrication",                       # позначення деталей у нас на шарі F.Fab
    "--highlight-pin1", "selected",
    "--include-nets", "--include-tracks",
]

TWEAKS = (
    # позначки зберігати за іменами деталей, а не за номером у списку: інакше після зміни плати вони з'їдуть
    ('[...refsSet].join(",")', '[...refsSet].map(i => pcbdata.footprints[i].ref).join(",")'),
    # клацання шукає деталь, а коло - лише з Shift: інакше площадки перехоплюють майже кожне клацання
    ("var net = netHitScan(layerdict.layer, ...v);",
     "var net = e.shiftKey ? netHitScan(layerdict.layer, ...v) : null;"),
    # DNP, тест-пади й отвори показувати контуром
    ('initBooleanSetting("dnpOutline", false', 'initBooleanSetting("dnpOutline", true'),
)


def main():
    sys.path.insert(0, os.path.join(HERE, ".pylib"))
    os.environ["INTERACTIVE_HTML_BOM_CLI_MODE"] = "1"       # без кнопки в KiCad і без вікон
    os.environ["INTERACTIVE_HTML_BOM_NO_DISPLAY"] = "1"
    try:
        from InteractiveHtmlBom.generate_interactive_bom import main as ibom
    except ImportError as e:
        raise SystemExit(f"{e}\nЯк поставити плагін, написано на початку {os.path.basename(__file__)}")
    sys.argv = [sys.argv[0], PCB] + OPTIONS
    ibom()
    with open(PAGE, encoding="utf-8") as f:
        page = f.read()
    for old, new in TWEAKS:
        if page.count(old) != 1:
            raise SystemExit(f"інша версія InteractiveHtmlBom: на сторінці немає «{old}»")
        page = page.replace(old, new)
    with open(PAGE, "w", encoding="utf-8", newline="") as f:
        f.write(page)
    print("готово:", PAGE)


if __name__ == "__main__":
    main()
