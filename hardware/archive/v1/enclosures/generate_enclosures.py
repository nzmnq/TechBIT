#!/usr/bin/env python3
"""
Parametric FreeCAD enclosure generator for TechBIT (v1.0 Demo):
  1. Wheel_Sensor_Amplifier (wheel_node_base, wheel_node_lid) x2
  2. S3_Master_Hub          (s3_master_base, s3_master_lid, s3_master_usbc_plug) x1
  3. 1.28" GC9A01 Display   (display_gc9a01_front, display_gc9a01_back,
                             display_gc9a01_sd_plug, display_gc9a01_stand_60deg) x1
  4. GY-SHT40 Clamshell     (sht40_hood_base, sht40_hood_cap) x2

Run with:
  /Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd hardware/archive/v1/enclosures/generate_enclosures.py
or:
  /Applications/FreeCAD.app/Contents/Resources/bin/python hardware/archive/v1/enclosures/generate_enclosures.py
"""

import json
import math
import os
import sys

FREECAD_LIB = "/Applications/FreeCAD.app/Contents/Resources/lib"
if os.path.isdir(FREECAD_LIB) and FREECAD_LIB not in sys.path:
    sys.path.append(FREECAD_LIB)

import FreeCAD
from FreeCAD import Vector
import Part

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import verify_and_render as vr


# ---------------------------------------------------------------------------
# Generic CAD geometry helpers
# ---------------------------------------------------------------------------

def box(x0, y0, z0, x1, y1, z1):
    dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
    if dx <= 0 or dy <= 0 or dz <= 0:
        raise ValueError(f"Invalid box dims: {(x0, y0, z0, x1, y1, z1)}")
    return Part.makeBox(dx, dy, dz, Vector(x0, y0, z0))


def cyl(cx, cy, z0, z1, d):
    return Part.makeCylinder(d / 2.0, z1 - z0, Vector(cx, cy, z0))


def cyl_y(cx, y0, y1, cz, d):
    return Part.makeCylinder(d / 2.0, y1 - y0, Vector(cx, y0, cz), Vector(0, 1, 0))


def cyl_x(x0, x1, cy, cz, d):
    return Part.makeCylinder(d / 2.0, x1 - x0, Vector(x0, cy, cz), Vector(1, 0, 0))


def rounded_rect_face(x0, y0, x1, y1, r, z=0.0):
    w = x1 - x0
    h = y1 - y0
    r = min(r, w / 2.0 - 0.02, h / 2.0 - 0.02)
    if r <= 0.05:
        pts = [
            Vector(x0, y0, z),
            Vector(x1, y0, z),
            Vector(x1, y1, z),
            Vector(x0, y1, z),
            Vector(x0, y0, z),
        ]
        return Part.Face(Part.makePolygon(pts))

    s2 = math.sin(math.pi / 4.0)
    c2 = math.cos(math.pi / 4.0)
    edges = [
        Part.makeLine(Vector(x0 + r, y0, z), Vector(x1 - r, y0, z)),
        Part.Arc(
            Vector(x1 - r, y0, z),
            Vector(x1 - r + r * c2, y0 + r - r * s2, z),
            Vector(x1, y0 + r, z),
        ).toShape(),
        Part.makeLine(Vector(x1, y0 + r, z), Vector(x1, y1 - r, z)),
        Part.Arc(
            Vector(x1, y1 - r, z),
            Vector(x1 - r + r * c2, y1 - r + r * s2, z),
            Vector(x1 - r, y1, z),
        ).toShape(),
        Part.makeLine(Vector(x1 - r, y1, z), Vector(x0 + r, y1, z)),
        Part.Arc(
            Vector(x0 + r, y1, z),
            Vector(x0 + r - r * c2, y1 - r + r * s2, z),
            Vector(x0, y1 - r, z),
        ).toShape(),
        Part.makeLine(Vector(x0, y1 - r, z), Vector(x0, y0 + r, z)),
        Part.Arc(
            Vector(x0, y0 + r, z),
            Vector(x0 + r - r * c2, y0 + r - r * s2, z),
            Vector(x0 + r, y0, z),
        ).toShape(),
    ]
    wire = Part.Wire(edges)
    return Part.Face(wire)


def rounded_prism(x0, y0, x1, y1, z0, z1, r):
    return rounded_rect_face(x0, y0, x1, y1, r, z0).extrude(Vector(0, 0, z1 - z0))


def hex_prism(cx, cy, s_flats, z0, z1):
    r = (s_flats / 2.0) / math.cos(math.pi / 6.0)
    pts = [
        Vector(cx + r * math.cos(math.radians(60 * i)), cy + r * math.sin(math.radians(60 * i)), z0)
        for i in range(7)
    ]
    face = Part.Face(Part.makePolygon(pts))
    return face.extrude(Vector(0, 0, z1 - z0))


def fuse_all(parts):
    res = parts[0]
    for p in parts[1:]:
        res = res.fuse(p)
    return res.removeSplitter()


def cut_all(base, cutters):
    res = base
    for c in cutters:
        res = res.cut(c)
    return res.removeSplitter()


def flip_lid_for_print(shape, z_top, w_x=None):
    """Rotate 180 deg around X and shift Z so original top face sits on Z = 0."""
    s = shape.copy()
    s.rotate(Vector(0, 0, 0), Vector(1, 0, 0), 180.0)
    bb = s.BoundBox
    s.translate(Vector(-bb.XMin, -bb.YMin, -bb.ZMin))
    return s


def make_u_cable_slot_y(cx, y0, y1, z_center, z_top, d):
    """U-shaped cutout along Y, open upward to z_top."""
    return fuse_all([
        cyl_y(cx, y0, y1, z_center, d),
        box(cx - d / 2.0, y0, z_center, cx + d / 2.0, y1, z_top),
    ])


def make_u_cable_clamp_tab_y(cx, y0, y1, z_center, z_lid_underside, d, fit=0.25):
    """Downward tab from lid with semicircular cable cradle at z_center."""
    tab_w = d - 2.0 * fit
    z_bot = z_center - 0.35
    tab = box(cx - tab_w / 2.0, y0, z_bot, cx + tab_w / 2.0, y1, z_lid_underside + 0.4)
    cradle_cut = cyl_y(cx, y0 - 0.5, y1 + 0.5, z_center, d)
    # Trim anything hanging below z_center near the hole sides cleanly
    below_cut = box(cx - tab_w / 2.0 - 0.5, y0 - 0.5, z_bot - 1.0,
                    cx + tab_w / 2.0 + 0.5, y1 + 0.5, z_center)
    return tab.cut(cradle_cut).cut(below_cut)


def make_tie_saddle_y(cx, cy, z_floor, z_cable_center, cable_d):
    """
    Cable strain-relief saddle with 45-degree peaked pass-through tunnel
    for a zip tie (4.5 x 2.4 mm) and top semicircular cradle for the cable.
    Zero overhangs > 45 deg.
    """
    z_cable_bot = z_cable_center - cable_d / 2.0
    sad_w = max(8.6, cable_d + 3.6)
    sad_l = 6.2
    x0, x1 = cx - sad_w / 2.0, cx + sad_w / 2.0
    y0, y1 = cy - sad_l / 2.0, cy + sad_l / 2.0
    z_top = z_cable_bot + 1.4

    block = box(x0, y0, z_floor - 0.3, x1, y1, z_top)
    cradle = cyl_y(cx, y0 - 0.5, y1 + 0.5, z_cable_center, cable_d)
    block = block.cut(cradle)

    # Peaked zip-tie tunnel along X: 4.5 mm wide (Y), 2.2 mm straight + 2.25 mm peak
    tw = 4.5
    tz0 = z_floor + 1.2
    tz1 = tz0 + 2.0
    tz_peak = tz1 + tw / 2.0
    if tz_peak >= z_cable_bot - 0.6:
        # Keep >= 0.7 mm solid bridge under cable cradle
        tz_peak = z_cable_bot - 0.7
        tz1 = tz_peak - tw / 2.0
        tz0 = max(z_floor + 1.0, tz1 - 1.8)

    pts = [
        Vector(x0 - 0.5, cy - tw / 2.0, tz0),
        Vector(x0 - 0.5, cy + tw / 2.0, tz0),
        Vector(x0 - 0.5, cy + tw / 2.0, tz1),
        Vector(x0 - 0.5, cy, tz_peak),
        Vector(x0 - 0.5, cy - tw / 2.0, tz1),
        Vector(x0 - 0.5, cy - tw / 2.0, tz0),
    ]
    tunnel = Part.Face(Part.makePolygon(pts)).extrude(Vector(sad_w + 1.0, 0, 0))
    return block.cut(tunnel)


