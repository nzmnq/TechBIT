#!/usr/bin/env python3
"""Плата зв'язкового вузла TechBIT v2: ревізія B із наявної плати ревізії A.

Це не нова розводка. Скрипт бере плату ревізії A з git і міняє лише те, що описує
п. 17 специфікації (docs/comm-node-v2-spec.md):

  1. знімає модуль LoRa U16 з обв'язкою R85, C66, C67 і всі доріжки кіл LORA_*;
  2. переносить слот microSD J12 з нижнього боку в лівий нижній кут згори,
     C68, C69 і підтяжки R69-R73 ставить поруч зі слотом (R68 лишається біля контролера);
  3. веде три лінії карти (SD_CLK_R, SD_CMD, SD_D0) від контролера до нового місця слота
     і місцеві кола слота; решту доріжок ревізії A не чіпає;
  4. оновлює шовкографію, перезаливає полігони, перевіряє плату.

Запускати інтерпретатором Python із KiCad (потрібні pcbnew і numpy), з кореня репозиторію:

  python scripts/comm_node_v2_revb_patch.py            # правка плати
  python scripts/comm_node_v2_revb_patch.py --debug    # те саме + картинки в output/debug

Шляхи до KiCad поза macOS задають змінні KICAD_CLI і KICAD_FOOTPRINT_DIR.
Вихідну плату скрипт щоразу бере з коміту REV_A, тому повторний запуск дає той самий результат.
"""
import heapq
import itertools
import math
import os
import struct
import subprocess
import sys
import zlib

import numpy as np
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gen_comm_node_v2_pcb as cg  # noqa: E402

a = cg.a
REPO = os.path.normpath(os.path.join(HERE, ".."))
PCB_REL = "kicad/comm_node_v2/comm_node_v2.kicad_pcb"
PCB = os.path.join(REPO, *PCB_REL.split("/"))
REV_A = "0b711c0"                       # коміт із платою ревізії A
OX, OY = a.OX, a.OY
W = H = 100.0
mm, to_mm = pcbnew.FromMM, pcbnew.ToMM

# ------------------------------------------------------------------ що міняємо
REMOVE = ("U16", "R85", "C66", "C67")
# нове розміщення: позначення -> (x, y, кут); усе на верхньому боці
SLOT = (17.9, 91.6, 270)                # J12: ряд контактів на x = 20,0, дивиться праворуч
MOVE = {
    "J12": SLOT,
    # підтяжки стовпчиком праворуч від слота: вивід 2 (сигнал) ліворуч, вивід 1 (3V3) праворуч
    "R72": (27.0, 87.3, 180),           # SD_D2
    "R73": (27.0, 88.95, 180),          # SD_D3
    "R69": (27.0, 90.6, 180),           # SD_CMD
    "R70": (27.0, 95.2, 180),           # SD_D0
    "R71": (27.0, 96.85, 180),          # SD_D1
    # розв'язка живлення слота: вивід 1 (3V3) ліворуч, навпроти контакту 4
    "C69": (30.3, 92.4, 0),
    "C68": (30.4, 94.3, 0),
}
RIPUP_PREFIX = ("LORA_",)               # кола, яких у ревізії B немає
RIPUP_SD = ("SD_CMD", "SD_D0", "SD_CLK_R", "SD_D1", "SD_D2", "SD_D3")

GRID = 0.1                              # крок сітки трасування, мм
NX = NY = int(round(W / GRID)) + 1
CLR = 0.2                               # зазор класу кіл
MARGIN = 0.035                          # запас на діагональні кроки сітки
SIG_W, PWR_W = 0.25, 0.5
VIA_D, VIA_DRILL = 0.6, 0.3
EDGE = 0.5                              # мідь до краю плати
RL = (pcbnew.F_Cu, pcbnew.In2_Cu, pcbnew.B_Cu)      # шари, якими ведемо доріжки (In1 - суцільна земля)
RL_NAME = ("F.Cu", "In2.Cu", "B.Cu")


_GRAVE = []                             # зняті з плати об'єкти: тримаємо, щоб Python їх не знищив


def take(board, item):
    """Знімає об'єкт із плати. board.Remove у KiCad 10 після зняття посадкового місця
    починає повертати об'єкти без типу, тому знімаємо через RemoveNative."""
    board.RemoveNative(item)
    _GRAVE.append(item)


def bxy(pt):
    return to_mm(pt.x) - OX, to_mm(pt.y) - OY


def P(x, y):
    return pcbnew.VECTOR2I(mm(OX + x), mm(OY + y))


# ------------------------------------------------------------- копія міді плати
class Copper:
    """Усе, що займає місце на шарах трасування: доріжки, переходи, площадки, отвори."""

    def __init__(self, board):
        self.board = board
        self.segs = []      # (шар 0..2, коло, x1, y1, x2, y2, r)
        self.circ = []      # (коло, x, y, r)            - на всіх шарах (переходи, отвори)
        self.rect = []      # (шари, коло, x1, y1, x2, y2, smd) - площадки
        self.keep = []      # (шар, x1, y1, x2, y2)      - зони заборони доріжок
        for t in board.GetTracks():
            self.add_item(t)
        for fp in board.GetFootprints():
            for pad in fp.Pads():
                self.add_pad(pad)
            for z in fp.Zones():
                self.add_keepout(z)
        for z in board.Zones():
            self.add_keepout(z)

    def add_item(self, t):
        n = t.GetNetname()
        if isinstance(t, pcbnew.PCB_VIA):
            x, y = bxy(t.GetPosition())
            self.circ.append((n, x, y, to_mm(t.GetWidth(pcbnew.F_Cu)) / 2))
        elif t.GetLayer() in RL:
            (x1, y1), (x2, y2) = bxy(t.GetStart()), bxy(t.GetEnd())
            self.segs.append((RL.index(t.GetLayer()), n, x1, y1, x2, y2, to_mm(t.GetWidth()) / 2))

    def add_pad(self, pad):
        bb = pad.GetBoundingBox()
        x1, y1 = to_mm(bb.GetLeft()) - OX, to_mm(bb.GetTop()) - OY
        x2, y2 = to_mm(bb.GetRight()) - OX, to_mm(bb.GetBottom()) - OY
        n = pad.GetNetname()
        attr = pad.GetAttribute()
        if attr == pcbnew.PAD_ATTRIB_NPTH:
            x, y = bxy(pad.GetPosition())
            self.circ.append(("", x, y, to_mm(pad.GetDrillSize().x) / 2 + 0.05))
        elif attr == pcbnew.PAD_ATTRIB_PTH:
            self.rect.append(((0, 1, 2), n, x1, y1, x2, y2, False))
        else:
            ls = pad.GetLayerSet()
            layers = tuple(i for i, l in enumerate(RL) if ls.Contains(l))
            if layers:
                self.rect.append((layers, n, x1, y1, x2, y2, True))

    def add_keepout(self, z):
        if not z.GetIsRuleArea() or not (z.GetDoNotAllowTracks() or z.GetDoNotAllowVias()):
            return
        bb = z.GetBoundingBox()
        box = (to_mm(bb.GetLeft()) - OX, to_mm(bb.GetTop()) - OY,
               to_mm(bb.GetRight()) - OX, to_mm(bb.GetBottom()) - OY)
        for i, l in enumerate(RL):
            if z.IsOnLayer(l):
                self.keep.append((i,) + box)


