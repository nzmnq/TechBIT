#!/usr/bin/env python3
"""Parametric FreeCAD 1.1+ generator for the TechBIT v2 cabin module enclosure.

Architecture (Spotify Car Thing minimalist style, no visor, 4-orientation AC vent clip):
  - Outer envelope: 140.0 x 65.0 x 27.1 mm (PETG / ASA + TPU 95A accents)
  - Target PCB: hardware/v2/kicad/cab_screen_v2/output/cab_screen_v2.step (90 x 57 x 1.6 mm)
  - Display: MSP3525 3.5" SPI IPS non-touch (98 x 55.5 mm, AA 73.44 x 48.96 mm)
  - Controls: SW3 rotary encoder (EC11E15244B2, 25 mm dual-material dial),
              SW1 tactile button (captive guided pusher), SW2 BOOT pinhole
  - RF zones: ESP32-S3 BLE antenna keep-out (no metal), dedicated GPS 25x25 mm pocket,
              smooth inner top-left LTE FPC strip zone
  - Mounting: 4-orientation modular twin-jaw AC vent clip ("пахнючка") + TPU grips + lower foot

Outputs:
  - hardware/v2/cad/cab_screen_enclosure/cab_screen_enclosure.FCStd
  - hardware/v2/cad/cab_screen_enclosure/cab_screen_enclosure_asm.step
  - hardware/v2/cad/cab_screen_enclosure/stl/*.stl (print-ready PETG & TPU 95A + calibration)
  - renders/cab_screen_enclosure/_asm_meshes/*.stl (gitignored assembly meshes for Blender)

Run on macOS:
  /Applications/FreeCAD.app/Contents/Resources/bin/python hardware/v2/scripts/gen_cab_screen_enclosure_fc.py
"""

import glob
import math
import os
import sys

FREECAD_LIB = os.environ.get("FREECAD_LIB", "/Applications/FreeCAD.app/Contents/Resources/lib")
if os.path.isdir(FREECAD_LIB) and FREECAD_LIB not in sys.path:
    sys.path.insert(0, FREECAD_LIB)

import FreeCAD as App  # noqa: E402
import Part  # noqa: E402
import MeshPart  # noqa: E402
import Import  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
V2_DIR = os.path.normpath(os.path.join(HERE, ".."))
REPO_ROOT = os.path.normpath(os.path.join(V2_DIR, "..", ".."))
PCB_STEP = os.path.join(V2_DIR, "kicad", "cab_screen_v2", "output", "cab_screen_v2.step")
OUT_DIR = os.path.join(V2_DIR, "cad", "cab_screen_enclosure")
STL_DIR = os.path.join(OUT_DIR, "stl")
CAL_DIR = os.path.join(STL_DIR, "calibration")
ASM_MESH_DIR = os.path.join(REPO_ROOT, "renders", "cab_screen_enclosure", "_asm_meshes")

FONT_DIR = "/System/Library/Fonts/Supplemental/"
FONT_FILE = "Arial Bold.ttf"

# ==============================================================================
# 1. CENTRALIZED PARAMETRIC TABLE (all dimensions in mm, degrees)
# ==============================================================================
PARAMS = {
    # --- KiCad -> Enclosure Transform: X = x_pcb - 28.50, Y = 28.50 - y_pcb ---
    "PCB_SHIFT_X": -28.50,
    "PCB_SHIFT_Y": 28.50,
    "PCB_W": 90.0,
    "PCB_H": 57.0,
    "PCB_T": 1.6,
    "PCB_Z0": 7.0,               # Rear face of cab_screen_v2 PCB (4.5 mm above 2.5 mm floor)
    "INTER_BOARD_GAP": 11.0,     # J4 8.5 mm socket + 2.5 mm pin insulator

    # --- MSP3525 3.5" IPS Display Module (LCDwiki official drawing) ---
    "LCD_PCB_W": 98.0,
    "LCD_PCB_H": 55.5,
    "LCD_PCB_T": 1.6,
    "LCD_RIGHT_X": 36.50,        # x_pcb=65.0 -> 65.0 - 28.50
    "LCD_TOP_Y": 27.75,          # y_pcb=0.75 -> 28.50 - 0.75
    "LCD_GLASS_LEFT_OFF": 6.54,  # Distance from MSP3525 left edge to glass
    "LCD_GLASS_W": 84.96,
    "LCD_GLASS_H": 55.50,
    "LCD_GLASS_T": 3.00,         # 0.50 mm adhesive + 2.50 mm glass
    "LCD_AA_LEFT_OFF": 9.65,
    "LCD_AA_TOP_OFF": 3.27,
    "LCD_AA_W": 73.44,
    "LCD_AA_H": 48.96,

    # --- Outer Enclosure Envelope (140.0 x 65.0 x 27.1 mm) ---
    "OUT_W": 140.0,              # X in [-70.0, +70.0]
    "OUT_H": 65.0,               # Y in [-32.5, +32.5]
    "OUT_R": 9.0,                # Outer corner radius
    "WALL_T": 2.6,               # Side wall thickness
    "REAR_FLOOR_T": 2.5,         # Rear wall thickness (Z = 0.0 .. 2.5)
    "PARTING_Z": 17.5,           # Shell parting plane
    "LIP_H": 1.3,                # Stepped rabbet overlap height (17.5 .. 18.8)
    "BEZEL_FRONT_Z": 27.1,       # Flat front face
    "BEZEL_PLATE_T": 2.0,        # Front bezel plate thickness (Z = 25.1 .. 27.1)
    "CHAMFER_EXT": 1.0,          # Exterior edge bevel

    # --- Screen Aperture & TPU Gasket ---
    "WIN_MARGIN": 0.50,          # Aperture margin around active area (74.44 x 49.96)
    "WIN_CORNER_R": 1.8,
    "WIN_CHAMFER": 1.3,          # 45-deg bezel chamfer around display window
    "GASKET_T_NOM": 1.20,        # Printed thickness
    "GASKET_T_COMP": 0.90,       # Compressed thickness (Z = 24.2 .. 25.1)

    # --- Heat-set Inserts (Ruthex M3x5.7) & Fasteners ---
    "M3_INS_HOLE_D": 4.0,
    "M3_INS_HOLE_DPT": 6.0,
    "M3_CLR_D": 3.4,
    "M3_SHCS_CB_D": 6.2,
    "M3_SHCS_CB_DPT": 3.5,
    "M25_PILOT_D": 2.15,
    "M25_PILOT_DPT": 4.5,

    # --- 4 Perimeter Bezel Bosses (TR shifted down for ESP32 BLE RF clearance) ---
    "BEZEL_BOSS_TL": (-65.50, 21.50),
    "BEZEL_BOSS_BL": (-65.50, -21.50),
    "BEZEL_BOSS_TR": (65.50, 11.00),
    "BEZEL_BOSS_BR": (65.50, -21.50),
    "TR_TAB_X": 50.0,            # Pure-plastic alignment tab at top-right

    # --- Controls: SW3 (EC11E), SW1 (TS665CJ), SW2 (BOOT) ---
    "SW3_X": 49.00,              # x_pcb=77.50 -> 49.00 (shaft center!)
    "SW3_Y": -5.60,              # y_pcb=34.10 -> -5.60
    "SW3_TRAVEL": 1.5,
    "KNOB_OD": 25.0,
    "KNOB_GRIP_OD": 25.4,
    "KNOB_WAIST_OD": 22.4,
    "KNOB_SLEEVE_OD": 10.0,
    "KNOB_BEZEL_HOLE_D": 12.0,
    "KNOB_SLEEVE_Z0": 24.1,      # 0.5 mm clear of M7 bushing (22.1) when pressed 1.5 mm
    "KNOB_SKIRT_Z0": 28.9,       # 1.8 mm gap above bezel (27.1) -> 0.3 mm clear when pressed
    "KNOB_TOP_Z": 39.1,
    "KNOB_D_BORE_R": 3.15,       # 6.30 mm nominal D-bore (+0.15 mm FDM clearance)
    "KNOB_D_FLAT": 1.68,         # Flat distance from shaft center

    "SW1_X": 49.00,              # Vertically aligned with SW3
    "SW1_Y": -24.00,             # y_pcb=52.50 -> -24.00
    "SW1_PLUNGER_Z": 13.6,       # 8.6 + 5.0
    "BTN_CAP_W": 10.0,
    "BTN_CAP_H": 6.5,
    "BTN_CAP_TOP_Z": 29.3,
    "BTN_FLANGE_W": 12.4,
    "BTN_FLANGE_H": 8.9,

    "SW2_PINHOLE_X": 57.50,      # Subtle recovery pinhole beside knob rim (clear of grip)
    "SW2_PINHOLE_Y": -16.30,
    "SW2_PINHOLE_D": 2.2,

    # --- Ports, Buzzer & RF Bays ---
    "USBC_X": 21.50,             # x_pcb=50.00 -> +21.50
    "USBC_Z": 10.20,             # Step Z=[8.59..11.80]
    "USBC_WIN_W": 14.2,
    "USBC_WIN_H": 8.2,

    "BZ1_X": -1.80,              # x_pcb=26.70 -> -1.80
    "BZ1_Y": -19.50,             # y_pcb=48.00 -> -19.50

    "GPS_CX": -43.75,            # 25x25x7.5 mm active patch pocket (0.95 mm rib gap to PCB)
    "GPS_CY": 0.0,
    "GPS_W": 25.4,
    "GPS_H": 25.4,
    "GPS_T": 7.5,
    "GPS_FLOOR_T": 1.8,          # Thinned rear wall for better GPS reception

    # --- 4-Orientation AC Vent Clip Mount ("пахнючка") ---
    "CLIP_CX": 6.0,              # Center-of-mass X
    "CLIP_CY": 0.0,
    "CLIP_PLATE_W": 28.0,
    "CLIP_BOLT_PITCH": 19.0,     # Symmetric 19x19 mm 4-bolt pattern
    "CLIP_PLATE_T": 4.0,
    "CLIP_KEY_W": 13.6,          # Anti-rotation key in 14.0 mm pocket
    "CLIP_KEY_D": 1.0,
    "CLIP_JAW_LEN": 26.0,
    "CLIP_JAW_GAP": 3.4,         # Grips 2.5..5.0 mm louvers with TPU sleeves
    "CLIP_LEG_DROP": 25.5,       # Stabilizer leg drop from CLIP_CY
}


