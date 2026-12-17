#!/usr/bin/env python3
"""Parametric FreeCAD 1.1+ generator for the waterproof TechBIT v2 main_module_v2 enclosure.

3-wall cable entry monoblock architecture (179 x 160 x 44 mm, all 8 lid bosses flush):
  - Left wall  (-X): 2-slot 3-deg wedge TPU block (1R, 2R) + ClampFlange_Left_PETG
  - Right wall (+X): 2-slot 3-deg wedge TPU block (1L, 2L) + ClampFlange_Right_PETG
  - Bottom wall(-Y): 1-slot 3-deg wedge TPU block (PWR) + ClampFlange_PWR_PETG,
                     ePTFE M12 pressure valve (left), IP67/IP68 BLE SMA bulkhead (right)
  - 4 Mounting ears with TPU silentblocks & closed strap slots (2 top + 2 lower-side)

Outputs:
  - hardware/v2/cad/main_module_enclosure/main_module_enclosure.FCStd
  - hardware/v2/cad/main_module_enclosure/main_module_enclosure_asm.step
  - hardware/v2/cad/main_module_enclosure/stl/*.stl (print-ready PETG & TPU 95A + cable_cubes + calibration)
  - renders/main_module_enclosure/_asm_meshes/*.stl (gitignored assembly meshes for Blender)

Run on macOS:
  /Applications/FreeCAD.app/Contents/Resources/bin/python hardware/v2/scripts/gen_main_module_enclosure_fc.py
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
PCB_STEP = os.path.join(V2_DIR, "kicad", "main_module_v2", "output", "main_module_v2.step")
OUT_DIR = os.path.join(V2_DIR, "cad", "main_module_enclosure")
STL_DIR = os.path.join(OUT_DIR, "stl")
CAL_DIR = os.path.join(STL_DIR, "calibration")
CUBES_DIR = os.path.join(STL_DIR, "cable_cubes")
ASM_MESH_DIR = os.path.join(REPO_ROOT, "renders", "main_module_enclosure", "_asm_meshes")

FONT_DIR = "/System/Library/Fonts/Supplemental/"
FONT_FILE = "Arial Bold.ttf"

# ==============================================================================
# 1. CENTRALIZED PARAMETRIC TABLE (all dimensions in mm, degrees)
# ==============================================================================
PARAMS = {
    # --- PCB (main_module_v2, rotated 180 deg around Z; center at X=0, Y=0) ---
    "PCB_W": 100.0,
    "PCB_H": 100.0,
    "PCB_T": 1.6,
    "PCB_Z0": 9.5,             # Bottom of PCB above Z=0 exterior floor
    "PCB_HOLE_XY": 46.0,       # H1..H4 at (+/-46, +/-46)

    # --- Cavity & Monoblock Outer Envelope (179.0 x 160.0 x 44.0 mm) ---
    "SIDE_CHAN_W": 22.0,       # Side wiring channels [-72..-50] and [+50..+72]
    "TOP_CLEAR": 4.0,          # Top blind clearance [+50..+54]
    "BOT_CLEAR": 22.0,         # Bottom wiring bay [-72..-50] (J10 ferrules end at -67.7)
    "BASE_FLOOR_T": 3.5,       # Solid floor thickness Z=0..3.5
    "SIDE_WALL_T": 17.5,       # Thick side walls [-89.5..-72.0] and [+72.0..+89.5]
    "TOP_WALL_T": 16.5,        # Thick top wall [+54.0..+70.5]
    "BOT_WALL_T": 17.5,        # Thick bottom wall [-89.5..-72.0]
    "PARTING_Z": 39.0,         # Lid crush-stop parting plane
    "LID_TOP_Z": 44.0,         # Total height = 44.0 mm
    "LID_PLATE_T": 3.5,        # Top lid plate Z=40.5..44.0
    "BASE_CORNER_R": 6.0,

    # --- Continuous Lid Gasket (TPU 95A, zero T-junctions) ---
    "GASKET_GROOVE_W": 2.6,
    "GASKET_GROOVE_D": 2.2,    # Z = 36.8 .. 39.0
    "GASKET_CORNER_R": 6.0,
    "GASKET_W": 2.4,           # Base width in groove
    "GASKET_RIDGE_W": 1.2,     # Narrow upper sealing ridge width for 95A TPU
    "GASKET_H": 3.0,           # Uncompressed height (top at Z=39.8 -> 0.8 mm crush)
    "LID_TONGUE_W": 1.4,
    "LID_TONGUE_H": 1.0,       # Drops to Z=38.0 inside groove
    "LID_SKIRT_H": 6.5,        # Unbroken 360-deg Kaercher drip skirt down to Z=32.5
    "LID_SKIRT_CLR": 0.4,
    "LID_SKIRT_T": 2.2,

    # --- Heat-set Inserts & Fasteners ---
    "M4_INS_HOLE_D": 5.6,      # Ruthex M4x8.1 blind hole
    "M4_INS_HOLE_DEPTH": 9.5,
    "M4_CLR_D": 4.5,
    "M4_WASHER_CB_D": 9.6,
    "M4_WASHER_CB_DPT": 1.5,
    "M3_INS_HOLE_D": 4.0,      # Ruthex M3x5.7 blind hole
    "M3_INS_HOLE_DEPTH": 6.0,
    "PCB_STANDOFF_Z_TOP": 7.5, # Standoff top at Z=7.5 (leaves 1.5 mm solid floor under blind hole!)

    # --- Unified 3-deg Wedge Cable Tunnel & Modular TPU Cubes ---
    "Z_ENTRY": 18.0,
    "SLOT_PITCH": 14.2,        # Spacing between adjacent slots in 2-slot side bays
    "TUNNEL_1_W_OUT": 15.6,    # 1-slot outer mouth width (PWR)
    "TUNNEL_2_W_OUT": 30.8,    # 2-slot outer mouth width (1R/2R, 1L/2L)
    "TUNNEL_H_OUT": 16.8,      # Outer mouth height
    "TUNNEL_TAPER_DEG": 3.0,
    "TUNNEL_TAPER_LEN": 16.0,  # Tapered zone depth (from outer face inward)
    "TUNNEL_RET_LEN": 1.5,     # Inner retention shoulder (16.0 + 1.5 = 17.5 mm wall!)
    "TUNNEL_1_RET_W": 12.6,    # Passes 3 crimped wires for J10
    "TUNNEL_2_RET_W": 28.2,    # Passes pre-terminated 5-pin Phoenix plug (27.8 mm)
    "TUNNEL_RET_H": 13.2,      # Passes 12.15 mm Phoenix plug
    "CUBE_LEN": 14.5,          # Installed 1.5 .. 16.0 mm inward from outer face
    "CUBE_SPLIT_W": 0.35,      # Stepped labyrinth slit width
    "CABLE_ODS": {
        "1R": 6.0,
        "2R": 6.0,
        "PWR": 6.5,
        "2L": 6.0,
        "1L": 6.0,
    },

    # --- Side Wheel Entries (Left -X and Right +X) ---
    "SIDE_ENTRY_Y": 13.4,      # Midpoint of J3/J1 (+27.9) and J4/J2 (-1.1) -> slots at +6.3 and +20.5
    "SIDE_FLANGE_M4_DY": 20.5, # M4 bolts at SIDE_ENTRY_Y +/- 20.5 (-7.1 and +33.9)
    "FLANGE_Z_LO": 7.0,
    "FLANGE_Z_HI": 29.0,

    # --- Bottom Entry Wall (Y = -89.5 .. -72.0, Z_ENTRY = 18.0) ---
    "PWR_FLANGE_M4_X": 14.0,   # M4 bolts at (+/-14.0, Z=18.0) flanking PWR slot
    "EPTFE_X": -46.0,          # M12x1.5 pressure equalization valve
    "EPTFE_HOLE_D": 12.2,
    "EPTFE_CB_D": 19.0,
    "EPTFE_CB_DPT": 0.8,
    "SMA_X": 46.0,             # IP67/IP68 SMA bulkhead (directly below U7 u.FL at +46.34)
    "SMA_HOLE_D": 6.5,
    "SMA_FLAT_W": 5.5,
    "SMA_CB_D": 13.0,
    "SMA_CB_DPT": 0.8,
    "SMA_SHROUD_ID": 20.0,
    "SMA_SHROUD_OD": 23.6,
    "SMA_SHROUD_LEN": 16.0,

    # --- External Mounting Ears (2 Top + 2 Lower-Side, with TPU Silentblocks) ---
    "TOP_EAR_X": 56.0,         # Top ears at (+/-56.0, +79.0) -> 112.0 mm pitch
    "TOP_EAR_Y": 79.0,
    "BOT_EAR_X": 98.0,         # Lower-side ears at (+/-98.0, -70.0) -> 196.0 mm pitch
    "BOT_EAR_Y": -70.0,
    "EAR_T": 10.0,             # Z = 0..10 mm
    "EAR_HOLE_D": 13.0,        # For TPU MountBushing
    "STRAP_SLOT_W": 3.5,
    "STRAP_SLOT_L": 12.0,

    # --- Silica Gel Cage inside Lid ---
    "SILICA_X0": -38.0,
    "SILICA_X1": 12.0,
    "SILICA_Y0": 12.0,
    "SILICA_Y1": 44.0,
    "SILICA_Z_BOT": 31.5,

    # --- Tolerances ---
    "CLEARANCE_FIT": 0.25,
    "TIGHT_FIT": 0.10,
}


# ==============================================================================
# 2. GEOMETRY HELPERS
# ==============================================================================
def rounded_rect_wire(x0, y0, x1, y1, r, z=0.0):
    """Create a closed rounded-rectangle Part.Wire in XY at height z."""
    r = min(r, (x1 - x0) * 0.45, (y1 - y0) * 0.45)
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


def rect_wire_xz(cx, cz, w, h, y):
    hx, hz = w * 0.5, h * 0.5
    p = App.Vector
    return Part.makePolygon([
        p(cx - hx, y, cz - hz), p(cx + hx, y, cz - hz),
        p(cx + hx, y, cz + hz), p(cx - hx, y, cz + hz),
        p(cx - hx, y, cz - hz),
    ])


def rect_wire_yz(cy, cz, w, h, x):
    hy, hz = w * 0.5, h * 0.5
    p = App.Vector
    return Part.makePolygon([
        p(x, cy - hy, cz - hz), p(x, cy + hy, cz - hz),
        p(x, cy + hy, cz + hz), p(x, cy - hy, cz + hz),
        p(x, cy - hy, cz - hz),
    ])


def make_box_bounds(x0, x1, y0, y1, z0, z1):
    return Part.makeBox(x1 - x0, y1 - y0, z1 - z0, App.Vector(x0, y0, z0))


def make_cyl(cx, cy, cz, r, h, axis=(0, 0, 1)):
    return Part.makeCylinder(r, h, App.Vector(cx, cy, cz), App.Vector(*axis))


def make_cone(cx, cy, cz, r1, r2, h, axis=(0, 0, 1)):
    return Part.makeCone(r1, r2, h, App.Vector(cx, cy, cz), App.Vector(*axis))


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


def text_extrude_xy(txt, cx, cy, z_face, height, depth, rot_deg=0.0):
    comp = _make_text_compound_xy(txt, height, depth)
    if comp is None:
        return None
    if rot_deg != 0.0:
        comp.rotate(App.Vector(0, 0, 0), App.Vector(0, 0, 1), rot_deg)
    comp.translate(App.Vector(cx, cy, z_face))
    return comp


def text_extrude_xz(txt, cx, y_face, cz, height, depth, out_dir_y=-1.0):
    comp = _make_text_compound_xy(txt, height, depth)
    if comp is None:
        return None
    comp.rotate(App.Vector(0, 0, 0), App.Vector(1, 0, 0), 90.0 if out_dir_y < 0 else -90.0)
    comp.translate(App.Vector(cx, y_face, cz))
    return comp


# ==============================================================================
# 3. DERIVED DIMENSIONS & BOSS POSITIONS
# ==============================================================================
def compute_layout(p):
    hx = p["PCB_W"] * 0.5 + p["SIDE_CHAN_W"]           # 72.0
    x_out = hx + p["SIDE_WALL_T"]                       # 89.5 (width = 179.0 mm)
    y_in_top = p["PCB_H"] * 0.5 + p["TOP_CLEAR"]        # +54.0
    y_out_top = y_in_top + p["TOP_WALL_T"]              # +70.5
    y_in_bot = -(p["PCB_H"] * 0.5 + p["BOT_CLEAR"])     # -72.0
    y_out_bot = y_in_bot - p["BOT_WALL_T"]              # -89.5 (height = 160.0 mm)

    # Continuous gasket loop along inner rim of all 4 thick walls (1.4 mm inner lip)
    gx0 = -(hx + 2.7)                                   # -74.7 (groove [-76.0..-73.4])
    gx1 = +(hx + 2.7)                                   # +74.7
    gy0 = y_in_bot - 2.7                                # -74.7 (groove [-76.0..-73.4])
    gy1 = y_in_top + 2.7                                # +56.7 (groove [+55.4..+58.0])

    # All 8 M4 Lid blind bosses sit flush inside the monoblock walls (>= 3.0 mm outside groove!)
    lid_bosses = [
        ("TL", -82.8, +63.8),
        ("TC",   0.0, +63.8),
        ("TR", +82.8, +63.8),
        ("ML", -82.8, -14.0),  # 9.2 mm clear below Left 2-slot tunnel (Y >= -2.0)
        ("MR", +82.8, -14.0),  # 9.2 mm clear below Right 2-slot tunnel (Y >= -2.0)
        ("BL", -82.8, -82.8),
        ("BC",   0.0, -82.8),  # 3.1 mm solid PETG above center PWR tunnel (Z_max=26.4)
        ("BR", +82.8, -82.8),
    ]
    return {
        "x_in0": -hx, "x_in1": +hx,
        "x_out0": -x_out, "x_out1": +x_out,
        "y_in_bot": y_in_bot, "y_in_top": y_in_top,
        "y_out_bot": y_out_bot, "y_out_top": y_out_top,
        "gx0": gx0, "gx1": gx1, "gy0": gy0, "gy1": gy1,
        "lid_bosses": lid_bosses,
    }


# ==============================================================================
# 4. BUILD ENCLOSURE PARTS
# ==============================================================================
def build_base_petg(p, lay):
    pz = p["PARTING_Z"]
    r_out = p["BASE_CORNER_R"]
    z_ent = p["Z_ENTRY"]
    t_len = p["TUNNEL_TAPER_LEN"]
    ang = math.radians(p["TUNNEL_TAPER_DEG"])

    # 1. Monoblock outer body (179.0 x 160.0 x 39.0 mm) & inner cavity
    outer = rounded_rect_prism(lay["x_out0"], lay["y_out_bot"], lay["x_out1"], lay["y_out_top"], r_out, 0.0, pz)
    cav = rounded_rect_prism(lay["x_in0"], lay["y_in_bot"], lay["x_in1"], lay["y_in_top"], 2.5, p["BASE_FLOOR_T"], pz + 1.0)
    base = outer.cut(cav)

    # 2. 4 External Mounting Ears (2 Top + 2 Lower-Side) with closed strap slots & gussets
    ear_h = p["EAR_T"]
    # 2a. 2 Top Ears protruding +Y from Y = +70.5
    ty_wall = lay["y_out_top"]  # +70.5
    ty_tip = p["TOP_EAR_Y"] + 10.0  # +89.0
    for sx in (-1, 1):
        ex = sx * p["TOP_EAR_X"]   # +/-56.0
        ey = p["TOP_EAR_Y"]        # +79.0
        # Tab spans X from +/-31.5 to +/-66.0 so horizontal strap slot has >= 3 mm solid PETG all around
        tx0 = min(ex - sx * 24.5, ex + sx * 10.0)
        tx1 = max(ex - sx * 24.5, ex + sx * 10.0)
        ear_pad = rounded_rect_prism(tx0, ty_wall - 2.0, tx1, ty_tip, 5.0, 0.0, ear_h)
        gusset = make_box_bounds(ex - 2.0, ex + 2.0, ty_wall - 1.0, ey - 6.8, ear_h - 1.0, ear_h + 6.0)
        base = base.fuse(ear_pad).fuse(gusset)
        # Cut bushing hole & closed horizontal strap slot
        base = base.cut(make_cyl(ex, ey, -1.0, p["EAR_HOLE_D"] * 0.5, ear_h + 8.0))
        slot_xc = sx * 40.5
        slot = rounded_rect_prism(
            slot_xc - p["STRAP_SLOT_L"] * 0.5, ey - p["STRAP_SLOT_W"] * 0.5,
            slot_xc + p["STRAP_SLOT_L"] * 0.5, ey + p["STRAP_SLOT_W"] * 0.5,
            1.2, -1.0, ear_h + 2.0,
        )
        base = base.cut(slot)

    # 2b. 2 Lower-Side Ears protruding +/-X from X = +/-89.5
    for sx in (-1, 1):
        x_wall = lay["x_out0"] if sx < 0 else lay["x_out1"]
        ex = sx * p["BOT_EAR_X"]   # +/-98.0
        ey = p["BOT_EAR_Y"]        # -70.0
        x_tip = ex + sx * 10.0     # +/-108.0
        bx0, bx1 = min(x_wall - sx * 2.0, x_tip), max(x_wall - sx * 2.0, x_tip)
        ear_pad = rounded_rect_prism(bx0, ey - 10.5, bx1, ey + 24.5, 5.0, 0.0, ear_h)
        gx_a = min(x_wall - sx * 1.0, ex - sx * 6.8)
        gx_b = max(x_wall - sx * 1.0, ex - sx * 6.8)
        gusset = make_box_bounds(gx_a, gx_b, ey - 2.0, ey + 2.0, ear_h - 1.0, ear_h + 6.0)
        base = base.fuse(ear_pad).fuse(gusset)
        # Cut bushing hole & closed vertical strap slot
        base = base.cut(make_cyl(ex, ey, -1.0, p["EAR_HOLE_D"] * 0.5, ear_h + 8.0))
        slot_yc = ey + 15.0  # -55.0 (well clear below side ClampFlange Y=-12.5)
        slot = rounded_rect_prism(
            ex - p["STRAP_SLOT_W"] * 0.5, slot_yc - p["STRAP_SLOT_L"] * 0.5,
            ex + p["STRAP_SLOT_W"] * 0.5, slot_yc + p["STRAP_SLOT_L"] * 0.5,
            1.2, -1.0, ear_h + 2.0,
        )
        base = base.cut(slot)

    # 3. 4 Internal PCB Standoffs at (+/-46, +/-46), Z=3.5..7.5
    hxy = p["PCB_HOLE_XY"]
    for sx in (-1, 1):
        for sy in (-1, 1):
            base = base.fuse(make_cyl(sx * hxy, sy * hxy, p["BASE_FLOOR_T"] - 0.5, 4.0, p["PCB_STANDOFF_Z_TOP"] - p["BASE_FLOOR_T"] + 0.5))

    # 4. LEFT & RIGHT 2-Slot 3-deg Wedge Cable Tunnels (Wheels 1R/2R left, 1L/2L right)
    yc_side = p["SIDE_ENTRY_Y"]  # +13.4
    w2_out = p["TUNNEL_2_W_OUT"]
    h_out = p["TUNNEL_H_OUT"]
    w2_in = w2_out - 2.0 * t_len * math.tan(ang)
    h_in = h_out - 2.0 * t_len * math.tan(ang)

    for sx in (-1, 1):
        x_out = lay["x_out0"] if sx < 0 else lay["x_out1"]  # -89.5 or +89.5
        x_in = lay["x_in0"] if sx < 0 else lay["x_in1"]     # -72.0 or +72.0
        x_ret = x_out - sx * t_len                          # -73.5 or +73.5
        w0 = rect_wire_yz(yc_side, z_ent, w2_out, h_out, x_out + sx * 0.5)
        w1 = rect_wire_yz(yc_side, z_ent, w2_in, h_in, x_ret)
        wedge_cut = Part.makeLoft([w0, w1], True, True)
        rx0 = min(x_ret + sx * 0.2, x_in - sx * 1.0)
        rx1 = max(x_ret + sx * 0.2, x_in - sx * 1.0)
        ret_cut = make_box_bounds(rx0, rx1, yc_side - p["TUNNEL_2_RET_W"] * 0.5, yc_side + p["TUNNEL_2_RET_W"] * 0.5,
                                  z_ent - p["TUNNEL_RET_H"] * 0.5, z_ent + p["TUNNEL_RET_H"] * 0.5)
        base = base.cut(wedge_cut).cut(ret_cut)

        # 4x M4 blind flange insert holes on side wall
        m4_r = p["M4_INS_HOLE_D"] * 0.5
        m4_d = p["M4_INS_HOLE_DEPTH"]
        ax_x = (-sx, 0, 0)  # inward toward cavity
        for sy_f in (-1, 1):
            fy = yc_side + sy_f * p["SIDE_FLANGE_M4_DY"]
            for fz in (p["FLANGE_Z_LO"], p["FLANGE_Z_HI"]):
                base = base.cut(make_cyl(x_out + sx * 0.5, fy, fz, m4_r, m4_d + 0.5, axis=ax_x))
                base = base.cut(make_cone(x_out + sx * 0.1, fy, fz, m4_r + 0.6, m4_r, 0.7, axis=ax_x))

    # 5. BOTTOM WALL: ePTFE (left), 1-Slot PWR Tunnel (center), SMA BLE (right)
    y_bot = lay["y_out_bot"]  # -89.5

    # 5a. ePTFE M12x1.5 + drip shield (X = -46.0)
    ex = p["EPTFE_X"]
    shield_o = make_cyl(ex, y_bot - 12.0, z_ent, 13.0, 12.5, axis=(0, 1, 0))
    shield_i = make_cyl(ex, y_bot - 13.0, z_ent, 10.2, 13.5, axis=(0, 1, 0))
    shield_d = make_box_bounds(ex - 9.0, ex + 9.0, y_bot - 13.0, y_bot + 0.5, z_ent - 14.0, z_ent - 2.0)
    baffle = shield_o.cut(shield_i).cut(shield_d)
    baffle = baffle.cut(make_box_bounds(ex - 15.0, ex + 15.0, y_bot - 14.0, y_bot + 1.0, 29.4, 40.0))
    base = base.fuse(baffle)
    base = base.cut(make_cyl(ex, y_bot - 1.0, z_ent, p["EPTFE_HOLE_D"] * 0.5, p["BOT_WALL_T"] + 2.0, axis=(0, 1, 0)))
    base = base.cut(make_cyl(ex, y_bot - 0.5, z_ent, p["EPTFE_CB_D"] * 0.5, p["EPTFE_CB_DPT"] + 0.5, axis=(0, 1, 0)))

    # 5b. SMA BLE bulkhead D-hole + cylindrical shroud (X = +46.0)
    sx_sma = p["SMA_X"]
    shroud_o = make_cyl(sx_sma, y_bot - p["SMA_SHROUD_LEN"], z_ent, p["SMA_SHROUD_OD"] * 0.5, p["SMA_SHROUD_LEN"] + 0.5, axis=(0, 1, 0))
    shroud_i = make_cyl(sx_sma, y_bot - p["SMA_SHROUD_LEN"] - 1.0, z_ent, p["SMA_SHROUD_ID"] * 0.5, p["SMA_SHROUD_LEN"] + 1.2, axis=(0, 1, 0))
    shroud_d = make_box_bounds(sx_sma - 3.5, sx_sma + 3.5, y_bot - p["SMA_SHROUD_LEN"] - 1.0, y_bot + 0.5, z_ent - 13.0, z_ent - 8.5)
    base = base.fuse(shroud_o.cut(shroud_i).cut(shroud_d))
    sma_cyl = make_cyl(sx_sma, y_bot - 1.0, z_ent, p["SMA_HOLE_D"] * 0.5, p["BOT_WALL_T"] + 2.0, axis=(0, 1, 0))
    sma_flat = make_box_bounds(sx_sma - 4.0, sx_sma + 4.0, y_bot - 1.0, y_bot + p["BOT_WALL_T"] + 1.0,
                               z_ent - p["SMA_HOLE_D"] * 0.5, z_ent - p["SMA_HOLE_D"] * 0.5 + p["SMA_FLAT_W"])
    base = base.cut(sma_cyl.common(sma_flat))
    base = base.cut(make_cyl(sx_sma, y_bot - 0.5, z_ent, p["SMA_CB_D"] * 0.5, p["SMA_CB_DPT"] + 0.5, axis=(0, 1, 0)))

    # 5c. Center 1-Slot PWR Tunnel (X = 0.0) + 2x M4 flange blind holes at (+/-14.0, Z=18.0)
    w1_out = p["TUNNEL_1_W_OUT"]
    w1_in = w1_out - 2.0 * t_len * math.tan(ang)
    y_ret = y_bot + t_len
    pw0 = rect_wire_xz(0.0, z_ent, w1_out, h_out, y_bot - 0.5)
    pw1 = rect_wire_xz(0.0, z_ent, w1_in, h_in, y_ret)
    base = base.cut(Part.makeLoft([pw0, pw1], True, True))
    base = base.cut(make_box_bounds(-p["TUNNEL_1_RET_W"] * 0.5, +p["TUNNEL_1_RET_W"] * 0.5,
                                    y_ret - 0.2, lay["y_in_bot"] + 1.0,
                                    z_ent - p["TUNNEL_RET_H"] * 0.5, z_ent + p["TUNNEL_RET_H"] * 0.5))
    m4_r = p["M4_INS_HOLE_D"] * 0.5
    m4_d = p["M4_INS_HOLE_DEPTH"]
    for sx in (-1, 1):
        fx = sx * p["PWR_FLANGE_M4_X"]
        base = base.cut(make_cyl(fx, y_bot - 0.5, z_ent, m4_r, m4_d + 0.5, axis=(0, 1, 0)))
        base = base.cut(make_cone(fx, y_bot - 0.1, z_ent, m4_r + 0.6, m4_r, 0.7, axis=(0, 1, 0)))

    # 6. Continuous Lid Gasket Groove at Z = 36.8 .. 39.0
    gw = p["GASKET_GROOVE_W"]
    gd = p["GASKET_GROOVE_D"]
    gr = p["GASKET_CORNER_R"]
    g_out = rounded_rect_prism(lay["gx0"] - gw * 0.5, lay["gy0"] - gw * 0.5,
                               lay["gx1"] + gw * 0.5, lay["gy1"] + gw * 0.5,
                               gr + gw * 0.5, pz - gd, pz + 1.0)
    g_in = rounded_rect_prism(lay["gx0"] + gw * 0.5, lay["gy0"] + gw * 0.5,
                              lay["gx1"] - gw * 0.5, lay["gy1"] - gw * 0.5,
                              max(1.0, gr - gw * 0.5), pz - gd - 0.5, pz + 1.5)
    base = base.cut(g_out.cut(g_in))

    # 7. 8x Flush M4 Lid blind insert holes & 4x M3 PCB standoff blind holes
    for _nm, bx, by in lay["lid_bosses"]:
        base = base.cut(make_cyl(bx, by, pz - m4_d, m4_r, m4_d + 1.0))
        base = base.cut(make_cone(bx, by, pz - 0.6, m4_r, m4_r + 0.6, 0.7))

    m3_r = p["M3_INS_HOLE_D"] * 0.5
    m3_d = p["M3_INS_HOLE_DEPTH"]
    z_st = p["PCB_STANDOFF_Z_TOP"]
    for sx in (-1, 1):
        for sy in (-1, 1):
            base = base.cut(make_cyl(sx * hxy, sy * hxy, z_st - m3_d, m3_r, m3_d + 0.5))
            base = base.cut(make_cone(sx * hxy, sy * hxy, z_st - 0.4, m3_r, m3_r + 0.4, 0.5))

    # 8. Embossed 3D Channel Labels (interior floor + bottom wall ePTFE / BLE)
    floor_z = p["BASE_FLOOR_T"] - 0.2
    for lbl, lx, ly, rot in [
        ("1R", lay["x_in0"] + 4.5, yc_side + p["SLOT_PITCH"] * 0.5, 90.0),
        ("2R", lay["x_in0"] + 4.5, yc_side - p["SLOT_PITCH"] * 0.5, 90.0),
        ("1L", lay["x_in1"] - 4.5, yc_side + p["SLOT_PITCH"] * 0.5, -90.0),
        ("2L", lay["x_in1"] - 4.5, yc_side - p["SLOT_PITCH"] * 0.5, -90.0),
        ("PWR", 0.0, lay["y_in_bot"] + 3.8, 0.0),
    ]:
        t_in = text_extrude_xy(lbl, lx, ly, floor_z, 3.4, 0.7, rot_deg=rot)
        if t_in is not None:
            base = base.fuse(t_in)

    t_eptfe = text_extrude_xz("ePTFE", p["EPTFE_X"], y_bot + 0.3, 31.1, 2.0, 0.9, out_dir_y=-1.0)
    if t_eptfe is not None:
        base = base.fuse(t_eptfe)
    t_ant = text_extrude_xz("BLE", p["SMA_X"], y_bot + 0.3, 31.1, 2.0, 0.9, out_dir_y=-1.0)
    if t_ant is not None:
        base = base.fuse(t_ant)

    return base


def build_lid_petg(p, lay):
    pz = p["PARTING_Z"]
    z_top = p["LID_TOP_Z"]
    z_plate_bot = z_top - p["LID_PLATE_T"]
    skirt_z0 = pz - p["LID_SKIRT_H"]  # 32.5
    clr = p["LID_SKIRT_CLR"]
    sk_off = clr + p["LID_SKIRT_T"]    # 2.6

    # 1. Unbroken 360-deg Lid Envelope + Drip Skirt (zero boss cutouts needed!)
    lid_out = rounded_rect_prism(
        lay["x_out0"] - sk_off, lay["y_out_bot"] - sk_off,
        lay["x_out1"] + sk_off, lay["y_out_top"] + sk_off,
        p["BASE_CORNER_R"] + sk_off, skirt_z0, z_top,
    )
    skirt_cut = rounded_rect_prism(
        lay["x_out0"] - clr, lay["y_out_bot"] - clr,
        lay["x_out1"] + clr, lay["y_out_top"] + clr,
        p["BASE_CORNER_R"] + clr, skirt_z0 - 1.0, pz,
    )
    dome_cut = rounded_rect_prism(
        lay["x_in0"], lay["y_in_bot"],
        lay["x_in1"], lay["y_in_top"],
        2.5, pz - 0.5, z_plate_bot,
    )
    lid = lid_out.cut(skirt_cut).cut(dome_cut)

    # 2. Continuous Pressing Tongue (1.4 mm wide, Z=38.0..39.2)
    tw = p["LID_TONGUE_W"]
    th = p["LID_TONGUE_H"]
    gr = p["GASKET_CORNER_R"]
    t_out = rounded_rect_prism(
        lay["gx0"] - tw * 0.5, lay["gy0"] - tw * 0.5,
        lay["gx1"] + tw * 0.5, lay["gy1"] + tw * 0.5,
        gr + tw * 0.5, pz - th, pz + 0.2,
    )
    t_in = rounded_rect_prism(
        lay["gx0"] + tw * 0.5, lay["gy0"] + tw * 0.5,
        lay["gx1"] - tw * 0.5, lay["gy1"] - tw * 0.5,
        max(1.0, gr - tw * 0.5), pz - th - 0.5, pz + 0.5,
    )
    lid = lid.fuse(t_out.cut(t_in))

    # 3. Internal Stiffening Ribs & Perforated Silica Gel Cage
    rib_z0 = 38.5
    for rx in (-48.0, 26.0, 48.0):
        lid = lid.fuse(make_box_bounds(rx - 1.0, rx + 1.0, lay["y_in_bot"] + 3.0, lay["y_in_top"] - 3.0, rib_z0, z_plate_bot + 0.2))
    for ry in (-42.0, -24.0):
        lid = lid.fuse(make_box_bounds(lay["x_in0"] + 3.0, lay["x_in1"] - 3.0, ry - 1.0, ry + 1.0, rib_z0, z_plate_bot + 0.2))

    sx0, sx1 = p["SILICA_X0"], p["SILICA_X1"]
    sy0, sy1 = p["SILICA_Y0"], p["SILICA_Y1"]
    sz0 = p["SILICA_Z_BOT"]
    cage_o = rounded_rect_prism(sx0, sy0, sx1, sy1, 3.0, sz0, z_plate_bot + 0.2)
    cage_i = rounded_rect_prism(sx0 + 1.8, sy0 + 1.8, sx1 - 1.8, sy1 - 1.8, 1.5, sz0 + 1.8, z_plate_bot + 0.5)
    cage = cage_o.cut(cage_i).cut(make_box_bounds(sx0 + 4.0, sx1 - 4.0, sy0 - 1.0, sy0 + 3.0, sz0 + 1.8, z_plate_bot))
    for vx in (-30.0, -20.0, -10.0, 0.0):
        for vy in (18.0, 28.0, 38.0):
            cage = cage.cut(make_box_bounds(vx - 2.5, vx + 2.5, vy - 2.5, vy + 2.5, sz0 - 0.5, sz0 + 2.5))
    lid = lid.fuse(cage)

    # 4. 8x M4 through holes + washer counterbores
    m4c_r = p["M4_CLR_D"] * 0.5
    cb_r = p["M4_WASHER_CB_D"] * 0.5
    cb_d = p["M4_WASHER_CB_DPT"]
    for _nm, bx, by in lay["lid_bosses"]:
        lid = lid.cut(make_cyl(bx, by, pz - 1.0, m4c_r, (z_top - pz) + 2.0))
        lid = lid.cut(make_cyl(bx, by, z_top - cb_d, cb_r, cb_d + 1.0))

    # 5. 2 Symmetric Pry-Slots (6 x 2 mm) in bottom edge of Lid Skirt
    for sx in (-1, 1):
        px = sx * (lay["x_out1"] + sk_off - 1.2)
        lid = lid.cut(make_box_bounds(px - 1.6, px + 1.6, -55.0 - 3.0, -55.0 + 3.0, skirt_z0 - 0.5, skirt_z0 + 2.0))

    # 6. Debossed TechBIT v2 logo on top exterior face
    t_logo = text_extrude_xy("TechBIT v2", 0.0, 0.0, z_top - 0.5, 9.0, 1.0)
    if t_logo is not None:
        lid = lid.cut(t_logo)

    return lid


def _build_local_clamp_flange(p, n_slots, bolt_offset, z_bolts, labels):
    """Build clamp flange in canonical local coords: wall face at Y=0, outward along -Y, slots along X."""
    z_ent = p["Z_ENTRY"]
    fl_t = 5.0
    z0, z1 = 2.0, 31.0  # Clears Z=0 floor and Z=32.5 lid skirt
    half_w = bolt_offset + 5.5
    x0, x1 = -half_w, +half_w

    plate = Part.Face(rect_wire_xz(0.0, 0.5 * (z0 + z1), x1 - x0, z1 - z0, 0.0)).extrude(App.Vector(0, -fl_t, 0))

    slot_w = 8.4
    pitch = p["SLOT_PITCH"]
    for idx in range(n_slots):
        cx = (idx - (n_slots - 1) * 0.5) * pitch
        plate = plate.cut(make_cyl(cx, -fl_t - 1.0, z_ent, slot_w * 0.5, fl_t + 2.0, axis=(0, 1, 0)))
        plate = plate.cut(make_box_bounds(cx - slot_w * 0.5, cx + slot_w * 0.5, -fl_t - 1.0, 1.0, z0 - 1.0, z_ent))

        # 1.5 mm pusher tab pressing TPU cube into 3-deg wedge (Y = 0 .. +1.5)
        tab_w = pitch - 0.6
        tab_h = 15.8
        tab = make_box_bounds(cx - tab_w * 0.5, cx + tab_w * 0.5, 0.0, 1.5, z_ent - tab_h * 0.5, z_ent + tab_h * 0.5)
        tab = tab.cut(make_cyl(cx, -0.5, z_ent, slot_w * 0.5, 2.5, axis=(0, 1, 0)))
        tab = tab.cut(make_box_bounds(cx - slot_w * 0.5, cx + slot_w * 0.5, -0.5, 2.0, z_ent - tab_h * 0.5 - 1.0, z_ent))
        plate = plate.fuse(tab)

    # Kaercher deflector hood strictly framed inside bolt clearance (10 mm overhang along -Y)
    hood_hw = (n_slots * pitch) * 0.5 + 1.5
    hx0, hx1 = -hood_hw, +hood_hw
    hood_y0, hood_y1 = -fl_t - 10.0, -fl_t + 0.5
    plate = plate.fuse(make_box_bounds(hx0, hx1, hood_y0, hood_y1, z1 - 3.2, z1))
    plate = plate.fuse(make_box_bounds(hx0, hx0 + 3.0, hood_y0, hood_y1, z0 + 6.0, z1))
    plate = plate.fuse(make_box_bounds(hx1 - 3.0, hx1, hood_y0, hood_y1, z0 + 6.0, z1))

    # Integrated strain-relief tie bar (Y = -fl_t - 8.5 .. -fl_t)
    sr_bar = make_box_bounds(hx0, hx1, -fl_t - 8.5, -fl_t + 0.2, z0, z_ent - 5.2)
    for idx in range(n_slots):
        cx = (idx - (n_slots - 1) * 0.5) * pitch
        sr_bar = sr_bar.cut(make_cyl(cx, -fl_t - 9.0, z_ent - 2.0, 3.6, 9.5, axis=(0, 1, 0)))
    for idx in range(n_slots + 1):
        tx = (idx - n_slots * 0.5) * pitch
        if n_slots == 1:
            tx = -6.2 if idx == 0 else +6.2
        sr_bar = sr_bar.cut(make_box_bounds(tx - 1.3, tx + 1.3, -fl_t - 6.0, -fl_t - 2.5, z0 - 0.5, z_ent - 5.0))
    plate = plate.fuse(sr_bar)

    # M4 clearance holes
    for sx in (-1, 1):
        for fz in z_bolts:
            plate = plate.cut(make_cyl(sx * bolt_offset, -fl_t - 1.0, fz, p["M4_CLR_D"] * 0.5, fl_t + 2.0, axis=(0, 1, 0)))

    # Embossed channel labels on top of hood
    for idx, lbl in enumerate(labels):
        cx = (idx - (n_slots - 1) * 0.5) * pitch
        t_hood = text_extrude_xy(lbl, cx, -fl_t - 5.0, z1 - 0.2, 3.4, 0.7)
        if t_hood is not None:
            plate = plate.fuse(t_hood)

    return plate


def build_clamp_flange_left(p, lay):
    sh = _build_local_clamp_flange(p, 2, p["SIDE_FLANGE_M4_DY"], (p["FLANGE_Z_LO"], p["FLANGE_Z_HI"]), ["2R", "1R"])
    # Local +X -> +Y, local -Y (outward) -> -X (Left wall X = -89.5) => rotate -90 deg around Z!
    sh.rotate(App.Vector(0, 0, 0), App.Vector(0, 0, 1), -90.0)
    sh.translate(App.Vector(lay["x_out0"], p["SIDE_ENTRY_Y"], 0.0))
    return sh


def build_clamp_flange_right(p, lay):
    sh = _build_local_clamp_flange(p, 2, p["SIDE_FLANGE_M4_DY"], (p["FLANGE_Z_LO"], p["FLANGE_Z_HI"]), ["1L", "2L"])
    # Local +X -> -Y, local -Y (outward) -> +X (Right wall X = +89.5) => rotate +90 deg around Z!
    sh.rotate(App.Vector(0, 0, 0), App.Vector(0, 0, 1), +90.0)
    sh.translate(App.Vector(lay["x_out1"], p["SIDE_ENTRY_Y"], 0.0))
    return sh


def build_clamp_flange_pwr(p, lay):
    sh = _build_local_clamp_flange(p, 1, p["PWR_FLANGE_M4_X"], (p["Z_ENTRY"],), ["PWR"])
    sh.translate(App.Vector(0.0, lay["y_out_bot"], 0.0))
    return sh


# ==============================================================================
# 5. BUILD TPU 95A PARTS
# ==============================================================================
def build_lid_gasket_tpu(p, lay):
    z_bot = p["PARTING_Z"] - p["GASKET_GROOVE_D"]  # 36.8
    z_mid = z_bot + 1.8                            # 38.6
    z_top = z_bot + p["GASKET_H"]                  # 39.8
    gr = p["GASKET_CORNER_R"]
    wb = p["GASKET_W"]
    wt = p["GASKET_RIDGE_W"]

    b_out = rounded_rect_prism(lay["gx0"] - wb * 0.5, lay["gy0"] - wb * 0.5,
                               lay["gx1"] + wb * 0.5, lay["gy1"] + wb * 0.5,
                               gr + wb * 0.5, z_bot, z_mid + 0.1)
    b_in = rounded_rect_prism(lay["gx0"] + wb * 0.5, lay["gy0"] + wb * 0.5,
                              lay["gx1"] - wb * 0.5, lay["gy1"] - wb * 0.5,
                              max(1.0, gr - wb * 0.5), z_bot - 0.5, z_mid + 0.5)
    band = b_out.cut(b_in)

    wo0 = rounded_rect_wire(lay["gx0"] - wb * 0.5, lay["gy0"] - wb * 0.5,
                            lay["gx1"] + wb * 0.5, lay["gy1"] + wb * 0.5, gr + wb * 0.5, z_mid)
    wo1 = rounded_rect_wire(lay["gx0"] - wt * 0.5, lay["gy0"] - wt * 0.5,
                            lay["gx1"] + wt * 0.5, lay["gy1"] + wt * 0.5, gr + wt * 0.5, z_top)
    wi0 = rounded_rect_wire(lay["gx0"] + wb * 0.5, lay["gy0"] + wb * 0.5,
                            lay["gx1"] - wb * 0.5, lay["gy1"] - wb * 0.5, max(1.0, gr - wb * 0.5), z_mid)
    wi1 = rounded_rect_wire(lay["gx0"] + wt * 0.5, lay["gy0"] + wt * 0.5,
                            lay["gx1"] - wt * 0.5, lay["gy1"] - wt * 0.5, max(1.0, gr - wt * 0.5), z_top)
    ridge = Part.makeLoft([wo0, wo1], True, True).cut(Part.makeLoft([wi0, wi1], True, True))
    return band.fuse(ridge)


def build_canonical_cable_cube_tpu(p, cable_od, is_blank=False):
    """Unified 3-deg tapered TPU 95A cube in canonical coordinates:
    X centered at 0, Z centered at Z_ENTRY, Y from 1.5 (outer) to 16.0 (inner).
    Fits ALL 5 slots across Left, Right, and Bottom walls identically!
    """
    y_front = 1.5
    c_len = p["CUBE_LEN"]             # 14.5
    y_back = y_front + c_len          # 16.0
    z_ent = p["Z_ENTRY"]
    ang = math.radians(p["TUNNEL_TAPER_DEG"])

    w_base = p["TUNNEL_1_W_OUT"]      # 15.6 (same per-slot width as 2-slot 30.8/2 = 15.4!)
    # Use 15.3 mm nominal per-slot base so 2 side-by-side cubes fit 30.8 mm 2-slot tunnel cleanly
    # and 15.6 mm 1-slot tunnel compresses smoothly with 1.5 mm pusher tab
    w_slot_nom = 15.35
    slot_w_f = (w_slot_nom - 2.0 * y_front * math.tan(ang)) - 0.08
    slot_w_b = (w_slot_nom - 2.0 * y_back * math.tan(ang)) - 0.08
    slot_h_f = (p["TUNNEL_H_OUT"] - 2.0 * y_front * math.tan(ang)) - 0.08
    slot_h_b = (p["TUNNEL_H_OUT"] - 2.0 * y_back * math.tan(ang)) - 0.08

    wf = rect_wire_xz(0.0, z_ent, slot_w_f, slot_h_f, y_front)
    wb = rect_wire_xz(0.0, z_ent, slot_w_b, slot_h_b, y_back)
    cube = Part.makeLoft([wf, wb], True, True)

    if is_blank:
        return cube

    r_rib = max(0.8, (cable_od - 0.4) * 0.5)
    r_grv = (cable_od + 0.3) * 0.5
    bore_main = make_cyl(0.0, y_front - 0.5, z_ent, r_grv, c_len + 1.0, axis=(0, 1, 0))
    chamf_f = make_cone(0.0, y_front - 0.5, z_ent, r_grv + 0.45, r_grv, 1.4, axis=(0, 1, 0))
    chamf_b = make_cone(0.0, y_back - 0.9, z_ent, r_grv, r_grv + 0.45, 1.4, axis=(0, 1, 0))
    cube = cube.cut(bore_main).cut(chamf_f).cut(chamf_b)

    rib_h = max(0.25, r_grv - r_rib)
    for ry in (y_front + 2.6, y_front + 7.25, y_front + 11.9):
        rib_len = 1.0 + 2.0 * rib_h
        rib_blank = make_cyl(0.0, ry - 0.5 - rib_h, z_ent, r_grv + 0.2, rib_len, axis=(0, 1, 0))
        hole_mid = make_cyl(0.0, ry - 0.5 - rib_h - 0.2, z_ent, r_rib, rib_len + 0.4, axis=(0, 1, 0))
        flare_f = make_cone(0.0, ry - 0.5 - rib_h - 0.1, z_ent, r_grv + 0.05, r_rib - 0.02, rib_h + 0.12, axis=(0, 1, 0))
        flare_b = make_cone(0.0, ry + 0.48, z_ent, r_rib - 0.02, r_grv + 0.05, rib_h + 0.12, axis=(0, 1, 0))
        cube = cube.fuse(rib_blank.cut(hole_mid).cut(flare_f).cut(flare_b))

    sw = p["CUBE_SPLIT_W"] * 0.5
    z_lo = z_ent - 0.35
    z_hi = z_ent + 1.55
    x_step = r_grv + 0.65
    x_out = slot_w_f * 0.65
    s_pts = [
        App.Vector(r_rib * 0.25, y_front - 0.5, z_lo - sw),
        App.Vector(x_step + sw,  y_front - 0.5, z_lo - sw),
        App.Vector(x_step + sw,  y_front - 0.5, z_hi - sw),
        App.Vector(x_out,        y_front - 0.5, z_hi - sw),
        App.Vector(x_out,        y_front - 0.5, z_hi + sw),
        App.Vector(x_step - sw,  y_front - 0.5, z_hi + sw),
        App.Vector(x_step - sw,  y_front - 0.5, z_lo + sw),
        App.Vector(r_rib * 0.25, y_front - 0.5, z_lo + sw),
        App.Vector(r_rib * 0.25, y_front - 0.5, z_lo - sw),
    ]
    s_cutter = Part.Face(Part.makePolygon(s_pts)).extrude(App.Vector(0, c_len + 1.0, 0))
    return cube.cut(s_cutter)


def place_cable_cube(p, lay, slot_name, cable_od):
    sh = build_canonical_cable_cube_tpu(p, cable_od)
    yc = p["SIDE_ENTRY_Y"]
    hp = p["SLOT_PITCH"] * 0.5
    if slot_name == "1R":
        sh.rotate(App.Vector(0, 0, 0), App.Vector(0, 0, 1), -90.0)
        sh.translate(App.Vector(lay["x_out0"], yc + hp, 0.0))
    elif slot_name == "2R":
        sh.rotate(App.Vector(0, 0, 0), App.Vector(0, 0, 1), -90.0)
        sh.translate(App.Vector(lay["x_out0"], yc - hp, 0.0))
    elif slot_name == "1L":
        sh.rotate(App.Vector(0, 0, 0), App.Vector(0, 0, 1), +90.0)
        sh.translate(App.Vector(lay["x_out1"], yc + hp, 0.0))
    elif slot_name == "2L":
        sh.rotate(App.Vector(0, 0, 0), App.Vector(0, 0, 1), +90.0)
        sh.translate(App.Vector(lay["x_out1"], yc - hp, 0.0))
    elif slot_name == "PWR":
        sh.translate(App.Vector(0.0, lay["y_out_bot"], 0.0))
    return sh


def build_mount_bushing_tpu(p, cx, cy):
    neck = make_cyl(cx, cy, -2.0, p["EAR_HOLE_D"] * 0.5, p["EAR_T"] + 4.0)
    fl_bot = make_cyl(cx, cy, -2.0, 9.0, 2.0)
    fl_top = make_cyl(cx, cy, p["EAR_T"], 9.0, 2.0)
    bore = make_cyl(cx, cy, -3.0, 5.0, p["EAR_T"] + 6.0)
    return neck.fuse(fl_bot).fuse(fl_top).cut(bore)


def build_pcb_damper_lower(p, cx, cy):
    z_st = p["PCB_STANDOFF_Z_TOP"]
    z_pcb = p["PCB_Z0"]
    pad = make_cyl(cx, cy, z_st, 3.8, z_pcb - z_st)
    bore = make_cyl(cx, cy, z_st - 0.5, 1.55, (z_pcb - z_st) + 1.0)
    return pad.cut(bore)


def build_pcb_damper_upper(p, cx, cy):
    z_top = p["PCB_Z0"] + p["PCB_T"]
    pad = make_cyl(cx, cy, z_top, 3.25, 1.5)
    bore = make_cyl(cx, cy, z_top - 0.5, 1.60, 2.5)
    return pad.cut(bore)


def build_panel_washer_tpu(cx, y_outer, z_ctr, od, id_, thick):
    w = make_cyl(cx, y_outer, z_ctr, od * 0.5, thick, axis=(0, 1, 0))
    b = make_cyl(cx, y_outer - 0.5, z_ctr, id_ * 0.5, thick + 1.0, axis=(0, 1, 0))
    return w.cut(b)


# ==============================================================================
# 6. CALIBRATION COUPONS
# ==============================================================================
def build_calibration_parts(p, lay):
    y_bot = lay["y_out_bot"]
    pz = p["PARTING_Z"]
    z_ent = p["Z_ENTRY"]
    t_len = p["TUNNEL_TAPER_LEN"]
    ang = math.radians(p["TUNNEL_TAPER_DEG"])

    c_base = make_box_bounds(-21.0, +21.0, y_bot, y_bot + 26.0, 0.0, pz)
    w_in = p["TUNNEL_1_W_OUT"] - 2.0 * t_len * math.tan(ang)
    h_in = p["TUNNEL_H_OUT"] - 2.0 * t_len * math.tan(ang)
    w0 = rect_wire_xz(0.0, z_ent, p["TUNNEL_1_W_OUT"], p["TUNNEL_H_OUT"], y_bot - 0.5)
    w2 = rect_wire_xz(0.0, z_ent, w_in, h_in, y_bot + t_len)
    c_base = c_base.cut(Part.makeLoft([w0, w2], True, True))
    c_base = c_base.cut(make_box_bounds(-6.3, +6.3, y_bot + t_len - 0.2, y_bot + 27.0, z_ent - 6.6, z_ent + 6.6))
    m4_r = p["M4_INS_HOLE_D"] * 0.5
    for sx in (-1, 1):
        c_base = c_base.cut(make_cyl(sx * p["PWR_FLANGE_M4_X"], y_bot - 0.5, z_ent, m4_r, 10.0, axis=(0, 1, 0)))
    c_base = c_base.cut(make_cyl(-14.0, y_bot + 16.0, pz - 9.5, m4_r, 10.5))
    c_base = c_base.cut(make_box_bounds(-22.0, +22.0, y_bot + 8.0 - 1.3, y_bot + 8.0 + 1.3, pz - 2.2, pz + 0.5))

    c_lid = make_box_bounds(-21.0, +21.0, y_bot - 2.6, y_bot + 26.0, pz, pz + 5.0)
    c_lid = c_lid.fuse(make_box_bounds(-21.0, +21.0, y_bot - 2.6, y_bot - 0.4, pz - 6.5, pz + 0.2))
    c_lid = c_lid.fuse(make_box_bounds(-21.0, +21.0, y_bot + 8.0 - 0.7, y_bot + 8.0 + 0.7, pz - 1.0, pz + 0.2))
    c_lid = c_lid.cut(make_cyl(-14.0, y_bot + 16.0, pz - 1.0, p["M4_CLR_D"] * 0.5, 7.0))

    c_gasket = make_box_bounds(-21.0, +21.0, y_bot + 8.0 - 1.2, y_bot + 8.0 + 1.2, pz - 2.2, pz - 0.3)
    p_l = [
        App.Vector(-21.0, y_bot + 8.0 - 1.2, pz - 0.4),
        App.Vector(-21.0, y_bot + 8.0 + 1.2, pz - 0.4),
        App.Vector(-21.0, y_bot + 8.0 + 0.6, pz + 0.8),
        App.Vector(-21.0, y_bot + 8.0 - 0.6, pz + 0.8),
        App.Vector(-21.0, y_bot + 8.0 - 1.2, pz - 0.4),
    ]
    c_gasket = c_gasket.fuse(Part.Face(Part.makePolygon(p_l)).extrude(App.Vector(42.0, 0, 0)))

    c_clamp = _build_local_clamp_flange(p, 1, p["PWR_FLANGE_M4_X"], (z_ent,), ["PWR"])
    c_clamp.translate(App.Vector(0.0, y_bot, 0.0))

    return {
        "Cal_CornerBase_PETG": c_base,
        "Cal_CornerLid_PETG": c_lid,
        "Cal_CornerGasket_TPU": c_gasket,
        "Cal_SingleClamp_PETG": c_clamp,
    }


# ==============================================================================
# 7. REFERENCE HARDWARE & VERIFICATION
# ==============================================================================
def build_ref_keepouts(p):
    z_pcb_top = p["PCB_Z0"] + p["PCB_T"]
    keepouts = []
    side_plugs = [
        ("J3_1R", -50.0, +27.89, -1),
        ("J4_2R", -50.0, -1.16, -1),
        ("J1_1L", +50.0, +28.00, +1),
        ("J2_2L", +50.0, -1.05, +1),
    ]
    for _n, px, py, sx in side_plugs:
        x_a, x_b = px, px + sx * 17.7
        keepouts.append(make_box_bounds(min(x_a, x_b), max(x_a, x_b), py - 13.9, py + 13.9, z_pcb_top + 0.5, z_pcb_top + 12.15))
    keepouts.append(make_box_bounds(16.45 - 10.4, 16.45 + 10.4, -67.7, -50.0, z_pcb_top + 0.5, z_pcb_top + 12.15))
    keepouts.append(make_cyl(-18.0, -9.0, z_pcb_top, 6.5, 24.0))
    return Part.makeCompound(keepouts)


def check_overlap(name_a, shape_a, name_b, shape_b, tol_vol=1e-2):
    vol = shape_a.common(shape_b).Volume
    status = "PASS" if vol <= tol_vol else "FAIL"
    print(f"  [{status}] Overlap {name_a} vs {name_b}: {vol:.4f} mm^3", flush=True)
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
    os.makedirs(CUBES_DIR, exist_ok=True)
    os.makedirs(ASM_MESH_DIR, exist_ok=True)

    p = PARAMS
    lay = compute_layout(p)
    doc = App.newDocument("main_module_enclosure")

    sp = doc.addObject("Spreadsheet::Sheet", "Params")
    row = 1
    for k, v in p.items():
        sp.set(f"A{row}", k)
        sp.set(f"B{row}", str(v))
        row += 1

    print("Building 3-wall parametric PETG & TPU solids...", flush=True)
    base_sh = build_base_petg(p, lay)
    lid_sh = build_lid_petg(p, lay)
    fl_left_sh = build_clamp_flange_left(p, lay)
    fl_right_sh = build_clamp_flange_right(p, lay)
    fl_pwr_sh = build_clamp_flange_pwr(p, lay)
    gasket_sh = build_lid_gasket_tpu(p, lay)

    cubes = []
    for sname in ("1R", "2R", "PWR", "2L", "1L"):
        od = p["CABLE_ODS"][sname]
        tag = f"d{od:.1f}".replace(".", "p")
        cubes.append((f"CableCube_TPU_{sname}_{tag}", place_cable_cube(p, lay, sname, od)))
    cube_blank_sh = build_canonical_cable_cube_tpu(p, 0.0, is_blank=True)

    ear_coords = [
        (-p["TOP_EAR_X"], p["TOP_EAR_Y"]),
        (+p["TOP_EAR_X"], p["TOP_EAR_Y"]),
        (-p["BOT_EAR_X"], p["BOT_EAR_Y"]),
        (+p["BOT_EAR_X"], p["BOT_EAR_Y"]),
    ]
    bushings = [build_mount_bushing_tpu(p, ex, ey) for ex, ey in ear_coords]

    hxy = p["PCB_HOLE_XY"]
    pcb_pts = [(-hxy, +hxy), (+hxy, +hxy), (-hxy, -hxy), (+hxy, -hxy)]
    dampers_lo = [build_pcb_damper_lower(p, x, y) for x, y in pcb_pts]
    dampers_hi = [build_pcb_damper_upper(p, x, y) for x, y in pcb_pts]

    washer_m12 = build_panel_washer_tpu(p["EPTFE_X"], lay["y_out_bot"], p["Z_ENTRY"], 18.0, p["EPTFE_HOLE_D"], 1.5)
    washer_sma = build_panel_washer_tpu(p["SMA_X"], lay["y_out_bot"], p["Z_ENTRY"], 12.0, 6.6, 1.2)

    print(f"Loading PCB STEP: {PCB_STEP}", flush=True)
    pcb_sh = Part.read(PCB_STEP)
    pcb_sh.Placement = App.Placement(App.Vector(150.0, -110.0, p["PCB_Z0"]), App.Rotation(App.Vector(0, 0, 1), 180.0))
    keepouts_sh = build_ref_keepouts(p)

    print("Validating OCCT shapes...", flush=True)
    for nm, sh in [
        ("Base_PETG", base_sh), ("Lid_PETG", lid_sh),
        ("ClampFlange_Left_PETG", fl_left_sh), ("ClampFlange_Right_PETG", fl_right_sh),
        ("ClampFlange_PWR_PETG", fl_pwr_sh), ("LidGasket_TPU", gasket_sh),
        ("CableCube_TPU_Blank", cube_blank_sh),
        ("PanelWasher_TPU_M12", washer_m12), ("PanelWasher_TPU_SMA", washer_sma),
    ] + cubes:
        assert sh.isValid(), f"{nm} is not a valid OCCT shape!"
        assert sh.Volume > 0, f"{nm} has zero volume!"
        bb = sh.BoundBox
        print(f"  OK {nm:28s}: Vol={sh.Volume:9.1f} mm^3 | BB=[{bb.XMin:.1f},{bb.XMax:.1f}]x[{bb.YMin:.1f},{bb.YMax:.1f}]x[{bb.ZMin:.1f},{bb.ZMax:.1f}]")

    print("Running collision checks against main_module_v2.step & keepouts...", flush=True)
    check_overlap("Ref_PCB", pcb_sh, "Base_PETG", base_sh)
    check_overlap("Ref_PCB", pcb_sh, "Lid_PETG", lid_sh)
    check_overlap("Ref_PCB", pcb_sh, "ClampFlange_Left", fl_left_sh)
    check_overlap("Ref_PCB", pcb_sh, "ClampFlange_Right", fl_right_sh)
    check_overlap("Ref_PCB", pcb_sh, "ClampFlange_PWR", fl_pwr_sh)
    check_overlap("Ref_PCB", pcb_sh, "LidGasket_TPU", gasket_sh)
    check_overlap("Ref_Keepouts", keepouts_sh, "Base_PETG", base_sh)
    check_overlap("Ref_Keepouts", keepouts_sh, "Lid_PETG", lid_sh)
    check_overlap("Base_PETG", base_sh, "Lid_PETG", lid_sh)
    check_overlap("Base_PETG", base_sh, "ClampFlange_Left", fl_left_sh)
    check_overlap("Base_PETG", base_sh, "ClampFlange_Right", fl_right_sh)
    check_overlap("Base_PETG", base_sh, "ClampFlange_PWR", fl_pwr_sh)
    for i, d_hi in enumerate(dampers_hi, 1):
        check_overlap(f"PCBDamper_Upper_{i}", d_hi, "Ref_PCB", pcb_sh)
        check_overlap(f"PCBDamper_Upper_{i}", d_hi, "Ref_Keepouts", keepouts_sh)

    d_keep_base = keepouts_sh.distToShape(base_sh)[0]
    d_keep_lid = keepouts_sh.distToShape(lid_sh)[0]
    p_bb = pcb_sh.BoundBox
    pcb_bot_clr = p_bb.ZMin - p["BASE_FLOOR_T"]
    pcb_top_to_lid = p["LID_TOP_Z"] - p["LID_PLATE_T"] - p_bb.ZMax
    print(f"Clearances: PCB_THT_to_Floor={pcb_bot_clr:.2f} mm | PCB_Top_to_LidPlate={pcb_top_to_lid:.2f} mm | "
          f"Keepouts<->Base={d_keep_base:.2f} mm | Keepouts<->Lid={d_keep_lid:.2f} mm", flush=True)

    g_petg = doc.addObject("App::DocumentObjectGroup", "PETG_Parts")
    g_tpu = doc.addObject("App::DocumentObjectGroup", "TPU_Parts")
    g_ref = doc.addObject("App::DocumentObjectGroup", "Reference_Hardware")
    g_cal = doc.addObject("App::DocumentObjectGroup", "Calibration_Parts")

    def add_part(group, name, shape):
        obj = doc.addObject("Part::Feature", name)
        obj.Shape = shape
        group.addObject(obj)
        return obj

    o_base = add_part(g_petg, "Base_PETG", base_sh)
    o_lid = add_part(g_petg, "Lid_PETG", lid_sh)
    o_fll = add_part(g_petg, "ClampFlange_Left_PETG", fl_left_sh)
    o_flr = add_part(g_petg, "ClampFlange_Right_PETG", fl_right_sh)
    o_flp = add_part(g_petg, "ClampFlange_PWR_PETG", fl_pwr_sh)

    o_gasket = add_part(g_tpu, "LidGasket_TPU", gasket_sh)
    o_cubes = [add_part(g_tpu, nm, sh) for nm, sh in cubes]
    add_part(g_tpu, "CableCube_TPU_Blank", cube_blank_sh)
    o_bushings = [add_part(g_tpu, f"MountBushing_TPU_{i}", sh) for i, sh in enumerate(bushings, 1)]
    o_dlo = [add_part(g_tpu, f"PCBDamper_TPU_Lower_{i}", sh) for i, sh in enumerate(dampers_lo, 1)]
    o_dhi = [add_part(g_tpu, f"PCBDamper_TPU_Upper_{i}", sh) for i, sh in enumerate(dampers_hi, 1)]
    o_wm12 = add_part(g_tpu, "PanelWasher_TPU_M12", washer_m12)
    o_wsma = add_part(g_tpu, "PanelWasher_TPU_SMA", washer_sma)

    add_part(g_ref, "Ref_PCB", pcb_sh)
    add_part(g_ref, "Ref_Keepouts", keepouts_sh)

    cal_dict = build_calibration_parts(p, lay)
    for cname, csh in cal_dict.items():
        assert csh.isValid(), f"{cname} invalid!"
        add_part(g_cal, cname, csh)

    doc.recompute()

    fcstd_path = os.path.join(OUT_DIR, "main_module_enclosure.FCStd")
    doc.saveAs(fcstd_path)
    for bak in glob.glob(os.path.join(OUT_DIR, "*.FCBak")):
        os.remove(bak)
    print(f"Saved FreeCAD document: {fcstd_path}", flush=True)

    asm_objs = [o_base, o_lid, o_fll, o_flr, o_flp, o_gasket, o_wm12, o_wsma] + o_cubes + o_bushings + o_dlo + o_dhi
    asm_step_path = os.path.join(OUT_DIR, "main_module_enclosure_asm.step")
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
        print(f"  STL {filename:36s}: {n_tri:6d} tris | size {s.BoundBox.XLength:.1f} x {s.BoundBox.YLength:.1f} x {s.BoundBox.ZLength:.1f} mm")

    save_oriented_stl(base_sh, "Base_PETG.stl")
    save_oriented_stl(lid_sh, "Lid_PETG.stl", rot_axis=(1, 0, 0), rot_deg=180.0)
    save_oriented_stl(fl_left_sh, "ClampFlange_Left_PETG.stl", rot_axis=(0, 1, 0), rot_deg=-90.0)
    save_oriented_stl(fl_right_sh, "ClampFlange_Right_PETG.stl", rot_axis=(0, 1, 0), rot_deg=90.0)
    save_oriented_stl(fl_pwr_sh, "ClampFlange_PWR_PETG.stl", rot_axis=(1, 0, 0), rot_deg=-90.0)
    save_oriented_stl(gasket_sh, "LidGasket_TPU.stl")
    save_oriented_stl(bushings[0], "MountBushing_TPU.stl")
    save_oriented_stl(dampers_lo[0], "PCBDamper_TPU_Lower.stl")
    save_oriented_stl(dampers_hi[0], "PCBDamper_TPU_Upper.stl")
    save_oriented_stl(washer_m12, "PanelWasher_TPU_M12.stl", rot_axis=(1, 0, 0), rot_deg=90.0)
    save_oriented_stl(washer_sma, "PanelWasher_TPU_SMA.stl", rot_axis=(1, 0, 0), rot_deg=90.0)

    for d_tenth in range(40, 85, 5):
        od = d_tenth / 10.0
        tag = f"d{od:.1f}".replace(".", "p")
        c_sh = build_canonical_cable_cube_tpu(p, od)
        save_oriented_stl(c_sh, f"CableCube_TPU_{tag}.stl", rot_axis=(1, 0, 0), rot_deg=90.0, folder=CUBES_DIR)
    save_oriented_stl(cube_blank_sh, "CableCube_TPU_Blank.stl", rot_axis=(1, 0, 0), rot_deg=90.0, folder=CUBES_DIR)

    save_oriented_stl(cal_dict["Cal_CornerBase_PETG"], "Cal_CornerBase_PETG.stl", folder=CAL_DIR)
    save_oriented_stl(cal_dict["Cal_CornerLid_PETG"], "Cal_CornerLid_PETG.stl", rot_axis=(1, 0, 0), rot_deg=180.0, folder=CAL_DIR)
    save_oriented_stl(cal_dict["Cal_CornerGasket_TPU"], "Cal_CornerGasket_TPU.stl", folder=CAL_DIR)
    save_oriented_stl(cal_dict["Cal_SingleClamp_PETG"], "Cal_SingleClamp_PETG.stl", rot_axis=(1, 0, 0), rot_deg=-90.0, folder=CAL_DIR)

    # Assembly-positioned meshes strictly inside gitignored /renders/
    for nm, sh in [
        ("Base_PETG", base_sh), ("Lid_PETG", lid_sh),
        ("ClampFlange_Left_PETG", fl_left_sh), ("ClampFlange_Right_PETG", fl_right_sh),
        ("ClampFlange_PWR_PETG", fl_pwr_sh), ("LidGasket_TPU", gasket_sh),
        ("PanelWasher_TPU_M12", washer_m12), ("PanelWasher_TPU_SMA", washer_sma),
    ] + cubes:
        export_stl(sh, os.path.join(ASM_MESH_DIR, f"{nm}.stl"))
    for i, sh in enumerate(bushings, 1):
        export_stl(sh, os.path.join(ASM_MESH_DIR, f"MountBushing_{i}.stl"))
    for i, sh in enumerate(dampers_lo, 1):
        export_stl(sh, os.path.join(ASM_MESH_DIR, f"DamperLo_{i}.stl"))
    for i, sh in enumerate(dampers_hi, 1):
        export_stl(sh, os.path.join(ASM_MESH_DIR, f"DamperHi_{i}.stl"))

    print("Done! All 3-wall FreeCAD files, STEP, and print-ready STLs generated successfully.")


if __name__ == "__main__":
    main()