# ------------------------------------------------------------------ растр
def _window(x1, y1, x2, y2):
    ia, ib = max(0, int(math.floor(x1 / GRID))), min(NX - 1, int(math.ceil(x2 / GRID)))
    ja, jb = max(0, int(math.floor(y1 / GRID))), min(NY - 1, int(math.ceil(y2 / GRID)))
    if ia > ib or ja > jb:
        return None
    xx, yy = np.meshgrid(np.arange(ia, ib + 1) * GRID, np.arange(ja, jb + 1) * GRID)
    return ia, ib, ja, jb, xx, yy


def stamp_seg(g, x1, y1, x2, y2, r):
    w = _window(min(x1, x2) - r, min(y1, y2) - r, max(x1, x2) + r, max(y1, y2) + r)
    if not w:
        return
    ia, ib, ja, jb, xx, yy = w
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-12:
        d2 = (xx - x1) ** 2 + (yy - y1) ** 2
    else:
        t = np.clip(((xx - x1) * dx + (yy - y1) * dy) / l2, 0.0, 1.0)
        d2 = (xx - x1 - t * dx) ** 2 + (yy - y1 - t * dy) ** 2
    g[ja:jb + 1, ia:ib + 1] |= d2 < r * r


def stamp_rect(g, x1, y1, x2, y2, r):
    w = _window(x1 - r, y1 - r, x2 + r, y2 + r)
    if not w:
        return
    ia, ib, ja, jb, xx, yy = w
    ddx = np.maximum(np.maximum(x1 - xx, xx - x2), 0.0)
    ddy = np.maximum(np.maximum(y1 - yy, yy - y2), 0.0)
    g[ja:jb + 1, ia:ib + 1] |= (ddx * ddx + ddy * ddy) < max(r, 1e-6) ** 2 if r > 0 else \
        ((ddx == 0) & (ddy == 0))


def edge_mask(g, d):
    k = int(math.ceil(d / GRID - 1e-9))
    g[:k, :] = True
    g[NY - k:, :] = True
    g[:, :k] = True
    g[:, NX - k:] = True


def obstacles(cu, net, hw, forbid=()):
    """Куди не можна класти вісь доріжки кола net півшириною hw: по одній карті на шар."""
    infl = hw + CLR + MARGIN
    maps = [np.zeros((NY, NX), bool) for _ in RL]
    for l, n, x1, y1, x2, y2, r in cu.segs:
        if n != net:
            stamp_seg(maps[l], x1, y1, x2, y2, r + infl)
    for n, x, y, r in cu.circ:
        if n != net:
            for m in maps:
                stamp_seg(m, x, y, x, y, r + infl)
    for layers, n, x1, y1, x2, y2, _smd in cu.rect:
        if n != net:
            for l in layers:
                stamp_rect(maps[l], x1, y1, x2, y2, infl)
    for l, x1, y1, x2, y2 in cu.keep:
        stamp_rect(maps[l], x1, y1, x2, y2, hw)
    for l, x1, y1, x2, y2 in forbid:
        stamp_rect(maps[l], x1, y1, x2, y2, 0)
    for m in maps:
        edge_mask(m, EDGE + hw + MARGIN)
    return maps


def via_sites(cu, net, forbid=()):
    """Де не можна ставити перехід кола net (перехід займає всі шари)."""
    vr = VIA_D / 2
    infl = vr + CLR + MARGIN
    m = np.zeros((NY, NX), bool)
    for _l, n, x1, y1, x2, y2, r in cu.segs:
        if n != net:
            stamp_seg(m, x1, y1, x2, y2, r + infl)
    for n, x, y, r in cu.circ:
        # свої переходи теж обходимо: два отвори впритул не свердлимо
        stamp_seg(m, x, y, x, y, r + (infl if n != net else vr + 0.25))
    for _layers, n, x1, y1, x2, y2, smd in cu.rect:
        if n != net:
            stamp_rect(m, x1, y1, x2, y2, infl)
        elif smd:
            stamp_rect(m, x1, y1, x2, y2, vr + 0.05)       # переходів у площадках не робимо
    for _l, x1, y1, x2, y2 in cu.keep:
        stamp_rect(m, x1, y1, x2, y2, vr)
    for x1, y1, x2, y2 in forbid:
        stamp_rect(m, x1, y1, x2, y2, 0)
    edge_mask(m, EDGE + vr + MARGIN)
    return m