def make_mounting_ear(cx, cy, z0, z1, side, wall_overlap, m4_d):
    """
    Low-profile external mounting ear on left (-1) or right (+1) wall
    with both an M4 screw hole and an 8.5 x 3.0 mm zip-tie slot.
    """
    ear_len = 12.0
    ear_w = 24.0
    y0, y1 = cy - ear_w / 2.0, cy + ear_w / 2.0
    if side < 0:
        x0, x1 = cx - ear_len, cx + wall_overlap
        hole_x = cx - 6.2
    else:
        x0, x1 = cx - wall_overlap, cx + ear_len
        hole_x = cx + 6.2

    ear = rounded_prism(x0, y0, x1, y1, z0, z1, 3.5)
    m4_cut = cyl(hole_x, cy + 5.5, z0 - 0.5, z1 + 0.5, m4_d)
    tie_cut = rounded_prism(hole_x - 1.5, cy - 8.2, hole_x + 1.5, cy + 0.3, z0 - 0.5, z1 + 0.5, 0.8)
    return ear.cut(m4_cut).cut(tie_cut)


def make_snap_tooth_x(x_inner_face, y_center, width_y, z_top, arm_len, arm_t, tooth_d, outward_sign):
    """
    Cantilever snap-fit arm hanging downward from z_top with 45-deg detent tooth
    pointing in outward_sign (-1 or +1 along X). Support-free when lid printed upside-down.
    """
    y0, y1 = y_center - width_y / 2.0, y_center + width_y / 2.0
    z_bot = z_top - arm_len
    if outward_sign < 0:
        ax0, ax1 = x_inner_face, x_inner_face + arm_t
        tx_tip = ax0 - tooth_d
        tx_base = ax0 + 0.2
    else:
        ax0, ax1 = x_inner_face - arm_t, x_inner_face
        tx_tip = ax1 + tooth_d
        tx_base = ax1 - 0.2

    arm = box(ax0, y0, z_bot, ax1, y1, z_top + 0.4)
    # Tooth centered near bottom of arm (z_bot + 1.2 .. z_bot + 3.8)
    tz0 = z_bot + 0.6
    tz1 = tz0 + tooth_d + 0.1
    tz2 = tz1 + 1.2
    tz3 = tz2 + tooth_d + 0.1
    pts = [
        Vector(tx_base, y0, tz0),
        Vector(tx_tip, y0, tz1),
        Vector(tx_tip, y0, tz2),
        Vector(tx_base, y0, tz3),
        Vector(tx_base, y0, tz0),
    ]
    tooth = Part.Face(Part.makePolygon(pts)).extrude(Vector(0, width_y, 0))
    return arm.fuse(tooth)


def make_snap_tooth_y(y_inner_face, x_center, width_x, z_top, arm_len, arm_t, tooth_d, outward_sign):
    """Same cantilever snap-fit arm for front/back walls along Y."""
    x0, x1 = x_center - width_x / 2.0, x_center + width_x / 2.0
    z_bot = z_top - arm_len
    if outward_sign < 0:
        ay0, ay1 = y_inner_face, y_inner_face + arm_t
        ty_tip = ay0 - tooth_d
        ty_base = ay0 + 0.2
    else:
        ay0, ay1 = y_inner_face - arm_t, y_inner_face
        ty_tip = ay1 + tooth_d
        ty_base = ay1 - 0.2

    arm = box(x0, ay0, z_bot, x1, ay1, z_top + 0.4)
    tz0 = z_bot + 0.6
    tz1 = tz0 + tooth_d + 0.1
    tz2 = tz1 + 1.2
    tz3 = tz2 + tooth_d + 0.1
    pts = [
        Vector(x0, ty_base, tz0),
        Vector(x0, ty_tip, tz1),
        Vector(x0, ty_tip, tz2),
        Vector(x0, ty_base, tz3),
        Vector(x0, ty_base, tz0),
    ]
    tooth = Part.Face(Part.makePolygon(pts)).extrude(Vector(width_x, 0, 0))
    return arm.fuse(tooth)


def make_pcb_corner_mounts(pcb_x0, pcb_y0, pcb_w, pcb_h, z_floor, z_pcb_bot, pcb_xy,
                           corner_masks=None, wall_h=3.8):
    """
    Create 4 corner L-shelves (support below z_pcb_bot) and outer alignment walls
    (with pcb_xy clearance) avoiding connector regions.
    corner_masks: dict {corner_idx: (shelf_x_len, shelf_y_len, wall_x_len, wall_y_len)}
    """
    if corner_masks is None:
        corner_masks = {
            0: (6.0, 6.0, 7.0, 7.0),   # bottom-left
            1: (6.0, 6.0, 7.0, 7.0),   # bottom-right
            2: (6.0, 6.0, 7.0, 7.0),   # top-right
            3: (6.0, 6.0, 7.0, 7.0),   # top-left
        }

    parts = []
    inset = 1.6  # overlap under PCB corner edges
    wt = 2.0     # alignment wall thickness
    px0, px1 = pcb_x0, pcb_x0 + pcb_w
    py0, py1 = pcb_y0, pcb_y0 + pcb_h
    z0 = z_floor - 0.3
    zt_wall = z_pcb_bot + wall_h

    # Corner 0: bottom-left (px0, py0)
    sx, sy, wx, wy = corner_masks[0]
    parts.append(box(px0 - wt, py0 - wt, z0, px0 + sx, py0 + inset, z_pcb_bot))
    parts.append(box(px0 - wt, py0 - wt, z0, px0 + inset, py0 + sy, z_pcb_bot))
    if wx > 0:
        parts.append(box(px0 - wt, py0 - wt, z_pcb_bot - 0.3, px0 + wx, py0 - pcb_xy, zt_wall))
    if wy > 0:
        parts.append(box(px0 - wt, py0 - wt, z_pcb_bot - 0.3, px0 - pcb_xy, py0 + wy, zt_wall))

    # Corner 1: bottom-right (px1, py0)
    sx, sy, wx, wy = corner_masks[1]
    parts.append(box(px1 - sx, py0 - wt, z0, px1 + wt, py0 + inset, z_pcb_bot))
    parts.append(box(px1 - inset, py0 - wt, z0, px1 + wt, py0 + sy, z_pcb_bot))
    if wx > 0:
        parts.append(box(px1 - wx, py0 - wt, z_pcb_bot - 0.3, px1 + wt, py0 - pcb_xy, zt_wall))
    if wy > 0:
        parts.append(box(px1 + pcb_xy, py0 - wt, z_pcb_bot - 0.3, px1 + wt, py0 + wy, zt_wall))

    # Corner 2: top-right (px1, py1)
    sx, sy, wx, wy = corner_masks[2]
    parts.append(box(px1 - sx, py1 - inset, z0, px1 + wt, py1 + wt, z_pcb_bot))
    parts.append(box(px1 - inset, py1 - sy, z0, px1 + wt, py1 + wt, z_pcb_bot))
    if wx > 0:
        parts.append(box(px1 - wx, py1 + pcb_xy, z_pcb_bot - 0.3, px1 + wt, py1 + wt, zt_wall))
    if wy > 0:
        parts.append(box(px1 + pcb_xy, py1 - sy * 0.0 - wy, z_pcb_bot - 0.3, px1 + wt, py1 + wt, zt_wall))

    # Corner 3: top-left (px0, py1)
    sx, sy, wx, wy = corner_masks[3]
    parts.append(box(px0 - wt, py1 - inset, z0, px0 + sx, py1 + wt, z_pcb_bot))
    parts.append(box(px0 - wt, py1 - sy, z0, px0 + inset, py1 + wt, z_pcb_bot))
    if wx > 0:
        parts.append(box(px0 - wt, py1 + pcb_xy, z_pcb_bot - 0.3, px0 + wx, py1 + wt, zt_wall))
    if wy > 0:
        parts.append(box(px0 - wt, py1 - wy, z_pcb_bot - 0.3, px0 - pcb_xy, py1 + wt, zt_wall))

    return parts


# ---------------------------------------------------------------------------
# 1. Wheel Node (Wheel_Sensor_Amplifier 66 x 50 mm)
# ---------------------------------------------------------------------------

