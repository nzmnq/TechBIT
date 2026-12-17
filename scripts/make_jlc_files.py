#!/usr/bin/env python3
"""Готує файли плат TechBIT v2 для замовлення в JLCPCB.

  python scripts/make_jlc_files.py                   осьовий вузол
  python scripts/make_jlc_files.py main_module_v2    основний модуль на 4 колеса
  python scripts/make_jlc_files.py cab_radio_v2      пристрій у прикурювачі, верхня плата
  python scripts/make_jlc_files.py cab_power_v2      пристрій у прикурювачі, нижня плата
  python scripts/make_jlc_files.py cab_screen_v2     кабінний прилад з екраном 3,5"

Поза macOS потрібна змінна KICAD_CLI: шлях до kicad-cli.

Створює в kicad/<плата>/output/:
  gerbers/                       Gerber (розширення Protel, без X2) і свердління Excellon
  <плата>_rev<X>_gerbers.zip     архів для завантаження: плата і трафарет (шар F.Paste)
  jlcpcb/<плата>_bom_jlc.csv     BOM: Comment, Designator, Footprint, LCSC Part #
  jlcpcb/<плата>_cpl_jlc.csv     CPL: Designator, Mid X, Mid Y, Layer, Rotation

BOM і CPL потрібні лише для монтажу на заводі. Основний модуль паяємо самі (JLCPCB не доставляє
змонтовані плати в Україну), тому для нього їх немає: див. таблицю BOARDS.

Перед експортом скрипт проганяє DRC зі звіркою схеми; якщо є зауваження, файлів не створює.

У BOM і CPL потрапляють лише деталі, які монтує завод: SMD з номером LCSC у схемі
(поле LCSC задає таблиця PARTS у gen_axle_node_v2.py). Клемники, J7, модуль U7 і L2 (DNP)
туди не входять.

Кути в CPL виправлено під бібліотеку JLCPCB (таблиця ROTATION). Це типові поправки,
тому перед оплатою обов'язково перевірити розміщення в переглядачі JLCPCB.
"""
import csv
import os
import re
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))

# плата -> (ревізія, чи монтує завод)
BOARDS = {
    "axle_node_v2": ("B", True),
    "main_module_v2": ("A", False),
    "cab_radio_v2": ("A", False),
    "cab_power_v2": ("A", False),
    "cab_screen_v2": ("A", False),
}
NAME = sys.argv[1] if len(sys.argv) > 1 else "axle_node_v2"
if NAME not in BOARDS:
    raise SystemExit(f"невідома плата {NAME}; є: " + ", ".join(BOARDS))
REV, ASSEMBLY = BOARDS[NAME]
PRJ = os.path.normpath(os.path.join(HERE, "..", "kicad", NAME))
CLI = os.environ.get("KICAD_CLI", "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli")
OUT = os.path.join(PRJ, "output")
SCH = os.path.join(PRJ, NAME + ".kicad_sch")
PCB = os.path.join(PRJ, NAME + ".kicad_pcb")

LAYERS = "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts"

# Поправка кута: KiCad і бібліотека JLCPCB по-різному задають нульове положення корпусу.
ROTATION = [
    (r"^T?SOT-23", 180),
    (r"^SOIC-", 270),
    (r"^TSSOP-", 270),
    (r"^QFN-", 270),
]


def run(*args):
    subprocess.run([CLI, *args], check=True, capture_output=True)