def copper_mask(cu, net, shrink):
    """Клітинки, що лежать на міді кола net (ціль для під'єднання)."""
    maps = [np.zeros((NY, NX), bool) for _ in RL]
    for l, n, x1, y1, x2, y2, r in cu.segs:
        if n == net:
            stamp_seg(maps[l], x1, y1, x2, y2, max(r - shrink, 0.06))
    for n, x, y, r in cu.circ:
        if n == net:
            for m in maps:
                stamp_seg(m, x, y, x, y, max(r - shrink, 0.06))
    for layers, n, x1, y1, x2, y2, _smd in cu.rect:
        if n == net:
            for l in layers:
                if x2 - x1 > 2 * shrink and y2 - y1 > 2 * shrink:
                    stamp_rect(maps[l], x1 + shrink, y1 + shrink, x2 - shrink, y2 - shrink, 0)
                else:
                    stamp_seg(maps[l], (x1 + x2) / 2, (y1 + y2) / 2, (x1 + x2) / 2, (y1 + y2) / 2, 0.06)
    return maps


# ------------------------------------------------------------------ пошук шляху
DIRS = ((1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
        (1, 1, 1.4142), (1, -1, 1.4142), (-1, 1, 1.4142), (-1, -1, 1.4142))


def astar(obst, viaok, starts, goal, via_cost=40.0, layer_cost=(1.0, 1.0, 1.0), bbox=None):
    """Найдешевший шлях сіткою від будь-якої клітинки starts до клітинки з goal.
    obst[l][iy, ix] - зайнято; viaok[iy, ix] - тут можна перехід; starts - [(l, ix, iy)];
    goal[l][iy, ix] - ціль. Повертає [(l, ix, iy), ...] або None."""
    gy, gx = np.nonzero(goal[0] | goal[1] | goal[2])
    if len(gx) == 0:
        return None
    gx1, gx2, gy1, gy2 = int(gx.min()), int(gx.max()), int(gy.min()), int(gy.max())
    cmin = min(layer_cost)
    ob = [m.tobytes() for m in obst]
    gl = [m.tobytes() for m in goal]
    vo = viaok.tobytes()
    x_lo, y_lo, x_hi, y_hi = bbox or (0, 0, NX - 1, NY - 1)

    def h(ix, iy):
        dx = gx1 - ix if ix < gx1 else (ix - gx2 if ix > gx2 else 0)
        dy = gy1 - iy if iy < gy1 else (iy - gy2 if iy > gy2 else 0)
        return (max(dx, dy) + 0.4142 * min(dx, dy)) * cmin

    best, parent, heap = {}, {}, []
    for l, ix, iy in starts:
        k = (l * NY + iy) * NX + ix
        best[k] = 0.0
        heapq.heappush(heap, (h(ix, iy), 0.0, k))
    plane = NY * NX
    while heap:
        f, g, k = heapq.heappop(heap)
        if g > best.get(k, 1e18):
            continue
        l, rem = divmod(k, plane)
        iy, ix = divmod(rem, NX)
        if gl[l][rem]:
            path = [(l, ix, iy)]
            while k in parent:
                k = parent[k]
                l, rem = divmod(k, plane)
                iy, ix = divmod(rem, NX)
                path.append((l, ix, iy))
            return path[::-1]
        o, lc = ob[l], layer_cost[l]
        for dx, dy, c in DIRS:
            jx, jy = ix + dx, iy + dy
            if jx < x_lo or jx > x_hi or jy < y_lo or jy > y_hi:
                continue
            r2 = jy * NX + jx
            if o[r2] and not gl[l][r2]:
                continue
            k2 = l * plane + r2
            g2 = g + c * lc
            if g2 < best.get(k2, 1e18):
                best[k2] = g2
                parent[k2] = k
                heapq.heappush(heap, (g2 + h(jx, jy), g2, k2))
        if not vo[rem]:
            for l2 in range(3):
                if l2 == l or (ob[l2][rem] and not gl[l2][rem]):
                    continue
                k2 = l2 * plane + rem
                g2 = g + via_cost
                if g2 < best.get(k2, 1e18):
                    best[k2] = g2
                    parent[k2] = k
                    heapq.heappush(heap, (g2 + h(ix, iy), g2, k2))
    return None


def _line_free(o, ax, ay, bx_, by_):
    dx, dy = bx_ - ax, by_ - ay
    n = max(abs(dx), abs(dy))
    if n == 0:
        return True
    sx, sy = (dx > 0) - (dx < 0), (dy > 0) - (dy < 0)
    if not (dx == 0 or dy == 0 or abs(dx) == abs(dy)):
        return False
    for i in range(1, n):
        if o[ay + sy * i, ax + sx * i]:
            return False
    return True


def _connect(o, p, q):
    """Пряма або двоколінна (45 градусів) заміна шматка шляху між клітинками p і q, якщо вона вільна."""
    (ax, ay), (bx_, by_) = p, q
    dx, dy = bx_ - ax, by_ - ay
    if dx == 0 or dy == 0 or abs(dx) == abs(dy):
        return [p, q] if _line_free(o, ax, ay, bx_, by_) else None
    d = min(abs(dx), abs(dy))
    sx, sy = (dx > 0) - (dx < 0), (dy > 0) - (dy < 0)
    for mid in ((ax + sx * d, ay + sy * d), (bx_ - sx * d, by_ - sy * d)):
        if not o[mid[1], mid[0]] and _line_free(o, ax, ay, *mid) and _line_free(o, mid[0], mid[1], bx_, by_):
            return [p, mid, q]
    return None


def smooth(o, pts):
    """Прибирає «сходинки» сіткового шляху: лишає довгі відрізки під 0, 45 і 90 градусів."""
    out, i = [pts[0]], 0
    while i < len(pts) - 1:
        j = len(pts) - 1
        while j > i + 1:
            c = _connect(o, pts[i], pts[j])
            if c:
                break
            j -= 1
        else:
            c = [pts[i], pts[i + 1]]
        out.extend(c[1:])
        i = j
    res = [out[0]]                       # зливаємо колінеарні точки
    for p in out[1:]:
        if len(res) >= 2:
            (x0, y0), (x1, y1) = res[-2], res[-1]
            if (x1 - x0) * (p[1] - y1) == (y1 - y0) * (p[0] - x1):
                res[-1] = p
                continue
        if p != res[-1]:
            res.append(p)
    return res


# ------------------------------------------------------------------ картинка
def write_png(path, rgb):
    hgt, wid, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(hgt))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", wid, hgt, 8, 2, 0, 0, 0)) +
                chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def debug_png(board, path, box, scale=4, layers=(0, 1, 2), highlight=()):
    """Картинка ділянки плати box = (x1, y1, x2, y2): F - червоний, In2 - зелений, B - синій."""
    cu = Copper(board)
    col = ((255, 70, 60), (60, 210, 90), (70, 120, 255))
    img = np.zeros((NY, NX, 3), np.uint16)
    for l in layers:
        m = np.zeros((NY, NX), bool)
        for sl, _n, x1, y1, x2, y2, r in cu.segs:
            if sl == l:
                stamp_seg(m, x1, y1, x2, y2, max(r, 0.06))
        pm = np.zeros((NY, NX), bool)
        for ls, _n, x1, y1, x2, y2, _s in cu.rect:
            if l in ls:
                stamp_rect(pm, x1, y1, x2, y2, 0)
        for c in range(3):
            img[:, :, c] += (m * col[l][c] * 0.75 + pm * col[l][c] * 0.5).astype(np.uint16)
    vm = np.zeros((NY, NX), bool)
    for _n, x, y, r in cu.circ:
        stamp_seg(vm, x, y, x, y, r)
    img[vm] = (240, 220, 60)
    hm = np.zeros((NY, NX), bool)
    for net in highlight:
        for _l, n, x1, y1, x2, y2, r in cu.segs:
            if n == net:
                stamp_seg(hm, x1, y1, x2, y2, max(r, 0.06))
    img[hm] = (255, 255, 255)
    cy = np.zeros((NY, NX), bool)        # контури посадкових місць
    for fp in board.GetFootprints():
        back = fp.GetLayer() == pcbnew.B_Cu
        bb = fp.GetCourtyard(pcbnew.B_CrtYd if back else pcbnew.F_CrtYd).BBox()
        if bb.GetWidth() == 0:
            continue
        x1, y1 = to_mm(bb.GetLeft()) - OX, to_mm(bb.GetTop()) - OY
        x2, y2 = to_mm(bb.GetRight()) - OX, to_mm(bb.GetBottom()) - OY
        for sx1, sy1, sx2, sy2 in ((x1, y1, x2, y1), (x2, y1, x2, y2), (x2, y2, x1, y2), (x1, y2, x1, y1)):
            stamp_seg(cy, sx1, sy1, sx2, sy2, 0.051)
    img[cy & (img.sum(axis=2) == 0)] = (120, 120, 120)
    x1, y1, x2, y2 = (int(round(v / GRID)) for v in box)
    crop = np.clip(img[y1:y2 + 1, x1:x2 + 1], 0, 255).astype(np.uint8)
    for gx in range(x1, x2 + 1):         # сітка 5 мм
        if gx % 50 == 0:
            crop[:, gx - x1][crop[:, gx - x1].sum(axis=1) == 0] = (45, 45, 45)
    for gy in range(y1, y2 + 1):
        if gy % 50 == 0:
            crop[gy - y1, :][crop[gy - y1, :].sum(axis=1) == 0] = (45, 45, 45)
    write_png(path, np.repeat(np.repeat(crop, scale, axis=0), scale, axis=1))


