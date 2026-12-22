"""Turns the Blender truck into the light model the page draws (web/truck.bin).

    blender -b renders/truck_xray/truck_xray.blend -P tools/device_sim/model/export_truck.py

The .blend is not in git (renders/ stays local), so run this only after the truck itself changes.
File: u32 header length, JSON header, then for each part its vertices and u16 indices, then the ground shadows.
A vertex is 12 bytes: int16 xyz (1/1800 m), u8 material, u8 open sky, int8 normal xyz, pad.
"""
from collections import defaultdict
import json
import math
from pathlib import Path
import random
import struct
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

OUT = Path(__file__).resolve().parents[1] / "web" / "truck.bin"
random.seed(1)
F, D, T = 1.40, 5.20, (11.00, 12.31, 13.62)  # axles, from build_truck.py
RT, RR = .507, .536
SCALE = 1800.0  # int16 reaches 18.2 m, the trailer ends at 16.7

# name: linear colour, metal, roughness, glow
SOLID = {
    "Frame paint": ((.075, .083, .092), .25, .5, 0), "Galvanised steel": ((.42, .44, .46), .75, .45, 0), "Cast iron": ((.10, .095, .09), .5, .62, 0),
    "Axle paint": ((.13, .14, .15), .3, .5, 0), "Machined steel": ((.54, .54, .53), 1, .33, 0), "Stainless sheet": ((.58, .58, .57), 1, .36, 0),
    "Brake disc": ((.56, .54, .52), 1, .28, 0), "Rusty hat": ((.16, .08, .045), .3, .8, 0), "Aluminium": ((.70, .71, .72), 1, .32, 0),
    "Forged rim": ((.72, .73, .74), 1, .28, 0), "Engine block": ((.14, .175, .175), .4, .5, 0), "Cast aluminium": ((.42, .42, .41), .9, .48, 0),
    "Exhaust steel": ((.29, .22, .165), .9, .45, 0), "Tyre rubber": ((.024, .024, .025), 0, .8, 0), "Air bag rubber": ((.028, .028, .03), 0, .6, 0),
    "Black plastic": ((.030, .031, .033), 0, .5, 0), "Air tank paint": ((.10, .11, .12), .2, .36, 0), "Greasy steel": ((.13, .12, .105), .8, .33, 0),
    "Spring steel": ((.11, .11, .113), .6, .46, 0), "Red hose": ((.55, .03, .022), 0, .4, 0), "Yellow hose": ((.70, .42, .02), 0, .4, 0),
    "Black hose": ((.022, .022, .024), 0, .45, 0), "Amber lens": ((.95, .30, .02), 0, .35, .25), "Red lens": ((.75, .015, .012), 0, .35, .35),
    "Sensor orange": ((1, .33, 0), 0, .35, .6), "Module blue": ((0, .13, .85), 0, .35, .35), "Cab device green": ((0, .5, .16), 0, .35, .5),
    "Sensor cable": ((1, .32, 0), 0, .4, .45), "Antenna cable": ((0, .28, 1), 0, .4, .4), "Sensor steel": ((.70, .70, .70), 1, .25, 0),
    "AdBlue blue": ((.02, .12, .40), 0, .4, 0), "Plate": ((.75, .75, .72), 0, .5, 0),
}
# name: linear colour, opacity seen face-on, opacity at a grazing angle, power of the falloff, back faces
GHOST = {
    "Body, see-through paint": ((.26, .47, .68), .045, .80, 2.3, .30), "Trailer wall, see-through": ((.34, .53, .72), .035, .50, 2.6, .8),
    "Window glass": ((.05, .10, .15), .20, .70, 1.8, .4), "Cab interior, see-through": ((.30, .36, .42), .10, .42, 1.6, .45),
    "Body trim, see-through": ((.12, .15, .18), .20, .66, 1.8, .45), "Body frame, see-through aluminium": ((.46, .60, .74), .50, .95, 1.6, .45),
    "Panel seam": ((.13, .25, .37), .60, .90, 1.5, .45), "Lamp glass": ((.85, .92, 1.0), .30, .85, 1.6, .45),
}
MATS = [*SOLID, *GHOST]

OB = bpy.data.objects
inv = OB["TRUCK"].matrix_world.inverted()


