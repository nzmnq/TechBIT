#!/usr/bin/env python3
"""
Картинки корпусу v1.1 у hardware/v1.1/enclosure/renders: переріз шва з підписами й три рендери. Модель береться з axle_box.FCStd.

  /Applications/FreeCAD.app/Contents/Resources/bin/python hardware/v1.1/scripts/render_axle_enclosure.py

Аргумент section або render робить лише переріз чи лише рендери.
Скрипт запускає сам себе ще раз у Blender: геометрію готує FreeCAD, рендер робить Blender.
"""
import math
import os
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.normpath(os.path.join(HERE, "..", "enclosure", "renders"))
BLENDER = os.environ.get("BLENDER", "/opt/homebrew/bin/blender")

COL = {
    "base": (0.16, 0.36, 0.58), "lid": (0.62, 0.70, 0.78), "silicone": (0.93, 0.93, 0.90), "glue": (0.95, 0.66, 0.16),
    "pcb": (0.10, 0.36, 0.20), "parts": (0.25, 0.62, 0.38), "modules": (0.20, 0.24, 0.42), "cables": (0.12, 0.12, 0.13)}


def section(p, solids, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import Part
    from FreeCAD import Vector as V
    from matplotlib.patches import PathPatch
    from matplotlib.path import Path

    x0 = 29.58          # вісь верхнього кабелю шини

    def draw(ax):
        for name, s in solids.items():
            wires = [w for so in s.Solids for w in so.slice(V(1, 0, 0), x0 + 0.013)]
            if not wires:
                continue
            for f in Part.makeFace(wires, "Part::FaceMakerBullseye").Faces:
                v, c = [], []
                for w in f.Wires:
                    pts = [(q.y, q.z) for q in w.discretize(Deflection=0.02)]
                    v += pts + [pts[0]]; c += [Path.MOVETO] + [Path.LINETO] * (len(pts) - 1) + [Path.CLOSEPOLY]
                ax.add_patch(PathPatch(Path(v, c), fc=COL[name], ec="#222", lw=0.6))
        ax.set_aspect("equal"); ax.axis("off")

    ye, zr = p.pcb_h + p.oy, p.z_rim
    fig, (a, b) = plt.subplots(1, 2, figsize=(15, 6.6), dpi=110, gridspec_kw={"width_ratios": [1.75, 1]})
    draw(a); a.set_xlim(38, 94); a.set_ylim(-3.5, 38)
    draw(b); b.set_xlim(ye - 9, ye + 3); b.set_ylim(zr - 6.5, zr + 5.5)

    def note(ax, txt, xy, at, ha="center"):
        ax.annotate(txt, xy, at, ha=ha, va="center", fontsize=11, arrowprops=dict(arrowstyle="-", color="#b00020", lw=1.1),
                    bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="#b00020", lw=0.8))

    zc = p.z_cable
    note(a, "кришка", (55, p.z_ceil + 1.5), (55, 36))
    note(a, "силікон у канавці", (ye - 3.2, p.z_rim - 2.8), (87, 30.5))
    note(a, "силікон зовні", (ye + 12.5, zc + 4.6), (89, 25))
    note(a, "термоклей", (ye + 4, zc - 4), (72, -1.8))
    note(a, "кабель", (ye + 17, zc), (91, 5))
    note(a, "плата", (47, p.z_pcb + 0.8), (43, 2.6))
    note(a, "клемник J3", (50, 17), (43, 26))
    a.set_title("Переріз через верхній кабель шини", fontsize=13)
    yc = ye - p.rim_c
    note(b, "гребінь кришки", (yc, zr - 0.6), (ye - 6.6, zr + 4.6))
    note(b, "вільне місце:\nсюди розходиться силікон", (yc + 1.35, zr - 0.7), (ye + 0.2, zr + 4.6))
    note(b, f"силікон {p.sil_h:.1f} мм,\nстиснутий на {p.squeeze:.2f} мм".replace(".", ","), (yc - 1.2, zr - 3), (ye - 6.4, zr - 5.4))
    note(b, "дно", (ye - 0.6, zr - 5), (ye + 1.8, zr - 5.4))
    b.set_title("Шов кришки", fontsize=13)
    fig.subplots_adjust(left=0.01, right=0.99, top=0.93, bottom=0.01, wspace=0.03); fig.savefig(path); plt.close(fig)