# ------------------------------------------------------------------ правка плати
def load_rev_a():
    """Кладе на місце плати її версію з коміту REV_A і відкриває її разом із проєктом."""
    data = subprocess.run(["git", "-C", REPO, "show", f"{REV_A}:{PCB_REL}"], check=True,
                          capture_output=True).stdout
    with open(PCB, "wb") as f:
        f.write(data)
    return pcbnew.LoadBoard(PCB)


def old_pads(board, refs):
    """Місця площадок, які зникнуть або переїдуть: звідси потім прибираємо обрізки доріжок."""
    out = []
    for ref in refs:
        for pad in board.FindFootprintByReference(ref).Pads():
            bb = pad.GetBoundingBox()
            box = (to_mm(bb.GetLeft()) - OX, to_mm(bb.GetTop()) - OY,
                   to_mm(bb.GetRight()) - OX, to_mm(bb.GetBottom()) - OY)
            for l in RL:
                if pad.GetLayerSet().Contains(l):
                    out.append((pad.GetNetname(), l) + box)
    return out


def strip(board):
    """Знімає LoRa і старі лінії карти. Повертає кількість знятих доріжок і переходів."""
    for ref in REMOVE:
        take(board, board.FindFootprintByReference(ref))
    n = 0
    for t in list(board.GetTracks()):
        short = t.GetNetname().split("/")[-1]
        if short.startswith(RIPUP_PREFIX) or short in RIPUP_SD:
            take(board, t)
            n += 1
    return n