def fit_lift_axle() -> None:
    """Trailer axle 1 lifts and has no sensors, but the .blend was drawn with sensors on axles 1 and 3 and the
    module between them. Move the front pair to axle 2 and the module between axles 2 and 3, cables included."""
    step, shift = T[1] - T[0], 1.10  # the module goes two gaps between the trailer cross members to the rear
    a, b = 11.82, 12.03  # where the cables enter the module: front side, rear side
    knots = {"Cable 1": ([0, T[0], a], [step, T[1], a + shift]), "Cable 2": ([b, T[2], 99], [b + shift, T[2], 99]),
             "Antenna": ([0, 9, a], [0, 9, a + shift])}
    for o in bpy.context.scene.objects:
        col, m = o.users_collection[0].name, inv @ o.matrix_world
        x = (m @ (sum((Vector(c) for c in o.bound_box), Vector()) / 8)).x
        if col == "Sensors" and abs(x - T[0]) < .3:
            o.matrix_world = inv.inverted() @ Matrix.Translation((step, 0, 0)) @ m
        elif col == "Modules" and abs(x - (a + b) / 2) < .2:
            o.matrix_world = inv.inverted() @ Matrix.Translation((shift, 0, 0)) @ m
        elif col == "Cables" and "trailer" in o.name:  # stretched along the truck, both ends stay plugged in
            for q in (q for s in o.data.splines for q in s.points):
                v = m @ q.co.xyz
                v.x = np.interp(v.x, *knots[o.name[:7]])
                q.co.xyz = m.inverted() @ v
    bpy.context.view_layer.update()


if abs((inv @ OB["Sensor 1L trailer"].matrix_world @ Vector(OB["Sensor 1L trailer"].bound_box[0])).x - T[0]) < .3:
    fit_lift_axle()


