#!/usr/bin/env python3
"""
Geometry validation, STL/STEP export, PCB collision checks, and 3D preview
rendering for TechBIT enclosures (executed under FreeCAD Python).
"""

import os
import sys

FREECAD_LIB = "/Applications/FreeCAD.app/Contents/Resources/lib"
if os.path.isdir(FREECAD_LIB) and FREECAD_LIB not in sys.path:
    sys.path.append(FREECAD_LIB)

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
import numpy as np

import Part
import MeshPart


def export_and_validate(parts_dict, stl_dir, step_dir):
    """Validate every FreeCAD Solid, export STEP & watertight STL, return metrics."""
    os.makedirs(stl_dir, exist_ok=True)
    os.makedirs(step_dir, exist_ok=True)
    results = []
    all_ok = True

    for name, shape in parts_dict.items():
        valid = bool(shape.isValid())
        solids = len(shape.Solids)
        vol = float(shape.Volume)
        bb = shape.BoundBox
        dx, dy, dz = bb.XLength, bb.YLength, bb.ZLength

        step_path = os.path.join(step_dir, f"{name}.step")
        stl_path = os.path.join(stl_dir, f"{name}.stl")

        shape.exportStep(step_path)
        mesh = MeshPart.meshFromShape(
            Shape=shape,
            LinearDeflection=0.05,
            AngularDeflection=0.15,
            Relative=False,
        )
        mesh.write(stl_path)

        is_solid = bool(mesh.isSolid())
        non_manifold = bool(mesh.hasNonManifolds())
        facets = int(mesh.CountFacets)
        fits_180 = (dx <= 180.0) and (dy <= 180.0) and (dz <= 180.0)

        ok = valid and (solids == 1) and (vol > 0.0) and is_solid and (not non_manifold) and fits_180
        if not ok:
            all_ok = False

        results.append({
            "name": name,
            "valid": valid,
            "solids": solids,
            "volume_cm3": vol / 1000.0,
            "dx": dx,
            "dy": dy,
            "dz": dz,
            "facets": facets,
            "mesh_solid": is_solid,
            "non_manifold": non_manifold,
            "fits_180": fits_180,
            "ok": ok,
        })

    return all_ok, results


def _pcb_box(pcb_ox, pcb_oy, pcb_h, z_base, kx0, ky0, kx1, ky1, z_rel0, z_rel1):
    """Convert KiCad (top-left origin, Y-down) box to CAD solid."""
    x0 = pcb_ox + min(kx0, kx1)
    x1 = pcb_ox + max(kx0, kx1)
    y0 = pcb_oy + (pcb_h - max(ky0, ky1))
    y1 = pcb_oy + (pcb_h - min(ky0, ky1))
    z0 = z_base + z_rel0
    z1 = z_base + z_rel1
    return Part.makeBox(x1 - x0, y1 - y0, z1 - z0, FreeCAD_Vec(x0, y0, z0))


def FreeCAD_Vec(x, y, z):
    import FreeCAD
    return FreeCAD.Vector(x, y, z)


def build_wheel_node_keepouts(cfg):
    """Build conservative 3D keepout solids for Wheel_Sensor_Amplifier (66x50 mm)."""
    w = cfg["wheel_node"]
    tol = cfg["tolerances"]
    pcb_ox = w["wall_t"] + w["corridor_left"] + tol["pcb_xy"]
    pcb_oy = w["wall_t"] + w["pocket_depth"] + w["bay_bottom"] + tol["pcb_xy"]
    z_pcb_bot = w["floor_t"] + w["standoff_h"]
    z_pcb_top = z_pcb_bot + w["pcb_t"]
    ph = w["pcb_h"]

    keepouts = {
        "PCB_board": _pcb_box(pcb_ox, pcb_oy, ph, z_pcb_bot, 0.0, 0.0, w["pcb_w"], ph, 0.0, w["pcb_t"]),
        "B_Cu_SMD_zone": _pcb_box(pcb_ox, pcb_oy, ph, z_pcb_bot, 2.0, 2.0, 64.0, 48.0, -2.6, 0.0),
        "J1_PIEZO": _pcb_box(pcb_ox, pcb_oy, ph, z_pcb_top, 0.8, 20.0, 8.2, 31.2, 0.0, 11.2),
        "J2_CAN_12V": _pcb_box(pcb_ox, pcb_oy, ph, z_pcb_top, 42.5, 39.2, 63.7, 47.8, 0.0, 11.2),
        "J3_SHT40_protruding": _pcb_box(pcb_ox, pcb_oy, ph, z_pcb_top, 57.0, 16.5, 66.8, 29.0, 0.0, 6.8),
        "U2_ESP32_C3": _pcb_box(pcb_ox, pcb_oy, ph, z_pcb_top, 31.5, 9.5, 49.5, 31.0, 0.0, 15.0),
        "MOD1_Mini360": _pcb_box(pcb_ox, pcb_oy, ph, z_pcb_top, 27.0, 35.0, 42.5, 47.0, 0.0, 10.5),
        "MOD2_SN65HVD230": _pcb_box(pcb_ox, pcb_oy, ph, z_pcb_top, 40.0, 1.0, 56.8, 8.2, 0.0, 10.5),
        "U1_MCP6002": _pcb_box(pcb_ox, pcb_oy, ph, z_pcb_top, 16.0, 19.0, 26.5, 30.0, 0.0, 8.5),
        "C5_10uF": _pcb_box(pcb_ox, pcb_oy, ph, z_pcb_top, 17.5, 40.2, 24.0, 46.2, 0.0, 12.0),
    }
    return keepouts