# ==============================================================================
# 2. GEOMETRY HELPERS
# ==============================================================================
def rounded_rect_wire(x0, y0, x1, y1, r, z=0.0):
    r = min(r, (x1 - x0) * 0.48, (y1 - y0) * 0.48)
    if r <= 1e-4:
        p = App.Vector
        return Part.makePolygon([p(x0, y0, z), p(x1, y0, z), p(x1, y1, z), p(x0, y1, z), p(x0, y0, z)])
    p = App.Vector
    pts = [
        p(x0 + r, y0, z), p(x1 - r, y0, z),
        p(x1, y0 + r, z), p(x1, y1 - r, z),
        p(x1 - r, y1, z), p(x0 + r, y1, z),
        p(x0, y1 - r, z), p(x0, y0 + r, z),
    ]
    c = [
        p(x1 - r + r * math.cos(math.radians(-45)), y0 + r + r * math.sin(math.radians(-45)), z),
        p(x1 - r + r * math.cos(math.radians(45)), y1 - r + r * math.sin(math.radians(45)), z),
        p(x0 + r + r * math.cos(math.radians(135)), y1 - r + r * math.sin(math.radians(135)), z),
        p(x0 + r + r * math.cos(math.radians(225)), y0 + r + r * math.sin(math.radians(225)), z),
    ]
    edges = [
        Part.makeLine(pts[0], pts[1]),
        Part.Arc(pts[1], c[0], pts[2]).toShape(),
        Part.makeLine(pts[2], pts[3]),
        Part.Arc(pts[3], c[1], pts[4]).toShape(),
        Part.makeLine(pts[4], pts[5]),
        Part.Arc(pts[5], c[2], pts[6]).toShape(),
        Part.makeLine(pts[6], pts[7]),
        Part.Arc(pts[7], c[3], pts[0]).toShape(),
    ]
    return Part.Wire(edges)


def rounded_rect_prism(x0, y0, x1, y1, r, z0, z1):
    w = rounded_rect_wire(x0, y0, x1, y1, r, z0)
    return Part.Face(w).extrude(App.Vector(0, 0, z1 - z0))


def rounded_rect_loft(x0_a, y0_a, x1_a, y1_a, r_a, z_a, x0_b, y0_b, x1_b, y1_b, r_b, z_b):
    wa = rounded_rect_wire(x0_a, y0_a, x1_a, y1_a, r_a, z_a)
    wb = rounded_rect_wire(x0_b, y0_b, x1_b, y1_b, r_b, z_b)
    return Part.makeLoft([wa, wb], True, True)


def make_box_bounds(x0, x1, y0, y1, z0, z1):
    return Part.makeBox(x1 - x0, y1 - y0, z1 - z0, App.Vector(x0, y0, z0))


def make_cyl(cx, cy, cz, r, h, axis=(0, 0, 1)):
    return Part.makeCylinder(r, h, App.Vector(cx, cy, cz), App.Vector(*axis))


def make_cone(cx, cy, cz, r1, r2, h, axis=(0, 0, 1)):
    return Part.makeCone(r1, r2, h, App.Vector(cx, cy, cz), App.Vector(*axis))


def stadium_extrude_y(cx, cz, w, h, y0, y1):
    """Stadium (slot) profile in XZ extruded along +Y from y0 to y1."""
    r = min(w, h) * 0.48
    hx, hz = w * 0.5, h * 0.5
    p = App.Vector
    pts = [
        p(cx - hx + r, y0, cz - hz), p(cx + hx - r, y0, cz - hz),
        p(cx + hx, y0, cz - hz + r), p(cx + hx, y0, cz + hz - r),
        p(cx + hx - r, y0, cz + hz), p(cx - hx + r, y0, cz + hz),
        p(cx - hx, y0, cz + hz - r), p(cx - hx, y0, cz - hz + r),
    ]
    c = [
        p(cx + hx - r + r * math.cos(math.radians(-45)), y0, cz - hz + r + r * math.sin(math.radians(-45))),
        p(cx + hx - r + r * math.cos(math.radians(45)), y0, cz + hz - r + r * math.sin(math.radians(45))),
        p(cx - hx + r + r * math.cos(math.radians(135)), y0, cz + hz - r + r * math.sin(math.radians(135))),
        p(cx - hx + r + r * math.cos(math.radians(225)), y0, cz - hz + r + r * math.sin(math.radians(225))),
    ]
    edges = [
        Part.makeLine(pts[0], pts[1]),
        Part.Arc(pts[1], c[0], pts[2]).toShape(),
        Part.makeLine(pts[2], pts[3]),
        Part.Arc(pts[3], c[1], pts[4]).toShape(),
        Part.makeLine(pts[4], pts[5]),
        Part.Arc(pts[5], c[2], pts[6]).toShape(),
        Part.makeLine(pts[6], pts[7]),
        Part.Arc(pts[7], c[3], pts[0]).toShape(),
    ]
    return Part.Face(Part.Wire(edges)).extrude(App.Vector(0, y1 - y0, 0))


def _make_text_compound_xy(txt, height, depth):
    if not os.path.isfile(os.path.join(FONT_DIR, FONT_FILE)):
        return None
    wire_groups = Part.makeWireString(txt, FONT_DIR, FONT_FILE, height, 0.0)
    solids = []
    for ch_wires in wire_groups:
        if not ch_wires:
            continue
        sorted_w = sorted(ch_wires, key=lambda w: w.BoundBox.XLength * w.BoundBox.YLength, reverse=True)
        outer = Part.Face(sorted_w[0])
        for hw in sorted_w[1:]:
            try:
                outer = outer.cut(Part.Face(hw))
            except Exception:
                pass
        solids.append(outer.extrude(App.Vector(0, 0, depth)))
    if not solids:
        return None
    comp = Part.makeCompound(solids)
    bb = comp.BoundBox
    comp.translate(App.Vector(-0.5 * (bb.XMin + bb.XMax), -0.5 * (bb.YMin + bb.YMax), 0.0))
    return comp


def kicad_to_enc(p, x_pcb, y_pcb):
    return (x_pcb + p["PCB_SHIFT_X"], p["PCB_SHIFT_Y"] - y_pcb)


def screen_aperture(p):
    ax0 = p["LCD_RIGHT_X"] - p["LCD_PCB_W"] + p["LCD_AA_LEFT_OFF"]
    ax1 = ax0 + p["LCD_AA_W"]
    ay1 = p["LCD_TOP_Y"] - p["LCD_AA_TOP_OFF"]
    ay0 = ay1 - p["LCD_AA_H"]
    m = p["WIN_MARGIN"]
    return (ax0 - m, ay0 - m, ax1 + m, ay1 + m)