def build_wheel_node(cfg):
    w = cfg["wheel_node"]
    tol = cfg["tolerances"]
    cab = cfg["cables"]

    wt = w["wall_t"]        # 5.8
    ft = w["floor_t"]       # 2.6
    lt = w["lid_t"]         # 3.0
    pcb_xy = tol["pcb_xy"]  # 0.30

    pcb_ox = wt + w["corridor_left"] + pcb_xy                  # 18.10
    pcb_oy = wt + w["pocket_depth"] + w["bay_bottom"] + pcb_xy # 35.10
    w_in = w["corridor_left"] + w["pcb_w"] + 2 * pcb_xy + w["corridor_right"]  # 95.0
    h_in = w["pocket_depth"] + w["bay_bottom"] + w["pcb_h"] + 2 * pcb_xy + w["top_margin"]  # 82.0
    w_out = w_in + 2.0 * wt  # 106.6
    h_out = h_in + 2.0 * wt  # 93.6
    z_in_h = w["standoff_h"] + w["pcb_t"] + w["headroom"]  # 23.5
    z_base = ft + z_in_h  # 26.1
    r_out = 5.0

    # Base shell
    outer = rounded_prism(0.0, 0.0, w_out, h_out, 0.0, z_base, r_out)
    inner = rounded_prism(wt, wt, w_out - wt, h_out - wt, ft, z_base + 1.0, 1.8)
    base = outer.cut(inner)

    # Tongue-and-groove U-channel along top rim of walls
    gw = w["groove_w"]  # 2.8
    gd = w["groove_d"]  # 3.2
    rim_out = (wt - gw) / 2.0  # 1.5
    groove_outer = rounded_prism(rim_out, rim_out, w_out - rim_out, h_out - rim_out,
                                 z_base - gd, z_base + 1.0, max(0.8, r_out - rim_out))
    groove_inner = rounded_prism(rim_out + gw, rim_out + gw, w_out - rim_out - gw, h_out - rim_out - gw,
                                 z_base - gd - 0.5, z_base + 2.0, max(0.5, r_out - rim_out - gw))
    base = base.cut(groove_outer.cut(groove_inner))

    # 6 M3 bosses outside silicone perimeter (4 corners on left/right + 2 middle top/bottom)
    boss_coords = [
        (-3.6, 9.0, 0.0, 3.6),
        (w_out + 3.6, 9.0, -3.6, 0.0),
        (-3.6, h_out - 9.0, 0.0, 3.6),
        (w_out + 3.6, h_out - 9.0, -3.6, 0.0),
        (w_out / 2.0, -3.6, 0.0, 0.0),
        (w_out / 2.0, h_out + 3.6, 0.0, 0.0),
    ]
    boss_r = 5.0
    boss_adds = []
    boss_cuts = []
    for bx, by, nx0, nx1 in boss_coords:
        boss_adds.append(cyl(bx, by, 0.0, z_base, boss_r * 2.0))
        if bx < 0:
            boss_adds.append(box(bx, by - boss_r, 0.0, 1.5, by + boss_r, z_base))
        elif bx > w_out:
            boss_adds.append(box(w_out - 1.5, by - boss_r, 0.0, bx, by + boss_r, z_base))
        elif by < 0:
            boss_adds.append(box(bx - boss_r, by, 0.0, bx + boss_r, 1.5, z_base))
        else:
            boss_adds.append(box(bx - boss_r, h_out - 1.5, 0.0, bx + boss_r, by, z_base))

        # Hex nut pocket + 0.2mm sacrificial bridge + M3 shaft
        nut_h = tol["m3_nut_h"]
        bridge = tol["sacrificial_bridge"]
        boss_cuts.append(hex_prism(bx, by, tol["m3_nut_s"], -0.5, nut_h))
        boss_cuts.append(cyl(bx, by, nut_h + bridge, z_base + 1.0, tol["m3_hole_d"]))

    # 4 mounting ears (M4 + zip-tie slot) on left and right sides
    for ey in (32.0, h_out - 32.0):
        boss_adds.append(make_mounting_ear(0.0, ey, 0.0, 4.5, -1, 1.5, tol["m4_hole_d"]))
        boss_adds.append(make_mounting_ear(w_out, ey, 0.0, 4.5, +1, 1.5, tol["m4_hole_d"]))

    # PCB corner mounts (avoiding J1 left y_kicad=20..31, J3 right y_kicad=16.8..28.7, J2 bot x_kicad=42.8..63.4)
    z_pcb_bot = ft + w["standoff_h"]  # 5.6
    z_pcb_top = z_pcb_bot + w["pcb_t"]  # 7.2
    corner_masks = {
        0: (6.0, 6.0, 7.0, 7.0),   # bottom-left (kicad x=0..6, y=44..50 -> clear)
        1: (2.0, 6.0, 0.0, 7.0),   # bottom-right (kicad x=64..66, y=44..50 -> right of J2!)
        2: (6.0, 6.0, 7.0, 7.0),   # top-right (kicad x=60..66, y=0..6 -> clear)
        3: (6.0, 6.0, 7.0, 7.0),   # top-left (kicad x=0..6, y=0..6 -> clear)
    }
    boss_adds.extend(make_pcb_corner_mounts(pcb_ox, pcb_oy, w["pcb_w"], w["pcb_h"], ft, z_pcb_bot, pcb_xy, corner_masks))

    # 3 bottom hot-glue / silicone pockets (y = wt .. wt + pocket_depth = 5.8 .. 20.8)
    y_p0 = wt - 0.3
    y_p1 = wt + w["pocket_depth"]  # 20.8
    y_pw = y_p1 + 2.0              # 22.8 (inner divider wall)
    z_ptop = z_base - 0.5          # 25.6 (clearance below lid)
    z_cab = 12.5

    pockets = [
        # (name, x_left_wall, x_right_wall, cab_cx, cab_d, is_leftmost, is_rightmost)
        ("piezo", wt, 18.0, 11.8, cab["piezo_d"], True, False),
        ("can12v", 59.2, 81.2, 71.2, cab["can_12v_d"], False, False),
        ("sht40", 83.2, w_out - wt, 92.6, cab["sht40_d"], False, True),
    ]

    pocket_cut_slots = []
    for pname, px0, px1, cx, d, is_l, is_r in pockets:
        # Inner side walls bounding the pocket (skip outer walls already built)
        if not is_l:
            boss_adds.append(box(px0, y_p0, ft - 0.3, px0 + 2.0, y_pw, z_ptop))
        if not is_r:
            boss_adds.append(box(px1 - 2.0, y_p0, ft - 0.3, px1, y_pw, z_ptop))
        # Inner front pocket closure wall (y_p1 .. y_pw) with entry U-slot
        front_w = box(px0, y_p1, ft - 0.3, px1, y_pw, z_ptop)
        front_w = front_w.cut(make_u_cable_slot_y(cx, y_p1 - 0.5, y_pw + 0.5, z_cab, z_ptop + 1.0, d + 0.8))
        boss_adds.append(front_w)

        # Two staggered internal anchor baffles inside pocket (locking hot glue)
        inner_xl = px0 + (0.0 if is_l else 2.0)
        inner_xr = px1 - (0.0 if is_r else 2.0)
        gap_half = d / 2.0 + 0.6
        if (cx - gap_half) - inner_xl > 1.2:
            boss_adds.append(box(inner_xl - 0.3, wt + 4.5, ft - 0.3, cx - gap_half, wt + 6.5, z_ptop - 1.0))
            boss_adds.append(box(inner_xl - 0.3, wt + 9.5, ft - 0.3, cx - gap_half, wt + 11.5, z_ptop - 1.0))
        if inner_xr - (cx + gap_half) > 1.2:
            boss_adds.append(box(cx + gap_half, wt + 4.5, ft - 0.3, inner_xr + 0.3, wt + 6.5, z_ptop - 1.0))
            boss_adds.append(box(cx + gap_half, wt + 9.5, ft - 0.3, inner_xr + 0.3, wt + 11.5, z_ptop - 1.0))

        # Outer wall U-slot exit
        pocket_cut_slots.append(make_u_cable_slot_y(cx, -1.0, wt + 1.0, z_cab, z_base + 1.0, d))

        # Internal tie-down saddle at y = 26.2 (clear of y_pw=22.8 and pcb_oy=35.1)
        boss_adds.append(make_tie_saddle_y(cx, y_pw + 3.8, ft, z_cab, d))

    base = fuse_all([base] + boss_adds)
    base = cut_all(base, boss_cuts + pocket_cut_slots)

    # --- Lid (wheel_node_lid) ---
    # Keep top face dead flat (lt = 3.6 mm) so entire lid sits flush on Z=0 when flipped for printing!
    lid_plate_t = max(lt, 3.6)
    lid_plate = rounded_prism(0.0, 0.0, w_out, h_out, z_base, z_base + lid_plate_t, r_out)
    tw = w["tongue_w"]  # 1.6
    th = w["tongue_h"]  # 2.3
    t_off = rim_out + (gw - tw) / 2.0  # 2.1
    tongue_out = rounded_prism(t_off, t_off, w_out - t_off, h_out - t_off,
                               z_base - th, z_base + 0.4, max(0.6, r_out - t_off))
    tongue_in = rounded_prism(t_off + tw, t_off + tw, w_out - t_off - tw, h_out - t_off - tw,
                              z_base - th - 0.5, z_base + 0.8, max(0.4, r_out - t_off - tw))
    tongue = tongue_out.cut(tongue_in)
    # Remove tongue where it passes across the 3 cable exits
    for _, _, _, cx, d, _, _ in pockets:
        tongue = tongue.cut(box(cx - d / 2.0 - 0.3, -1.0, z_base - th - 1.0,
                                cx + d / 2.0 + 0.3, wt + 1.0, z_base + 1.0))

    lid_adds = [lid_plate, tongue]
    lid_cuts = []

    # 6 M3 screw ears flush with lid top (1.5 mm counterbore leaves 2.1 mm solid clamping flange)
    for bx, by, _, _ in boss_coords:
        lid_adds.append(cyl(bx, by, z_base, z_base + lid_plate_t, boss_r * 2.0))
        if bx < 0:
            lid_adds.append(box(bx, by - boss_r, z_base, 1.5, by + boss_r, z_base + lid_plate_t))
        elif bx > w_out:
            lid_adds.append(box(w_out - 1.5, by - boss_r, z_base, bx, by + boss_r, z_base + lid_plate_t))
        elif by < 0:
            lid_adds.append(box(bx - boss_r, by, z_base, bx + boss_r, 1.5, z_base + lid_plate_t))
        else:
            lid_adds.append(box(bx - boss_r, h_out - 1.5, z_base, bx + boss_r, by, z_base + lid_plate_t))

        lid_cuts.append(cyl(bx, by, z_base - 1.0, z_base + lid_plate_t + 1.0, tol["m3_hole_d"]))
        lid_cuts.append(cyl(bx, by, z_base + lid_plate_t - 1.5, z_base + lid_plate_t + 1.0, 6.4))

    # 3 cable clamp tabs sealing upper portion of U-slots
    for _, _, _, cx, d, _, _ in pockets:
        lid_adds.append(make_u_cable_clamp_tab_y(cx, 0.25, wt - 0.25, z_cab, z_base, d, fit=0.20))

    # 4 PCB hold-down standoffs on verified bare copper/silk areas (KiCad coords)
    hold_down_kicad = [(4.0, 4.0), (5.0, 44.0), (62.0, 5.0), (64.2, 34.0)]
    for kx, ky in hold_down_kicad:
        hx = pcb_ox + kx
        hy = pcb_oy + (w["pcb_h"] - ky)
        lid_adds.append(cyl(hx, hy, z_pcb_top, z_base + 0.4, 4.2))

    lid_assembled = cut_all(fuse_all(lid_adds), lid_cuts)
    lid_print = flip_lid_for_print(lid_assembled, z_base + lid_plate_t)
    return base, lid_print, lid_assembled


