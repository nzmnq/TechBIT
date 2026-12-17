#!/usr/bin/env python3
"""Генератор схеми осьового вузла TechBIT v2 (KiCad 10).

Створює в v2/kicad/axle_node_v2/:
  axle_node_v2.kicad_pro / .kicad_sch   - проєкт і кореневий аркуш
  power / bus_can / afe / temp / mcu .kicad_sch - п'ять підаркушів
  TechBIT_v2.kicad_sym + sym-lib-table  - власні символи

Після генерації скрипт перевіряє себе: експортує нетлист через kicad-cli
і порівнює його з таблицею EXPECTED (кожен вивід -> очікуване коло).

Усі координати на аркушах задані в кроках сітки 1,27 мм.
Запуск:  python3 v2/scripts/gen_axle_node_v2.py
"""
import copy
import json
import os
import re
import subprocess
import sys
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.normpath(os.path.join(HERE, "..", "kicad", "axle_node_v2"))
KICAD = os.environ.get("KICAD_APP", "/Applications/KiCad/KiCad.app/Contents")
SYMDIR = os.environ.get("KICAD_SYMBOL_DIR", KICAD + "/SharedSupport/symbols")
CLI = os.environ.get("KICAD_CLI", KICAD + "/MacOS/kicad-cli")
PROJECT = "axle_node_v2"
LIB = "TechBIT_v2"
U = 1.27
DATE = "2026-12-09"
REV = "B"
SCH_VERSION = "20260306"
NS = uuid.UUID("7b0b7b06-1c2f-4f4e-9d6e-a41e0de0b202")


def uid(key):
    return str(uuid.uuid5(NS, key))


ROOT_UUID = uid("root")


# ----------------------------------------------------------------- S-вирази
class Q(str):
    """Рядок у лапках (вміст зберігається вже екранованим)."""