# ==============================================================================
# 3. STRUCTURAL SHELLS (REAR SHELL & FRONT BEZEL)
# ==============================================================================
def build_rear_shell(p):
    hx = p["OUT_W"] * 0.5
    hy = p["OUT_H"] * 0.5
    r_out = p["OUT_R"]
    wt = p["WALL_T"]
    ch = p["CHAMFER_EXT"]
    pz = p["PARTING_Z"]
    lip_h = p["LIP_H"]
    r_in = r_out - wt

    # Outer shell with clean 1.0 mm rear bottom bevel (prints flat on bed at Z=0 with zero supports)
    rear_bot = rounded_rect_loft(-hx + ch, -hy + ch, hx - ch, hy - ch, r_out - ch, 0.0,
                                 -hx, -hy, hx, hy, r_out, ch)
    rear_body = rounded_rect_prism(-hx, -hy, hx, hy, r_out, ch, pz)
    shell = rear_bot.fuse(rear_body)

    # Inner rabbet lip (17.5 .. 18.8 mm, inset 1.45 mm from outer face)
    lip_inset = 1.45
    lip = rounded_rect_prism(-hx + lip_inset, -hy + lip_inset, hx - lip_inset, hy - lip_inset,
                             r_out - lip_inset, pz - 0.1, pz + lip_h)
    shell = shell.fuse(lip)

    # Hollow out interior cavity above floor (Z >= 2.5 mm)
    cav = rounded_rect_prism(-hx + wt, -hy + wt, hx - wt, hy - wt, r_in,
                             p["REAR_FLOOR_T"], pz + lip_h + 1.0)
    shell = shell.cut(cav)

    # Relieve inner rabbet lip around 4 bezel screw bosses so FrontBezel bosses sit cleanly
    boss_pts = [p["BEZEL_BOSS_TL"], p["BEZEL_BOSS_BL"], p["BEZEL_BOSS_TR"], p["BEZEL_BOSS_BR"]]
    for bx, by in boss_pts:
        shell = shell.cut(make_cyl(bx, by, pz - 0.2, 4.3, lip_h + 1.0))

    # Relieve top-right rabbet lip & shallow pocket for pure-plastic alignment tab on FrontBezel
    shell = shell.cut(make_box_bounds(p["TR_TAB_X"] - 4.3, p["TR_TAB_X"] + 4.3,
                                      hy - wt - 0.2, hy - lip_inset - 0.05, pz - 1.8, pz + lip_h + 0.5))

    # 4 perimeter M3 screw bosses in RearShell (Z = 0 .. 17.5)
    for bx, by in boss_pts:
        boss = make_cyl(bx, by, p["REAR_FLOOR_T"] - 0.5, 3.6, pz - p["REAR_FLOOR_T"] + 0.5)
        # Keep strictly inside outer perimeter
        outer_clip = rounded_rect_prism(-hx + 0.2, -hy + 0.2, hx - 0.2, hy - 0.2, r_out - 0.2, 0.0, pz)
        boss = boss.common(outer_clip)
        shell = shell.fuse(boss)

    # Internal VentClip mounting plateau (28x28 mm centered at (+6.0, 0.0), Z = 0..6.4 mm)
    cx, cy = p["CLIP_CX"], p["CLIP_CY"]
    plat_w = p["CLIP_PLATE_W"]
    plat = rounded_rect_prism(cx - plat_w * 0.5, cy - plat_w * 0.5,
                              cx + plat_w * 0.5, cy + plat_w * 0.5, 3.5,
                              p["REAR_FLOOR_T"] - 0.5, 6.4)
    shell = shell.fuse(plat)

    # 3 x M2.5 PCB mounting bosses (H3, H4, H5) -> top at PCB_Z0 = 7.0 mm
    h_m25 = [kicad_to_enc(p, 3.5, 3.5), kicad_to_enc(p, 3.5, 53.5), kicad_to_enc(p, 86.5, 53.5)]
    for mx, my in h_m25:
        b = make_cyl(mx, my, p["REAR_FLOOR_T"] - 0.5, 2.7, p["PCB_Z0"] - p["REAR_FLOOR_T"] + 0.5)
        shell = shell.fuse(b)

    # 2 x H1/H2 support pads (M3x11 standoffs with recessed pocket for M3x6 pan screw heads)
    for hx_pcb, hy_pcb in ((62.0, 3.75), (62.0, 53.25)):
        sx, sy = kicad_to_enc(p, hx_pcb, hy_pcb)
        pad = make_cyl(sx, sy, p["REAR_FLOOR_T"] - 0.5, 4.4, p["PCB_Z0"] - p["REAR_FLOOR_T"] + 0.5)
        shell = shell.fuse(pad)

    # 2 x Left MSP3525 M3 standoff towers (Z = 2.5 .. 19.6 mm, slim OD 6.8 mm top to clear LCD glass)
    lcd_z0 = p["PCB_Z0"] + p["PCB_T"] + p["INTER_BOARD_GAP"]  # 19.6 mm
    lx = p["LCD_RIGHT_X"] - p["LCD_PCB_W"] + 3.0               # -58.50 mm
    for ly in (p["LCD_TOP_Y"] - 3.0, p["LCD_TOP_Y"] - p["LCD_PCB_H"] + 3.0):  # +/-24.75 mm
        base_tw = make_cyl(lx, ly, p["REAR_FLOOR_T"] - 0.5, 3.9, 13.0)
        top_tw = make_cyl(lx, ly, 15.0, 3.4, lcd_z0 - 15.0)
        shell = shell.fuse(base_tw).fuse(top_tw)

    # GPS 25x25 mm active patch corner cradle ribs (left bay)
    gx, gy = p["GPS_CX"], p["GPS_CY"]
    ghw = p["GPS_W"] * 0.5
    ghh = p["GPS_H"] * 0.5
    rib_h = p["GPS_FLOOR_T"] + p["GPS_T"] + 1.0  # 10.3 mm
    for sx in (-1, 1):
        for sy in (-1, 1):
            # L-shaped corner guides leaving center & coax exit open
            rx0 = gx + sx * ghw if sx > 0 else gx - ghw - 1.6
            rx1 = gx + sx * ghw + 1.6 if sx > 0 else gx - ghw
            ry0 = gy + sy * (ghh - 5.5) if sy > 0 else gy - ghh - 1.6
            ry1 = gy + sy * ghh + 1.6 if sy > 0 else gy - ghh + 5.5
            shell = shell.fuse(make_box_bounds(rx0, rx1, ry0, ry1, p["GPS_FLOOR_T"] - 0.3, rib_h))

            rx2 = gx + sx * (ghw - 5.5) if sx > 0 else gx - ghw - 1.6
            rx3 = gx + sx * ghw + 1.6 if sx > 0 else gx - ghw + 5.5
            ry2 = gy + sy * ghh if sy > 0 else gy - ghh - 1.6
            ry3 = gy + sy * ghh + 1.6 if sy > 0 else gy - ghh
            shell = shell.fuse(make_box_bounds(rx2, rx3, ry2, ry3, p["GPS_FLOOR_T"] - 0.3, rib_h))

    # --- Cutouts ---
    # 1. GPS thinned rear wall pocket (25.4 x 25.4 mm, Z = 1.8 .. 2.5)
    shell = shell.cut(make_box_bounds(gx - ghw, gx + ghw, gy - ghh, gy + ghh,
                                      p["GPS_FLOOR_T"], p["REAR_FLOOR_T"] + 0.5))

    # 2. 4 perimeter bezel screw through-holes + rear counterbores
    for bx, by in boss_pts:
        shell = shell.cut(make_cyl(bx, by, -0.5, p["M3_CLR_D"] * 0.5, pz + 1.0))
        shell = shell.cut(make_cyl(bx, by, -0.5, p["M3_SHCS_CB_D"] * 0.5, p["M3_SHCS_CB_DPT"] + 0.5))

    # 3. 4 blind M3x5.7 insert holes + central square key recess for VentClip
    bp = p["CLIP_BOLT_PITCH"] * 0.5
    for sx in (-1, 1):
        for sy in (-1, 1):
            shell = shell.cut(make_cyl(cx + sx * bp, cy + sy * bp, -0.5,
                                       p["M3_INS_HOLE_D"] * 0.5, p["M3_INS_HOLE_DPT"] + 0.3))
    kh = 7.0
    shell = shell.cut(make_box_bounds(cx - kh, cx + kh, cy - kh, cy + kh, -0.5, p["CLIP_KEY_D"]))

    # 4. H3, H4, H5 M2.5 pilot holes
    for mx, my in h_m25:
        shell = shell.cut(make_cyl(mx, my, p["PCB_Z0"] - p["M25_PILOT_DPT"],
                                   p["M25_PILOT_D"] * 0.5, p["M25_PILOT_DPT"] + 0.5))

    # 5. H1, H2 M3x6 pan screw head clearance pockets
    for hx_pcb, hy_pcb in ((62.0, 3.75), (62.0, 53.25)):
        sx, sy = kicad_to_enc(p, hx_pcb, hy_pcb)
        shell = shell.cut(make_cyl(sx, sy, p["PCB_Z0"] - 2.8, 3.25, 3.3))

    # 6. Left MSP3525 M3x5.7 blind insert holes
    for ly in (p["LCD_TOP_Y"] - 3.0, p["LCD_TOP_Y"] - p["LCD_PCB_H"] + 3.0):
        shell = shell.cut(make_cyl(lx, ly, lcd_z0 - p["M3_INS_HOLE_DPT"],
                                   p["M3_INS_HOLE_D"] * 0.5, p["M3_INS_HOLE_DPT"] + 0.5))

    # 7. USB-C stadium window in bottom wall
    shell = shell.cut(stadium_extrude_y(p["USBC_X"], p["USBC_Z"],
                                        p["USBC_WIN_W"], p["USBC_WIN_H"], -hy - 0.5, -hy + wt + 1.0))

    # 8. Buzzer acoustic stadium slots (5 bottom wall + 4 rear wall clear of all 4 VentClip orientations)
    for k in range(-2, 3):
        bx_s = p["BZ1_X"] + k * 4.2
        shell = shell.cut(stadium_extrude_y(bx_s, 10.2, 2.2, 6.8, -hy - 0.5, -hy + wt + 1.0))
    for k in range(4):
        rx_s = -14.0 + k * 3.8
        shell = shell.cut(rounded_rect_prism(rx_s - 0.9, -24.5, rx_s + 0.9, -17.5, 0.8, -0.5, p["REAR_FLOOR_T"] + 0.5))

    # 9. Modem convection vents (top wall + rear intake clear of GPS & VentClip)
    for vx in (-22.0, -14.0, -6.0, 2.0, 10.0, 18.0):
        shell = shell.cut(stadium_extrude_y(vx, 10.2, 5.2, 2.4, hy - wt - 1.0, hy + 0.5))
    for vx in (-24.0, -19.5, -15.0):
        shell = shell.cut(rounded_rect_prism(vx - 1.0, 13.5, vx + 1.0, 23.5, 0.9, -0.5, p["REAR_FLOOR_T"] + 0.5))

    # 10. Subtle recessed label on rear floor ("TechBIT CAB v2") clear of GPS & buzzer slots
    lbl = _make_text_compound_xy("TechBIT CAB v2", 3.6, 0.6)
    if lbl is not None:
        lbl.rotate(App.Vector(0, 0, 0), App.Vector(0, 1, 0), 180.0)
        lbl.translate(App.Vector(-42.0, -22.0, 0.45))
        shell = shell.cut(lbl)

    return shell