def build_s3_master_keepouts(cfg):
    """Build conservative 3D keepout solids for S3_Master_Hub (71x96 mm)."""
    s = cfg["s3_master"]
    tol = cfg["tolerances"]
    pcb_ox = s["wall_t"] + s["corridor_left"] + tol["pcb_xy"]
    pcb_oy = s["wall_t"] + s["bottom_margin"] + tol["pcb_xy"]
    z_pcb_bot = s["floor_t"] + s["standoff_h"]
    z_pcb_top = z_pcb_bot + s["pcb_t"]
    ph = s["pcb_h"]

    keepouts = {
        "PCB_board": _pcb_box(pcb_ox, pcb_oy, ph, z_pcb_bot, 0.0, 0.0, s["pcb_w"], ph, 0.0, s["pcb_t"]),
        "B_Cu_SMD_zone": _pcb_box(pcb_ox, pcb_oy, ph, z_pcb_bot, 2.0, 2.0, 69.0, 94.0, -2.6, 0.0),
        "U1_ESP32_S3": _pcb_box(pcb_ox, pcb_oy, ph, z_pcb_top, 26.0, 24.0, 54.5, 93.2, 0.0, 16.0),
        "J1_CAN_12V": _pcb_box(pcb_ox, pcb_oy, ph, z_pcb_top, 45.0, 5.2, 66.2, 13.8, 0.0, 11.2),
        "J2A_J2B_J3_JST": _pcb_box(pcb_ox, pcb_oy, ph, z_pcb_top, -0.5, 43.2, 10.0, 84.3, 0.0, 7.2),
        "MOD1_MP1584EN": _pcb_box(pcb_ox, pcb_oy, ph, z_pcb_top, 3.8, 17.0, 21.0, 36.0, 0.0, 11.5),
        "MOD2_SN65HVD230": _pcb_box(pcb_ox, pcb_oy, ph, z_pcb_top, 22.8, 8.0, 39.2, 16.5, 0.0, 10.5),
        "JP1_120R": _pcb_box(pcb_ox, pcb_oy, ph, z_pcb_top, 40.5, 13.0, 43.6, 18.8, 0.0, 9.5),
        "C1_100uF": _pcb_box(pcb_ox, pcb_oy, ph, z_pcb_top, 13.0, 84.5, 19.0, 90.5, 0.0, 12.5),
        "C2_10uF": _pcb_box(pcb_ox, pcb_oy, ph, z_pcb_top, 19.0, 39.5, 25.0, 45.5, 0.0, 11.5),
    }
    return keepouts


def build_display_keepouts(cfg):
    """Build 3D keepout solids for the vertical 36.1x50.1mm 1.28in GC9A01 display."""
    d = cfg["display_gc9a01"]
    tol = cfg["tolerances"]
    pcb_xy = d.get("pcb_xy", tol["pcb_xy"])
    wt = d["wall_t"]
    ft = d["front_t"]
    w_out = d["pcb_w"] + 2.0 * pcb_xy + 2.0 * wt
    h_out = d["pcb_h"] + 2.0 * pcb_xy + 2.0 * wt
    cx, cy = w_out / 2.0, h_out / 2.0
    scr_cy = cy + d.get("screen_y_offset", 0.0)
    sd_cy = cy + d.get("sd_y_offset", 0.0)
    pcb_x0 = wt + pcb_xy
    pcb_y0 = wt + pcb_xy
    z_pcb_front = ft + 2.0
    z_pcb_back = z_pcb_front + d["pcb_t"]

    keepouts = {
        "PCB_board": Part.makeBox(d["pcb_w"], d["pcb_h"], d["pcb_t"], FreeCAD_Vec(pcb_x0, pcb_y0, z_pcb_front)),
        "LCD_glass": Part.makeCylinder(35.5 / 2.0, 2.6, FreeCAD_Vec(cx, scr_cy, z_pcb_front - 2.6)),
        "FPC_ribbon": Part.makeBox(14.0, 5.0, 2.2, FreeCAD_Vec(cx - 7.0, scr_cy - 19.8, z_pcb_front - 2.2)),
        "Header_8pin_TFT_Dupont": Part.makeBox(21.0, 3.2, 21.0, FreeCAD_Vec(cx - 10.5, pcb_y0 + d["pcb_h"] - 4.3, z_pcb_back)),
        "Header_5pin_TF_Dupont": Part.makeBox(13.5, 3.2, 21.0, FreeCAD_Vec(cx - 6.75, pcb_y0 + 2.5, z_pcb_back)),
        "MicroSD_cage_and_card": Part.makeBox(16.5, 14.0, 3.2, FreeCAD_Vec(pcb_x0 + d["pcb_w"] - 14.0, sd_cy - 7.0, z_pcb_back)),
    }
    return keepouts