# ---------------------------------------------------------------------------
# 2. S3 Master Hub (S3_Master_Hub 71 x 96 mm)
# ---------------------------------------------------------------------------

def build_s3_master(cfg):
    s = cfg["s3_master"]
    tol = cfg["tolerances"]
    cab = cfg["cables"]

    wt = s["wall_t"]        # 3.0
    ft = s["floor_t"]       # 2.4
    lt = s["lid_t"]         # 2.6
    lab = s["labyrinth_d"]  # 2.5
    pcb_xy = tol["pcb_xy"]  # 0.30
    fit = tol["lid_fit"]    # 0.25

    pcb_ox = wt + s["corridor_left"] + pcb_xy         # 19.30
    pcb_oy = wt + s["bottom_margin"] + pcb_xy         # 5.70
    w_in = s["corridor_left"] + s["pcb_w"] + 2 * pcb_xy + s["right_margin"]  # 90.0
    h_in = s["bottom_margin"] + s["pcb_h"] + 2 * pcb_xy + s["bay_top"]       # 113.0
    w_out = w_in + 2.0 * wt  # 96.0
    h_out = h_in + 2.0 * wt  # 119.0
    z_in_h = s["standoff_h"] + s["pcb_t"] + s["headroom"]  # 25.0
    z_base = ft + z_in_h     # 27.4
    r_out = 3.5

    outer = rounded_prism(0.0, 0.0, w_out, h_out, 0.0, z_base, r_out)
    inner = rounded_prism(wt, wt, w_out - wt, h_out - wt, ft, z_base + 1.0, 1.0)
    base = outer.cut(inner)

    # Stepped labyrinth inner shelf cut (inner 1.5 mm of 3.0 mm wall down by 2.5 mm)
    rim_out = 1.5
    lab_cut = rounded_prism(rim_out, rim_out, w_out - rim_out, h_out - rim_out,
                            z_base - lab, z_base + 1.0, max(0.5, r_out - rim_out))
    base = base.cut(lab_cut)

    base_adds = []
    base_cuts = []

    # 4 low-profile mounting ears on left & right walls
    for ey in (30.0, h_out - 30.0):
        base_adds.append(make_mounting_ear(0.0, ey, 0.0, 4.0, -1, 1.5, tol["m4_hole_d"]))
        base_adds.append(make_mounting_ear(w_out, ey, 0.0, 4.0, +1, 1.5, tol["m4_hole_d"]))

    # PCB corner mounts (avoiding J2A/J2B/J3 left y_kicad=43.5..84.0, J1 top x=45.3..65.9, USB-C bot x=30..50)
    z_pcb_bot = ft + s["standoff_h"]  # 5.4
    z_pcb_top = z_pcb_bot + s["pcb_t"]  # 7.0
    corner_masks = {
        0: (6.0, 6.0, 7.0, 7.0),   # bottom-left
        1: (6.0, 6.0, 7.0, 7.0),   # bottom-right
        2: (4.0, 6.0, 3.0, 7.0),   # top-right (avoid J1 which ends at x=65.9 on 71mm board -> 5.1mm clear)
        3: (6.0, 6.0, 7.0, 7.0),   # top-left
    }
    base_adds.extend(make_pcb_corner_mounts(pcb_ox, pcb_oy, s["pcb_w"], s["pcb_h"], ft, z_pcb_bot, pcb_xy, corner_masks))

    # Top wall (y = h_out - wt .. h_out) 2 cable exits: display harness (left) + CAN/12V (right)
    z_cab = 13.0
    top_cables = [
        (11.0, cab["display_harness_d"]),
        (pcb_ox + 55.6, cab["can_12v_d"]),  # J1 center = 55.62 mm -> 74.9 mm
    ]
    for cx, d in top_cables:
        base_cuts.append(make_u_cable_slot_y(cx, h_out - wt - 1.0, h_out + 1.0, z_cab, z_base + 1.0, d))
        # Internal labyrinth baffles flanking cable path near top wall
        gap = d / 2.0 + 0.5
        base_adds.append(box(cx - gap - 2.0, h_out - wt - 7.0, ft - 0.3, cx - gap, h_out - wt + 0.3, z_base - lab - 0.5))
        base_adds.append(box(cx + gap, h_out - wt - 7.0, ft - 0.3, cx + gap + 2.0, h_out - wt + 0.3, z_base - lab - 0.5))
        # Tie-down saddle inside bay_top
        base_adds.append(make_tie_saddle_y(cx, h_out - wt - 10.5, ft, z_cab, d))

    # Bottom wall (y = 0 .. wt) Dual USB-C window + stepped outer recess
    usb_cx = pcb_ox + s["usbc_center_x_pcb"]       # 59.5
    usb_cz = z_pcb_top + s["usbc_center_z_above_pcb"]  # 18.7
    win_w, win_h = s["usbc_win_w"], s["usbc_win_h"]    # 25.0 x 8.5
    base_cuts.append(box(usb_cx - win_w / 2.0, -1.0, usb_cz - win_h / 2.0,
                         usb_cx + win_w / 2.0, wt + 1.0, usb_cz + win_h / 2.0))
    # Outer recess 29.0 x 11.5 mm (stays below z_base - lab = 24.9!)
    rec_w, rec_h = win_w + 4.0, win_h + 3.0
    base_cuts.append(box(usb_cx - rec_w / 2.0, -0.5, usb_cz - rec_h / 2.0,
                         usb_cx + rec_w / 2.0, 1.4, usb_cz + rec_h / 2.0))

    # 4 blind internal snap-fit pockets + subtle top pry notches (2 left, 2 right)
    snap_ys = [46.0, 74.0]
    for sy in snap_ys:
        # Left wall (x = 0..3.0)
        base_cuts.append(box(1.5, sy - 5.3, z_base - 9.5, 3.5, sy + 5.3, z_base + 0.5))
        base_cuts.append(box(1.0, sy - 5.3, z_base - 8.2, 2.0, sy + 5.3, z_base - 5.8))
        base_cuts.append(box(-0.5, sy - 6.0, z_base - 1.1, 1.8, sy + 6.0, z_base + 0.5))
        # Right wall (x = w_out-3.0 .. w_out)
        base_cuts.append(box(w_out - 3.5, sy - 5.3, z_base - 9.5, w_out - 1.5, sy + 5.3, z_base + 0.5))
        base_cuts.append(box(w_out - 2.0, sy - 5.3, z_base - 8.2, w_out - 1.0, sy + 5.3, z_base - 5.8))
        base_cuts.append(box(w_out - 1.8, sy - 6.0, z_base - 1.1, w_out + 0.5, sy + 6.0, z_base + 0.5))

    base = cut_all(fuse_all([base] + base_adds), base_cuts)

    # --- Lid (s3_master_lid) ---
    lid_plate = rounded_prism(0.0, 0.0, w_out, h_out, z_base, z_base + lt, r_out)
    # Inner labyrinth skirt (clearance fit = 0.25 inside outer rim 1.5)
    sk_out = rim_out + fit  # 1.75
    sk_t = 1.4
    sk_h = lab - 0.3        # 2.2
    skirt_o = rounded_prism(sk_out, sk_out, w_out - sk_out, h_out - sk_out,
                            z_base - sk_h, z_base + 0.4, max(0.5, r_out - sk_out))
    skirt_i = rounded_prism(sk_out + sk_t, sk_out + sk_t, w_out - sk_out - sk_t, h_out - sk_out - sk_t,
                            z_base - sk_h - 0.5, z_base + 0.8, max(0.3, r_out - sk_out - sk_t))
    skirt = skirt_o.cut(skirt_i)
    # Clear skirt at the 2 top cable exits
    for cx, d in top_cables:
        skirt = skirt.cut(box(cx - d / 2.0 - 0.3, h_out - wt - 1.0, z_base - sk_h - 1.0,
                              cx + d / 2.0 + 0.3, h_out + 1.0, z_base + 1.0))

    lid_adds = [lid_plate, skirt]
    for sy in snap_ys:
        lid_adds.append(make_snap_tooth_x(sk_out, sy, 10.0, z_base, 8.5, 1.3, 0.65, -1))
        lid_adds.append(make_snap_tooth_x(w_out - sk_out, sy, 10.0, z_base, 8.5, 1.3, 0.65, +1))

    for cx, d in top_cables:
        lid_adds.append(make_u_cable_clamp_tab_y(cx, h_out - wt + 0.25, h_out - 0.25, z_cab, z_base, d, fit=0.20))

    # 4 hold-down standoffs on verified bare copper/component zones
    hold_down_kicad = [(2.5, 4.0), (5.0, 93.0), (65.0, 88.0), (68.0, 25.0)]
    for kx, ky in hold_down_kicad:
        hx = pcb_ox + kx
        hy = pcb_oy + (s["pcb_h"] - ky)
        lid_adds.append(cyl(hx, hy, z_pcb_top, z_base + 0.4, 4.2))

    lid_assembled = fuse_all(lid_adds)
    lid_print = flip_lid_for_print(lid_assembled, z_base + lt)

    # --- USB-C Plug (s3_master_usbc_plug) printed cap down on Z = 0 ---
    pf = tol["plug_fit"]  # 0.20
    cap_w, cap_h, cap_t = rec_w - 2 * pf, rec_h - 2 * pf, 1.6
    stem_w, stem_h, stem_d = win_w - 2 * pf, win_h - 2 * pf, 3.0
    plug_cap = rounded_prism(0.0, 0.0, cap_w, cap_h, 0.0, cap_t, 1.2)
    plug_stem = rounded_prism((cap_w - stem_w) / 2.0, (cap_h - stem_h) / 2.0,
                              (cap_w + stem_w) / 2.0, (cap_h + stem_h) / 2.0,
                              cap_t - 0.2, cap_t + stem_d, 0.8)
    # Side pull-tab (flat on Z=0 for zero-support print)
    pull_tab = rounded_prism(cap_w - 1.0, cap_h / 2.0 - 4.0, cap_w + 4.5, cap_h / 2.0 + 4.0, 0.0, 1.4, 1.2)
    usbc_plug = fuse_all([plug_cap, plug_stem, pull_tab])

    return base, lid_print, lid_assembled, usbc_plug