def build_front_bezel(p):
    hx = p["OUT_W"] * 0.5
    hy = p["OUT_H"] * 0.5
    r_out = p["OUT_R"]
    wt = p["WALL_T"]
    ch = p["CHAMFER_EXT"]
    pz = p["PARTING_Z"]
    fz = p["BEZEL_FRONT_Z"]
    pt = p["BEZEL_PLATE_T"]
    plate_z0 = fz - pt            # 25.1 mm
    lip_inset = 1.45
    skirt_in = lip_inset - 0.25   # 1.20 mm -> 0.25 mm radial clearance around RearShell lip
    r_in = r_out - wt

    # Sleek Spotify Car Thing outer bezel body with 1.0 mm front chamfer
    b_body = rounded_rect_prism(-hx, -hy, hx, hy, r_out, pz, fz - ch)
    b_top = rounded_rect_loft(-hx, -hy, hx, hy, r_out, fz - ch,
                              -hx + ch, -hy + ch, hx - ch, hy - ch, r_out - ch, fz)
    bezel = b_body.fuse(b_top)

    # Hollow interior cavity: stepped to mate over RearShell rabbet lip
    cav_lo = rounded_rect_prism(-hx + skirt_in, -hy + skirt_in, hx - skirt_in, hy - skirt_in,
                                r_out - skirt_in, pz - 0.5, pz + p["LIP_H"] + 0.35)
    cav_hi = rounded_rect_prism(-hx + wt, -hy + wt, hx - wt, hy - wt,
                                r_in, pz + p["LIP_H"] + 0.2, plate_z0)
    bezel = bezel.cut(cav_lo).cut(cav_hi)

    # 4 perimeter bezel bosses (Z = 17.6 .. 25.5) with M3x5.7 blind insert holes
    boss_pts = [p["BEZEL_BOSS_TL"], p["BEZEL_BOSS_BL"], p["BEZEL_BOSS_TR"], p["BEZEL_BOSS_BR"]]
    outer_clip = rounded_rect_prism(-hx + 0.2, -hy + 0.2, hx - 0.2, hy - 0.2, r_out - 0.2, pz, fz - 0.5)
    for bx, by in boss_pts:
        boss = make_cyl(bx, by, pz + 0.1, 3.5, plate_z0 - pz + 0.4)
        boss = boss.common(outer_clip)
        bezel = bezel.fuse(boss)

    # Pure-plastic top-right alignment tab (zero metal near ESP32 antenna)
    tab = make_box_bounds(p["TR_TAB_X"] - 4.0, p["TR_TAB_X"] + 4.0,
                          hy - wt - 0.05, hy - lip_inset - 0.30, pz - 1.5, plate_z0 + 0.3)
    bezel = bezel.fuse(tab)

    # Internal button guide collar wrapping outside the captive flange (Z = 22.2 .. 25.1)
    sw1x, sw1y = p["SW1_X"], p["SW1_Y"]
    collar_out = rounded_rect_prism(sw1x - (p["BTN_FLANGE_W"] * 0.5 + 1.4), sw1y - (p["BTN_FLANGE_H"] * 0.5 + 1.3),
                                    sw1x + (p["BTN_FLANGE_W"] * 0.5 + 1.4), sw1y + (p["BTN_FLANGE_H"] * 0.5 + 1.3),
                                    3.6, 22.2, plate_z0 + 0.3)
    bezel = bezel.fuse(collar_out)

    # --- Cutouts ---
    # 1. M3x5.7 blind insert holes in the 4 bosses
    for bx, by in boss_pts:
        bezel = bezel.cut(make_cyl(bx, by, pz - 0.2, p["M3_INS_HOLE_D"] * 0.5, p["M3_INS_HOLE_DPT"] + 0.3))

    # 2. Chamfered screen window
    wx0, wy0, wx1, wy1 = screen_aperture(p)
    wr = p["WIN_CORNER_R"]
    wch = p["WIN_CHAMFER"]
    win_thru = rounded_rect_prism(wx0, wy0, wx1, wy1, wr, plate_z0 - 0.5, fz + 0.5)
    win_chamf = rounded_rect_loft(wx0, wy0, wx1, wy1, wr, fz - wch,
                                  wx0 - wch, wy0 - wch, wx1 + wch, wy1 + wch, wr + wch, fz + 0.1)
    bezel = bezel.cut(win_thru).cut(win_chamf)

    # 3. SW3 encoder neck hole (12.0 mm dia + 0.4 mm front chamfer)
    kx, ky = p["SW3_X"], p["SW3_Y"]
    kr = p["KNOB_BEZEL_HOLE_D"] * 0.5
    bezel = bezel.cut(make_cyl(kx, ky, plate_z0 - 0.5, kr, pt + 1.0))
    bezel = bezel.cut(make_cone(kx, ky, fz - 0.4, kr, kr + 0.5, 0.5))

    # 4. SW1 captive button flange pocket (Z < 25.1) + cap window (Z = 25.1 .. 27.1, 0.3 mm clearance)
    fw_clr = p["BTN_FLANGE_W"] + 0.6
    fh_clr = p["BTN_FLANGE_H"] + 0.6
    bezel = bezel.cut(rounded_rect_prism(sw1x - fw_clr * 0.5, sw1y - fh_clr * 0.5,
                                         sw1x + fw_clr * 0.5, sw1y + fh_clr * 0.5,
                                         3.0, 21.8, plate_z0))
    bw = p["BTN_CAP_W"] + 0.6
    bh = p["BTN_CAP_H"] + 0.6
    bezel = bezel.cut(rounded_rect_prism(sw1x - bw * 0.5, sw1y - bh * 0.5,
                                         sw1x + bw * 0.5, sw1y + bh * 0.5,
                                         2.5, plate_z0 - 0.5, fz + 0.5))
    bezel = bezel.cut(rounded_rect_loft(sw1x - bw * 0.5, sw1y - bh * 0.5,
                                        sw1x + bw * 0.5, sw1y + bh * 0.5, 2.5, fz - 0.4,
                                        sw1x - bw * 0.5 - 0.4, sw1y - bh * 0.5 - 0.4,
                                        sw1x + bw * 0.5 + 0.4, sw1y + bh * 0.5 + 0.4, 2.9, fz + 0.1))

    # 5. SW2 BOOT recovery pinhole
    bezel = bezel.cut(make_cyl(p["SW2_PINHOLE_X"], p["SW2_PINHOLE_Y"],
                               plate_z0 - 0.5, p["SW2_PINHOLE_D"] * 0.5, pt + 1.0))

    return bezel