def check_collisions(enclosure_parts, keepouts):
    """Return list of (part_name, comp_name, overlap_vol_mm3) for any overlap > 0.01."""
    overlaps = []
    for pname, pshape in enclosure_parts.items():
        for cname, cshape in keepouts.items():
            # Fast bounding-box precheck
            pbb = pshape.BoundBox
            cbb = cshape.BoundBox
            if (pbb.XMax < cbb.XMin or pbb.XMin > cbb.XMax or
                pbb.YMax < cbb.YMin or pbb.YMin > cbb.YMax or
                pbb.ZMax < cbb.ZMin or pbb.ZMin > cbb.ZMax):
                continue
            inter = pshape.common(cshape)
            vol = float(inter.Volume)
            if vol > 0.01:
                overlaps.append((pname, cname, vol))
    return overlaps


def _shape_to_tris(shape, deflection=0.22):
    mesh = MeshPart.meshFromShape(
        Shape=shape,
        LinearDeflection=deflection,
        AngularDeflection=0.35,
        Relative=False,
    )
    pts, facets = mesh.Topology
    arr = np.array([[pts[i][0], pts[i][1], pts[i][2]] for i in range(len(pts))], dtype=float)
    tris = arr[np.array(facets, dtype=int)]
    return tris


def _shade_tris(tris, base_rgb, light_dir=(0.45, -0.55, 0.70)):
    v0 = tris[:, 1] - tris[:, 0]
    v1 = tris[:, 2] - tris[:, 0]
    normals = np.cross(v0, v1)
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    normals = normals / norms
    l = np.array(light_dir, dtype=float)
    l = l / np.linalg.norm(l)
    dot = np.clip(np.abs(np.dot(normals, l)), 0.15, 1.0)
    intensity = 0.35 + 0.65 * dot
    colors = np.zeros((len(tris), 4), dtype=float)
    colors[:, 0] = np.clip(base_rgb[0] * intensity, 0, 1)
    colors[:, 1] = np.clip(base_rgb[1] * intensity, 0, 1)
    colors[:, 2] = np.clip(base_rgb[2] * intensity, 0, 1)
    colors[:, 3] = base_rgb[3] if len(base_rgb) > 3 else 1.0
    return colors


def _plot_shapes_on_ax(ax, shape_color_pairs, elev=32, azim=-55, title="", deflection=0.22):
    all_pts = []
    for shape, rgba in shape_color_pairs:
        tris = _shape_to_tris(shape, deflection=deflection)
        if len(tris) == 0:
            continue
        colors = _shade_tris(tris, rgba)
        poly = Poly3DCollection(tris, facecolors=colors, edgecolors=(0, 0, 0, 0.04), linewidths=0.15)
        ax.add_collection3d(poly)
        all_pts.append(tris.reshape(-1, 3))

    if all_pts:
        pts = np.vstack(all_pts)
        xmin, ymin, zmin = pts.min(axis=0)
        xmax, ymax, zmax = pts.max(axis=0)
        cx, cy, cz = (xmin + xmax) / 2, (ymin + ymax) / 2, (zmin + zmax) / 2
        span = max(xmax - xmin, ymax - ymin, zmax - zmin) * 0.56
        ax.set_xlim(cx - span, cx + span)
        ax.set_ylim(cy - span, cy + span)
        ax.set_zlim(cz - span, cz + span)
        try:
            ax.set_box_aspect((1, 1, 1))
        except Exception:
            pass

    ax.view_init(elev=elev, azim=azim)
    ax.set_xlabel("X (mm)", fontsize=8)
    ax.set_ylabel("Y (mm)", fontsize=8)
    ax.set_zlabel("Z (mm)", fontsize=8)
    ax.tick_params(labelsize=7)
    ax.set_title(title, fontsize=10, fontweight="bold")


def render_preview_quad(out_png, suptitle, panels):
    """Render a 1x3 or 2x2 preview figure to PNG."""
    n = len(panels)
    fig = plt.figure(figsize=(5.5 * n, 5.4), dpi=150)
    for idx, (title, elev, azim, pairs) in enumerate(panels, start=1):
        ax = fig.add_subplot(1, n, idx, projection="3d")
        _plot_shapes_on_ax(ax, pairs, elev=elev, azim=azim, title=title)
    fig.suptitle(suptitle, fontsize=12, fontweight="bold", y=0.98)
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    fig.savefig(out_png, dpi=150)
    plt.close(fig)
