#!/usr/bin/env python3
"""Render 4 technical inspection PNGs of the 3-wall main_module_v2 enclosure.

Reads assembly meshes from gitignored renders/main_module_enclosure/_asm_meshes/
and writes PNGs into gitignored renders/main_module_enclosure/.

Usage:
    /opt/homebrew/bin/blender -b -P hardware/v2/cad/main_module_enclosure/render_preview.py
"""
import math
import os
import bpy
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
ASM_DIR = os.path.join(REPO, "renders", "main_module_enclosure", "_asm_meshes")
OUT_DIR = os.path.join(REPO, "renders", "main_module_enclosure")
BOARD_BLEND = os.path.join(REPO, "renders", "truck_xray", "assets", "main_module_v2_board.blend")
MM = 0.001

os.makedirs(OUT_DIR, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene


def setup_cycles():
    sc.render.engine = "CYCLES"
    try:
        pr = bpy.context.preferences.addons["cycles"].preferences
        pr.compute_device_type = "METAL"
        pr.get_devices()
        mdevs = [d for d in pr.devices if d.type == "METAL"]
        for d in pr.devices:
            d.use = d.type == "METAL"
        sc.cycles.device = "GPU" if mdevs else "CPU"
    except Exception:
        sc.cycles.device = "CPU"
    sc.cycles.samples = 48
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 6
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"


def make_mat(name, color, rough=0.38, metal=0.0):
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    return m


M_BASE = make_mat("PETG_Base", (0.09, 0.10, 0.12), rough=0.38)
M_LID = make_mat("PETG_Lid", (0.20, 0.22, 0.25), rough=0.35)
M_FLANGE = make_mat("PETG_Flange", (0.13, 0.15, 0.18), rough=0.36)
M_TPU = make_mat("TPU_95A_Orange", (0.90, 0.22, 0.02), rough=0.45)


def import_stl_part(fname, mat, loc=(0, 0, 0)):
    path = os.path.join(ASM_DIR, fname)
    bpy.ops.wm.stl_import(filepath=path, global_scale=MM)
    ob = bpy.context.active_object
    ob.data.materials.clear()
    ob.data.materials.append(mat)
    ob.location = Vector(loc)
    return ob


def load_board():
    with bpy.data.libraries.load(BOARD_BLEND) as (src, dst):
        dst.meshes = list(src.meshes)
    ob = bpy.data.objects.new("Ref_PCB", dst.meshes[0])
    sc.collection.objects.link(ob)
    ob.rotation_euler = (0.0, 0.0, math.pi)
    ob.location = Vector((0.0, 0.0, 9.5 * MM))
    return ob


def setup_world_and_lights():
    w = bpy.data.worlds.new("Studio")
    sc.world = w
    nt = w.node_tree
    bg = nt.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.92, 0.93, 0.95, 1.0)
    bg.inputs["Strength"].default_value = 0.85

    def add_sun(name, rot_deg, energy):
        ld = bpy.data.lights.new(name, "SUN")
        ld.energy = energy
        ld.angle = math.radians(12.0)
        lo = bpy.data.objects.new(name, ld)
        lo.rotation_euler = tuple(math.radians(a) for a in rot_deg)
        sc.collection.objects.link(lo)

    add_sun("Key", (48, 12, -35), 2.8)
    add_sun("Fill", (65, -20, 145), 1.4)
    add_sun("Rim", (-35, 15, 110), 1.0)


def point_camera(cam_ob, eye, target, lens=50.0, ortho_scale=None):
    cam_ob.location = Vector(eye)
    direction = Vector(target) - Vector(eye)
    cam_ob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    if ortho_scale is not None:
        cam_ob.data.type = "ORTHO"
        cam_ob.data.ortho_scale = ortho_scale
    else:
        cam_ob.data.type = "PERSP"
        cam_ob.data.lens = lens


def build_scene_objects():
    parts = {}
    parts["base"] = import_stl_part("Base_PETG.stl", M_BASE)
    parts["lid"] = import_stl_part("Lid_PETG.stl", M_LID)
    parts["fl_left"] = import_stl_part("ClampFlange_Left_PETG.stl", M_FLANGE)
    parts["fl_right"] = import_stl_part("ClampFlange_Right_PETG.stl", M_FLANGE)
    parts["fl_pwr"] = import_stl_part("ClampFlange_PWR_PETG.stl", M_FLANGE)
    parts["gasket"] = import_stl_part("LidGasket_TPU.stl", M_TPU)
    parts["wm12"] = import_stl_part("PanelWasher_TPU_M12.stl", M_TPU)
    parts["wsma"] = import_stl_part("PanelWasher_TPU_SMA.stl", M_TPU)
    for k in ("1R_d6p0", "2R_d6p0", "PWR_d6p5", "2L_d6p0", "1L_d6p0"):
        parts[f"cube_{k}"] = import_stl_part(f"CableCube_TPU_{k}.stl", M_TPU)
    for i in range(1, 5):
        parts[f"bush_{i}"] = import_stl_part(f"MountBushing_{i}.stl", M_TPU)
        parts[f"dlo_{i}"] = import_stl_part(f"DamperLo_{i}.stl", M_TPU)
        parts[f"dhi_{i}"] = import_stl_part(f"DamperHi_{i}.stl", M_TPU)
    parts["pcb"] = load_board()
    return parts