# ==============================================================================
# 4. CONTROLS & ELASTIC PARTS (KNOB, BUTTON, GASKET)
# ==============================================================================
def build_knob_core_petg(p):
    kx, ky = p["SW3_X"], p["SW3_Y"]
    z_top = p["KNOB_TOP_Z"]
    z_sk0 = p["KNOB_SKIRT_Z0"]
    z_sl0 = p["KNOB_SLEEVE_Z0"]
    r_out = p["KNOB_OD"] * 0.5
    r_waist = p["KNOB_WAIST_OD"] * 0.5
    r_sl = p["KNOB_SLEEVE_OD"] * 0.5

    # Support-free upside-down profile: upper lip (37.3..39.1), spline waist (31.6..37.3),
    # 45-deg expansion (30.3..31.6), lower lip (28.9..30.3), D-shaft sleeve (24.1..28.9)
    upper_lip = make_cyl(kx, ky, 37.3, r_out, z_top - 37.3)
    waist = make_cyl(kx, ky, 31.6, r_waist, 37.3 - 31.6)
    chamf_exp = make_cone(kx, ky, 30.3, r_out, r_waist, 31.6 - 30.3)
    lower_lip = make_cyl(kx, ky, z_sk0, r_out, 30.3 - z_sk0)
    sleeve = make_cyl(kx, ky, z_sl0, r_sl, z_sk0 - z_sl0 + 0.5)
    knob = upper_lip.fuse(waist).fuse(chamf_exp).fuse(lower_lip).fuse(sleeve)

    # 12 axial anti-slip splines on waist for Knob_Grip_TPU
    for i in range(12):
        ang = math.radians(i * 30.0)
        sx = kx + (r_waist + 0.1) * math.cos(ang)
        sy = ky + (r_waist + 0.1) * math.sin(ang)
        knob = knob.fuse(make_cyl(sx, sy, 31.6, 0.55, 37.3 - 31.6))

    # Subtle outer top chamfer + thumb dish
    top_ring = make_cyl(kx, ky, z_top - 0.8, r_out + 1.0, 1.5)
    top_keep = make_cone(kx, ky, z_top - 0.8, r_out, r_out - 0.8, 0.8)
    knob = knob.cut(top_ring.cut(top_keep))
    dish = make_cone(kx, ky, z_top - 0.65, 5.5, 8.0, 0.7)
    knob = knob.cut(dish)

    # Internal D-shaft bore (up to Z = 29.0 -> 0.4 mm clear above shaft tip 28.6)
    r_b = p["KNOB_D_BORE_R"]
    bore = make_cyl(kx, ky, z_sl0 - 0.5, r_b, 29.0 - z_sl0 + 0.5)
    # Leave D-flat (EC11E flat is on +Y or -Y; EC11E footprint has pins along Y -> flat faces -X or +Y;
    # keep symmetric orientation with D-flat facing +Y)
    flat_block = make_box_bounds(kx - r_b - 0.5, kx + r_b + 0.5,
                                 ky + p["KNOB_D_FLAT"], ky + r_b + 0.5, z_sl0 - 0.5, 29.0)
    d_cutter = bore.cut(flat_block)
    knob = knob.cut(d_cutter)

    return knob


def build_knob_grip_tpu(p):
    kx, ky = p["SW3_X"], p["SW3_Y"]
    z0, z1 = 31.75, 37.15
    h = z1 - z0
    r_out = p["KNOB_GRIP_OD"] * 0.5
    r_in = p["KNOB_WAIST_OD"] * 0.5 + 0.08

    grip = make_cyl(kx, ky, z0, r_out, h)
    # 24 crisp tactile flutes around circumference
    for i in range(24):
        ang = math.radians(i * 15.0)
        fx = kx + (r_out + 0.35) * math.cos(ang)
        fy = ky + (r_out + 0.35) * math.sin(ang)
        grip = grip.cut(make_cyl(fx, fy, z0 - 0.2, 0.65, h + 0.4))

    grip = grip.cut(make_cyl(kx, ky, z0 - 0.2, r_in, h + 0.4))
    # Matching 12 internal spline pockets
    for i in range(12):
        ang = math.radians(i * 30.0)
        sx = kx + (r_in + 0.05) * math.cos(ang)
        sy = ky + (r_in + 0.05) * math.sin(ang)
        grip = grip.cut(make_cyl(sx, sy, z0 - 0.2, 0.65, h + 0.4))

    return grip


def build_button_cap_petg(p):
    bx, by = p["SW1_X"], p["SW1_Y"]
    cw, ch = p["BTN_CAP_W"], p["BTN_CAP_H"]
    fw, fh = p["BTN_FLANGE_W"], p["BTN_FLANGE_H"]
    z_top = p["BTN_CAP_TOP_Z"]
    z_pl = p["SW1_PLUNGER_Z"]

    # Exposed rounded-pill cap (Z = 24.4 .. 29.3) with 0.5 mm top chamfer
    cap_body = rounded_rect_prism(bx - cw * 0.5, by - ch * 0.5, bx + cw * 0.5, by + ch * 0.5,
                                  2.2, 24.4, z_top - 0.5)
    cap_top = rounded_rect_loft(bx - cw * 0.5, by - ch * 0.5, bx + cw * 0.5, by + ch * 0.5, 2.2, z_top - 0.5,
                                bx - cw * 0.5 + 0.5, by - ch * 0.5 + 0.5, bx + cw * 0.5 - 0.5, by + ch * 0.5 - 0.5,
                                1.7, z_top)
    # 45-deg printable captive flange (Z = 22.8 .. 24.4)
    fl_taper = rounded_rect_loft(bx - cw * 0.5, by - ch * 0.5, bx + cw * 0.5, by + ch * 0.5, 2.2, 24.4,
                                 bx - fw * 0.5, by - fh * 0.5, bx + fw * 0.5, by + fh * 0.5, 2.8, 23.2)
    fl_base = rounded_rect_prism(bx - fw * 0.5, by - fh * 0.5, bx + fw * 0.5, by + fh * 0.5,
                                 2.8, 22.6, 23.2)
    # Guided stem down to SW1 plunger (Z = 13.6 .. 22.8)
    stem = rounded_rect_prism(bx - 4.0, by - 2.4, bx + 4.0, by + 2.4, 1.5, z_pl, 22.8)

    return cap_body.fuse(cap_top).fuse(fl_taper).fuse(fl_base).fuse(stem)


def build_screen_gasket_tpu(p, compressed=True):
    wx0, wy0, wx1, wy1 = screen_aperture(p)
    gx0 = p["LCD_RIGHT_X"] - p["LCD_PCB_W"] + p["LCD_GLASS_LEFT_OFF"] - 0.2   # -55.16
    gx1 = p["LCD_RIGHT_X"] - 6.8                                               # +29.70 (clear of H1/H2 screws)
    gy0 = -p["LCD_GLASS_H"] * 0.5                                              # -27.75
    gy1 = +p["LCD_GLASS_H"] * 0.5                                              # +27.75

    z0 = p["PCB_Z0"] + p["PCB_T"] + p["INTER_BOARD_GAP"] + p["LCD_PCB_T"] + p["LCD_GLASS_T"]  # 24.20
    thick = p["GASKET_T_COMP"] if compressed else p["GASKET_T_NOM"]

    outer = rounded_rect_prism(gx0, gy0, gx1, gy1, 1.2, z0, z0 + thick)
    inner = rounded_rect_prism(wx0 - 0.4, wy0 - 0.4, wx1 + 0.4, wy1 + 0.4,
                               p["WIN_CORNER_R"] + 0.3, z0 - 0.2, z0 + thick + 0.2)
    return outer.cut(inner)


# ==============================================================================
# 5. 4-ORIENTATION AC VENT CLIP MOUNT ("ПАХНЮЧКА")
# ==============================================================================
def build_vent_clip_petg(p):
    cx, cy = p["CLIP_CX"], p["CLIP_CY"]
    pw = p["CLIP_PLATE_W"]
    pt = p["CLIP_PLATE_T"]
    bp = p["CLIP_BOLT_PITCH"] * 0.5

    # Baseplate Z = -4.0 .. 0.0 + anti-rotation square key Z = 0.0 .. +0.9
    plate = rounded_rect_prism(cx - pw * 0.5, cy - pw * 0.5, cx + pw * 0.5, cy + pw * 0.5,
                               3.5, -pt, 0.0)
    kh = p["CLIP_KEY_W"] * 0.5
    key = rounded_rect_prism(cx - kh, cy - kh, cx + kh, cy + kh, 1.5, -0.1, p["CLIP_KEY_D"] - 0.1)
    clip = plate.fuse(key)

    # Central spine bridge connecting both spring jaws + 45-deg structural gussets
    spine_w = 13.0
    spine = make_box_bounds(cx - spine_w * 0.5, cx + spine_w * 0.5, cy - 5.2, cy + 5.2, -10.5, -pt + 0.2)
    clip = clip.fuse(spine)

    # Twin spring jaws extending backward (-Z = -4.0 .. -30.0)
    gap = p["CLIP_JAW_GAP"]
    jaw_t = 2.6
    jaw_len = p["CLIP_JAW_LEN"]
    z_base = -pt
    z_tip = z_base - jaw_len  # -30.0

    for sy in (-1, 1):
        y_in = sy * (gap * 0.5)
        y_out = sy * (gap * 0.5 + jaw_t)
        y0, y1 = min(y_in, y_out), max(y_in, y_out)
        jaw = make_box_bounds(cx - 6.0, cx + 6.0, y0, y1, z_tip, z_base + 0.2)
        # 45-deg root gusset between baseplate and jaw
        gus = make_box_bounds(cx - 6.0, cx + 6.0,
                              min(y_out, sy * (gap * 0.5 + jaw_t + 3.2)),
                              max(y_out, sy * (gap * 0.5 + jaw_t + 3.2)),
                              z_base - 4.0, z_base + 0.1)
        clip = clip.fuse(jaw).fuse(gus)

        # Inward retention barb near tip
        by0 = min(y_in, y_in - sy * 0.9)
        by1 = max(y_in, y_in - sy * 0.9)
        barb = make_box_bounds(cx - 5.5, cx + 5.5, by0, by1, z_tip + 1.0, z_tip + 4.5)
        clip = clip.fuse(barb)

    # Integrated lower anti-sag stabilizer leg (with rounded tip for VentFoot_TPU)
    leg_y0 = cy - p["CLIP_LEG_DROP"]
    leg_y1 = cy - 5.0
    leg = rounded_rect_prism(cx - 5.0, leg_y0, cx + 5.0, leg_y1, 2.5, -10.5, -pt + 0.2)
    foot_post = rounded_rect_prism(cx - 4.5, leg_y0 + 1.0, cx + 4.5, leg_y0 + 9.0, 2.0, -18.5, -9.5)
    clip = clip.fuse(leg).fuse(foot_post)

    # 4 x M3 through-holes + counterbores on baseplate
    for sx in (-1, 1):
        for sy in (-1, 1):
            bx, by = cx + sx * bp, cy + sy * bp
            clip = clip.cut(make_cyl(bx, by, -pt - 0.5, p["M3_CLR_D"] * 0.5, pt + 1.0))
            clip = clip.cut(make_cyl(bx, by, -pt - 0.5, 3.0, 1.8))

    return clip