def q(s):
    return Q(s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n"))


def parse(s):
    stack = [[]]
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c == "(":
            stack.append([])
            i += 1
        elif c == ")":
            done = stack.pop()
            stack[-1].append(done)
            i += 1
        elif c.isspace():
            i += 1
        elif c == '"':
            j = i + 1
            while s[j] != '"':
                j += 2 if s[j] == "\\" else 1
            stack[-1].append(Q(s[i + 1:j]))
            i = j + 1
        else:
            j = i
            while j < n and not s[j].isspace() and s[j] not in "()":
                j += 1
            stack[-1].append(s[i:j])
            i = j
    return stack[0][0]


def dump(t, ind=0):
    pad = "\t" * ind
    if not isinstance(t, list):
        return pad + (f'"{t}"' if isinstance(t, Q) else str(t))
    if not any(isinstance(e, list) for e in t):
        return pad + "(" + " ".join(f'"{e}"' if isinstance(e, Q) else str(e) for e in t) + ")"
    head = []
    rest = []
    for e in t:
        if isinstance(e, list) or rest:
            rest.append(e)
        else:
            head.append(f'"{e}"' if isinstance(e, Q) else str(e))
    out = [pad + "(" + " ".join(head)]
    out += [dump(e, ind + 1) for e in rest]
    out.append(pad + ")")
    return "\n".join(out)


def child(t, name):
    for e in t:
        if isinstance(e, list) and e and e[0] == name:
            return e
    return None


# ------------------------------------------------------- бібліотека символів
_libtext = {}
_symcache = {}
CUSTOM = {}


def _chunk(lib, name):
    if lib not in _libtext:
        with open(os.path.join(SYMDIR, lib + ".kicad_sym"), encoding="utf-8") as f:
            _libtext[lib] = f.read()
    s = _libtext[lib]
    m = re.search(r'\n\t\(symbol "%s"\n' % re.escape(name), s)
    if not m:
        raise KeyError(f"{lib}:{name} not found in KiCad library")
    i = m.start() + 2
    depth, j, inq = 0, i, False
    while True:
        c = s[j]
        if inq:
            if c == "\\":
                j += 1
            elif c == '"':
                inq = False
        elif c == '"':
            inq = True
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                break
        j += 1
    return s[i:j + 1]


def _load_std(lib, name):
    tree = parse(_chunk(lib, name))
    ext = child(tree, "extends")
    if not ext:
        return tree
    pname = str(ext[1])
    parent = copy.deepcopy(_load_std(lib, pname))
    parent[1] = Q(name)
    cprops = {str(e[1]): e for e in tree if isinstance(e, list) and e[0] == "property"}
    out = []
    seen = set()
    for e in parent:
        if isinstance(e, list) and e[0] == "property":
            k = str(e[1])
            seen.add(k)
            out.append(copy.deepcopy(cprops.get(k, e)))
        elif isinstance(e, list) and e[0] == "symbol":
            e[1] = Q(name + str(e[1])[len(pname):])
            out.append(e)
        else:
            out.append(e)
    # властивості нащадка, яких немає у предка, вставляємо перед графікою
    extra = [copy.deepcopy(v) for k, v in cprops.items() if k not in seen]
    if extra:
        idx = next(i for i, e in enumerate(out) if isinstance(e, list) and e[0] == "symbol")
        out[idx:idx] = extra
    return out


def get_symbol(lib_id):
    """Дерево символу; верхнє ім'я без префікса бібліотеки."""
    if lib_id in _symcache:
        return _symcache[lib_id]
    lib, name = lib_id.split(":", 1)
    tree = CUSTOM[name] if lib == LIB else _load_std(lib, name)
    _symcache[lib_id] = tree
    return tree


def sym_pins(tree):
    """[(unit, number, x_mm, y_mm)] - точки підключення в координатах символу (Y вгору)."""
    res = []
    for e in tree:
        if isinstance(e, list) and e[0] == "symbol":
            m = re.search(r"_(\d+)_(\d+)$", str(e[1]))
            unit = int(m.group(1))
            for p in e:
                if isinstance(p, list) and p[0] == "pin":
                    at = child(p, "at")
                    res.append((unit, str(child(p, "number")[1]), float(at[1]), float(at[2])))
    return res


def sym_prop(tree, name):
    for e in tree:
        if isinstance(e, list) and e[0] == "property" and str(e[1]) == name:
            return e
    return None


def is_power(tree):
    return child(tree, "power") is not None


# ----------------------------------------------------------- власні символи
FONT = "(effects (font (size 1.27 1.27)))"


def _prop(name, value, x, y, hide=False, justify=None):
    j = f" (justify {justify})" if justify else ""
    h = " (hide yes)" if hide else ""
    return (f'(property "{name}" "{value}" (at {x} {y} 0) (show_name no) (do_not_autoplace no){h} '
            f'(effects (font (size 1.27 1.27)){j}))')


def mk_ic(name, ref, half_w, top, bottom, pins, descr, fp="", datasheet="~", ref_x=None, val_x=None):
    """pins: (number, name, etype, x, y, angle, hide)."""
    ref_x = -half_w if ref_x is None else ref_x
    val_x = -half_w if val_x is None else val_x
    body = [
        f'(symbol "{name}" (exclude_from_sim no) (in_bom yes) (on_board yes) (in_pos_files yes) '
        f'(duplicate_pin_numbers_are_jumpers no)',
        _prop("Reference", ref, ref_x, top + 1.27, justify="left"),
        _prop("Value", name, val_x, bottom - 1.27, justify="left"),
        _prop("Footprint", fp, 0, 0, hide=True),
        _prop("Datasheet", datasheet, 0, 0, hide=True),
        _prop("Description", descr, 0, 0, hide=True),
        f'(symbol "{name}_0_1" (rectangle (start {-half_w} {top}) (end {half_w} {bottom}) '
        f'(stroke (width 0.254) (type default)) (fill (type background))))',
        f'(symbol "{name}_1_1"',
    ]
    for num, pname, etype, x, y, ang, hide in pins:
        h = " (hide yes)" if hide else ""
        body.append(f'(pin {etype} line (at {x} {y} {ang}) (length 2.54){h} '
                    f'(name "{pname}" {FONT}) (number "{num}" {FONT}))')
    body.append(")")
    body.append("(embedded_fonts no))")
    return parse("\n".join(body))


def build_custom():
    P = 2.54
    # --- PCM1808, TSSOP-14 (розпіновка за SLES177) ---
    CUSTOM["PCM1808"] = mk_ic(
        "PCM1808", "U", 10.16, 12.7, -17.78,
        [("13", "VINL", "input", -12.7, 10.16, 0, False),
         ("14", "VINR", "input", -12.7, 5.08, 0, False),
         ("1", "VREF", "passive", -12.7, -5.08, 0, False),
         ("6", "SCKI", "input", 12.7, 10.16, 180, False),
         ("8", "BCK", "input", 12.7, 5.08, 180, False),
         ("7", "LRCK", "input", 12.7, 0, 180, False),
         ("9", "DOUT", "output", 12.7, -5.08, 180, False),
         ("12", "FMT", "input", 12.7, -10.16, 180, False),
         ("10", "MD0", "input", 12.7, -12.7, 180, False),
         ("11", "MD1", "input", 12.7, -15.24, 180, False),
         ("3", "VCC", "power_in", -P, 15.24, 270, False),
         ("4", "VDD", "power_in", P, 15.24, 270, False),
         ("2", "AGND", "power_in", -P, -20.32, 90, False),
         ("5", "DGND", "power_in", P, -20.32, 90, False)],
        "24-bit 96 kHz stereo ADC, I2S, TSSOP-14",
        fp="Package_SO:TSSOP-14_4.4x5mm_P0.65mm",
        datasheet="https://www.ti.com/lit/gpn/pcm1808", ref_x=5.08, val_x=5.08)

    # --- MCP9600, MQFN-20 5x5 (таблиця 3-1, DS20005426) ---
    gnd_real = ["3", "5", "13", "17"]
    gnd_tied = ["7", "9", "10", "18"]
    pins = [("2", "VIN+", "input", -12.7, 7.62, 0, False),
            ("4", "VIN-", "input", -12.7, -7.62, 0, False),
            ("19", "SCL", "input", 12.7, 10.16, 180, False),
            ("20", "SDA", "bidirectional", 12.7, 5.08, 180, False),
            ("16", "ADDR", "input", 12.7, 0, 180, False),
            ("11", "ALERT1", "output", 12.7, -5.08, 180, False),
            ("12", "ALERT2", "output", 12.7, -7.62, 180, False),
            ("14", "ALERT3", "output", 12.7, -10.16, 180, False),
            ("15", "ALERT4", "output", 12.7, -12.7, 180, False),
            ("8", "VDD", "power_in", 0, 15.24, 270, False),
            ("1", "GND", "power_in", -2 * P, -22.86, 90, False),
            ("6", "GND*", "passive", 0, -22.86, 90, False),
            ("21", "EP", "passive", 2 * P, -22.86, 90, False)]
    pins += [(n, "GND", "passive", -2 * P, -22.86, 90, True) for n in gnd_real]
    pins += [(n, "GND*", "passive", 0, -22.86, 90, True) for n in gnd_tied]
    CUSTOM["MCP9600"] = mk_ic(
        "MCP9600", "U", 10.16, 12.7, -20.32, pins,
        "Thermocouple EMF to temperature converter, I2C, MQFN-20 5x5. "
        "GND = 1,3,5,13,17; GND* (6,7,9,10,18) must be tied to GND",
        fp="Package_DFN_QFN:QFN-20-1EP_5x5mm_P0.65mm_EP3.35x3.35mm",
        datasheet="https://www.microchip.com/en-us/product/MCP9600", ref_x=2.54, val_x=5.08)

    # --- ESP32-C3 Super Mini (16 виводів; нумерація як на платі v1) ---
    left = [("16", "5V", "power_in"), ("15", "GND", "power_in"), ("14", "3V3", "power_out"),
            ("13", "GPIO4", "bidirectional"), ("12", "GPIO3", "bidirectional"),
            ("11", "GPIO2", "bidirectional"), ("10", "GPIO1", "bidirectional"),
            ("9", "GPIO0", "bidirectional")]
    right = [("1", "GPIO5"), ("2", "GPIO6"), ("3", "GPIO7"), ("4", "GPIO8/LED"),
             ("5", "GPIO9/BOOT"), ("6", "GPIO10"), ("7", "GPIO20"), ("8", "GPIO21")]
    pins = []
    for i, (num, nm, et) in enumerate(left):
        pins.append((num, nm, et, -15.24, 17.78 - 5.08 * i, 0, False))
    for i, (num, nm) in enumerate(right):
        pins.append((num, nm, "bidirectional", 15.24, 17.78 - 5.08 * i, 180, False))
    CUSTOM["ESP32-C3_SuperMini"] = mk_ic(
        "ESP32-C3_SuperMini", "U", 12.7, 20.32, -20.32, pins,
        "ESP32-C3 Super Mini module (USB-C, LDO, LED on GPIO8, BOOT on GPIO9)",
        fp=f"{LIB}:ESP32-C3_SuperMini")

    # --- TCAN1042HV: геометрія як у TJA1051T-3, вивід 8 = STB ---
    t = copy.deepcopy(_load_std("Interface_CAN_LIN", "TJA1051T-3"))
    old = str(t[1])
    t[1] = Q("TCAN1042HV")
    for e in t:
        if isinstance(e, list) and e[0] == "symbol":
            e[1] = Q("TCAN1042HV" + str(e[1])[len(old):])
            for p in e:
                if isinstance(p, list) and p[0] == "pin" and str(child(p, "number")[1]) == "8":
                    child(p, "name")[1] = Q("STB")
        if isinstance(e, list) and e[0] == "property":
            if str(e[1]) == "Value":
                e[2] = Q("TCAN1042HV")
            elif str(e[1]) == "Datasheet":
                e[2] = Q("https://www.ti.com/lit/gpn/tcan1042hv")
            elif str(e[1]) == "Description":
                e[2] = Q("CAN FD transceiver, +/-58 V bus fault protection, VIO, SOIC-8")
    CUSTOM["TCAN1042HV"] = t

    # --- BAV199: графіка як у BAV99 (1 = анод, 2 = катод, 3 = спільна точка) ---
    t = copy.deepcopy(_load_std("Diode", "BAV99"))
    t[1] = Q("BAV199")
    for e in t:
        if isinstance(e, list) and e[0] == "symbol":
            e[1] = Q("BAV199" + str(e[1])[len("BAV99"):])
        if isinstance(e, list) and e[0] == "property":
            if str(e[1]) == "Value":
                e[2] = Q("BAV199")
            elif str(e[1]) == "Description":
                e[2] = Q("Dual series low-leakage diode (5 pA), SOT-23")
    CUSTOM["BAV199"] = t

    # --- символи шин живлення: копії power:+5V з іншим ім'ям ---
    for rail in ("+24V_BUS", "5V_MOD", "AVDD", "3V3_P"):
        t = copy.deepcopy(_load_std("power", "+5V"))
        t[1] = Q(rail)
        for e in t:
            if isinstance(e, list) and e[0] == "symbol":
                e[1] = Q(rail + str(e[1])[len("+5V"):])
            if isinstance(e, list) and e[0] == "property":
                if str(e[1]) == "Value":
                    e[2] = Q(rail)
                elif str(e[1]) == "Description":
                    e[2] = q(f'Power symbol creates a global label with name "{rail}"')
        CUSTOM[rail] = t


RAILS = {"+24V_BUS", "5V_MOD", "AVDD", "3V3_P"}
STD_PWR = {"GND": "power:GND", "PWR_FLAG": "power:PWR_FLAG"}

# ------------------------------------------------------------- геометрія


def xf(px, py, rot, mirror):
    if mirror == "y":
        px = -px
    if mirror == "x":
        py = -py
    if rot == 0:
        return px, -py
    if rot == 90:
        return -py, -px
    if rot == 180:
        return -px, py
    if rot == 270:
        return py, px
    raise ValueError(rot)


def mm(v):
    return f"{round(v * U, 4):g}"


def tw(s):
    return len(s) * 1.05


V_OFF = {"Device:R": 1.9, "Device:L": 1.9, "Device:C": 2.9, "Device:FerriteBead": 2.3,
         "Device:Polyfuse": 2.3}
H_OFF = {"Device:R": 2.4, "Device:L": 2.4, "Device:C": 3.4, "Device:FerriteBead": 3.9,
         "Device:Polyfuse": 2.9, "Jumper:SolderJumper_2_Open": 2.9, "Device:NetTie_2": 2.2}

_pwr_n = [0]
_flg_n = [0]
ALL_SHEETS = []


class Sheet:
    def __init__(self, key, title, page, paper="A3"):
        self.key = key
        self.title = title
        self.page = page
        self.paper = paper
        self.fname = f"{key}.kicad_sch"
        self.uuid = uid("file:" + key)
        self.symuuid = uid("sheetsym:" + key)
        self.path = f"/{ROOT_UUID}/{self.symuuid}"
        self.items = []
        self.wires = []
        self.pinpts = []
        self.placed = []     # (ref, unit, lib_id, x, y, rot, mirror)
        self.used = []
        self._n = 0
        ALL_SHEETS.append(self)

    def _id(self, kind):
        self._n += 1
        return uid(f"{self.key}:{kind}:{self._n}")

    # ---- символи
    def sym(self, lib_id, ref, value, at, rot=0, mirror=None, unit=1, fp="", dnp=False,
            hide_value=False, ref_at=None, val_at=None, extra=None):
        tree = get_symbol(lib_id)
        if lib_id not in self.used:
            self.used.append(lib_id)
        x, y = at[0] * U, at[1] * U
        power = is_power(tree)
        if not fp:
            lp = sym_prop(tree, "Footprint")
            fp = str(lp[2]) if lp else ""
        pins = [(n, px, py) for (un, n, px, py) in sym_pins(tree) if un in (0, unit)]
        for n, px, py in pins:
            dx, dy = xf(px, py, rot, mirror)
            self.pinpts.append((round((x + dx) / U, 3), round((y + dy) / U, 3), ref, n))
        self.placed.append((ref, unit, lib_id, at[0], at[1], rot, mirror))

        def field(name, default_txt):
            p = sym_prop(tree, name)
            pat = child(p, "at")
            dx, dy = xf(float(pat[1]), float(pat[2]), 0, mirror)
            eff = child(p, "effects")
            just = child(eff, "justify") if eff else None
            jtxt = ""
            if just and rot == 0:
                words = [str(w) for w in just[1:]]
                if mirror == "y":
                    words = [{"left": "right", "right": "left"}.get(w, w) for w in words]
                jtxt = " (justify " + " ".join(words) + ")"
            return x + dx, y + dy, jtxt

        rx, ry, rj = field("Reference", ref)
        vx, vy, vj = field("Value", value)
        fang = 90 if rot in (90, 270) else 0
        if ref_at is not None:
            rx, ry, rj = x + ref_at[0], y + ref_at[1], ""
        if val_at is not None:
            vx, vy, vj = x + val_at[0], y + val_at[1], ""
        mir = f" (mirror {mirror})" if mirror else ""
        hide_ref = " (hide yes)" if power else ""
        hide_val = " (hide yes)" if hide_value else ""
        inbom = "no" if power or ref.startswith(("TP", "H", "NT", "JP")) else "yes"
        s = [f'(symbol (lib_id "{lib_id}") (at {x:g} {y:g} {rot}){mir} (unit {unit}) '
             f'(exclude_from_sim no) (in_bom {inbom}) (on_board yes) (dnp {"yes" if dnp else "no"}) '
             f'(uuid "{uid(f"{self.key}:sym:{ref}:{unit}")}")',
             f'(property "Reference" "{ref}" (at {rx:g} {ry:g} {fang}) (show_name no) '
             f'(do_not_autoplace no){hide_ref} (effects (font (size 1.27 1.27)){rj}))',
             f'(property "Value" "{value}" (at {vx:g} {vy:g} {fang}) (show_name no) '
             f'(do_not_autoplace no){hide_val} (effects (font (size 1.27 1.27)){vj}))',
             f'(property "Footprint" "{fp}" (at {x:g} {y:g} 0) (show_name no) (do_not_autoplace no) '
             f'(hide yes) (effects (font (size 1.27 1.27))))']
        for pname in ("Datasheet", "Description"):
            p = sym_prop(tree, pname)
            val = str(p[2]) if p else ""
            s.append(f'(property "{pname}" "{val}" (at {x:g} {y:g} 0) (show_name no) '
                     f'(do_not_autoplace no) (hide yes) (effects (font (size 1.27 1.27))))')
        part = None if power else PARTS.get(value)
        if part:
            extra = dict(extra or {}, LCSC=part[0], MPN=part[1])
        for k, v in (extra or {}).items():
            s.append(f'(property "{k}" "{v}" (at {x:g} {y:g} 0) (show_name no) '
                     f'(do_not_autoplace no) (hide yes) (effects (font (size 1.27 1.27))))')
        for n, _, _ in pins:
            s.append(f'(pin "{n}" (uuid "{uid(f"{self.key}:pin:{ref}:{unit}:{n}")}"))')
        s.append(f'(instances (project "{PROJECT}" (path "{self.path}" '
                 f'(reference "{ref}") (unit {unit}))))')
        s.append(")")
        self.items.append("\n".join(s))

    def P(self, ref, num):
        for x, y, r, n in self.pinpts:
            if r == ref and n == str(num):
                return (x, y)
        raise KeyError(f"{self.key}: no pin {ref}.{num}")

    def two(self, lib_id, ref, value, fp, at, pin="1", d="R", **kw):
        """Двовивідний елемент: вивід `pin` стає в точку `at`, другий - у напрямку d."""
        tree = get_symbol(lib_id)
        pp = {n: (px, py) for (_, n, px, py) in sym_pins(tree)}
        other = next(n for n in pp if n != str(pin))
        for rot in (0, 90, 180, 270):
            ax, ay = xf(*pp[str(pin)], rot, None)
            bx, by = xf(*pp[other], rot, None)
            vx, vy = round(bx - ax, 3), round(by - ay, 3)
            ok = {"R": vx > 0 and vy == 0, "L": vx < 0 and vy == 0,
                  "D": vy > 0 and vx == 0, "U": vy < 0 and vx == 0}[d]
            if ok:
                cx, cy = at[0] - ax / U, at[1] - ay / U
                if d in "RL":
                    off = H_OFF.get(lib_id, 3.2)
                    kw.setdefault("ref_at", (0, -off))
                    kw.setdefault("val_at", (0, off))
                else:
                    off = V_OFF.get(lib_id, 2.9)
                    kw.setdefault("ref_at", (off + tw(ref) / 2, -1.27))
                    kw.setdefault("val_at", (off + tw(value) / 2, 1.27))
                self.sym(lib_id, ref, value, (cx, cy), rot=rot, fp=fp, **kw)
                return (round(at[0] + vx / U, 3), round(at[1] + vy / U, 3))
        raise ValueError(f"cannot orient {ref}")

    def pwr(self, name, at, rot=0):
        if name == "PWR_FLAG":
            _flg_n[0] += 1
            ref = f"#FLG{_flg_n[0]:02d}"
        else:
            _pwr_n[0] += 1
            ref = f"#PWR{_pwr_n[0]:03d}"
        lib_id = f"{LIB}:{name}" if name in RAILS else STD_PWR[name]
        self.sym(lib_id, ref, name, at, rot=rot)

    def hang(self, lib_id, ref, value, fp, top, bottom="GND", **kw):
        b = self.two(lib_id, ref, value, fp, top, "1", "D", **kw)
        if bottom:
            self.pwr(bottom, b)
        return b

    def ser(self, lib_id, ref, value, fp, left, pin="1", **kw):
        return self.two(lib_id, ref, value, fp, left, pin, "R", **kw)

    # ---- дроти, мітки
    def wire(self, *pts):
        for a, b in zip(pts, pts[1:]):
            if a == b:
                continue
            if a[0] != b[0] and a[1] != b[1]:
                raise ValueError(f"{self.key}: diagonal wire {a}->{b}")
            self.wires.append((a, b))
            self.items.append(f'(wire (pts (xy {mm(a[0])} {mm(a[1])}) (xy {mm(b[0])} {mm(b[1])})) '
                              f'(stroke (width 0) (type default)) (uuid "{self._id("w")}"))')

    def lab(self, name, at, ang=0):
        j = "left bottom" if ang in (0, 90) else "right bottom"
        self.items.append(f'(label "{name}" (at {mm(at[0])} {mm(at[1])} {ang}) '
                          f'(effects (font (size 1.27 1.27)) (justify {j})) (uuid "{self._id("l")}"))')

    def glab(self, name, at, ang=0, shape="passive"):
        j = "left" if ang in (0, 90) else "right"
        self.items.append(
            f'(global_label "{name}" (shape {shape}) (at {mm(at[0])} {mm(at[1])} {ang}) '
            f'(effects (font (size 1.27 1.27)) (justify {j})) (uuid "{self._id("g")}") '
            f'(property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at 0 0 0) (show_name no) '
            f'(do_not_autoplace no) (hide yes) (effects (font (size 1.27 1.27)))))')

    def nc(self, at):
        self.items.append(f'(no_connect (at {mm(at[0])} {mm(at[1])}) (uuid "{self._id("nc")}"))')

    def text(self, s, at, size=1.27, bold=False):
        b = " (bold yes)" if bold else ""
        self.items.append(f'(text "{q(s)}" (exclude_from_sim no) (at {mm(at[0])} {mm(at[1])} 0) '
                          f'(effects (font (size {size} {size}){b}) (justify left bottom)) '
                          f'(uuid "{self._id("t")}"))')

    def tp(self, ref, net, at, down=False):
        """Тест-пад: вивід у точці at; тіло вгору (або вниз)."""
        self.sym("Connector:TestPoint", ref, net, at, rot=180 if down else 0,
                 fp="TestPoint:TestPoint_Pad_D1.5mm", hide_value=True,
                 ref_at=(0, 6.2 if down else -4.6))

    # ---- з'єднання-крапки
    def junctions(self):
        ends = {}
        for a, b in self.wires:
            for p in (a, b):
                ends[p] = ends.get(p, 0) + 1
        pins = {}
        for x, y, _, _ in self.pinpts:
            pins[(x, y)] = pins.get((x, y), 0) + 1

        def interior(p):
            for a, b in self.wires:
                if a[0] == b[0] == p[0] and min(a[1], b[1]) < p[1] < max(a[1], b[1]):
                    return True
                if a[1] == b[1] == p[1] and min(a[0], b[0]) < p[0] < max(a[0], b[0]):
                    return True
            return False

        out = []
        for p in set(ends) | set(pins):
            cnt = ends.get(p, 0) + pins.get(p, 0)
            if cnt >= 3 or (cnt >= 1 and interior(p)):
                out.append(p)
        for p in sorted(out):
            self.items.append(f'(junction (at {mm(p[0])} {mm(p[1])}) (diameter 0) (color 0 0 0 0) '
                              f'(uuid "{uid(f"{self.key}:j:{p}")}"))')

    # ---- запис файла
    def write(self, extra_items=(), root=False):
        self.junctions()
        libs = []
        for lib_id in self.used:
            t = copy.deepcopy(get_symbol(lib_id))
            t[1] = Q(lib_id)
            libs.append(dump(t, 2))
        head = (f'(kicad_sch\n\t(version {SCH_VERSION})\n\t(generator "techbit_gen")\n'
                f'\t(generator_version "10.0")\n\t(uuid "{ROOT_UUID if root else self.uuid}")\n'
                f'\t(paper "{self.paper}")\n'
                f'\t(title_block (title "{q(self.title)}") (date "{DATE}") (rev "{REV}") '
                f'(company "TechBIT") (comment 1 "{q("Осьовий вузол v2 - тестовий варіант для збору даних")}"))\n')
        body = "\t(lib_symbols\n" + "\n".join(libs) + "\n\t)\n"
        body += "\n".join("\t" + it.replace("\n", "\n\t") for it in list(self.items) + list(extra_items))
        tail = "\n\t(sheet_instances (path \"/\" (page \"1\")))\n" if root else "\n"
        tail += "\t(embedded_fonts no)\n)\n"
        with open(os.path.join(OUT, f"{PROJECT}.kicad_sch" if root else self.fname), "w",
                  encoding="utf-8") as f:
            f.write(head + body + tail)


# ----------------------------------------------------------- посадкові місця
R0603 = "Resistor_SMD:R_0603_1608Metric"
R0805 = "Resistor_SMD:R_0805_2012Metric"
R1206 = "Resistor_SMD:R_1206_3216Metric"
C0603 = "Capacitor_SMD:C_0603_1608Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
C1206 = "Capacitor_SMD:C_1206_3216Metric"
C1210 = "Capacitor_SMD:C_1210_3225Metric"
SMA = "Diode_SMD:D_SMA"
SMB = "Diode_SMD:D_SMB"
SOD323 = "Diode_SMD:D_SOD-323"
SOT23 = "Package_TO_SOT_SMD:SOT-23"
SOIC8 = "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"
FB0603 = "Inductor_SMD:L_0603_1608Metric"
FB0805 = "Inductor_SMD:L_0805_2012Metric"


# Деталі для монтажу в JLCPCB: номінал у схемі -> (номер LCSC, тип виробника).
# Наявність на складі JLCPCB перевірено 2026-12-09. Деталей THT (клемники, J7, модуль U7) тут немає.
PARTS = {
    "4.7u/100V": ("C385986", "HMK325C7475KMHPE"),
    "100n/100V": ("C28233", "CL21B104KCFNNNE"),
    "100n": ("C14663", "CC0603KRX7R9BB104"),
    "22u/10V": ("C12891", "CL31A226KAHNNNE"),
    "10u/10V": ("C15850", "CL21A106KAYNNNE"),
    "1u": ("C15849", "CL10A105KB8NNNC"),
    "4.7n/100V": ("C12164", "0603B472K101NT"),
    "100n C0G": ("C97946", "GRM31C5C1H104JA01L"),
    "470p C0G": ("C62771", "CC0805JRNPO9BN471"),
    "4.7n C0G": ("C85980", "GRM1885C1H472JA01D"),
    "SS210": ("C14996", "SS210"),
    "SMBJ36A": ("C114001", "SMBJ36A"),
    "SS14": ("C2480", "SS14"),
    "NUP2105L": ("C14486", "NUP2105LT1G"),
    "PESD15VL1BA": ("C85378", "PESD15VL1BA,115"),
    "BAV199": ("C40919", "BAV199,215"),
    "300mA/60V": ("C2798025", "BSMD1812-030-60V"),
    "600R/1A": ("C21519", "MPZ2012S601AT000"),
    "600R": ("C1002", "GZ1608D601TF"),
    "22u/1A": ("C48689556", "FXL0530-220-M"),
    "100k": ("C25803", "0603WAF1003T5E"),
    "30k 1%": ("C22984", "0603WAF3002T5E"),
    "5.1k 1%": ("C23186", "0603WAF5101T5E"),
    "10k": ("C25804", "0603WAF1002T5E"),
    "10k 1%": ("C25804", "0603WAF1002T5E"),
    "60.4R 1%": ("C57572", "1206W4F604JT5E"),
    "0R": ("C21189", "0603WAF0000T5E"),
    "1k": ("C21190", "0603WAF1001T5E"),
    "10M": ("C26108", "0805W8F1005T5E"),
    "1M": ("C22935", "0603WAF1004T5E"),
    "33R": ("C23140", "0603WAF330JT5E"),
    "100R": ("C22775", "0603WAF1000T5E"),
    "4.7k": ("C23162", "0603WAF4701T5E"),
    "2M": ("C22976", "0603WAF2004T5E"),
    "LMR16006X": ("C87080", "LMR16006XDDCR"),
    "AP2112K-3.3": ("C51118", "AP2112K-3.3TRG1"),
    "TCAN1042HV": ("C127869", "TCAN1042HVDR"),
    "MCP6022": ("C57639", "MCP6022T-I/SN"),
    "PCM1808": ("C55513", "PCM1808PWR"),
    "MCP9600": ("C220851", "MCP9600-E/MX"),
}


def PHX(n):
    return (f"Connector_Phoenix_MC:PhoenixContact_MC_1,5_{n}-GF-3.5_1x0{n}_P3.50mm_"
            f"Horizontal_ThreadedFlange")


R, C, L, FB = "Device:R", "Device:C", "Device:L", "Device:FerriteBead"


# =================================================================== POWER
def sheet_power():
    s = Sheet("power", "Живлення: вхід 9-36 В, 5V_MOD, 3V3_P, AVDD, VREF", 2)
    y = 60
    s.text("ВХІД 9-36 В -> 5,3 В -> 5V_MOD -> 3V3_P", (20, 36), 2.2, True)
    s.text("Понижувач LMR16006X (700 кГц): на 2,1 МГц при 36 -> 5 В час увімкнення ключа менший за мінімальний (80 нс).\n"
           "Vout = 0,765 В * (1 + 30/5,1) = 5,27 В (R2=30k, R3=5.1k). Після D4 виходить 5V_MOD ~ 4,96 В.\n"
           "D4 не пускає напругу з USB у понижувач; для одночасних 24 В і USB зняти джампер J7 (mcu).",
           (20, 44))
    # вхідний ланцюг
    s.pwr("+24V_BUS", (24, y))
    s.wire((24, y), (30, y))
    p = s.ser("Device:Polyfuse", "F1", "300mA/60V", "Fuse:Fuse_1812_4532Metric", (30, y))
    s.wire(p, (42, y))
    p = s.ser("Diode:SS210", "D1", "SS210", SMA, (42, y), pin="2")           # анод зліва
    s.wire(p, (66, y))
    s.lab("VIN_PROT", (49, y))
    s.hang("Device:D_Zener", "D2", "SMBJ36A", SMB, (56, y))                 # катод угорі
    p = s.ser(FB, "FB1", "600R/1A", FB0805, (66, y))
    s.wire(p, (110, y))
    s.lab("VIN_F", (73, y))
    s.hang(C, "C1", "4.7u/100V", C1210, (77, y))
    s.pwr("PWR_FLAG", (83, y))
    s.hang(C, "C2", "100n/100V", C0805, (89, y))
    s.tp("TP14", "VIN_F", (95, y))
    # понижувач
    s.sym("Regulator_Switching:LMR16006YQ", "U1", "LMR16006X", (120, 64),
          fp="Package_TO_SOT_SMD:TSOT-23-6")
    b = s.two(R, "R1", "100k", R0603, (101, y), "1", "D")
    s.wire(b, (108, b[1]), (108, 64), (110, 64))
    s.pwr("GND", s.P("U1", 2))
    # CB - C3 - SW
    s.wire((130, 60), (134, 60), (134, 54))
    p = s.ser(C, "C3", "100n", C0603, (134, 54))
    s.wire(p, (140, 54), (140, 64))
    s.wire((130, 64), (148, 64))
    s.lab("SW", (141, 64))
    s.hang("Diode:SS210", "D3", "SS210", SMA, (144, 64))                    # катод угорі
    p = s.ser(L, "L1", "22u/1A", "Inductor_SMD:L_Changjiang_FXL0530", (148, 64),
              ref_at=(-3.2, -2.6), val_at=(4.2, -2.6))
    s.wire(p, (192, 64))
    s.lab("+5V3", (163, 64))
    # зворотний зв'язок
    b = s.two(R, "R2", "30k 1%", R0603, (160, 64), "1", "D")
    s.wire(b, (160, 76))
    s.hang(R, "R3", "5.1k 1%", R0603, (160, 76))
    s.wire((130, 68), (136, 68), (136, 76), (160, 76))
    s.lab("FB", (137, 76))
    s.hang(C, "C4", "22u/10V", C1206, (171, 64))
    s.hang(C, "C5", "22u/10V", C1206, (182, 64))
    # діод до 5V_MOD
    p = s.ser("Diode:SS14", "D4", "SS14", SMA, (192, 64), pin="2")
    s.wire(p, (250, 64))
    s.pwr("5V_MOD", (203, 64))
    s.pwr("PWR_FLAG", (212, 64))
    s.hang(C, "C6", "10u/10V", C0805, (206, 64))
    s.hang(C, "C7", "100n", C0603, (217, 64))
    s.tp("TP1", "5V_MOD", (226, 64))
    s.hang(C, "C8", "1u", C0603, (236, 64))
    # LDO 3,3 В
    s.sym("Regulator_Linear:AP2112K-3.3", "U2", "AP2112K-3.3", (256, 66),
          fp="Package_TO_SOT_SMD:SOT-23-5")
    s.wire((250, 66), (246, 66), (246, 64))
    s.pwr("GND", s.P("U2", 2))
    s.wire((262, 64), (286, 64))
    s.hang(C, "C9", "10u/10V", C0805, (270, 64))
    s.pwr("3V3_P", (278, 64))
    s.tp("TP4", "3V3_P", (286, 64))
    s.text("3V3_P живить PCM1808 (VDD), MCP9600 x2, VIO трансивера й підтяжки I2C.\n"
           "Вбудований LDO Super Mini живить лише сам ESP32-C3 і підтяжку R38 (GPIO2).", (236, 88))

    # аналогове живлення й опорна напруга
    y = 130
    s.text("АНАЛОГОВЕ ЖИВЛЕННЯ AVDD І ОПОРНА НАПРУГА VREF", (20, 112), 2.2, True)
    s.pwr("5V_MOD", (24, y))
    s.wire((24, y), (30, y))
    p = s.ser(FB, "FB2", "600R", FB0603, (30, y))
    s.wire(p, (88, y))
    s.hang(C, "C13", "10u/10V", C0805, (44, y))
    s.hang(C, "C14", "100n", C0603, (55, y))
    s.pwr("AVDD", (63, y))
    s.pwr("PWR_FLAG", (71, y))
    s.tp("TP2", "AVDD", (79, y))
    b = s.two(R, "R9", "10k 1%", R0603, (88, y), "1", "D")
    s.hang(R, "R10", "10k 1%", R0603, b)
    s.wire(b, (122, b[1]))
    s.hang(C, "C15", "10u/10V", C0805, (98, b[1]))
    s.hang(C, "C16", "100n", C0603, (109, b[1]))
    s.tp("TP3", "VREF", (116, b[1]))
    s.glab("VREF", (122, b[1]), 0, "output")
    s.text("VREF = AVDD / 2 ~ 2,5 В: середня точка підсилювачів заряду.", (88, 158))

    # земля
    s.text("СУЦІЛЬНА ЗЕМЛЯ GND (In1.Cu)", (150, 112), 2.2, True)
    s.wire((154, 134), (160, 134), (160, 128))
    s.pwr("GND", (160, 134))
    s.pwr("PWR_FLAG", (160, 128))
    s.tp("TP5", "GND", (154, 134))
    s.text("На 4-шаровій платі In1.Cu - суцільний нерозрізаний полігон GND (за рекомендацією TI PCM1808).\n"
           "Чистоту аналога забезпечує фізичне зонування: DC-DC і CAN винесені окремо від AFE.", (150, 150))
    return s


# ================================================================= BUS/CAN
def sheet_bus():
    s = Sheet("bus_can", "Шина: роз'єми BUS_IN / BUS_OUT і CAN-трансивер", 3)
    s.text("РОЗ'ЄМИ ШИНИ", (20, 36), 2.2, True)
    names = ["+24V_BUS", "GND", "CANH", "CANL", "SHIELD"]
    for ref, val, y in (("J5", "BUS_IN", 60), ("J6", "BUS_OUT", 86)):
        s.sym("Connector_Generic:Conn_01x05", ref, val, (26, y), mirror="y", fp=PHX(5))
        for i, nm in enumerate(names):
            py = y - 4 + 2 * i
            s.wire((30, py), (36, py))
            s.glab(nm, (36, py), 0, "passive")
    s.text("Ланцюжок: вхід -> вихід, усі п'ять кіл ідуть транзитом.\n"
           "1 = +24 В   2 = GND   3 = CAN_H   4 = CAN_L   5 = екран\n"
           "Екран кабелю шини йде транзитом; на масу його садять лише в схованому блоці S3.",
           (20, 104))
    s.wire((64, 56), (72, 56))
    s.pwr("+24V_BUS", (64, 56))
    s.pwr("PWR_FLAG", (72, 56))

    s.text("CAN-ТРАНСИВЕР TCAN1042HV (лінія витримує +/-58 В)", (100, 36), 2.2, True)
    s.sym(f"{LIB}:TCAN1042HV", "U3", "TCAN1042HV", (150, 80), fp=SOIC8)
    s.wire((140, 76), (132, 76))
    s.glab("CAN_TX", (132, 76), 180, "input")
    s.wire((140, 78), (132, 78))
    s.glab("CAN_RX", (132, 78), 180, "output")
    # VIO
    s.wire((140, 82), (110, 82))
    s.pwr("3V3_P", (110, 82))
    s.hang(C, "C11", "100n", C0603, (116, 82))
    # STB
    s.wire((140, 84), (134, 84))
    s.hang(R, "R4", "10k", R0603, (134, 84))
    s.lab("STB", (135, 84))
    # VCC
    s.wire((150, 72), (150, 58))
    s.pwr("5V_MOD", (150, 58))
    s.wire((150, 60), (164, 60))
    s.hang(C, "C10", "100n", C0603, (164, 60))
    s.pwr("GND", (150, 88))
    # лінії до шини
    s.wire((160, 78), (170, 78))
    s.lab("CANH_T", (161, 78))
    p = s.ser(R, "R7", "0R", R0603, (170, 78))
    s.wire(p, (240, 78))
    s.wire((160, 82), (170, 82))
    s.lab("CANL_T", (161, 82), 0)
    p = s.ser(R, "R8", "0R", R0603, (170, 82), ref_at=(0, 2.4), val_at=(0, 4.2))
    s.wire(p, (226, 82))
    # синфазний дросель (не встановлюється)
    s.sym("Device:Filter_EMI_CommonMode", "L2", "51uH (DNP)", (173, 100), dnp=True,
          fp="Inductor_SMD:L_CommonModeChoke_Coilank_ACM4532")
    s.wire((169, 98), (164, 98))
    s.lab("CANH_T", (164, 98), 180)
    s.wire((177, 98), (182, 98))
    s.glab("CANH", (182, 98), 0, "bidirectional")
    s.wire((169, 102), (164, 102))
    s.lab("CANL_T", (164, 102), 180)
    s.wire((177, 102), (182, 102))
    s.glab("CANL", (182, 102), 0, "bidirectional")
    s.text("L2 не ставимо. Якщо завад багато: зняти R7, R8 і запаяти L2.", (150, 110))
    # ESD
    s.sym("Power_Protection:NUP2105L", "D5", "NUP2105L", (196, 92), fp=SOT23)
    s.wire((194, 88), (194, 78))
    s.wire((198, 88), (198, 82))
    s.pwr("GND", (196, 96))
    # глобальні мітки й тест-пади
    s.wire((206, 78), (206, 70))
    s.glab("CANH", (206, 70), 90, "bidirectional")
    s.wire((212, 82), (212, 92))
    s.glab("CANL", (212, 92), 270, "bidirectional")
    s.tp("TP11", "CANH", (218, 78))
    s.tp("TP12", "CANL", (222, 82), down=True)
    # розділений термінатор
    JP = "Jumper:SolderJumper_2_Open"
    JPF = "Jumper:SolderJumper-2_P1.3mm_Open_RoundedPad1.0x1.5mm"
    b = s.two(JP, "JP1", "TERM", JPF, (240, 78), "1", "D")
    b = s.two(R, "R5", "60.4R 1%", R1206, b, "1", "D")
    mid = b
    b = s.two(R, "R6", "60.4R 1%", R1206, b, "1", "D")
    b = s.two(JP, "JP2", "TERM", JPF, b, "1", "D")
    s.wire(b, (226, b[1]), (226, 82))
    s.wire(mid, (256, mid[1]))
    s.hang(C, "C12", "4.7n/100V", C0603, (256, mid[1]))
    s.text("Термінатор 2 x 60,4 Ом + 4,7 нФ.\n"
           "JP1 і JP2 запаюємо ОБИДВІ і лише на\nостанньому вузлі шини.", (266, 84))
    return s


# ===================================================================== AFE
def afe_channel(s, Y, side, r):
    """r: словник позначень каналу."""
    ys = Y - 2
    s.sym("Connector_Generic:Conn_01x03", r["J"], f"KNOCK_{side}", (24, Y), mirror="y", fp=PHX(3))
    s.wire((28, Y), (36, Y))
    s.pwr("GND", (36, Y))
    s.wire((28, Y + 2), (31, Y + 2))
    s.pwr("GND", (31, Y + 2))
    s.wire((28, ys), (46, ys))
    s.lab(f"KNOCK_{side}", (29, ys))
    s.hang("Device:D_TVS", r["TVS"], "PESD15VL1BA", SOD323, (41, ys))
    p = s.ser(R, r["Rin"], "1k", R0603, (46, ys))
    s.wire(p, (56, ys))
    p = s.ser(C, r["Cin"], "100n C0G", C1206, (56, ys))
    s.wire(p, (94, ys))
    s.lab(f"INN_{side}", (63, ys))
    # маловитоковий захист входу ОП
    s.sym(f"{LIB}:BAV199", r["Dc"], "BAV199", (72, Y + 2), mirror="x", fp=SOT23,
          ref_at=(-5.5, -3.2), val_at=(6, -3.2))
    s.wire((66, Y + 2), (66, Y + 4))
    s.pwr("GND", (66, Y + 4))
    s.wire((78, Y + 2), (82, Y + 2), (82, Y - 6))
    s.pwr("AVDD", (82, Y - 6))
    # ОП
    s.sym("Amplifier_Operational:MCP6022", "U4", "MCP6022", (100, Y), mirror="x", unit=r["unit"],
          fp=SOIC8, ref_at=(2.5, 5.2), val_at=(4.5, 7.2))
    # зворотний зв'язок
    s.wire((88, ys), (88, ys - 8), (92, ys - 8))
    p = s.ser(R, r["Rf"], "10M", R0805, (92, ys - 8))
    s.wire(p, (110, ys - 8))
    s.wire((88, ys - 8), (88, ys - 16), (92, ys - 16))
    p = s.ser(C, r["Cf"], "470p C0G", C0805, (92, ys - 16))
    s.wire(p, (110, ys - 16), (110, Y))
    # неінвертувальний вхід
    s.wire((94, Y + 2), (90, Y + 2), (90, Y + 10))
    s.lab(f"INP_{side}", (90, Y + 9), 90)
    s.two(R, r["Rb"], "10k", R0603, (90, Y + 10), "1", "L", ref_at=(0, 2.4), val_at=(0, 4.3))
    s.wire((84, Y + 10), (80, Y + 10))
    s.glab("VREF", (80, Y + 10), 180, "input")
    b = s.two(R, r["Rt"], "1M", R0603, (90, Y + 10), "1", "D")
    s.wire(b, (90, Y + 18))
    s.glab("DIAG_1K", (90, Y + 18), 270, "input")
    # вихід -> фільтр -> АЦП
    s.wire((106, Y), (124, Y))
    s.tp(r["TP"], f"AMP_{side}", (114, Y))
    s.lab(f"AMP_{side}", (116.5, Y))
    p = s.ser(R, r["Ra"], "1k", R0603, (124, Y))
    s.wire(p, (146, Y))
    s.hang(C, r["Ca"], "4.7n C0G", C0603, (133, Y))
    p = s.ser(C, r["Cc"], "10u/10V", C0805, (146, Y))
    s.wire(p, (158, Y))
    s.lab(f"ADC_IN{side}", (158, Y))


def sheet_afe():
    s = Sheet("afe", "Вібрація: підсилювачі заряду MCP6022 і АЦП PCM1808", 4)
    s.text("ЛІВИЙ КАНАЛ: датчик детонації -> підсилювач заряду", (20, 30), 2.2, True)
    afe_channel(s, 62, "L", dict(J="J1", TVS="D6", Rin="R11", Cin="C19", Dc="D8", unit=1,
                                 Rf="R12", Cf="C20", Rb="R13", Rt="R14", Ra="R15", Ca="C21",
                                 Cc="C22", TP="TP6"))
    s.text("ПРАВИЙ КАНАЛ", (20, 116), 2.2, True)
    afe_channel(s, 148, "R", dict(J="J3", TVS="D7", Rin="R17", Cin="C24", Dc="D9", unit=2,
                                  Rf="R18", Cf="C25", Rb="R19", Rt="R20", Ra="R21", Ca="C26",
                                  Cc="C27", TP="TP7"))
    s.text("Підсилення за зарядом ~ C_датчика / Cf. Нижня частота 1/(2*pi*Rf*Cf) ~ 34 Гц.\n"
           "D6/D7 (PESD15VL1BA, ~16 пФ) стоять ДО розділового конденсатора; на вході ОП - лише маловитоковий BAV199\n"
           "(витік BAT54S на гарячому через Rf = 10 МОм загнав би ОП у насичення).\n"
           "Діагностика обриву: GPIO3 (DIAG_1K) подає квадрат 1 кГц, ~33 мВ, на вхід «+».\n"
           "Його підсилення = 1 + C_входу/Cf: ~3,5 з датчиком, ~1,3 при обриві, насичення при КЗ.\n"
           "Пороги калібруємо на першій партії (ємність кабелю додається до C_входу).\n"
           "C19/C24 - лише C0G: X7R під зміщенням 2,5 В і вібрацією сам генерує заряд (мікрофонний ефект).",
           (20, 196))
    # живлення ОП
    s.sym("Amplifier_Operational:MCP6022", "U4", "MCP6022", (172, 190), unit=3, fp=SOIC8,
          ref_at=(-5.5, -1.3), val_at=(-7.5, 1.3))
    s.wire((170, 184), (170, 180), (190, 180))
    s.pwr("AVDD", (170, 180))
    s.pwr("GND", (170, 196))
    s.hang(C, "C17", "100n", C0603, (180, 180))
    s.hang(C, "C18", "1u", C0603, (190, 180))

    # АЦП
    s.text("АЦП PCM1808: 24 біт, I2S, режим slave (MD0 = MD1 = FMT = 0)", (200, 30), 2.2, True)
    s.sym(f"{LIB}:PCM1808", "U5", "PCM1808", (230, 100))
    s.wire((220, 92), (208, 92))
    s.lab("ADC_INL", (208, 92), 0)
    s.wire((220, 96), (208, 96))
    s.lab("ADC_INR", (208, 96), 0)
    s.wire((220, 104), (202, 104))
    s.lab("ADC_VREF", (203, 104))
    s.hang(C, "C32", "10u/10V", C0805, (202, 104))
    s.hang(C, "C33", "100n", C0603, (213, 104))
    # VCC (аналог)
    s.wire((228, 88), (228, 66))
    s.pwr("AVDD", (228, 66))
    s.wire((228, 70), (208, 70))
    s.hang(C, "C28", "10u/10V", C0805, (208, 70))
    s.hang(C, "C29", "100n", C0603, (219, 70))
    # VDD (цифра)
    s.wire((232, 88), (232, 74))
    s.pwr("3V3_P", (232, 74))
    s.wire((232, 78), (250, 78))
    s.hang(C, "C30", "100n", C0603, (241, 78))
    s.hang(C, "C31", "10u/10V", C0805, (250, 78))
    # землі та режим
    s.pwr("GND", (228, 116))
    s.wire((240, 108), (244, 108))
    s.wire((240, 110), (244, 110))
    s.wire((240, 112), (244, 112))
    s.wire((244, 108), (244, 120))
    s.wire((232, 116), (232, 120), (244, 120))
    s.pwr("GND", (244, 120))
    # I2S через демпфувальні резистори
    rows = [("R22", 92, 258, "I2S_MCLK", "input"), ("R23", 96, 268, "I2S_BCK", "input"),
            ("R24", 100, 278, "I2S_LRCK", "input"), ("R25", 104, 288, "I2S_DIN", "output")]
    for ref, y, x, net, shape in rows:
        s.wire((240, y), (x, y))
        p = s.ser(R, ref, "33R", R0603, (x, y))
        s.wire(p, (300, y))
        s.glab(net, (300, y), 0, shape)
    s.text("fs = 32 кГц (до 48 кГц), MCLK = 256 * fs від ESP32-C3.\n"
           "R22-R24 на платі ставимо біля Super Mini, R25 - біля PCM1808.\n"
           "Вхід АЦП: повна шкала ~0,6 * VCC ~ 3 В розмаху, зміщення VCC/2 задає сам АЦП.",
           (200, 136))
    return s


# ==================================================================== TEMP
def temp_channel(s, Y, side, r):
    s.sym("Connector_Generic:Conn_01x02", r["J"], f"TC_{side}", (26, Y - 6), mirror="y", fp=PHX(2))
    yp, yn = Y - 6, Y + 6
    s.wire((30, yp), (40, yp))
    s.lab(f"TC{side}_P", (31, yp))
    s.wire((30, Y - 4), (34, Y - 4), (34, yn), (40, yn))
    s.lab(f"TC{side}_N", (35, yn))
    p = s.ser(FB, r["FBp"], "600R", FB0603, (40, yp))
    s.wire(p, (70, yp))
    p = s.ser(FB, r["FBn"], "600R", FB0603, (40, yn))
    s.wire(p, (70, yn))
    # зміщення й виявлення обриву
    t = s.two(R, r["Rup"], "1M", R0603, (52, yp), "2", "U")
    s.pwr("3V3_P", t)
    s.hang(R, r["Rdp"], "2M", R0603, (60, yp))
    s.hang(R, r["Rdn"], "2M", R0603, (64, yn))
    # RC-фільтр
    p = s.ser(R, r["Rp"], "100R", R0603, (70, yp))
    s.wire(p, (100, yp))
    p = s.ser(R, r["Rn"], "100R", R0603, (70, yn))
    s.wire(p, (100, yn))
    s.wire((86, yp), (86, Y - 3))
    b = s.two(C, r["Cd"], "100n", C0603, (86, Y - 3), "1", "D")
    s.wire(b, (86, yn))
    # перетворювач
    s.sym(f"{LIB}:MCP9600", r["U"], "MCP9600", (110, Y))
    s.wire((120, Y - 8), (132, Y - 8))
    s.glab("I2C_SCL", (132, Y - 8), 0, "input")
    s.wire((120, Y - 4), (132, Y - 4))
    s.glab("I2C_SDA", (132, Y - 4), 0, "bidirectional")
    for k in (4, 6, 8, 10):
        s.nc((120, Y + k))
    s.wire((110, Y - 12), (110, Y - 22))
    s.pwr("3V3_P", (110, Y - 22))
    s.wire((110, Y - 20), (92, Y - 20))
    s.hang(C, r["C1"], "100n", C0603, (101, Y - 20))
    s.hang(C, r["C2"], "1u", C0603, (92, Y - 20))
    if side == "L":
        s.wire((120, Y), (126, Y))
        s.pwr("GND", (126, Y))
        s.text("ADDR = GND -> адреса 0x60", (134, Y + 2))
    else:
        s.wire((120, Y), (124, Y), (124, Y - 16), (110, Y - 16))
        s.text("ADDR = VDD -> адреса 0x67", (134, Y + 2))
    s.wire((106, Y + 18), (114, Y + 18))
    s.pwr("GND", (110, Y + 18))


def sheet_temp():
    s = Sheet("temp", "Температура: термопари K і MCP9600", 5)
    s.text("ЛІВИЙ КАНАЛ: термопара K -> MCP9600 (0x60)", (20, 30), 2.2, True)
    temp_channel(s, 66, "L", dict(J="J2", FBp="FB3", FBn="FB4", Rup="R32", Rdp="R33", Rdn="R34",
                                  Rp="R26", Rn="R27", Cd="C38", U="U6", C1="C34", C2="C36"))
    s.text("ПРАВИЙ КАНАЛ: термопара K -> MCP9600 (0x67)", (20, 106), 2.2, True)
    temp_channel(s, 142, "R", dict(J="J4", FBp="FB5", FBn="FB6", Rup="R35", Rdp="R36", Rdn="R37",
                                   Rp="R28", Rn="R29", Cd="C39", U="U8", C1="C35", C2="C37"))
    s.text("ПІДТЯЖКИ I2C", (190, 30), 2.2, True)
    for ref, x, net in (("R30", 200, "I2C_SDA"), ("R31", 216, "I2C_SCL")):
        t = s.two(R, ref, "4.7k", R0603, (x, 62), "2", "U")
        s.pwr("3V3_P", t)
        s.wire((x, 62), (x, 68))
        s.glab(net, (x, 68), 270, "bidirectional")
    s.text("Вхідне коло за даташитом MCP9600 (рис. 6-9): феритові бусини, 2 x 100 Ом + 100 нФ.\n"
           "Резистори 1 МОм / 2 МОм / 2 МОм задають синфазну напругу 0,5 * VDD для ізольованої\n"
           "термопари й дають виявити обрив (біт Input Range у регістрі стану).\n"
           "У даташиті RB = 10 кОм, але тоді через термопару тече ~80 мкА: кожен ом проводу\n"
           "дає ~2 °C похибки. З 1 МОм струм ~0,8 мкА, похибка < 0,3 °C на 10 Ом.\n"
           "Клемник термопари на платі стоїть <= 5 мм від свого MCP9600, канали дзеркальні.\n"
           "Спай термопари обов'язково ізольований від шайби (> 10 МОм).", (150, 110))
    return s


# ===================================================================== MCU
def sheet_mcu():
    s = Sheet("mcu", "Контролер ESP32-C3 Super Mini, тест-пади, кріплення", 6)
    s.text("ESP32-C3 SUPER MINI (єдиний готовий модуль на платі)", (20, 30), 2.2, True)
    s.sym(f"{LIB}:ESP32-C3_SuperMini", "U7", "ESP32-C3_SuperMini", (150, 100))
    lx, rx = 138, 162
    # перемичка ізоляції J7 між 5V_MOD і виводом 5V модуля (він же VBUS роз'єму USB)
    s.pwr("5V_MOD", (104, 84))
    s.wire((104, 84), (118, 84))
    s.sym("Connector_Generic:Conn_01x02", "J7", "5V_ESP", (114, 84), mirror="y",
          fp="Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
          ref_at=(0, -3.8), val_at=(0, 5.4))
    s.wire((118, 86), (lx, 86))
    s.lab("5V_ESP", (124, 86))
    # JP3 - запаювана перемичка паралельно J7: постійне з'єднання для вузлів, що їдуть на машину
    s.wire((108, 84), (108, 74))
    p = s.ser("Jumper:SolderJumper_2_Open", "JP3", "5V_BYP",
              "Jumper:SolderJumper-2_P1.3mm_Open_RoundedPad1.0x1.5mm", (108, 74))
    s.wire(p, (128, 74), (128, 86))
    s.wire((132, 86), (132, 82))
    s.pwr("PWR_FLAG", (132, 82))
    s.wire((lx, 90), (120, 90))
    s.pwr("GND", (120, 90))
    # вивід 3V3 модуля живить лише підтяжку strapping-піна GPIO2
    s.wire((lx, 94), (112, 94), (112, 96))
    s.lab("3V3_ESP", (124, 94))
    left = [(98, "I2S_MCLK", "output"), (102, "DIAG_1K", "output"), (106, None, None),
            (110, "I2C_SCL", "output"), (114, "I2C_SDA", "bidirectional")]
    for y, net, shape in left:
        if net:
            s.wire((lx, y), (132, y))
            s.glab(net, (132, y), 180, shape)
    # GPIO2: підтяжка до 3V3 модуля (вивід вибору режиму завантаження)
    s.wire((lx, 106), (112, 106), (112, 102))
    s.two(R, "R38", "10k", R0603, (112, 102), "2", "U")
    s.lab("GPIO2", (124, 106))
    right = [(86, "I2S_DIN", "input"), (90, "I2S_BCK", "output"), (94, "I2S_LRCK", "output"),
             (98, None, None), (102, "BOOT", None), (106, "CAN_TX", "output"),
             (110, "CAN_RX", "input"), (114, None, None)]
    for y, net, shape in right:
        if net == "BOOT":
            s.wire((rx, y), (178, y))
            s.lab("BOOT", (166, y))
            s.tp("TP13", "BOOT", (178, y))
        elif net:
            s.wire((rx, y), (168, y))
            s.glab(net, (168, y), 0, shape)
        else:
            s.nc((rx, y))
    s.text("GPIO8 - світлодіод на модулі, GPIO9 - кнопка BOOT на модулі.\n"
           "GPIO10 - CAN_TX (тихий при старті, на відміну від GPIO21/U0TXD із boot-логом ROM).\n"
           "GPIO21 - резерв. GPIO2 - резерв із підтяжкою 10 кОм до 3V3_ESP (вивід 3V3 модуля).\n"
           "Вивід 3V3 модуля не живить периферію (для цього є 3V3_P).\n"
           "J7 - перемичка 2,54 мм між 5V_MOD і виводом 5V модуля (це ж VBUS роз'єму USB):\n"
           "  лише 24 В або лише USB: перемичка замкнута, падіння на діодах немає (на USB 5V_MOD >= 4,8 В);\n"
           "  USB і 24 В одночасно на столі: перемичку зняти - повна ізоляція порту ПК від плати.\n"
           "JP3 - пади під пайку паралельно J7. На вузлі, що їде на машину, JP3 запаяти, а ковпачок J7 зняти:\n"
           "  з'єднання не залежить від ковпачка, який може злетіти від вібрації. На столі JP3 розімкнена.",
           (60, 136))

    s.text("ТЕСТ-ПАДИ I2S", (200, 60), 2.2, True)
    for i, (ref, net) in enumerate((("TP8", "I2S_BCK"), ("TP9", "I2S_LRCK"), ("TP10", "I2S_DIN"))):
        y = 76 + 10 * i
        s.tp(ref, net, (206, y))
        s.wire((206, y), (214, y))
        s.glab(net, (214, y), 0, "passive")

    s.text("КРІПЛЕННЯ ПЛАТИ: 4 отвори M3", (200, 116), 2.2, True)
    for i in range(4):
        s.sym("Mechanical:MountingHole", f"H{i + 1}", "M3", (206 + 12 * i, 130),
              fp="MountingHole:MountingHole_3.2mm_M3")
    return s


# ==================================================================== ROOT
def write_root(sheets):
    root = Sheet("root", "TechBIT - осьовий вузол v2 (тестовий)", 1)
    ALL_SHEETS.remove(root)
    root.text("TechBIT - ОСЬОВИЙ ВУЗОЛ v2", (20, 28), 4, True)
    root.text("Тестовий варіант для збору даних на фурі. Два канали (ліве й праве колесо):\n"
              "вібрація - датчик детонації -> підсилювач заряду -> PCM1808 (I2S);\n"
              "температура - термопара K -> MCP9600 (I2C). Дані йдуть по CAN у блок S3.\n"
              "Усе розпаяно на платі, крім модуля ESP32-C3 Super Mini.", (20, 46), 1.8)
    boxes = []
    pos = [(20, 60), (120, 60), (220, 60), (20, 120), (120, 120)]
    descr = {
        "power": "Вхід 9-36 В, захист,\nLMR16006X -> 5V_MOD,\nAP2112K -> 3V3_P,\nAVDD, VREF, суцільний GND",
        "bus_can": "BUS_IN / BUS_OUT,\nTCAN1042HV, ESD,\nтермінатор JP1 + JP2",
        "afe": "KNOCK_L / KNOCK_R,\nMCP6022 (заряд),\nPCM1808 (I2S),\nдіагностика обриву",
        "temp": "TC_L / TC_R,\nMCP9600 x2 (I2C),\nфільтр і зміщення",
        "mcu": "ESP32-C3 Super Mini,\nперемички J7 і JP3, тест-пади",
    }
    for sh, (x, y) in zip(sheets, pos):
        w, h = 70, 40
        boxes.append(
            f'(sheet (at {mm(x)} {mm(y)}) (size {mm(w)} {mm(h)}) (exclude_from_sim no) (in_bom yes) '
            f'(on_board yes) (dnp no) (stroke (width 0.1524) (type solid)) '
            f'(fill (color 255 255 194 0.3)) (uuid "{sh.symuuid}")\n'
            f'(property "Sheetname" "{sh.key}" (at {mm(x)} {mm(y - 0.6)} 0) (show_name no) '
            f'(do_not_autoplace no) (effects (font (size 1.6 1.6) (bold yes)) (justify left bottom)))\n'
            f'(property "Sheetfile" "{sh.fname}" (at {mm(x)} {mm(y + h + 0.6)} 0) (show_name no) '
            f'(do_not_autoplace no) (effects (font (size 1.27 1.27)) (justify left top)))\n'
            f'(instances (project "{PROJECT}" (path "/{ROOT_UUID}" (page "{sh.page}")))))')
        root.text(descr[sh.key], (x + 3, y + 26), 1.6)
    root.text("Кола між аркушами (глобальні мітки):\n"
              "живлення: +24V_BUS, 5V_MOD, 3V3_P, AVDD, VREF, GND\n"
              "шина: CANH, CANL, SHIELD, CAN_TX, CAN_RX\n"
              "АЦП: I2S_MCLK, I2S_BCK, I2S_LRCK, I2S_DIN, DIAG_1K\n"
              "термопари: I2C_SDA, I2C_SCL", (220, 130), 1.6)
    root.text("Специфікація: v2/docs/axle-node-v2-spec.md. Генератор: v2/scripts/gen_axle_node_v2.py.\n"
              "Схему не правити руками: зміни вносити в генератор і запускати його знову.",
              (20, 178), 1.6)
    root.write(extra_items=boxes, root=True)


# ====================================================== очікуваний нетлист
EXPECTED = """
+24V_BUS: J5.1 J6.1 F1.1
N_F1: F1.2 D1.2
VIN_PROT: D1.1 D2.1 FB1.1
VIN_F: FB1.2 C1.1 C2.1 U1.5 R1.1 TP14.1
SHDN: R1.2 U1.4
CB: U1.1 C3.1
SW: U1.6 C3.2 D3.1 L1.1
+5V3: L1.2 R2.1 C4.1 C5.1 D4.2
FB: U1.3 R2.2 R3.1
5V_MOD: D4.1 C6.1 C7.1 C8.1 U2.1 U2.3 FB2.1 TP1.1 U3.3 C10.1 J7.1 JP3.1
5V_ESP: U7.16 J7.2 JP3.2
3V3_P: U2.5 C9.1 TP4.1 U3.5 C11.1 U5.4 C30.1 C31.1 U6.8 C34.1 C36.1 U8.8 U8.16 C35.1 C37.1 R30.1 R31.1 R32.1 R35.1
3V3_ESP: U7.14 R38.1
AVDD: FB2.2 C13.1 C14.1 R9.1 TP2.1 D8.2 D9.2 U4.8 C17.1 C18.1 U5.3 C28.1 C29.1
VREF: R9.2 R10.1 C15.1 C16.1 TP3.1 R13.2 R19.2
GND: D2.2 C1.2 C2.2 U1.2 D3.2 R3.2 C4.2 C5.2 C6.2 C7.2 C8.2 U2.2 C9.2 C13.2 C14.2 R10.2 C15.2 C16.2 TP5.1 J5.2 J6.2 U3.2 C10.2 C11.2 R4.2 D5.3 C12.2 J1.2 J1.3 J3.2 J3.3 D6.2 D7.2 D8.1 D9.1 U4.4 C17.2 C18.2 C21.2 C26.2 U5.2 U5.5 U5.10 U5.11 U5.12 C28.2 C29.2 C30.2 C31.2 C32.2 C33.2 U6.1 U6.3 U6.5 U6.13 U6.17 U6.6 U6.7 U6.9 U6.10 U6.18 U6.21 U6.16 C34.2 C36.2 R33.2 R34.2 U8.1 U8.3 U8.5 U8.13 U8.17 U8.6 U8.7 U8.9 U8.10 U8.18 U8.21 C35.2 C37.2 R36.2 R37.2 U7.15
CANH: J5.3 J6.3 R7.2 L2.2 D5.1 JP1.1 TP11.1
CANL: J5.4 J6.4 R8.2 L2.4 D5.2 JP2.2 TP12.1
SHIELD: J5.5 J6.5
CAN_TX: U3.1 U7.6
CAN_RX: U3.4 U7.7
STB: U3.8 R4.1
CANH_T: U3.7 R7.1 L2.1
CANL_T: U3.6 R8.1 L2.3
TERM_H: JP1.2 R5.1
TERM_MID: R5.2 R6.1 C12.1
TERM_L: R6.2 JP2.1
KNOCK_L: J1.1 D6.1 R11.1
KL_A: R11.2 C19.1
INN_L: C19.2 D8.3 U4.2 R12.1 C20.1
INP_L: U4.3 R13.1 R14.1
AMP_L: U4.1 R12.2 C20.2 R15.1 TP6.1
FLT_L: R15.2 C21.1 C22.1
ADC_INL: C22.2 U5.13
KNOCK_R: J3.1 D7.1 R17.1
KR_A: R17.2 C24.1
INN_R: C24.2 D9.3 U4.6 R18.1 C25.1
INP_R: U4.5 R19.1 R20.1
AMP_R: U4.7 R18.2 C25.2 R21.1 TP7.1
FLT_R: R21.2 C26.1 C27.1
ADC_INR: C27.2 U5.14
DIAG_1K: R14.2 R20.2 U7.12
ADC_VREF: U5.1 C32.1 C33.1
SCKI_R: U5.6 R22.1
BCK_R: U5.8 R23.1
LRCK_R: U5.7 R24.1
DOUT_R: U5.9 R25.1
I2S_MCLK: R22.2 U7.13
I2S_BCK: R23.2 U7.2 TP8.1
I2S_LRCK: R24.2 U7.3 TP9.1
I2S_DIN: R25.2 U7.1 TP10.1
TCL_P: J2.1 FB3.1
TCL_N: J2.2 FB4.1
TCL_PA: FB3.2 R32.2 R33.1 R26.1
TCL_NA: FB4.2 R34.1 R27.1
TCL_PB: R26.2 C38.1 U6.2
TCL_NB: R27.2 C38.2 U6.4
TCR_P: J4.1 FB5.1
TCR_N: J4.2 FB6.1
TCR_PA: FB5.2 R35.2 R36.1 R28.1
TCR_NA: FB6.2 R37.1 R29.1
TCR_PB: R28.2 C39.1 U8.2
TCR_NB: R29.2 C39.2 U8.4
I2C_SDA: U6.20 U8.20 R30.2 U7.9
I2C_SCL: U6.19 U8.19 R31.2 U7.10
GPIO2: U7.11 R38.2
BOOT: U7.5 TP13.1
"""
EXPECTED_NC = "U2.4 U6.11 U6.12 U6.14 U6.15 U8.11 U8.12 U8.14 U8.15 U7.8 U7.4".split()


def expected_groups():
    groups = {}
    for line in EXPECTED.strip().splitlines():
        name, pins = line.split(":")
        groups[name.strip()] = frozenset(pins.split())
    return groups


def verify():
    """Експортує нетлист через kicad-cli й порівнює з EXPECTED."""
    net_path = os.path.join(OUT, f"{PROJECT}.net")
    r = subprocess.run([CLI, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", net_path,
                        os.path.join(OUT, f"{PROJECT}.kicad_sch")], capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(net_path):
        print("netlist export failed:", r.stdout, r.stderr)
        return False
    tree = parse(open(net_path, encoding="utf-8").read())
    os.remove(net_path)
    nets = child(tree, "nets")
    actual = {}
    for n in nets[1:]:
        nodes = frozenset(f"{child(e, 'ref')[1]}.{child(e, 'pin')[1]}"
                          for e in n if isinstance(e, list) and e[0] == "node")
        actual[nodes] = str(child(n, "name")[1])
    ok = True
    exp = expected_groups()
    seen = set()
    for name, pins in exp.items():
        seen |= pins
        if pins not in actual:
            ok = False
            print(f"MISMATCH {name}: expected {sorted(pins)}")
            for a, an in actual.items():
                if a & pins:
                    print(f"    got net {an}: missing {sorted(pins - a)} extra {sorted(a - pins)}")
    for a, an in actual.items():
        extra = a - seen - set(EXPECTED_NC)
        if extra:
            ok = False
            print(f"UNEXPECTED pins on net {an}: {sorted(extra)}")
    for p in EXPECTED_NC:
        for a, an in actual.items():
            if p in a and len(a) > 1:
                ok = False
                print(f"NC pin {p} is connected to net {an}")
    comps = child(tree, "components")
    print(f"netlist: {len(comps) - 1} components, {len(actual)} nets, "
          f"{len(exp)} expected nets -> {'OK' if ok else 'FAILED'}")
    return ok


def write_supermini_footprint():
    """Посадкове місце Super Mini: 2 x 8 отворів, крок 2,54 мм, між рядами 15,24 мм.

    Нумерація як на платі v1: 1-8 лівий ряд (GPIO5..GPIO21), 9-16 правий ряд знизу вгору
    (GPIO0..5V). Контур модуля приблизний: перед розводкою звірити з модулем штангенциркулем.
    """
    d = os.path.join(OUT, f"{LIB}.pretty")
    os.makedirs(d, exist_ok=True)
    fnt = "(effects (font (size 1 1) (thickness 0.15)))"
    pads = []
    for i in range(8):
        shape = "roundrect" if i == 0 else "circle"
        rr = " (roundrect_rratio 0.25)" if i == 0 else ""
        pads.append(f'\t(pad "{i + 1}" thru_hole {shape} (at 0 {2.54 * i:g}) (size 1.7 1.7) (drill 1) '
                    f'(layers "*.Cu" "*.Mask"){rr})')
    for i in range(8):
        pads.append(f'\t(pad "{9 + i}" thru_hole circle (at 15.24 {17.78 - 2.54 * i:g}) (size 1.7 1.7) '
                    f'(drill 1) (layers "*.Cu" "*.Mask"))')
    lines = "\n".join(pads)
    body = f'''(footprint "ESP32-C3_SuperMini"
\t(version 20241229)
\t(generator "techbit_gen")
\t(layer "F.Cu")
\t(descr "ESP32-C3 Super Mini, 2x8 pins, 2.54 mm pitch, 15.24 mm row spacing. Outline is approximate")
\t(property "Reference" "REF**" (at 7.62 -4 0) (layer "F.SilkS") {fnt})
\t(property "Value" "ESP32-C3_SuperMini" (at 7.62 21.5 0) (layer "F.Fab") {fnt})
\t(attr through_hole)
\t(fp_rect (start -1.38 -2.4) (end 16.62 20.12) (stroke (width 0.1) (type solid)) (fill no) (layer "F.Fab"))
\t(fp_rect (start -1.5 -2.52) (end 16.74 20.24) (stroke (width 0.12) (type solid)) (fill no) (layer "F.SilkS"))
\t(fp_rect (start -1.63 -2.65) (end 16.87 20.37) (stroke (width 0.05) (type solid)) (fill no) (layer "F.CrtYd"))
\t(fp_text user "USB-C" (at 7.62 -1.2 0) (layer "F.SilkS") {fnt})
{lines}
)
'''
    with open(os.path.join(d, "ESP32-C3_SuperMini.kicad_mod"), "w", encoding="utf-8") as f:
        f.write(body)
    with open(os.path.join(OUT, "fp-lib-table"), "w", encoding="utf-8") as f:
        f.write(f'(fp_lib_table\n  (version 7)\n  (lib (name "{LIB}")(type "KiCad")'
                f'(uri "${{KIPRJMOD}}/{LIB}.pretty")(options "")(descr "TechBIT v2"))\n)\n')


def main():
    os.makedirs(OUT, exist_ok=True)
    build_custom()
    sheets = [sheet_power(), sheet_bus(), sheet_afe(), sheet_temp(), sheet_mcu()]
    for sh in sheets:
        sh.write()
    write_root(sheets)
    # власна бібліотека символів
    with open(os.path.join(OUT, f"{LIB}.kicad_sym"), "w", encoding="utf-8") as f:
        f.write('(kicad_symbol_lib\n\t(version 20251024)\n\t(generator "techbit_gen")\n'
                '\t(generator_version "10.0")\n')
        for name in CUSTOM:
            f.write(dump(CUSTOM[name], 1) + "\n")
        f.write(")\n")
    with open(os.path.join(OUT, "sym-lib-table"), "w", encoding="utf-8") as f:
        f.write(f'(sym_lib_table\n  (version 7)\n  (lib (name "{LIB}")(type "KiCad")'
                f'(uri "${{KIPRJMOD}}/{LIB}.kicad_sym")(options "")(descr "TechBIT v2"))\n)\n')
    write_supermini_footprint()
    pro = os.path.join(OUT, f"{PROJECT}.kicad_pro")
    if not os.path.exists(pro):
        with open(pro, "w", encoding="utf-8") as f:
            json.dump({"meta": {"filename": f"{PROJECT}.kicad_pro", "version": 3},
                       "schematic": {"legacy_lib_dir": "", "legacy_lib_list": []},
                       "sheets": [], "text_variables": {}}, f, indent=2)
    print("generated", OUT)
    if "--no-verify" not in sys.argv:
        sys.exit(0 if verify() else 1)


if __name__ == "__main__":
    main()