# ---------------------------------------------------------------------------
# 3. 1.28" GC9A01 Display Housing + SD Plug + 60-deg Stand
# ---------------------------------------------------------------------------

def build_display_gc9a01(cfg):
    d = cfg["display_gc9a01"]
    tol = cfg["tolerances"]
    cab = cfg["cables"]

    wt = d["wall_t"]     # 3.0
    ft = d["front_t"]    # 3.0
    bt = d["back_t"]     # 2.6
    pcb_xy = d.get("pcb_xy", tol["pcb_xy"])  # 0.35
    fit = tol["lid_fit"]
    lab = 2.5

    w_in = d["pcb_w"] + 2.0 * pcb_xy  # 36.8
    h_in = d["pcb_h"] + 2.0 * pcb_xy  # 50.8
    w_out = w_in + 2.0 * wt           # 42.8
    h_out = h_in + 2.0 * wt           # 56.8
    cx, cy = w_out / 2.0, h_out / 2.0
    scr_cy = cy + d.get("screen_y_offset", 0.0)

    z_pcb_front = ft + 2.0            # 5.0
    z_pcb_back = z_pcb_front + d["pcb_t"]  # 6.6
    z_back_rim = z_pcb_back + d["inner_depth_behind_pcb"]  # 33.6
    r_out = 3.5

    outer = rounded_prism(0.0, 0.0, w_out, h_out, 0.0, z_back_rim, r_out)
    inner = rounded_prism(wt, wt, w_out - wt, h_out - wt, ft, z_back_rim + 1.0, 1.0)
    front = outer.cut(inner)

    front_adds = []
    front_cuts = []

    # Circular viewing window (centered at cx, scr_cy) + 45-deg front chamfer + 45-deg support-free transition
    front_cuts.append(cyl(cx, scr_cy, -0.5, ft + 2.5, d["screen_window_d"]))
    r_win = d["screen_window_d"] / 2.0
    r_bez = d["screen_bezel_d"] / 2.0
    front_cuts.append(Part.makeCone(r_win + 0.85, r_win, 0.85, Vector(cx, scr_cy, -0.05)))
    cone_h = max(0.5, r_bez - r_win)  # 1.5 mm
    front_cuts.append(Part.makeCone(r_win, r_bez, cone_h, Vector(cx, scr_cy, 0.9)))
    front_cuts.append(cyl(cx, scr_cy, 0.9 + cone_h - 0.1, z_pcb_front + 0.3, d["screen_bezel_d"]))

    # Relief pocket at 6 o'clock for the blue FPC flex ribbon protruding from bottom of LCD glass
    # Starts at z=2.6 (strictly behind the z=0.9..2.4 chamfer cone) so the circular bezel stays 100% clean!
    front_cuts.append(box(cx - 8.5, wt + 2.5, 2.6, cx + 8.5, scr_cy - 14.5, z_pcb_front + 0.2))

    # 4 corner PCB mounting standoffs (shifted by hole_y_offset)
    hx_off = d["hole_dx"] / 2.0
    hy_off = d["hole_dy"] / 2.0
    hole_cy = cy + d.get("hole_y_offset", 0.0)
    for sx in (-1, 1):
        for sy in (-1, 1):
            px = cx + sx * hx_off
            py = hole_cy + sy * hy_off
            front_adds.append(cyl(px, py, ft - 0.3, z_pcb_front, 5.2))
            front_cuts.append(cyl(px, py, 1.4, z_pcb_front + 0.5, d["hole_d"]))

    # Right wall microSD slot + outer finger recess (on right long side, shifted by sd_y_offset)
    sd_cy = cy + d.get("sd_y_offset", 0.0)
    sd_z = z_pcb_back + d["sd_z_from_pcb_back"]  # 8.8
    sd_w, sd_h = d["sd_slot_w"], d["sd_slot_h"]   # 15.0 x 4.0
    front_cuts.append(box(w_out - wt - 1.0, sd_cy - sd_w / 2.0, sd_z - sd_h / 2.0,
                          w_out + 1.0, sd_cy + sd_w / 2.0, sd_z + sd_h / 2.0))
    front_cuts.append(box(w_out - 1.3, sd_cy - (sd_w + 2.5) / 2.0, sd_z - (sd_h + 3.0) / 2.0,
                          w_out + 0.5, sd_cy + (sd_w + 2.5) / 2.0, sd_z + (sd_h + 3.0) / 2.0))

    # Labyrinth step on back rim
    rim_out = 1.5
    front_cuts.append(rounded_prism(rim_out, rim_out, w_out - rim_out, h_out - rim_out,
                                    z_back_rim - lab, z_back_rim + 1.0, max(0.5, r_out - rim_out)))

    # Bottom-back harness exit (U-slot at y=0..wt, z_center=28.0 mm) + twin vertical tie ribs outside 5-pin header
    cab_d = cab["display_harness_d"]  # 7.2
    z_cab = z_back_rim - 5.6           # 28.0
    front_cuts.append(make_u_cable_slot_y(cx, -1.0, wt + 1.0, z_cab, z_back_rim + 1.0, cab_d))
    for side in (-1, 1):
        rx = cx + side * 8.5  # clear of 5-pin TF-CARD header (cx ± 6.75 mm)
        rib = box(rx - 1.4, wt - 0.3, z_cab - 3.5, rx + 1.4, wt + 5.2, z_back_rim - lab - 0.4)
        rib = rib.cut(box(rx - 2.0, wt + 1.4, z_cab - 1.5, rx + 2.0, wt + 3.4, z_cab + 2.5))
        front_adds.append(rib)

    # 4 blind snap-fit pockets on LEFT and RIGHT long walls (y = 13.0 and h_out - 13.0)
    snap_ys = [13.0, h_out - 13.0]
    for sy in snap_ys:
        # Left wall (x = 0..wt)
        front_cuts.append(box(1.5, sy - 4.8, z_back_rim - 9.0, wt + 0.5, sy + 4.8, z_back_rim + 0.5))
        front_cuts.append(box(1.0, sy - 4.8, z_back_rim - 7.8, 2.0, sy + 4.8, z_back_rim - 5.4))
        front_cuts.append(box(-0.5, sy - 5.5, z_back_rim - 1.1, 1.8, sy + 5.5, z_back_rim + 0.5))
        # Right wall (x = w_out - wt .. w_out)
        front_cuts.append(box(w_out - wt - 0.5, sy - 4.8, z_back_rim - 9.0, w_out - 1.5, sy + 4.8, z_back_rim + 0.5))
        front_cuts.append(box(w_out - 2.0, sy - 4.8, z_back_rim - 7.8, w_out - 1.0, sy + 4.8, z_back_rim - 5.4))
        front_cuts.append(box(w_out - 1.8, sy - 5.5, z_back_rim - 1.1, w_out + 0.5, sy + 5.5, z_back_rim + 0.5))

    front = cut_all(fuse_all([front] + front_adds), front_cuts)

    # --- Back Lid (display_gc9a01_back) ---
    back_plate = rounded_prism(0.0, 0.0, w_out, h_out, z_back_rim, z_back_rim + bt, r_out)
    sk_out = rim_out + fit
    sk_t = 1.4
    sk_h = lab - 0.3
    skirt_o = rounded_prism(sk_out, sk_out, w_out - sk_out, h_out - sk_out,
                            z_back_rim - sk_h, z_back_rim + 0.4, max(0.5, r_out - sk_out))
    skirt_i = rounded_prism(sk_out + sk_t, sk_out + sk_t, w_out - sk_out - sk_t, h_out - sk_out - sk_t,
                            z_back_rim - sk_h - 0.5, z_back_rim + 0.8, max(0.3, r_out - sk_out - sk_t))
    skirt = skirt_o.cut(skirt_i).cut(box(cx - cab_d / 2.0 - 0.3, -1.0, z_back_rim - sk_h - 1.0,
                                         cx + cab_d / 2.0 + 0.3, wt + 1.0, z_back_rim + 1.0))
    back_adds = [back_plate, skirt]
    for sy in snap_ys:
        back_adds.append(make_snap_tooth_x(sk_out, sy, 9.0, z_back_rim, 8.0, 1.3, 0.65, -1))
        back_adds.append(make_snap_tooth_x(w_out - sk_out, sy, 9.0, z_back_rim, 8.0, 1.3, 0.65, +1))
    back_adds.append(make_u_cable_clamp_tab_y(cx, 0.25, wt - 0.25, z_cab, z_back_rim, cab_d, fit=0.20))

    back_assembled = fuse_all(back_adds)
    # 2 optional M3 rear mounting holes along vertical centerline (cx, cy ± 16.0)
    for my in (cy - 16.0, cy + 16.0):
        back_assembled = back_assembled.cut(cyl(cx, my, z_back_rim - 1.0, z_back_rim + bt + 1.0, 3.4))
    back_print = flip_lid_for_print(back_assembled, z_back_rim + bt)

    # --- microSD Plug (display_gc9a01_sd_plug) — fits outer recess even with card inserted! ---
    pf = tol["plug_fit"]
    cap_w, cap_h, cap_t = sd_w + 2.1, sd_h + 2.6, 2.0
    stem_w, stem_h, stem_d = sd_w - 2 * pf, sd_h - 2 * pf, 0.8
    sd_cap = rounded_prism(0.0, 0.0, cap_w, cap_h, 0.0, cap_t, 1.0)
    sd_stem = rounded_prism((cap_w - stem_w) / 2.0, (cap_h - stem_h) / 2.0,
                            (cap_w + stem_w) / 2.0, (cap_h + stem_h) / 2.0,
                            cap_t - 0.2, cap_t + stem_d, 0.6)
    sd_tab = rounded_prism(cap_w - 0.8, cap_h / 2.0 - 2.4, cap_w + 4.0, cap_h / 2.0 + 2.4, 0.0, 1.3, 0.9)
    sd_plug = fuse_all([sd_cap, sd_stem, sd_tab])
    # Relief pocket on inner face of plug so a protruding microSD card edge fits cleanly inside!
    sd_plug = sd_plug.cut(box((cap_w - 12.6) / 2.0, (cap_h - 2.4) / 2.0, 1.0,
                              (cap_w + 12.6) / 2.0, (cap_h + 2.4) / 2.0, cap_t + stem_d + 0.5))

    # --- 60-deg Desk / Dash Stand (display_gc9a01_stand_60deg) ---
    z_total_disp = z_back_rim + bt  # 36.2
    pocket_d = z_total_disp + 0.6   # 36.8
    pocket_w = w_out + 0.6          # 43.4
    st_wall = 3.2
    st_w = pocket_w + 2.0 * st_wall # 49.8
    base_len = 66.0

    stand_base = rounded_prism(0.0, 0.0, st_w, base_len, 0.0, 4.0, 4.0)

    cradle_h = 24.0
    cradle_outer = box(0.0, 0.0, -30.0, st_w, pocket_d + 2.0 * st_wall, cradle_h + 4.0)
    cradle_inner = box(st_wall, st_wall, 4.0, st_w - st_wall, st_wall + pocket_d, cradle_h + 6.0)
    # Front cutout down to z_local=7.5 (3.5 mm lower lip keeps vertical screen bezel unobstructed!)
    front_win = box(st_wall + 4.5, -1.0, 7.5, st_w - st_wall - 4.5, st_wall + 1.5, cradle_h + 6.0)
    rear_slot = box(st_w / 2.0 - 7.0, st_wall + pocket_d - 1.0, 4.5,
                    st_w / 2.0 + 7.0, st_wall + pocket_d + st_wall + 1.0, cradle_h + 6.0)
    cradle = cut_all(cradle_outer, [cradle_inner, front_win, rear_slot])
    cradle.rotate(Vector(0, 0, 0), Vector(1, 0, 0), -30.0)
    y_back_in = st_wall + pocket_d
    z_floor_rot = 4.0 * math.cos(math.radians(30.0)) - y_back_in * math.sin(math.radians(30.0))
    cradle.translate(Vector(0.0, 14.0, 5.5 - z_floor_rot))
    stand = stand_base.fuse(cradle).cut(box(-10.0, -30.0, -60.0, st_w + 10.0, base_len + 40.0, 0.0))
    stand = stand.removeSplitter()

    return front, back_print, back_assembled, sd_plug, stand