def build_vent_grip_tpu(p, sy=1):
    cx, cy = p["CLIP_CX"], p["CLIP_CY"]
    gap = p["CLIP_JAW_GAP"]
    jaw_t = 2.6
    z_tip = -p["CLIP_PLATE_T"] - p["CLIP_JAW_LEN"]
    z0 = z_tip - 1.5     # -31.5 (closed soft tip)
    z1 = z_tip + 19.0    # -11.0 (0.5 mm clear of central spine at -10.5)

    y_in = sy * (gap * 0.5)
    y_out = sy * (gap * 0.5 + jaw_t)
    t_pad = 1.2
    t_out = 1.1

    y_sl_in = y_in - sy * t_pad
    y_sl_out = y_out + sy * t_out
    sl_y0, sl_y1 = min(y_sl_in, y_sl_out), max(y_sl_in, y_sl_out)

    sleeve = rounded_rect_prism(cx - 7.1, sl_y0, cx + 7.1, sl_y1, 1.4, z0, z1)

    # 3 traction grip ridges on inner louver-contacting face
    for rz in (z_tip + 6.0, z_tip + 11.0, z_tip + 16.0):
        ry0 = min(y_sl_in, y_sl_in - sy * 0.45)
        ry1 = max(y_sl_in, y_sl_in - sy * 0.45)
        sleeve = sleeve.fuse(make_box_bounds(cx - 6.5, cx + 6.5, ry0, ry1, rz - 0.8, rz + 0.8))

    # Hollow out exact jaw pocket + barb cavity
    j_y0, j_y1 = min(y_in, y_out) - 0.12, max(y_in, y_out) + 0.12
    jaw_cav = make_box_bounds(cx - 6.15, cx + 6.15, j_y0, j_y1, z_tip - 0.15, z1 + 0.5)
    by0 = min(y_in, y_in - sy * 0.9) - 0.12
    by1 = max(y_in, y_in - sy * 0.9) + 0.12
    barb_cav = make_box_bounds(cx - 5.65, cx + 5.65, by0, by1, z_tip + 0.85, z_tip + 4.65)
    return sleeve.cut(jaw_cav).cut(barb_cav)


def build_vent_foot_tpu(p):
    cx, cy = p["CLIP_CX"], p["CLIP_CY"]
    leg_y0 = cy - p["CLIP_LEG_DROP"]
    outer = rounded_rect_prism(cx - 5.9, leg_y0 - 0.4, cx + 5.9, leg_y0 + 10.4, 2.8, -20.5, -10.5)
    cav = rounded_rect_prism(cx - 4.65, leg_y0 + 0.85, cx + 4.65, leg_y0 + 9.15, 2.1, -18.7, -9.5)
    return outer.cut(cav)


# ==============================================================================
# 6. CALIBRATION COUPONS
# ==============================================================================
def build_calibration_parts(p):
    # 1. D-shaft fit gauge (single target bore matching Knob_Core_PETG)
    r_b = p["KNOB_D_BORE_R"]
    g_knob = make_cyl(0.0, 0.0, 0.0, 8.0, 6.0)
    bore = make_cyl(0.0, 0.0, -0.5, r_b, 7.0)
    flat_b = make_box_bounds(-r_b - 0.5, r_b + 0.5, p["KNOB_D_FLAT"], r_b + 0.5, -0.5, 7.0)
    g_knob = g_knob.cut(bore.cut(flat_b))

    # 2. Single VentClip jaw + M3x5.7 insert block
    g_jaw = rounded_rect_prism(-10.0, -10.0, 10.0, 10.0, 2.5, 0.0, 6.0)
    g_jaw = g_jaw.cut(make_cyl(0.0, 0.0, -0.2, p["M3_INS_HOLE_D"] * 0.5, p["M3_INS_HOLE_DPT"] + 0.2))
    g_jaw = g_jaw.fuse(make_box_bounds(-6.0, 6.0, 4.0, 6.6, 5.5, 24.0))

    return {"Cal_KnobShaftFit_PETG": g_knob, "Cal_VentJaw_PETG": g_jaw}


# ==============================================================================
# 7. REFERENCE HARDWARE & VERIFICATION
# ==============================================================================
def build_reference_hardware(p):
    z_pcb = p["PCB_Z0"]
    z_pcb_top = z_pcb + p["PCB_T"]
    lcd_z0 = z_pcb_top + p["INTER_BOARD_GAP"]
    lcd_z1 = lcd_z0 + p["LCD_PCB_T"]
    glass_z1 = lcd_z1 + p["LCD_GLASS_T"]

    rx = p["LCD_RIGHT_X"]
    lx = rx - p["LCD_PCB_W"]
    ty = p["LCD_TOP_Y"]
    by = ty - p["LCD_PCB_H"]

    # MSP3525 PCB
    msp_pcb = make_box_bounds(lx, rx, by, ty, lcd_z0, lcd_z1)
    for hx in (lx + 3.0, rx - 3.0):
        for hy in (by + 3.0, ty - 3.0):
            msp_pcb = msp_pcb.cut(make_cyl(hx, hy, lcd_z0 - 0.5, 1.6, p["LCD_PCB_T"] + 1.0))

    # MSP3525 Glass/Backlight + Active Area
    gx0 = lx + p["LCD_GLASS_LEFT_OFF"]
    gx1 = gx0 + p["LCD_GLASS_W"]
    msp_glass = make_box_bounds(gx0, gx1, by, ty, lcd_z1, glass_z1)

    ax0 = lx + p["LCD_AA_LEFT_OFF"]
    ax1 = ax0 + p["LCD_AA_W"]
    ay1 = ty - p["LCD_AA_TOP_OFF"]
    ay0 = ay1 - p["LCD_AA_H"]
    msp_aa = make_box_bounds(ax0, ax1, ay0, ay1, glass_z1 - 0.2, glass_z1 + 0.05)

    # MSP3525 Back SMD components + 14-pin header (from check_cab_screen_v2.py)
    back_boxes = [(43, 60, 37, 55, 2.2), (83, 93, 21, 35, 2.2), (38, 46, 8, 19, 2.2), (18, 27, 8, 55, 2.0)]
    back_sols = [make_box_bounds(rx - u2, rx - u1, ty - v2, ty - v1, lcd_z0 - h, lcd_z0)
                 for u1, u2, v1, v2, h in back_boxes]
    # 14-pin header at x_pcb=63.0 -> X=+34.50
    hdr_x = 63.0 + p["PCB_SHIFT_X"]
    back_sols.append(make_box_bounds(hdr_x - 1.27, hdr_x + 1.27, ty - 46.8, ty - 10.2, lcd_z0 - 11.17, lcd_z0))
    msp_back = Part.makeCompound(back_sols)

    # EC11E15244B2 Rotary Encoder (body + M7 bushing + D-shaft)
    kx, ky = p["SW3_X"], p["SW3_Y"]
    enc_body = make_box_bounds(kx - 5.85, kx + 5.85, ky - 6.6, ky + 6.6, z_pcb_top, z_pcb_top + 6.5)
    enc_bush = make_cyl(kx, ky, z_pcb_top + 6.5, 3.6, 7.0)  # M7x0.75 + collar keepout
    enc_shaft_full = make_cyl(kx, ky, z_pcb_top + 13.5, 3.0, 6.5)
    enc_shaft_flat = make_box_bounds(kx - 3.5, kx + 3.5, ky + 1.5, ky + 3.5, z_pcb_top + 13.5, z_pcb_top + 20.1)
    enc_shaft = enc_shaft_full.cut(enc_shaft_flat)

    # A7670E-FASE modem keepout (24x24x2.4 mm at x_pcb=14.0, y_pcb=24.0 -> (-14.5, +4.5))
    mx, my = kicad_to_enc(p, 14.0, 24.0)
    modem = make_box_bounds(mx - 12.0, mx + 12.0, my - 12.0, my + 12.0, z_pcb_top, z_pcb_top + 2.4)

    # Antennas: GPS 25x25x7.5 mm patch & LTE 40x12x0.5 mm FPC
    gps = make_box_bounds(p["GPS_CX"] - 12.5, p["GPS_CX"] + 12.5,
                          p["GPS_CY"] - 12.5, p["GPS_CY"] + 12.5,
                          p["GPS_FLOOR_T"], p["GPS_FLOOR_T"] + p["GPS_T"])
    lte = make_box_bounds(-56.0, -16.0, p["OUT_H"] * 0.5 - p["WALL_T"] - 0.6,
                          p["OUT_H"] * 0.5 - p["WALL_T"] - 0.1, 4.0, 16.0)

    # USB-C plug overmold keepout (stadium profile in XZ entering along +Y)
    usb_plug = stadium_extrude_y(p["USBC_X"], p["USBC_Z"], 13.0, 7.2,
                                 -p["OUT_H"] * 0.5 - 12.0, -p["OUT_H"] * 0.5 + p["WALL_T"] + 0.5)

    # M3x11 standoffs at H1/H2
    st_list = []
    for hx_pcb, hy_pcb in ((62.0, 3.75), (62.0, 53.25)):
        sx, sy = kicad_to_enc(p, hx_pcb, hy_pcb)
        st_list.append(make_cyl(sx, sy, z_pcb_top, 2.75, p["INTER_BOARD_GAP"]))
    standoffs = Part.makeCompound(st_list)

    return {
        "Ref_MSP3525_PCB": msp_pcb,
        "Ref_MSP3525_Glass": msp_glass,
        "Ref_MSP3525_AA": msp_aa,
        "Ref_MSP3525_BackComps": msp_back,
        "Ref_Encoder_Body": enc_body,
        "Ref_Encoder_Bushing": enc_bush,
        "Ref_Encoder_Shaft": enc_shaft,
        "Ref_Modem_A7670E": modem,
        "Ref_GPS_Antenna": gps,
        "Ref_LTE_Antenna": lte,
        "Ref_USB_Plug_Keepout": usb_plug,
        "Ref_Standoffs": standoffs,
    }