def render_to(cam_ob, name, w=1280, h=960):
    sc.camera = cam_ob
    sc.render.resolution_x = w
    sc.render.resolution_y = h
    sc.render.filepath = os.path.join(OUT_DIR, name)
    bpy.ops.render.render(write_still=True)


def main():
    setup_cycles()
    setup_world_and_lights()
    parts = build_scene_objects()

    cam_d = bpy.data.cameras.new("Cam")
    cam = bpy.data.objects.new("Cam", cam_d)
    sc.collection.objects.link(cam)

    # 1. Assembled ISO showing Left wheel exit (1R/2R) + Bottom PWR/ePTFE/BLE + mounting ears
    point_camera(cam, (-0.25, -0.34, 0.21), (0.0, -0.01, 0.02), lens=50.0)
    render_to(cam, "view_assembled_iso.png")

    # 2. Exploded view (all 3 walls' flanges & TPU cubes + PCB + gasket + unbroken Lid)
    orig_locs = {k: ob.location.copy() for k, ob in parts.items()}
    parts["lid"].location = Vector((0, 0, 74 * MM))
    parts["gasket"].location = Vector((0, 0, 44 * MM))
    for i in range(1, 5):
        parts[f"dhi_{i}"].location = Vector((0, 0, 24 * MM))
        parts[f"dlo_{i}"].location = Vector((0, 0, 10 * MM))
        parts[f"bush_{i}"].location = Vector((0, 0, -18 * MM))
    parts["pcb"].location = Vector((0, 0, 18 * MM + 9.5 * MM))
    parts["fl_left"].location = Vector((-34 * MM, 0, 0))
    parts["cube_1R_d6p0"].location = Vector((-18 * MM, 0, 0))
    parts["cube_2R_d6p0"].location = Vector((-18 * MM, 0, 0))
    parts["fl_right"].location = Vector((+34 * MM, 0, 0))
    parts["cube_1L_d6p0"].location = Vector((+18 * MM, 0, 0))
    parts["cube_2L_d6p0"].location = Vector((+18 * MM, 0, 0))
    parts["fl_pwr"].location = Vector((0, -34 * MM, 0))
    parts["cube_PWR_d6p5"].location = Vector((0, -18 * MM, 0))
    parts["wm12"].location = Vector((0, -18 * MM, 0))
    parts["wsma"].location = Vector((0, -18 * MM, 0))

    point_camera(cam, (-0.30, -0.36, 0.27), (0.0, -0.01, 0.04), lens=48.0)
    render_to(cam, "view_exploded.png")

    for k, ob in parts.items():
        ob.location = orig_locs[k]

    def apply_cutaway(cutter_center, cutter_size):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=cutter_center)
        cutter = bpy.context.active_object
        cutter.scale = cutter_size
        bpy.ops.object.transform_apply(scale=True)
        for k, ob in parts.items():
            if k == "pcb":
                continue
            m = ob.modifiers.new("Cut", "BOOLEAN")
            m.operation = "DIFFERENCE"
            m.solver = "EXACT"
            m.object = cutter
        cutter.hide_render = True
        return cutter

    # 3. Cutaway XZ through Y = +6.3 mm (cuts away Y < +6.3 mm -> slices 2R left & 2L right cubes + J4/J2)
    c1 = apply_cutaway((0.0, -0.150 + 0.0063, 0.025), (0.34, 0.30, 0.15))
    point_camera(cam, (0.0, -0.38, 0.042), (0.0, 0.006, 0.022), ortho_scale=0.225)
    render_to(cam, "view_section_xz.png")

    for k, ob in parts.items():
        ob.modifiers.clear()
    bpy.data.objects.remove(c1, do_unlink=True)

    # 4. Cutaway YZ through X = 0.0 mm (cuts away X < 0 -> slices center PWR cube + ClampFlange_PWR + J10 + flush M4)
    c2 = apply_cutaway((-0.160, -0.01, 0.025), (0.32, 0.32, 0.15))
    point_camera(cam, (-0.38, -0.01, 0.036), (0.0, -0.01, 0.022), ortho_scale=0.220)
    render_to(cam, "view_section_yz.png")

    print("Rendered all 4 3-wall preview views to", OUT_DIR)


if __name__ == "__main__":
    main()