def lighten(o) -> None:
    """Fewer facets where nobody can see them at this size."""
    if o.type == "CURVE":
        thin = o.name.startswith("Coiled")
        o.data.bevel_resolution = 0 if thin else 1
        o.data.resolution_u = 1 if thin else max(2, o.data.resolution_u // 3)
    for m in o.modifiers:
        if m.type == "BEVEL":
            m.segments = 1


def triangles(o, ratio=1.0):
    """World triangles of one object as (positions, corner normals, materials), all in truck space."""
    extra = None
    if ratio < 1:
        extra = o.modifiers.new("Less", "DECIMATE")
        extra.ratio = ratio
        bpy.context.view_layer.update()
    e = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = e.to_mesh()
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    m = inv @ o.matrix_world
    nm = m.to_3x3().inverted().transposed()
    co = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get("co", co)
    co = np.c_[co.reshape(-1, 3), np.ones(len(me.vertices))] @ np.array(m.transposed())
    cn = np.empty(len(me.loops) * 3, np.float32); me.corner_normals.foreach_get("vector", cn)
    cn = cn.reshape(-1, 3) @ np.array(nm.transposed())
    lt = np.empty(n * 3, np.int32); me.loop_triangles.foreach_get("loops", lt)
    vt = np.empty(n * 3, np.int32); me.loop_triangles.foreach_get("vertices", vt)
    mt = np.empty(n, np.int32); me.loop_triangles.foreach_get("material_index", mt)
    slots = [s.material.name.split(".")[0] if s.material else "Machined steel" for s in o.material_slots] or ["Machined steel"]
    mats = np.array([MATS.index(slots[min(i, len(slots) - 1)]) for i in mt], np.int32)
    p, q = co[vt][:, :3], cn[lt]
    e.to_mesh_clear()
    if extra:
        o.modifiers.remove(extra)
    return p, q / np.maximum(1e-9, np.linalg.norm(q, axis=1, keepdims=True)), mats


def split_long(p, q, m, limit=1.1):
    """Cuts long triangles so that shading baked into vertices has somewhere to live."""
    for _ in range(5):
        a = p.reshape(-1, 3, 3)
        e = np.linalg.norm(a - np.roll(a, -1, 1), axis=2)
        k = e.argmax(1)
        long = e[np.arange(len(e)), k] > limit
        if not long.any():
            break
        P, Q = a, q.reshape(-1, 3, 3)
        i = np.nonzero(long)[0]
        r = k[i]
        A, B, C = P[i, r], P[i, (r + 1) % 3], P[i, (r + 2) % 3]
        a1, b1, c1 = Q[i, r], Q[i, (r + 1) % 3], Q[i, (r + 2) % 3]
        M, m1 = (A + B) / 2, (a1 + b1) / 2
        m1 /= np.maximum(1e-9, np.linalg.norm(m1, axis=1, keepdims=True))
        keep = ~long
        p = np.concatenate([P[keep], np.stack([A, M, C], 1), np.stack([M, B, C], 1)]).reshape(-1, 3)
        q = np.concatenate([Q[keep], np.stack([a1, m1, c1], 1), np.stack([m1, b1, c1], 1)]).reshape(-1, 3)
        m = np.concatenate([m[keep], m[i], m[i]])
    return p, q, m


# ---- Wheels: one mesh per kind, drawn many times ------------------------------------------------------
def tyre(R, w, lug_every, segs):
    """Rubber ring around Y with four grooves and cut shoulders."""
    r0 = .292
    side = [(-.36, r0), (-.385, r0 + .022), (-.455, r0 + .075), (-.5, (r0 + R) / 2), (-.49, R - .065), (-.462, R - .028), (-.435, R - .012)]
    prof = [(y * w, r, 0) for y, r in side]
    for g in (-.265, -.09, .09, .265):
        prof += [((g - .022) * w, R, 0), ((g - .014) * w, R - .016, 1), ((g + .014) * w, R - .016, 1), ((g + .022) * w, R, 0)]
    prof += [(-y * w, r, 0) for y, r in reversed(side)]
    ring = []
    for i in range(segs):
        t = 2 * math.pi * i / segs
        cut = .013 if i % lug_every == 0 else 0
        ring.append([(((r - (cut if abs(y) > .29 * w and r > R - .05 else 0)) * math.cos(t)), y, (r - (cut if abs(y) > .29 * w and r > R - .05 else 0)) * math.sin(t)) for y, r, _ in prof])
    v = np.array(ring)
    p, m = [], []
    for i in range(segs):
        a, b = v[i], v[(i + 1) % segs]
        for k in range(len(prof) - 1):
            p += [a[k], b[k], b[k + 1], a[k], b[k + 1], a[k + 1]]
    p = np.array(p)
    # smooth around, flat across: the normal of each profile segment turned to the angle of the vertex
    tri = p.reshape(-1, 3, 3)
    fn = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    fn /= np.maximum(1e-9, np.linalg.norm(fn, axis=1, keepdims=True))
    c = tri.mean(1)
    out = np.where((fn * c)[:, [0, 2]].sum(1) + fn[:, 1] * c[:, 1] * .5 < 0, -1, 1)
    fn *= out[:, None]
    q = np.repeat(fn, 3, 0)
    return p, q, np.full(len(p) // 3, MATS.index("Tyre rubber"))


def local(o, ratio):
    """An object in its own space."""
    p, q, m = triangles(o, ratio)
    b = np.array((inv @ o.matrix_world).inverted().transposed())
    r = np.array((inv @ o.matrix_world).to_3x3())
    return (np.c_[p, np.ones(len(p))] @ b)[:, :3], q @ r, m


def rings(rows, mat, segs=48):
    """Flat metal ring from (radius, y) outline, closed."""
    p, q = [], []
    for (r0, y0), (r1, y1) in zip(rows, rows[1:] + rows[:1]):
        n = Vector((y1 - y0, r0 - r1)).normalized() if (r0, y0) != (r1, y1) else Vector((1, 0))
        for i in range(segs):
            a, b = 2 * math.pi * i / segs, 2 * math.pi * (i + 1) / segs
            P = lambda r, y, t: (r * math.cos(t), y, r * math.sin(t))
            N = lambda t: (n[0] * math.cos(t), n[1], n[0] * math.sin(t))
            p += [P(r0, y0, a), P(r0, y0, b), P(r1, y1, b), P(r0, y0, a), P(r1, y1, b), P(r1, y1, a)]
            q += [N(a), N(b), N(b), N(a), N(b), N(a)]
    return np.array(p), np.array(q), np.full(len(p) // 3, MATS.index(mat))


kinds = {
    "tyreS": tyre(RT, .300, 3, 84), "tyreD": tyre(RT, .270, 3, 72), "tyreT": tyre(RR, .385, 3, 84),
    "rimF": local(OB["Rim front L"], .45), "rimO": local(OB["Rim drive out L"], .45), "rimI": local(OB["Rim drive in L"], .25), "rimT": local(OB["Rim trailer 1L"], .45),
    "disc": rings([(.118, -.046), (.2175, -.046), (.2175, .002), (.120, .002)], "Brake disc"),
}
stations = []  # wheel index, kind, x, y, z
for w, (x, z) in enumerate([(F, RT), (D, RT), (T[0], RR), (T[1], RR), (T[2], RR)]):
    for s in (-1, 1):
        i = w * 2 + (s > 0)
        if w == 0:
            parts = [("tyreS", 1.09), ("rimF", 1.09), ("disc", .94 - .045)]
        elif w == 1:
            parts = [("tyreD", .775), ("rimI", .775), ("tyreD", 1.095), ("rimO", 1.095), ("disc", .64 - .045)]
        else:
            parts = [("tyreT", 1.045), ("rimT", 1.045), ("disc", .852 - .045)]
        stations += [[i, k, x, round(s * y, 4), z, s] for k, y in parts]

# ---- Everything else, joined by what it belongs to -----------------------------------------------------
parts = defaultdict(list)
for o in list(bpy.context.scene.objects):
    if o.type not in ("MESH", "CURVE") or o.hide_render:
        continue
    col, name = o.users_collection[0].name, o.name
    if col in ("Wheels", "Markers") or name.startswith(("Disc front", "Disc drive", "Disc trailer", "Disc b ", "Disc vanes")):
        continue
    d = max(o.dimensions)
    if name.startswith("bolt") or d < .05 and col.endswith("chassis"):
        continue
    lighten(o)
    if name.startswith("Spare"):
        continue
    parts[(col, name)].append(o)
bpy.context.view_layer.update()

spare = {}
sp = inv @ OB["Spare tyre"].matrix_world
for k, (p, q, m) in {"t": kinds["tyreT"], "r": kinds["rimT"]}.items():
    r = np.array(sp.to_3x3().normalized())
    spare[k] = (p @ r.T + np.array(sp.translation), q @ r.T, m)

groups = defaultdict(list)
for (col, name), obs in parts.items():
    for o in obs:
        e = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
        n = len(e.data.polygons) * 2 if o.type == "MESH" else 0
        got = triangles(o, (.2 if n > 2000 else .4 if n > 380 else 1.0) if "see-through" not in col else 1.0)
        x = got[0][:, 0].mean()
        ghost = got[2] >= len(SOLID)
        if ghost.any():
            assert ghost.all() or col.startswith("Body"), name
        tractor = name.endswith("tractor") or col == "Tractor chassis" or (col != "Trailer chassis" and not name.endswith("trailer") and x < 3.04 or name.startswith("Tractor module"))
        if col == "Modules" and not tractor:
            tractor = x < 6
        if col == "Cables" and "cable trailer" in name:
            tractor = False
        side = "tractor" if tractor else "trailer"
        keep = np.repeat(ghost, 3)
        for sel, kind in ((ghost, "glass"), (~ghost, "solid")):
            if sel.any():
                rep = np.repeat(sel, 3)
                groups[f"{side}-{kind}"].append((got[0][rep], got[1][rep], got[2][sel]))
groups["trailer-solid"] += list(spare.values())

if "--sizes" in sys.argv:
    size = defaultdict(lambda: [0, 0])
    for (col, name), obs in parts.items():
        size[name.split(".")[0].rstrip("0123456789 -")][0] += 1
        size[name.split(".")[0].rstrip("0123456789 -")][1] += sum(len(triangles(o)[2]) for o in obs)
    for k, v in sorted(size.items(), key=lambda x: -x[1][1])[:45]:
        print(k, *v)
    sys.exit()

meshes = {}
for k, items in groups.items():
    p, q, m = (np.concatenate([i[j] for i in items]) for j in range(3))
    meshes[k] = split_long(p, q, m) if k.endswith("solid") else (p, q, m)
meshes.update(kinds)

# ---- Occlusion: how much open sky each vertex sees within half a metre ----------------------------------
solid = [meshes["tractor-solid"][0], meshes["trailer-solid"][0]]
for i, k, x, y, z, s in stations:
    solid.append(kinds[k][0] * (1 if s > 0 else -1, 1 if s > 0 else -1, 1) + np.array([x, y, z]))
allp = np.concatenate(solid)
tree = BVHTree.FromPolygons([tuple(v) for v in allp], [(i, i + 1, i + 2) for i in range(0, len(allp), 3)])
own = {k: BVHTree.FromPolygons([tuple(v) for v in m[0]], [(i, i + 1, i + 2) for i in range(0, len(m[0]), 3)]) for k, m in kinds.items()}
G = (math.sqrt(5) - 1) / 2
RAYS = [Vector((math.sqrt(1 - z * z) * math.cos(2 * math.pi * G * i), math.sqrt(1 - z * z) * math.sin(2 * math.pi * G * i), z))
        for i in range(26) for z in [1 - (i + .5) / 26]]


def occlusion(t, p, n, reach):
    n = Vector(n)
    turn = Vector((0, 0, 1)).rotation_difference(n)
    o = Vector(p) + n * .004
    miss = weight = 0.0
    for r in RAYS:
        d = turn @ r
        hit = t.ray_cast(o, d, reach)
        weight += r.z
        miss += r.z * (1 if hit[0] is None else min(1, (hit[3] / reach) ** 1.0) * .8)
    return miss / weight


blob, head = bytearray(), {"scale": SCALE, "mats": [[*map(float, c), *map(float, r)] for c, *r in [*SOLID.values(), *GHOST.values()]], "solids": len(SOLID),
                           "parts": {}, "stations": stations}
for k, (p, q, m) in meshes.items():
    pi = np.round(p * SCALE).astype(np.int16)
    qi = np.round(q * 127).astype(np.int8)
    key = np.c_[pi, qi, np.repeat(m, 3)].astype(np.int32)
    uniq, idx = np.unique(key, axis=0, return_inverse=True)
    idx = idx.reshape(-1, 3)
    good = (idx[:, 0] != idx[:, 1]) & (idx[:, 1] != idx[:, 2]) & (idx[:, 0] != idx[:, 2])
    idx = idx[good]
    ao = np.full(len(uniq), 255, np.uint8)
    if not k.endswith("glass"):
        t, reach = (own[k], .25) if k in own else (tree, .6)
        ao = np.array([round(255 * occlusion(t, v[:3] / SCALE, v[3:6] / 127.0, reach)) for v in uniq], np.uint8)
    rec = np.zeros(len(uniq), dtype=[("p", "<i2", 3), ("m", "u1", 2), ("n", "i1", 4)])
    rec["p"] = uniq[:, :3]
    rec["n"][:, :3] = uniq[:, 3:6]
    rec["m"][:, 0] = uniq[:, 6]
    rec["m"][:, 1] = ao
    head["parts"][k] = {"v": len(uniq), "i": int(idx.size), "at": len(blob)}
    assert len(uniq) < 65536, k
    blob += rec.tobytes() + idx.astype("<u2").tobytes()
    blob += bytes(-len(blob) % 4)
    print(f"{k}: {len(uniq)} vertices, {len(idx)} triangles")

# ---- Soft shadow on the ground --------------------------------------------------------------------------
W, H, x0, x1, y0, y1 = 176, 48, -2.0, 18.6, -2.8, 2.8
sky = [Vector((math.sqrt(1 - z * z) * math.cos(2 * math.pi * G * i), math.sqrt(1 - z * z) * math.sin(2 * math.pi * G * i), z)) for i in range(48) for z in [1 - (i + .5) / 48 * .9]]
img = {}
for part in ("tractor", "trailer"):
    pts = [meshes[f"{part}-solid"][0]] + [kinds[k][0] * (s, s, 1) + np.array([x, y, z]) for i, k, x, y, z, s in stations if (i < 4) == (part == "tractor")]
    a = np.concatenate(pts)
    t = BVHTree.FromPolygons([tuple(v) for v in a], [(i, i + 1, i + 2) for i in range(0, len(a), 3)])
    g = np.zeros((H, W), np.uint8)
    for j in range(H):
        for i in range(W):
            o = Vector((x0 + (x1 - x0) * (i + .5) / W, y0 + (y1 - y0) * (j + .5) / H, .002))
            s = sum(r.z for r in sky if t.ray_cast(o, r, 2.2)[0] is not None) / sum(r.z for r in sky)
            g[j, i] = min(255, round(255 * s))
    head["parts"][f"{part}-shadow"] = {"at": len(blob)}
    blob += g.tobytes()
head["shadow"] = [W, H, x0, x1, y0, y1]
h = json.dumps(head, separators=(",", ":")).encode()
h += b" " * (-(len(h) + 4) % 4)
OUT.write_bytes(struct.pack("<I", len(h)) + h + blob)
print(OUT, OUT.stat().st_size // 1024, "KB")