def check_overlap(name_a, shape_a, name_b, shape_b, tol_vol=1e-2):
    vol = shape_a.common(shape_b).Volume
    status = "PASS" if vol <= tol_vol else "FAIL"
    print(f"  [{status}] Overlap {name_a:24s} vs {name_b:24s}: {vol:.4f} mm^3", flush=True)
    if vol > tol_vol:
        raise RuntimeError(f"Collision detected between {name_a} and {name_b}: {vol:.4f} mm^3")
    return vol


def export_stl(shape, path, linear_defl=0.05, angular_defl=0.15):
    m = MeshPart.meshFromShape(Shape=shape, LinearDeflection=linear_defl, AngularDeflection=angular_defl)
    m.write(path)
    return m.CountFacets


# ==============================================================================
# 8. MAIN EXECUTION
# ==============================================================================
def main():
    os.makedirs(STL_DIR, exist_ok=True)
    os.makedirs(CAL_DIR, exist_ok=True)
    os.makedirs(ASM_MESH_DIR, exist_ok=True)

    p = PARAMS
    doc = App.newDocument("cab_screen_enclosure")

    sp = doc.addObject("Spreadsheet::Sheet", "Params")
    for row, (k, v) in enumerate(p.items(), start=1):
        sp.set(f"A{row}", k)
        sp.set(f"B{row}", str(v))

    print("Building parametric PETG & TPU solids for cab_screen_v2...", flush=True)
    rear_sh = build_rear_shell(p)
    bezel_sh = build_front_bezel(p)
    knob_core_sh = build_knob_core_petg(p)
    knob_grip_sh = build_knob_grip_tpu(p)
    btn_sh = build_button_cap_petg(p)
    gasket_comp_sh = build_screen_gasket_tpu(p, compressed=True)
    gasket_nom_sh = build_screen_gasket_tpu(p, compressed=False)
    clip_sh = build_vent_clip_petg(p)
    grip_top_sh = build_vent_grip_tpu(p, sy=+1)
    grip_bot_sh = build_vent_grip_tpu(p, sy=-1)
    foot_sh = build_vent_foot_tpu(p)

    print(f"Loading PCB STEP: {PCB_STEP}", flush=True)
    pcb_sh = Part.read(PCB_STEP)
    pcb_sh.Placement = App.Placement(App.Vector(-128.50, 88.50, p["PCB_Z0"]), App.Rotation())
    refs = build_reference_hardware(p)

    print("Validating OCCT shapes...", flush=True)
    printable_check = [
        ("RearShell_PETG", rear_sh),
        ("FrontBezel_PETG", bezel_sh),
        ("Knob_Core_PETG", knob_core_sh),
        ("Knob_Grip_TPU", knob_grip_sh),
        ("ButtonCap_PETG", btn_sh),
        ("ScreenGasket_TPU_Nom", gasket_nom_sh),
        ("VentClip_PETG", clip_sh),
        ("VentGrip_TPU_Top", grip_top_sh),
        ("VentGrip_TPU_Bot", grip_bot_sh),
        ("VentFoot_TPU", foot_sh),
    ]
    for nm, sh in printable_check:
        assert sh.isValid(), f"{nm} is not a valid OCCT shape!"
        assert sh.Volume > 0, f"{nm} has zero volume!"
        bb = sh.BoundBox
        print(f"  OK {nm:24s}: Vol={sh.Volume:8.1f} mm^3 | BB=[{bb.XMin:.1f},{bb.XMax:.1f}]x[{bb.YMin:.1f},{bb.YMax:.1f}]x[{bb.ZMin:.1f},{bb.ZMax:.1f}]")

    print("Running OCCT collision checks (including pressed states & 4-orientation clip sweep)...", flush=True)
    # 1. Shell & PCB & Display checks
    check_overlap("Ref_PCB", pcb_sh, "RearShell_PETG", rear_sh)
    check_overlap("Ref_PCB", pcb_sh, "FrontBezel_PETG", bezel_sh)
    check_overlap("RearShell_PETG", rear_sh, "FrontBezel_PETG", bezel_sh)
    check_overlap("Ref_MSP3525_PCB", refs["Ref_MSP3525_PCB"], "RearShell_PETG", rear_sh)
    check_overlap("Ref_MSP3525_PCB", refs["Ref_MSP3525_PCB"], "FrontBezel_PETG", bezel_sh)
    check_overlap("Ref_MSP3525_Glass", refs["Ref_MSP3525_Glass"], "RearShell_PETG", rear_sh)
    check_overlap("Ref_MSP3525_Glass", refs["Ref_MSP3525_Glass"], "FrontBezel_PETG", bezel_sh)
    check_overlap("Ref_MSP3525_BackComps", refs["Ref_MSP3525_BackComps"], "RearShell_PETG", rear_sh)
    check_overlap("Ref_Modem_A7670E", refs["Ref_Modem_A7670E"], "RearShell_PETG", rear_sh)
    check_overlap("Ref_Standoffs", refs["Ref_Standoffs"], "RearShell_PETG", rear_sh)

    # 2. Screen Gasket checks (compressed height vs shells/glass; nominal has 0.30 mm design crush vs FrontBezel)
    check_overlap("ScreenGasket_TPU", gasket_comp_sh, "RearShell_PETG", rear_sh)
    check_overlap("ScreenGasket_TPU", gasket_comp_sh, "FrontBezel_PETG", bezel_sh)
    check_overlap("ScreenGasket_TPU", gasket_comp_sh, "Ref_MSP3525_Glass", refs["Ref_MSP3525_Glass"])

    # 3. Knob & Button nominal + pressed travel checks
    check_overlap("Knob_Core_PETG", knob_core_sh, "FrontBezel_PETG", bezel_sh)
    check_overlap("Knob_Core_PETG", knob_core_sh, "Knob_Grip_TPU", knob_grip_sh)
    check_overlap("Knob_Core_PETG", knob_core_sh, "Ref_Encoder_Body", refs["Ref_Encoder_Body"])
    check_overlap("Knob_Core_PETG", knob_core_sh, "Ref_Encoder_Bushing", refs["Ref_Encoder_Bushing"])
    check_overlap("Knob_Core_PETG", knob_core_sh, "Ref_Encoder_Shaft", refs["Ref_Encoder_Shaft"])

    knob_pressed = knob_core_sh.copy()
    knob_pressed.translate(App.Vector(0.0, 0.0, -p["SW3_TRAVEL"]))
    check_overlap("Knob_Core_Pressed", knob_pressed, "FrontBezel_PETG", bezel_sh)
    check_overlap("Knob_Core_Pressed", knob_pressed, "Ref_Encoder_Bushing", refs["Ref_Encoder_Bushing"])

    check_overlap("ButtonCap_PETG", btn_sh, "FrontBezel_PETG", bezel_sh)
    btn_pressed = btn_sh.copy()
    btn_pressed.translate(App.Vector(0.0, 0.0, -0.5))
    check_overlap("ButtonCap_Pressed", btn_pressed, "FrontBezel_PETG", bezel_sh)
    check_overlap("ButtonCap_PETG", btn_sh, "Knob_Grip_TPU", knob_grip_sh)

    # 4. Antennas & USB-C keepout checks
    check_overlap("Ref_GPS_Antenna", refs["Ref_GPS_Antenna"], "RearShell_PETG", rear_sh)
    check_overlap("Ref_GPS_Antenna", refs["Ref_GPS_Antenna"], "Ref_MSP3525_PCB", refs["Ref_MSP3525_PCB"])
    check_overlap("Ref_GPS_Antenna", refs["Ref_GPS_Antenna"], "Ref_PCB", pcb_sh)
    check_overlap("Ref_LTE_Antenna", refs["Ref_LTE_Antenna"], "RearShell_PETG", rear_sh)
    check_overlap("Ref_LTE_Antenna", refs["Ref_LTE_Antenna"], "Ref_MSP3525_PCB", refs["Ref_MSP3525_PCB"])
    check_overlap("Ref_USB_Plug_Keepout", refs["Ref_USB_Plug_Keepout"], "RearShell_PETG", rear_sh)
    check_overlap("Ref_USB_Plug_Keepout", refs["Ref_USB_Plug_Keepout"], "FrontBezel_PETG", bezel_sh)

    # 5. VentClip + TPU sleeves + 4-orientation check vs RearShell
    check_overlap("VentClip_PETG", clip_sh, "VentGrip_TPU_Top", grip_top_sh)
    check_overlap("VentClip_PETG", clip_sh, "VentGrip_TPU_Bot", grip_bot_sh)
    check_overlap("VentClip_PETG", clip_sh, "VentFoot_TPU", foot_sh)
    for ang_deg in (0, 90, 180, 270):
        c_rot = clip_sh.copy()
        c_rot.rotate(App.Vector(p["CLIP_CX"], p["CLIP_CY"], 0.0), App.Vector(0, 0, 1), ang_deg)
        check_overlap(f"VentClip_{ang_deg}deg", c_rot, "RearShell_PETG", rear_sh)

    # Clearance telemetry
    p_bb = pcb_sh.BoundBox
    tht_to_floor = p_bb.ZMin - p["REAR_FLOOR_T"]
    plateau_to_pcb = p["PCB_Z0"] - 6.4
    knob_pressed_to_bushing = knob_pressed.BoundBox.ZMin - refs["Ref_Encoder_Bushing"].BoundBox.ZMax
    knob_pressed_skirt_to_bezel = (p["KNOB_SKIRT_Z0"] - p["SW3_TRAVEL"]) - p["BEZEL_FRONT_Z"]
    knob_to_btn_gap = btn_sh.distToShape(knob_grip_sh)[0]
    tr_bx, tr_by = p["BEZEL_BOSS_TR"]
    # Nearest ESP32-S3 antenna corner is (+40.7, +22.0) .. (+60.3, +28.5)
    esp_to_insert = math.hypot(tr_bx - 60.3, 22.0 - tr_by) - p["M3_INS_HOLE_D"] * 0.5
    print(f"Clearances: PCB_THT_to_Floor={tht_to_floor:.2f} mm | Plateau_to_PCB={plateau_to_pcb:.2f} mm | "
          f"KnobPressed_to_Bushing={knob_pressed_to_bushing:.2f} mm | KnobPressed_to_Bezel={knob_pressed_skirt_to_bezel:.2f} mm | "
          f"Knob_to_Btn={knob_to_btn_gap:.2f} mm | ESP32_Ant_to_TR_Insert={esp_to_insert:.2f} mm", flush=True)

    # Build document groups
    g_petg = doc.addObject("App::DocumentObjectGroup", "PETG_Parts")
    g_tpu = doc.addObject("App::DocumentObjectGroup", "TPU_Parts")
    g_ref = doc.addObject("App::DocumentObjectGroup", "Reference_Hardware")
    g_cal = doc.addObject("App::DocumentObjectGroup", "Calibration_Parts")

    def add_part(group, name, shape):
        obj = doc.addObject("Part::Feature", name)
        obj.Shape = shape
        group.addObject(obj)
        return obj

    o_rear = add_part(g_petg, "RearShell_PETG", rear_sh)
    o_bezel = add_part(g_petg, "FrontBezel_PETG", bezel_sh)
    o_knob_c = add_part(g_petg, "Knob_Core_PETG", knob_core_sh)
    o_btn = add_part(g_petg, "ButtonCap_PETG", btn_sh)
    o_clip = add_part(g_petg, "VentClip_PETG", clip_sh)

    o_knob_g = add_part(g_tpu, "Knob_Grip_TPU", knob_grip_sh)
    o_gasket = add_part(g_tpu, "ScreenGasket_TPU", gasket_comp_sh)
    o_vg_top = add_part(g_tpu, "VentGrip_TPU_Top", grip_top_sh)
    o_vg_bot = add_part(g_tpu, "VentGrip_TPU_Bot", grip_bot_sh)
    o_vfoot = add_part(g_tpu, "VentFoot_TPU", foot_sh)

    add_part(g_ref, "Ref_PCB", pcb_sh)
    for rname, rsh in refs.items():
        add_part(g_ref, rname, rsh)

    cal_dict = build_calibration_parts(p)
    for cname, csh in cal_dict.items():
        assert csh.isValid(), f"{cname} invalid!"
        add_part(g_cal, cname, csh)

    doc.recompute()

    fcstd_path = os.path.join(OUT_DIR, "cab_screen_enclosure.FCStd")
    doc.saveAs(fcstd_path)
    for bak in glob.glob(os.path.join(OUT_DIR, "*.FCBak")):
        os.remove(bak)
    print(f"Saved FreeCAD document: {fcstd_path}", flush=True)

    asm_objs = [o_rear, o_bezel, o_knob_c, o_knob_g, o_btn, o_gasket, o_clip, o_vg_top, o_vg_bot, o_vfoot]
    asm_step_path = os.path.join(OUT_DIR, "cab_screen_enclosure_asm.step")
    Import.export(asm_objs, asm_step_path)
    print(f"Saved assembly STEP: {asm_step_path}", flush=True)

    print("Exporting print-ready STLs...", flush=True)

    def save_oriented_stl(shape, filename, rot_axis=None, rot_deg=0.0, folder=STL_DIR):
        s = shape.copy()
        if rot_deg != 0.0 and rot_axis is not None:
            s.rotate(App.Vector(0, 0, 0), App.Vector(*rot_axis), rot_deg)
        bb = s.BoundBox
        s.translate(App.Vector(-0.5 * (bb.XMin + bb.XMax), -0.5 * (bb.YMin + bb.YMax), -bb.ZMin))
        out_p = os.path.join(folder, filename)
        n_tri = export_stl(s, out_p)
        print(f"  STL {filename:32s}: {n_tri:6d} tris | size {s.BoundBox.XLength:.1f} x {s.BoundBox.YLength:.1f} x {s.BoundBox.ZLength:.1f} mm")

    save_oriented_stl(rear_sh, "RearShell_PETG.stl")
    save_oriented_stl(bezel_sh, "FrontBezel_PETG.stl", rot_axis=(1, 0, 0), rot_deg=180.0)
    save_oriented_stl(knob_core_sh, "Knob_Core_PETG.stl", rot_axis=(1, 0, 0), rot_deg=180.0)
    save_oriented_stl(knob_grip_sh, "Knob_Grip_TPU.stl")
    save_oriented_stl(btn_sh, "ButtonCap_PETG.stl", rot_axis=(1, 0, 0), rot_deg=180.0)
    save_oriented_stl(gasket_nom_sh, "ScreenGasket_TPU.stl")
    save_oriented_stl(clip_sh, "VentClip_PETG.stl", rot_axis=(0, 1, 0), rot_deg=90.0)
    save_oriented_stl(grip_top_sh, "VentGrip_TPU.stl")
    save_oriented_stl(foot_sh, "VentFoot_TPU.stl")

    for cname, csh in cal_dict.items():
        save_oriented_stl(csh, f"{cname}.stl", folder=CAL_DIR)

    # Assembly-positioned meshes strictly inside gitignored /renders/
    asm_exports = [
        ("RearShell_PETG", rear_sh),
        ("FrontBezel_PETG", bezel_sh),
        ("Knob_Core_PETG", knob_core_sh),
        ("Knob_Grip_TPU", knob_grip_sh),
        ("ButtonCap_PETG", btn_sh),
        ("ScreenGasket_TPU", gasket_comp_sh),
        ("VentClip_PETG", clip_sh),
        ("VentGrip_TPU_Top", grip_top_sh),
        ("VentGrip_TPU_Bot", grip_bot_sh),
        ("VentFoot_TPU", foot_sh),
        ("Ref_PCB", pcb_sh),
    ] + list(refs.items())

    for nm, sh in asm_exports:
        export_stl(sh, os.path.join(ASM_MESH_DIR, f"{nm}.stl"))

    print("Done! All cab_screen_enclosure FreeCAD files, STEP, and print-ready STLs generated successfully.")


if __name__ == "__main__":
    main()