def _pt_seg(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    t = 0.0 if l2 < 1e-12 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    return math.hypot(px - x1 - t * dx, py - y1 - t * dy)


def _touching(board, net, layer, x, y, skip):
    """Що ще з міді кола net торкається точки (x, y) на шарі layer: (доріжки, переходи, площадки)."""
    tracks, vias, pads = [], [], 0
    for t in board.GetTracks():
        if t.GetNetname() != net or t in skip:
            continue
        if isinstance(t, pcbnew.PCB_VIA):
            vx, vy = bxy(t.GetPosition())
            if math.hypot(vx - x, vy - y) <= to_mm(t.GetWidth(pcbnew.F_Cu)) / 2 + 1e-3:
                vias.append(t)
        elif t.GetLayer() == layer:
            (x1, y1), (x2, y2) = bxy(t.GetStart()), bxy(t.GetEnd())
            if _pt_seg(x, y, x1, y1, x2, y2) <= to_mm(t.GetWidth()) / 2 + 1e-3:
                tracks.append(t)
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetNetname() == net and pad.GetLayerSet().Contains(layer) and \
                    pad.HitTest(pcbnew.VECTOR2I(mm(OX + x), mm(OY + y))):
                pads += 1
    return tracks, vias, pads


def prune_from(board, seeds):
    """Прибирає обрізки доріжок, що вели до знятих площадок: від площадки до першого
    розгалуження, переходу або іншої площадки. Переходи лишає."""
    removed = 0
    for net, layer, x1, y1, x2, y2 in seeds:
        if not net:
            continue
        starts = []
        for t in board.GetTracks():
            if isinstance(t, pcbnew.PCB_VIA) or t.GetNetname() != net or t.GetLayer() != layer:
                continue
            for a_, b_ in ((t.GetStart(), t.GetEnd()), (t.GetEnd(), t.GetStart())):
                ax, ay = bxy(a_)
                if x1 - 1e-3 <= ax <= x2 + 1e-3 and y1 - 1e-3 <= ay <= y2 + 1e-3:
                    starts.append((t, bxy(b_)))
                    break
        for t, far in starts:
            while t is not None:
                tracks, vias, pads = _touching(board, net, layer, far[0], far[1], skip=(t,))
                take(board, t)
                removed += 1
                if vias or pads or len(tracks) != 1:
                    break
                nxt = tracks[0]
                (sx, sy), (ex, ey) = bxy(nxt.GetStart()), bxy(nxt.GetEnd())
                if math.hypot(sx - far[0], sy - far[1]) < 0.02:
                    t, far = nxt, (ex, ey)
                elif math.hypot(ex - far[0], ey - far[1]) < 0.02:
                    t, far = nxt, (sx, sy)
                else:
                    break                # доріжка проходить повз точку серединою: це розгалуження
    return removed


def _end_on_track(x, y, x1, y1, x2, y2, r):
    """Чи кінець доріжки (x, y) справді сидить на іншій доріжці: на її кінці або на її осі
    (заокруглений торець за кінцем не рахуємо - так само це бачить перевірка KiCad)."""
    if min(math.hypot(x - x1, y - y1), math.hypot(x - x2, y - y2)) < 0.02:
        return True
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-9:
        return False
    u = ((x - x1) * dx + (y - y1) * dy) / l2
    return 0.0 <= u <= 1.0 and abs((x - x1) * dy - (y - y1) * dx) / math.sqrt(l2) <= r + 1e-3


def trim_dead(board, net, keep=()):
    """Прибирає глухі доріжки й переходи кола, в якого немає полігонів: доріжку з вільним
    кінцем і перехід, що тримається лише одного шару. Повторює, доки є що прибирати.
    keep - точки переходів, які чіпати не можна (до них ще підійде нова доріжка)."""
    tracks, vias, pads = [], [], []
    for t in board.GetTracks():
        if t.GetNetname() != net:
            continue
        if isinstance(t, pcbnew.PCB_VIA):
            x, y = bxy(t.GetPosition())
            vias.append([t, x, y, to_mm(t.GetWidth(pcbnew.F_Cu)) / 2, True])
        else:
            (x1, y1), (x2, y2) = bxy(t.GetStart()), bxy(t.GetEnd())
            tracks.append([t, t.GetLayer(), x1, y1, x2, y2, to_mm(t.GetWidth()) / 2, True])
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetNetname() == net:
                bb = pad.GetBoundingBox()
                pads.append((pad.GetLayerSet(), to_mm(bb.GetLeft()) - OX, to_mm(bb.GetTop()) - OY,
                             to_mm(bb.GetRight()) - OX, to_mm(bb.GetBottom()) - OY))

    def on_pad(layer, x, y):
        return any(ls.Contains(layer) and x1 - 1e-3 <= x <= x2 + 1e-3 and y1 - 1e-3 <= y <= y2 + 1e-3
                   for ls, x1, y1, x2, y2 in pads)

    removed = 0
    while True:
        dead = []
        for t in tracks:
            if not t[7]:
                continue
            for x, y in ((t[2], t[3]), (t[4], t[5])):
                if on_pad(t[1], x, y):
                    continue
                if any(v[4] and math.hypot(v[1] - x, v[2] - y) <= v[3] + 1e-3 for v in vias):
                    continue
                if any(o is not t and o[7] and o[1] == t[1] and _end_on_track(x, y, *o[2:7])
                       for o in tracks):
                    continue
                dead.append(t)
                break
        for v in vias:
            if not v[4] or any(math.hypot(v[1] - kx, v[2] - ky) < 0.05 for kx, ky in keep):
                continue
            layers = set()
            for l in RL:
                if on_pad(l, v[1], v[2]) or any(
                        o[7] and o[1] == l and _pt_seg(v[1], v[2], *o[2:6]) <= max(o[6], v[3]) + 1e-3
                        for o in tracks):
                    layers.add(l)
            if len(layers) < 2:
                dead.append(v)
        if not dead:
            return removed
        for d in dead:
            d[-1] = False
            take(board, d[0])
        removed += len(dead)


def relocate(board):
    for ref, (x, y, rot) in MOVE.items():
        fp = board.FindFootprintByReference(ref)
        if fp.GetLayer() == pcbnew.B_Cu:
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        fp.SetPosition(P(x, y))
        fp.SetOrientationDegrees(rot)
        refo = fp.Reference()
        refo.SetLayer(pcbnew.F_Fab)
        refo.SetPosition(fp.GetPosition())
        refo.SetTextAngleDegrees(0)


def sync_netlist(board):
    """Кола й шляхи аркушів - зі схеми ревізії B (аркуш lora_sd став аркушем sd)."""
    comps, pad_net = a.load_netlist()
    on_board = {fp.GetReference() for fp in board.GetFootprints()}
    if on_board != set(comps):
        raise SystemExit(f"плата і схема різняться: {sorted(on_board ^ set(comps))}")
    nets = {}

    def net(name):
        if name not in nets:
            ni = board.FindNet(name)
            if ni is None:
                ni = pcbnew.NETINFO_ITEM(board, name)
                board.Add(ni)
            nets[name] = ni
        return nets[name]

    changed = 0
    for fp in board.GetFootprints():
        c = comps[fp.GetReference()]
        fp.SetPath(pcbnew.KIID_PATH(c["sheet"] + c["uuid"]))
        for pad in fp.Pads():
            want = pad_net.get((fp.GetReference(), pad.GetNumber()), "")
            if pad.GetNetname() != want:
                changed += 1
                if want:
                    pad.SetNet(net(want))
                else:
                    pad.SetNetCode(0)
    return changed, net


# ------------------------------------------------------------------ нові доріжки
class NoRoute(Exception):
    pass


class _Sub:
    """Частина міді одного кола - у тому ж вигляді, що й Copper (для copper_mask)."""

    def __init__(self):
        self.segs, self.circ, self.rect = [], [], []


def clusters(cu, net):
    """Розбиває мідь кола net на зв'язані острівці. Зв'язок рахуємо так само, як KiCad:
    кінець доріжки або центр переходу має лежати на іншій доріжці, переході чи площадці."""
    items = [("s",) + s for s in cu.segs if s[1] == net] + \
            [("v",) + c for c in cu.circ if c[0] == net] + \
            [("p",) + r for r in cu.rect if r[1] == net]
    parent = list(range(len(items)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def joined(a_, b_):
        ka, kb = a_[0], b_[0]
        if ka > kb:
            a_, b_, ka, kb = b_, a_, kb, ka
        if ka == "p" and kb == "p" or ka == "v" and kb == "v":
            return False
        if ka == "s" and kb == "s":
            if a_[1] != b_[1]:
                return False
            return any(_pt_seg(x, y, *b_[3:7]) <= b_[7] + 5e-3 for x, y in (a_[3:5], a_[5:7])) or \
                any(_pt_seg(x, y, *a_[3:7]) <= a_[7] + 5e-3 for x, y in (b_[3:5], b_[5:7]))
        if ka == "s" and kb == "v":
            return _pt_seg(b_[2], b_[3], *a_[3:7]) <= max(a_[7], b_[4]) + 5e-3
        if ka == "p" and kb == "s":
            return b_[1] in a_[1] and any(a_[3] - 5e-3 <= x <= a_[5] + 5e-3 and a_[4] - 5e-3 <= y <= a_[6] + 5e-3
                                          for x, y in (b_[3:5], b_[5:7]))
        # площадка і перехід
        return a_[3] - 5e-3 <= b_[2] <= a_[5] + 5e-3 and a_[4] - 5e-3 <= b_[3] <= a_[6] + 5e-3

    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            if find(i) != find(j) and joined(items[i], items[j]):
                parent[find(i)] = find(j)
    out = {}
    for i, it in enumerate(items):
        sub = out.setdefault(find(i), _Sub())
        {"s": sub.segs, "v": sub.circ, "p": sub.rect}[it[0]].append(it[1:])
    return list(out.values())


class Router:
    def __init__(self, board, net):
        self.board, self.net = board, net
        self.cu = Copper(board)
        self.log = []
        self.made = []

    def pad(self, ref, num):
        for p in self.board.FindFootprintByReference(ref).Pads():
            if p.GetNumber() == str(num):
                x, y = bxy(p.GetPosition())
                return x, y, 0 if p.GetLayerSet().Contains(pcbnew.F_Cu) else 2
        raise KeyError(f"{ref}.{num}")

    def mark(self):
        return len(self.made), len(self.cu.segs), len(self.cu.circ), len(self.log)

    def undo(self, mark):
        for item in self.made[mark[0]:]:
            take(self.board, item)
        del self.made[mark[0]:], self.cu.segs[mark[1]:], self.cu.circ[mark[2]:], self.log[mark[3]:]

    def _track(self, name, l, w, p, q):
        if math.hypot(p[0] - q[0], p[1] - q[1]) < 1e-4:
            return 0.0
        t = pcbnew.PCB_TRACK(self.board)
        t.SetStart(P(*p))
        t.SetEnd(P(*q))
        t.SetLayer(RL[l])
        t.SetWidth(mm(w))
        t.SetNet(self.net(name))
        self.board.Add(t)
        self.cu.add_item(t)
        self.made.append(t)
        return math.hypot(p[0] - q[0], p[1] - q[1])

    def via(self, name, x, y):
        v = pcbnew.PCB_VIA(self.board)
        v.SetPosition(P(x, y))
        v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        v.SetDrill(mm(VIA_DRILL))
        v.SetWidth(pcbnew.F_Cu, mm(VIA_D))
        v.SetNet(self.net(name))
        self.board.Add(v)
        self.cu.add_item(v)
        self.made.append(v)

    def _far_copper(self, name, src, shrink):
        """Ціль «решта кола»: найбільший острівець міді кола, до якого src ще не під'єднаний."""
        best = None
        for sub in clusters(self.cu, name):
            mine = any(src[2] in r[0] and r[2] - 0.01 <= src[0] <= r[4] + 0.01 and
                       r[3] - 0.01 <= src[1] <= r[5] + 0.01 for r in sub.rect) or \
                any(s[0] == src[2] and _pt_seg(src[0], src[1], *s[2:6]) <= s[6] + 0.01 for s in sub.segs)
            if not mine:
                key = (len(sub.rect), len(sub.segs) + len(sub.circ))
                if best is None or key > best[0]:
                    best = (key, sub)
        if best is None:
            raise NoRoute(f"{name}: немає міді, до якої під'єднуватись")
        return copper_mask(best[1], name, shrink)

    def route(self, name, src, dst, w=SIG_W, layer_cost=(1.0, 1.0, 1.0), via_cost=40.0,
              forbid=(), via_forbid=(), bbox=None, vias=True, label=""):
        """Доріжка кола name від точки src = (x, y, шар) до dst: точка (x, y, шар)
        або "copper" - найближча мідь решти цього кола."""
        obst = obstacles(self.cu, name, w / 2, forbid)
        block = via_sites(self.cu, name, via_forbid) if vias else np.ones((NY, NX), bool)
        if isinstance(dst, str):
            goal, end = self._far_copper(name, src, w / 2), None
        else:
            goal = [np.zeros((NY, NX), bool) for _ in RL]
            goal[dst[2]][int(round(dst[1] / GRID)), int(round(dst[0] / GRID))] = True
            end = (dst[0], dst[1])
        start = [(src[2], int(round(src[0] / GRID)), int(round(src[1] / GRID)))]
        box = None if bbox is None else tuple(int(round(v / GRID)) for v in bbox)
        path = astar(obst, block, start, goal, via_cost, layer_cost, box)
        if path is None:
            raise NoRoute(f"не вдалося провести {name} {label}")
        runs, cur = [], [path[0]]
        for node in path[1:]:
            if node[0] != cur[-1][0]:
                runs.append(cur)
                cur = [node]
            else:
                cur.append(node)
        runs.append(cur)
        length, nvia, per_layer = 0.0, 0, [0.0, 0.0, 0.0]
        for i, run in enumerate(runs):
            l = run[0][0]
            pts = smooth(obst[l], [(ix, iy) for _l, ix, iy in run])
            xy = [(ix * GRID, iy * GRID) for ix, iy in pts]
            if i == 0:
                xy.insert(0, (src[0], src[1]))
            if i == len(runs) - 1 and end:
                xy.append(end)
            for p_, q_ in zip(xy, xy[1:]):
                d = self._track(name, l, w, p_, q_)
                length += d
                per_layer[l] += d
            if i < len(runs) - 1:
                self.via(name, run[-1][1] * GRID, run[-1][2] * GRID)
                nvia += 1
        self.log.append((name, label, length, nvia, per_layer))

    def ground(self, ref, num, w=0.4, reach=3.0, label=""):
        """Земляна площадка -> найближче вільне місце під перехід у площину GND."""
        x, y, l = self.pad(ref, num) if isinstance(num, (str, int)) else num
        obst = obstacles(self.cu, "GND", w / 2)
        block = via_sites(self.cu, "GND")
        goal = [np.zeros((NY, NX), bool) for _ in RL]
        goal[l] = ~block & ~obst[l]
        nowhere = np.ones((NY, NX), bool)
        bbox = tuple(int(round(v / GRID)) for v in (max(x - reach, 0), max(y - reach, 0),
                                                    min(x + reach, W), min(y + reach, H)))
        path = astar(obst, nowhere, [(l, int(round(x / GRID)), int(round(y / GRID)))], goal, bbox=bbox)
        if path is None:
            raise NoRoute(f"немає місця під земляний перехід біля {ref}.{num}")
        pts = smooth(obst[l], [(ix, iy) for _l, ix, iy in path])
        xy = [(x, y)] + [(ix * GRID, iy * GRID) for ix, iy in pts]
        for p_, q_ in zip(xy, xy[1:]):
            self._track("GND", l, w, p_, q_)
        self.via("GND", *xy[-1])
        self.log.append(("GND", label or f"{ref}.{num}", 0.0, 1, [0.0, 0.0, 0.0]))


def clear_vias(board, refs):
    """Знімає земляні переходи, які опинилися в нових площадках або впритул до них."""
    n = 0
    pads = [p for r in refs for p in board.FindFootprintByReference(r).Pads()]
    for t in list(board.GetTracks()):
        if not isinstance(t, pcbnew.PCB_VIA) or t.GetNetname() != "GND":
            continue
        x, y = bxy(t.GetPosition())
        r = to_mm(t.GetWidth(pcbnew.F_Cu)) / 2
        for p in pads:
            bb = p.GetBoundingBox()
            x1, y1 = to_mm(bb.GetLeft()) - OX, to_mm(bb.GetTop()) - OY
            x2, y2 = to_mm(bb.GetRight()) - OX, to_mm(bb.GetBottom()) - OY
            d = math.hypot(max(x1 - x, x - x2, 0.0), max(y1 - y, y - y2, 0.0))
            if d < r + (0.05 if p.GetNetname() == "GND" else CLR + 0.05):
                take(board, t)
                n += 1
                break
    return n


def silk(board):
    for d in list(board.GetDrawings()):
        if isinstance(d, pcbnew.PCB_TEXT):
            if d.GetText() == "TechBIT COMM v2 rev A":
                d.SetText("TechBIT COMM v2 rev B")
            elif d.GetText() == "microSD":
                take(board, d)
    t = pcbnew.PCB_TEXT(board)
    t.SetText("microSD")
    t.SetPosition(P(SLOT[0] + 1.4, SLOT[1] - 8.75))
    t.SetLayer(pcbnew.F_SilkS)
    t.SetTextSize(pcbnew.VECTOR2I(mm(0.9), mm(0.9)))
    t.SetTextThickness(mm(0.14))
    board.Add(t)


# Куди довгим лініям карти не можна:
#   F.Cu над лівою аналоговою частиною - там входи підсилювача заряду і термопари,
#     лінії йдуть під суцільною землею In1 (шари In2 і B);
#   смуга клемників KNOCK_L / TC_L біля лівого краю (виводи наскрізні) - на жодному шарі;
#   край плати під антеною модуля контролера - на жодному шарі;
#   F.Cu під корпусом слота - щоб під картою не було сигнальної міді;
#   переходи ближче ніж SENS_GAP до міді входів (датчик детонації, термопара) не ставимо:
#     перехід пронизує всі шари, земля In1 його не екранує.
SD_FORBID = [(0, 0.0, 36.0, 70.0, 82.0), (0, 10.4, 84.0, 19.1, 99.3)] + \
            [(l, 0.0, 34.0, 13.0, 82.5) for l in range(3)] + [(l, 0.0, 0.0, 3.5, 100.0) for l in range(3)]
SENS_NETS = ("/afe/KNOCK_L", "/afe/INN_L", "/afe/INP_L", "/temp/TCL_P", "/temp/TCL_N")
SENS_GAP = 3.0


def sensitive_boxes(board):
    """Прямокутники навколо міді чутливих входів (для заборони переходів)."""
    out = []
    for t in board.GetTracks():
        if t.GetNetname() not in SENS_NETS:
            continue
        if isinstance(t, pcbnew.PCB_VIA):
            pts = [bxy(t.GetPosition())]
        else:
            (x1, y1), (x2, y2) = bxy(t.GetStart()), bxy(t.GetEnd())
            n = max(1, int(math.hypot(x2 - x1, y2 - y1) / 0.5))
            pts = [(x1 + (x2 - x1) * i / n, y1 + (y2 - y1) * i / n) for i in range(n + 1)]
        out += [(x - SENS_GAP, y - SENS_GAP, x + SENS_GAP, y + SENS_GAP) for x, y in pts]
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetNetname() in SENS_NETS:
                bb = pad.GetBoundingBox()
                out.append((to_mm(bb.GetLeft()) - OX - SENS_GAP, to_mm(bb.GetTop()) - OY - SENS_GAP,
                            to_mm(bb.GetRight()) - OX + SENS_GAP, to_mm(bb.GetBottom()) - OY + SENS_GAP))
    return out


# Лінія SD_CLK на In2 між y = 48 і y = 64 тримається лівіше: праворуч від неї, між нею і
# переходами LED_STAT / 3V3 / PFAIL_N, лишається місце рівно на одну доріжку - для SD_CMD.
CLK_KEEP_WEST = [(1, 20.95, 48.0, 30.0, 64.0)]
SD_COST = (1.6, 1.0, 1.15)              # F дорожчий: тримаємо лінії на In2 і B
SD_BOX = (0.0, 0.0, 62.0, 100.0)
VIA_3V3_SLOT = (30.01, 90.98)           # перехід на живлення In2, що лишився від LoRa: живить слот


def route_all(board, net):
    r = Router(board, net)
    near = (9.0, 81.0, 36.0, 100.0)
    # 1. місцеві кола слота: контакт -> своя підтяжка
    for pin, res, name in ((1, "R72", "/sd/SD_D2"), (2, "R73", "/sd/SD_D3"), (3, "R69", "SD_CMD"),
                           (7, "R70", "SD_D0"), (8, "R71", "/sd/SD_D1")):
        r.route(name, r.pad("J12", pin), r.pad(res, 2), bbox=near, vias=False, label=f"J12.{pin} - {res}")
    # 2. живлення слота: готовий перехід 3V3 -> C69 -> контакт 4, C68, підтяжки
    c69 = r.pad("C69", 1)
    r.route("3V3", c69, VIA_3V3_SLOT + (0,), w=PWR_W, bbox=near, vias=False, label="C69 - перехід 3V3")
    r.route("3V3", r.pad("J12", 4), c69, w=PWR_W, bbox=near, vias=False, label="J12.4 - C69")
    r.route("3V3", r.pad("C68", 1), c69, w=PWR_W, bbox=near, vias=False, label="C68 - C69")
    for res in ("R69", "R73", "R72", "R70", "R71"):
        r.route("3V3", r.pad(res, 1), "copper", w=0.3, bbox=near, vias=False, label=f"{res} - 3V3")
    # 3. три довгі лінії від контролера. Порядок проведення впливає на результат (лінії
    #    заважають одна одній), тому пробуємо всі шість і лишаємо найкращий.
    kw = dict(layer_cost=SD_COST, via_forbid=sensitive_boxes(board), bbox=SD_BOX)
    jobs = (("/sd/SD_CLK_R", ("R68", 2), r.pad("J12", 5), "R68 - J12.5", CLK_KEEP_WEST),
            ("SD_CMD", ("U7", 32), "copper", "U7.32 - слот", []),
            ("SD_D0", ("U7", 33), "copper", "U7.33 - слот", []))

    def run(order):
        for i in order:
            name, src, dst, label, extra = jobs[i]
            r.route(name, r.pad(*src), dst, label=label, forbid=SD_FORBID + extra, **kw)

    best = None
    for order in itertools.permutations(range(3)):
        m = r.mark()
        try:
            run(order)
            score = sum(e[2] + 15.0 * e[3] for e in r.log[m[3]:])
            lens = ", ".join(f"{e[2]:.0f} мм/{e[3]} перех." for e in sorted(r.log[m[3]:]))
            print(f"  порядок {order}: {lens}")
            if best is None or score < best[0]:
                best = (score, order)
        except NoRoute as e:
            print(f"  порядок {order}: {e}")
        r.undo(m)
    if best is None:
        raise SystemExit("довгі лінії карти не проводяться")
    run(best[1])
    # 4. земля: контакт 6, екранні лапки слота, конденсатори
    r.ground("J12", 6)
    for p in board.FindFootprintByReference("J12").Pads():
        if p.GetNumber() == "SH":
            x, y = bxy(p.GetPosition())
            r.ground("J12", (x, y, 0), label=f"J12.SH ({x:.1f}, {y:.1f})")
    r.ground("C69", 2)
    r.ground("C68", 2)
    return r


def main():
    debug = "--debug" in sys.argv
    dbg = os.path.join(REPO, "kicad", "comm_node_v2", "output", "debug")
    board = load_rev_a()
    seeds = old_pads(board, REMOVE + tuple(MOVE))
    n_strip = strip(board)
    n_prune = prune_from(board, [s for s in seeds if s[0] == "GND"])
    relocate(board)
    changed, net = sync_netlist(board)
    n_via = clear_vias(board, tuple(MOVE))
    n_dead = trim_dead(board, "3V3", keep=(VIA_3V3_SLOT,))
    print(f"знято доріжок і переходів: {n_strip}; обрізків землі: {n_prune}; обрізків 3V3: {n_dead}; "
          f"земляних переходів під новими площадками: {n_via}; площадок зі зміненим колом: {changed}")
    if debug:
        debug_png(board, os.path.join(dbg, "prep_corner.png"), (0, 76, 46, 100), 8)
    if "--prep-only" in sys.argv:
        return
    r = route_all(board, net)
    for name, label, length, nvia, per in r.log:
        if name != "GND":
            print(f"  {name:16} {label:22} {length:6.1f} мм, переходів {nvia}, "
                  + ", ".join(f"{RL_NAME[i]} {per[i]:.1f}" for i in range(3) if per[i] > 0.05))
    n_dead = trim_dead(board, "3V3")
    silk(board)
    cg.stitch(board)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(PCB, board)
    print(f"обрізків 3V3 після трасування: {n_dead}; збережено {PCB}")
    if debug:
        sd = ("/sd/SD_CLK_R", "SD_CMD", "SD_D0")
        debug_png(board, os.path.join(dbg, "revb_corner.png"), (0, 76, 46, 100), 8)
        debug_png(board, os.path.join(dbg, "revb_left.png"), (0, 0, 62, 100), 4, highlight=sd)
    cg.verify_layout(board, routed=True)


if __name__ == "__main__":
    main()