def check():
    """DRC зі звіркою схеми: із помилками замовляти не можна."""
    res = subprocess.run([CLI, "pcb", "drc", "--severity-all", "--schematic-parity", "--refill-zones",
                          "--exit-code-violations", "-o", os.devnull, PCB],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode:
        raise SystemExit("DRC не пройдено, файлів не створено:\n" + res.stdout + res.stderr)


def gerbers():
    gdir = os.path.join(OUT, "gerbers")
    shutil.rmtree(gdir, ignore_errors=True)
    os.makedirs(gdir)
    run("pcb", "export", "gerbers", "-o", gdir + "/", "--layers", LAYERS, "--no-x2",
        "--no-netlist", "--subtract-soldermask", PCB)
    run("pcb", "export", "drill", "-o", gdir + "/", "--format", "excellon",
        "--drill-origin", "absolute", "--excellon-zeros-format", "decimal",
        "--excellon-oval-format", "alternate", "-u", "mm", "--excellon-separate-th", PCB)
    for f in os.listdir(gdir):
        if f.endswith(".gbrjob"):
            os.remove(os.path.join(gdir, f))
    zpath = os.path.join(OUT, f"{NAME}_rev{REV}_gerbers.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(gdir)):
            z.write(os.path.join(gdir, f), f)
    return zpath, len(os.listdir(gdir))


def bom(jdir):
    raw = os.path.join(jdir, "_bom_raw.csv")
    run("sch", "export", "bom", "--fields", "Reference,Value,Footprint,LCSC,MPN,${DNP}",
        "--labels", "Refs,Value,Footprint,LCSC,MPN,DNP", "--group-by", "Value,Footprint,LCSC",
        "--ref-range-delimiter", "", "-o", raw, SCH)
    rows, mounted, skipped = [], set(), []
    for r in csv.DictReader(open(raw, encoding="utf-8")):
        refs = [x.strip() for x in r["Refs"].split(",")]
        if not r["LCSC"] or r["DNP"]:
            skipped += refs
            continue
        package = r["Footprint"].split(":")[-1]
        mounted.update(refs)
        same = next((x for x in rows if x[3] == r["LCSC"]), None)
        if same:                                   # та сама деталь під двома номіналами схеми
            same[1] += "," + ",".join(refs)
            continue
        rows.append([f'{r["Value"]} ({r["MPN"]})', ",".join(refs), package, r["LCSC"]])
    os.remove(raw)
    path = os.path.join(jdir, NAME + "_bom_jlc.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, quoting=csv.QUOTE_ALL)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        w.writerows(rows)
    return path, rows, mounted, skipped


def cpl(jdir, mounted):
    raw = os.path.join(jdir, "_pos_raw.csv")
    run("pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "both",
        "--exclude-dnp", "-o", raw, PCB)
    rows, seen = [], set()
    for r in csv.DictReader(open(raw, encoding="utf-8")):
        if r["Ref"] not in mounted:
            continue
        rot = float(r["Rot"])
        for pattern, corr in ROTATION:
            if re.match(pattern, r["Package"]):
                rot += corr
                break
        rows.append([r["Ref"], f'{float(r["PosX"]):.4f}mm', f'{float(r["PosY"]):.4f}mm',
                     "Top" if r["Side"] == "top" else "Bottom", f"{rot % 360:g}"])
        seen.add(r["Ref"])
    os.remove(raw)
    missing = mounted - seen
    if missing:
        raise SystemExit("у BOM є, а на платі немає: " + " ".join(sorted(missing)))
    path = os.path.join(jdir, NAME + "_cpl_jlc.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, quoting=csv.QUOTE_ALL)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        w.writerows(rows)
    return path, rows


def main():
    check()
    print("drc: 0")
    zpath, nfiles = gerbers()
    print(f"gerbers: {nfiles} files -> {zpath}")
    if not ASSEMBLY:
        return
    jdir = os.path.join(OUT, "jlcpcb")
    os.makedirs(jdir, exist_ok=True)
    bpath, brows, mounted, skipped = bom(jdir)
    print(f"bom: {len(brows)} rows, {len(mounted)} parts -> {bpath}")
    print("not assembled by the factory:", " ".join(sorted(skipped)))
    cpath, crows = cpl(jdir, mounted)
    print(f"cpl: {len(crows)} placements -> {cpath}")


if __name__ == "__main__":
    main()