def prepare(what):
    sys.path.insert(0, HERE)
    import gen_axle_enclosure as g
    import Part
    os.makedirs(OUT, exist_ok=True)
    doc = g.App.openDocument(g.FCSTD); p = g.read_params(doc)
    base, lid, ring, plugs, glue, cables, board = (g.shape_of(doc, n) for n in ("Base", "Lid", "SilRing", "SilGlands", "Glue", "Cables", "Board"))
    pcb = max(board.Solids, key=lambda s: s.BoundBox.XLength * s.BoundBox.YLength)

    def k(x0, y0, x1, y1, z0, z1):          # координати KiCad, висота над платою
        return Part.makeBox(x1 - x0, y1 - y0, z1 - z0, g.V(x0, p.pcb_h - y1, p.z_top + z0))

    def cap(x, y):
        return Part.makeCylinder(4, 10.4, g.V(x, y, p.z_top + 6.6))
    solids = {
        "base": base, "lid": lid, "silicone": Part.makeCompound([ring, plugs]), "glue": glue,
        "pcb": pcb, "parts": Part.makeCompound([s for s in board.Solids if not s.isSame(pcb)]),
        "modules": Part.makeCompound([                  # спрощені LM2596, ESP32-C3 і модуль CAN
            k(0.75, 10.75, 49.25, 33.75, 5, 6.6), k(14, 14, 26, 26, 6.6, 13), cap(8, 30), cap(42, 30),
            k(0.6, 34, 23.2, 52, 11, 12.2), k(-0.8, 38.5, 6.5, 47.5, 12.2, 15.4),
            k(1.8, 34.2, 22, 36.5, 0, 11), k(1.8, 49.4, 22, 51.8, 0, 11), k(23.2, 34.3, 38.8, 42.3, 9, 10.2)]),
        "cables": cables}
    if what != "render":
        section(p, {**{n: solids[n] for n in ("base", "lid", "pcb", "parts", "glue", "cables")},
                    "silicone": Part.makeCompound([ring.cut(lid), plugs])}, os.path.join(OUT, "seal_section.png"))
    if what == "section":
        return
    with tempfile.TemporaryDirectory() as d:
        for n, s in solids.items():
            g.mesh(s).write(os.path.join(d, n + ".stl"))
        g.mesh(ring).write(os.path.join(d, "ring.stl"))
        subprocess.run([BLENDER, "-b", "-P", os.path.abspath(__file__), "--", d], check=True, stdout=subprocess.DEVNULL)
    print("Готово:", os.path.relpath(OUT))


def blender(src):
    import bpy
    from mathutils import Vector
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    try:
        pr = bpy.context.preferences.addons["cycles"].preferences
        pr.compute_device_type = "METAL"; pr.get_devices()
        for dev in pr.devices:
            dev.use = dev.type == "METAL"
        sc.cycles.device = "GPU"
    except Exception:
        pass
    sc.cycles.samples, sc.cycles.use_denoising = 24, True
    sc.render.resolution_x, sc.render.resolution_y = 1200, 880
    sc.render.image_settings.file_format, sc.render.image_settings.quality = "JPEG", 90
    sc.view_settings.view_transform = "Standard"
    sc.world = bpy.data.worlds.new("w"); sc.world.use_nodes = True
    sc.world.node_tree.nodes["Background"].inputs[0].default_value = (0.86, 0.89, 0.93, 1)
    sc.world.node_tree.nodes["Background"].inputs[1].default_value = 0.6
    ob = {}
    for n in list(COL) + ["ring"]:
        bpy.ops.wm.stl_import(filepath=os.path.join(src, n + ".stl"))
        o = bpy.context.selected_objects[0]; o.name = n; ob[n] = o
        m = bpy.data.materials.new(n); m.use_nodes = True
        p = m.node_tree.nodes["Principled BSDF"]
        p.inputs["Base Color"].default_value = (*[c ** 2.2 for c in COL.get(n, COL["silicone"])], 1)
        p.inputs["Roughness"].default_value = 0.45
        o.data.materials.clear(); o.data.materials.append(m)
        o.select_set(True); bpy.context.view_layer.objects.active = o
        bpy.ops.object.shade_auto_smooth(angle=math.radians(30))
    ob["ring"].hide_render = True
    for loc, e in (((-120, -160, 260), 0.85e6), ((220, 40, 200), 0.35e6)):
        li = bpy.data.lights.new("l", "AREA"); li.energy, li.size = e, 160
        o = bpy.data.objects.new("l", li); o.location = loc; sc.collection.objects.link(o)
        o.rotation_euler = (Vector((25, 26, 10)) - o.location).to_track_quat("-Z", "Y").to_euler()
    cam = bpy.data.objects.new("c", bpy.data.cameras.new("c")); sc.collection.objects.link(cam); sc.camera = cam
    cam.data.type = "ORTHO"; cam.data.clip_end = 2000

    def shot(name, d, target, scale):
        t = Vector(target); cam.location = t + Vector(d).normalized() * 500
        cam.rotation_euler = (t - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.ortho_scale = scale; sc.render.filepath = os.path.join(OUT, name); bpy.ops.render.render(write_still=True)

    shot("closed.jpg", (-0.55, -0.9, 0.95), (25, 26, 12), 205)
    ob["lid"].hide_render = True
    shot("open.jpg", (-0.35, -0.7, 1.25), (25, 26, 8), 200)
    for n in ("silicone", "glue", "cables"):
        ob[n].hide_render = True
    ob["ring"].hide_render = False
    ob["ring"].location.z, ob["lid"].location.z = 18, 72
    for n in ("pcb", "parts", "modules"):
        ob[n].location.z = 36
    ob["lid"].hide_render = False
    shot("exploded.jpg", (-0.6, -1, 0.62), (25, 26, 48), 215)


if __name__ == "__main__":
    if "--" in sys.argv:
        blender(sys.argv[sys.argv.index("--") + 1])
    else:
        prepare(sys.argv[1] if len(sys.argv) > 1 else "all")