# ---------------------------------------------------------------------------
# 4. GY-SHT40 Two-Piece Clamshell (Pre-soldered sensor, zero desoldering!)
# ---------------------------------------------------------------------------

def build_sht40_hood(cfg):
    sh = cfg["sht40_hood"]
    tol = cfg["tolerances"]
    cab = cfg["cables"]

    wt = sh["wall_t"]       # 2.4
    pcb_xy = tol["pcb_xy"]  # 0.30
    fit = tol["lid_fit"]    # 0.25

    in_w = sh["pcb_max_w"] + 2.0 * pcb_xy  # 16.4
    front_l = sh["pcb_max_l"] + 2.0 * pcb_xy  # 14.6
    dam_t = sh["dam_t"]     # 2.0
    pock_l = sh["pocket_l"] # 11.0
    w_out = in_w + 2.0 * wt # 21.2
    l_out = wt + front_l + dam_t + pock_l + wt  # 32.4
    ft = 2.4
    h_base = 10.5

    outer = rounded_prism(0.0, 0.0, w_out, l_out, 0.0, h_base, 2.5)
    inner = rounded_prism(wt, wt, w_out - wt, l_out - wt, ft, h_base + 1.0, 1.0)
    base = outer.cut(inner)

    base_adds = []
    base_cuts = []

    # 4 bottom louver slots under front sensor chamber (y = wt+1.0 .. wt+front_l-1.0)
    slot_w = sh["louver_slot_w"]  # 2.0
    rib_w = sh["louver_rib_w"]    # 1.5
    total_louver = 4 * slot_w + 3 * rib_w  # 12.5
    ly_start = wt + (front_l - total_louver) / 2.0
    for i in range(4):
        sy0 = ly_start + i * (slot_w + rib_w)
        base_cuts.append(box(wt + 2.0, sy0, -0.5, w_out - wt - 2.0, sy0 + slot_w, ft + 0.5))

    # 4 corner ledge supports in front chamber (raising PCB 2.0 mm over louvers -> z = 4.4)
    z_pcb_bot = ft + 2.0  # 4.4
    for px0, px1 in ((wt - 0.3, wt + 2.4), (w_out - wt - 2.4, w_out - wt + 0.3)):
        for py0, py1 in ((wt - 0.3, wt + 2.4), (wt + front_l - 2.4, wt + front_l + 0.3)):
            base_adds.append(box(px0, py0, ft - 0.3, px1, py1, z_pcb_bot))

    # Middle hot-glue dam wall (y = wt+front_l .. wt+front_l+dam_t)
    y_dam0 = wt + front_l
    y_dam1 = y_dam0 + dam_t
    dam = box(wt - 0.3, y_dam0, ft - 0.3, w_out - wt + 0.3, y_dam1, ft + sh["dam_h"])
    # Upper pass-through notch (8.4 mm wide, bottom at z=4.4 stops molten glue!)
    dam = dam.cut(box(w_out / 2.0 - 4.2, y_dam0 - 0.5, z_pcb_bot,
                      w_out / 2.0 + 4.2, y_dam1 + 0.5, ft + sh["dam_h"] + 1.0))
    base_adds.append(dam)

    # Rear hot-glue anchor ribs inside soldering pocket
    y_pock_mid = y_dam1 + pock_l / 2.0
    base_adds.append(box(wt - 0.3, y_pock_mid - 1.0, ft - 0.3, wt + 2.2, y_pock_mid + 1.0, h_base - 1.5))
    base_adds.append(box(w_out - wt - 2.2, y_pock_mid - 1.0, ft - 0.3, w_out - wt + 0.3, y_pock_mid + 1.0, h_base - 1.5))

    # Rear cable U-slot (open upward so pre-soldered sensor just drops in!)
    cab_d = cab["sht40_d"]  # 4.4
    z_cab = z_pcb_bot + cab_d / 2.0  # 6.6
    base_cuts.append(make_u_cable_slot_y(w_out / 2.0, l_out - wt - 1.0, l_out + 1.0, z_cab, h_base + 1.0, cab_d))

    # Front nose mounting ear (M5/M4 bolt hole Ø5.4 mm)
    ear = rounded_prism(w_out / 2.0 - 7.0, -11.5, w_out / 2.0 + 7.0, 2.0, 0.0, 4.0, 4.5)
    ear = ear.cut(cyl(w_out / 2.0, -5.8, -0.5, 4.5, sh["bolt_ear_hole_d"]))
    base_adds.append(ear)

    # 2 bottom zip-tie grooves (6.5 mm wide x 0.9 mm deep) at y = 6.5..13.0 and y = 21.0..27.5
    tie_ys = [(6.5, 6.5 + sh["ziptie_w"]), (21.0, 21.0 + sh["ziptie_w"])]
    for ty0, ty1 in tie_ys:
        base_cuts.append(box(-1.0, ty0, -0.5, w_out + 1.0, ty1, 0.9))

    base = cut_all(fuse_all([base] + base_adds), base_cuts)

    # --- Top Splash Cap (sht40_hood_cap) ---
    cap_wt = 2.0
    cap_w_out = w_out + 2.0 * (fit + cap_wt)  # 25.7
    cap_l_out = l_out + 2.0 * (fit + cap_wt)  # 36.9
    x_off = -(fit + cap_wt)                   # -2.25
    y_off = -(fit + cap_wt)                   # -2.25
    z_cap_bot = 2.2                           # overlaps base down to z = 2.2 (8.3 mm skirt!)
    z_cap_top = h_base + 2.6                  # 13.1 (roof 2.6 mm thick above base top)

    cap_outer = rounded_prism(x_off, y_off, x_off + cap_w_out, y_off + cap_l_out, z_cap_bot, z_cap_top, 3.5)
    cap_inner = rounded_prism(-fit, -fit, w_out + fit, l_out + fit, z_cap_bot - 0.5, h_base + 0.4, 2.7)
    cap = cap_outer.cut(cap_inner)

    cap_adds = []
    cap_cuts = []
    # Open front skirt where mounting ear exits (y = y_off-0.5..2.0, z = z_cap_bot-0.5..4.5)
    cap_cuts.append(box(w_out / 2.0 - 7.3, y_off - 0.5, z_cap_bot - 0.5,
                        w_out / 2.0 + 7.3, 1.0, 4.5))
    # Open rear skirt below cable U-slot
    cap_cuts.append(make_u_cable_slot_y(w_out / 2.0, l_out - 0.5, y_off + cap_l_out + 1.0,
                                        z_cab, h_base + 0.5, cab_d + 0.4))
    # Internal PCB corner hold-down pins (press gently on PCB top z = z_pcb_bot + pcb_t = 6.0)
    z_pcb_top = z_pcb_bot + sh["pcb_t"]
    for px in (wt + 1.5, w_out - wt - 1.5):
        for py in (wt + 1.5, wt + front_l - 1.5):
            cap_adds.append(cyl(px, py, z_pcb_top + 0.2, h_base + 0.6, 2.6))
    # Rear cable clamp tab filling base U-slot down to z_cab
    cap_adds.append(make_u_cable_clamp_tab_y(w_out / 2.0, l_out - wt + 0.2, l_out - 0.2,
                                             z_cab, h_base + 0.6, cab_d, fit=0.20))

    # Matching side zip-tie grooves aligned with tie_ys (keeping top face dead flat on Z=0 when flipped!)
    for ty0, ty1 in tie_ys:
        cap_cuts.append(box(x_off - 0.5, ty0, z_cap_bot - 0.5, x_off + 0.9, ty1, z_cap_top + 0.5))
        cap_cuts.append(box(x_off + cap_w_out - 0.9, ty0, z_cap_bot - 0.5, x_off + cap_w_out + 0.5, ty1, z_cap_top + 0.5))

    cap_assembled = cut_all(fuse_all([cap] + cap_adds), cap_cuts)
    cap_print = flip_lid_for_print(cap_assembled, z_cap_top)

    return base, cap_print, cap_assembled


# ---------------------------------------------------------------------------
# Main runner
# ---------------------------------------------------------------------------

def main():
    with open(os.path.join(HERE, "config.json"), "r", encoding="utf-8") as f:
        cfg = json.load(f)

    print("Building TechBIT parametric enclosures...")
    wn_base, wn_lid_pr, wn_lid_asm = build_wheel_node(cfg)
    s3_base, s3_lid_pr, s3_lid_asm, s3_plug = build_s3_master(cfg)
    disp_front, disp_back_pr, disp_back_asm, disp_sd_plug, disp_stand = build_display_gc9a01(cfg)
    sh_base, sh_cap_pr, sh_cap_asm = build_sht40_hood(cfg)

    export_parts = {
        "wheel_node_base": wn_base,
        "wheel_node_lid": wn_lid_pr,
        "s3_master_base": s3_base,
        "s3_master_lid": s3_lid_pr,
        "s3_master_usbc_plug": s3_plug,
        "display_gc9a01_front": disp_front,
        "display_gc9a01_back": disp_back_pr,
        "display_gc9a01_sd_plug": disp_sd_plug,
        "display_gc9a01_stand_60deg": disp_stand,
        "sht40_hood_base": sh_base,
        "sht40_hood_cap": sh_cap_pr,
    }

    stl_dir = os.path.join(HERE, "stl")
    step_dir = os.path.join(HERE, "step")
    renders_dir = os.path.join(HERE, "renders")

    print("Validating solids and exporting STL/STEP...")
    all_ok, results = export_and_validate_safe(export_parts, stl_dir, step_dir)

    print("\n=== MESH & GEOMETRY REPORT ===")
    print(f"{'Part Name':30s} | {'Size (mm)':20s} | {'Vol(cm3)':8s} | {'Facets':7s} | {'Status'}")
    print("-" * 86)
    for r in results:
        dims = f"{r['dx']:.1f}x{r['dy']:.1f}x{r['dz']:.1f}"
        status = "OK" if r["ok"] else f"FAIL(valid={r['valid']},solids={r['solids']},solidMesh={r['mesh_solid']},nm={r['non_manifold']},180={r['fits_180']})"
        print(f"{r['name']:30s} | {dims:20s} | {r['volume_cm3']:8.2f} | {r['facets']:7d} | {status}")

    print("\nRunning PCB collision checks (Wheel_Sensor_Amplifier, S3_Master_Hub, Display 1.28\")...")
    wn_keepouts = vr.build_wheel_node_keepouts(cfg)
    wn_overlaps = vr.check_collisions({"wheel_node_base": wn_base, "wheel_node_lid_asm": wn_lid_asm}, wn_keepouts)
    s3_keepouts = vr.build_s3_master_keepouts(cfg)
    s3_overlaps = vr.check_collisions({"s3_master_base": s3_base, "s3_master_lid_asm": s3_lid_asm}, s3_keepouts)
    disp_keepouts = vr.build_display_keepouts(cfg)
    disp_overlaps = vr.check_collisions({"display_gc9a01_front": disp_front, "display_gc9a01_back_asm": disp_back_asm}, disp_keepouts)

    for label, ovs in (("wheel_node", wn_overlaps), ("s3_master", s3_overlaps), ("display_gc9a01", disp_overlaps)):
        if ovs:
            print(f"  [COLLISION] {label}: {ovs}")
            all_ok = False
        else:
            print(f"  [PASS] {label}: 0.00 mm^3 overlap with PCB & components")

    print("\nRendering multi-view 3D PNG previews...")
    c_base = (0.18, 0.52, 0.78, 1.0)
    c_lid = (0.28, 0.72, 0.56, 0.92)
    c_pcb = (0.12, 0.42, 0.22, 0.85)
    c_comp = (0.85, 0.35, 0.22, 0.70)
    c_plug = (0.92, 0.68, 0.20, 1.0)

    # 1. Wheel node preview
    wn_comp_shapes = [(v, c_pcb if "PCB" in k else c_comp) for k, v in wn_keepouts.items()]
    vr.render_preview_quad(
        os.path.join(renders_dir, "wheel_node_preview.png"),
        "TechBIT Wheel Node (Wheel_Sensor_Amplifier 66x50 mm) — Silicone Groove + 3 Hot-Glue Pockets",
        [
            ("Base Interior + 3 Cable Pockets", 34, -55, [(wn_base, c_base)]),
            ("Top View + PCB Keepout Fit", 89, -90, [(wn_base, c_base)] + wn_comp_shapes),
            ("Lid Print Orientation (Upside-Down)", 34, -40, [(wn_lid_pr, c_lid)]),
        ],
    )

    # 2. S3 Master preview
    s3_comp_shapes = [(v, c_pcb if "PCB" in k else c_comp) for k, v in s3_keepouts.items()]
    plug_vis = s3_plug.copy()
    plug_vis.translate(Vector(115, 30, 0))
    vr.render_preview_quad(
        os.path.join(renders_dir, "s3_master_preview.png"),
        "TechBIT S3 Master Hub (71x96 mm) — Labyrinth + Snap-Fit + Dual USB-C",
        [
            ("Base Interior + Top Cable Exits", 32, -52, [(s3_base, c_base)]),
            ("Front Bottom View (Dual USB-C Window)", 24, -128, [(s3_base, c_base)]),
            ("Lid + USB-C Plug (Print Orientation)", 34, -42, [(s3_lid_pr, c_lid), (plug_vis, c_plug)]),
        ],
    )

    # 3. Display 1.28" GC9A01 preview
    disp_comp_shapes = [(v, c_pcb if "PCB" in k else c_comp) for k, v in disp_keepouts.items()]
    sd_vis = disp_sd_plug.copy()
    sd_vis.translate(Vector(58, 10, 0))
    vr.render_preview_quad(
        os.path.join(renders_dir, "display_gc9a01_preview.png"),
        'TechBIT 1.28" GC9A01 Vertical Housing (36.1x50.1 mm) — FPC Relief + microSD + 60° Stand',
        [
            ("Front Housing + Real PCB & Headers Fit", 36, -50, [(disp_front, c_base)] + disp_comp_shapes),
            ("Front Face (33 mm Bezel + SD Slot)", -32, -55, [(disp_front, c_base)]),
            ("Back Lid + SD Plug + 60° Desk Stand", 28, -50, [
                (disp_back_pr, c_lid),
                (sd_vis, c_plug),
                (disp_stand.translated(Vector(58, 28, 0)), (0.55, 0.55, 0.62, 1.0)),
            ]),
        ],
    )

    # 4. GY-SHT40 Clamshell preview
    vr.render_preview_quad(
        os.path.join(renders_dir, "sht40_hood_preview.png"),
        "TechBIT GY-SHT40 Pre-Soldered Clamshell — Bottom Louvers + Hot-Glue Dam + Tie Grooves",
        [
            ("Bottom Tray (Louvers + Dam + Rear Glue Pocket)", 36, -50, [(sh_base, c_base)]),
            ("Bottom View (Louver Slots + Tie Grooves + Bolt Ear)", -40, -55, [(sh_base, c_base)]),
            ("Top Splash Cap (Print Orientation)", 34, -45, [(sh_cap_pr, c_lid)]),
        ],
    )

    if not all_ok:
        print("\nERROR: One or more geometry/collision checks failed!")
        sys.exit(1)
    print("\nSUCCESS: All 11 STL/STEP parts, mesh checks, collision tests, and PNG renders passed!")


def export_and_validate_safe(export_parts, stl_dir, step_dir):
    return vr.export_and_validate(export_parts, stl_dir, step_dir)


if __name__ == "__main__":
    main()
