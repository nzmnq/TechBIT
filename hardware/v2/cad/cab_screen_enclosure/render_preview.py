#!/usr/bin/env python3
"""Render 5 technical inspection PNGs of the TechBIT v2 cabin module enclosure.

Reads assembly meshes from gitignored renders/cab_screen_enclosure/_asm_meshes/
and writes PNGs into gitignored renders/cab_screen_enclosure/.

Usage:
    /opt/homebrew/bin/blender -b -P hardware/v2/cad/cab_screen_enclosure/render_preview.py
"""
import math
import os
import bpy
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
ASM_DIR = os.path.join(REPO, "renders", "cab_screen_enclosure", "_asm_meshes")
OUT_DIR = os.path.join(REPO, "renders", "cab_screen_enclosure")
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


M_REAR = make_mat("PETG_Rear", (0.08, 0.09, 0.11), rough=0.38)
M_BEZEL = make_mat("PETG_Bezel", (0.12, 0.13, 0.15), rough=0.34)
M_KNOB = make_mat("PETG_Knob", (0.14, 0.15, 0.18), rough=0.32)
M_CLIP = make_mat("PETG_Clip", (0.16, 0.18, 0.21), rough=0.36)
M_TPU = make_mat("TPU_95A_Orange", (0.90, 0.22, 0.02), rough=0.45)
M_PCB = make_mat("PCB_DarkGreen", (0.06, 0.22, 0.10), rough=0.35)
M_LCD_PCB = make_mat("LCD_RedPCB", (0.45, 0.06, 0.06), rough=0.38)
M_GLASS = make_mat("LCD_Glass", (0.02, 0.02, 0.03), rough=0.08)
M_SCREEN_AA = make_mat("LCD_AA_Glow", (0.04, 0.08, 0.14), rough=0.05)
M_METAL = make_mat("Metal_Steel", (0.70, 0.72, 0.75), rough=0.25, metal=0.9)
M_GPS = make_mat("GPS_Ceramic", (0.78, 0.72, 0.58), rough=0.45)
M_LTE = make_mat("LTE_FPC", (0.15, 0.15, 0.16), rough=0.40)


def import_stl_part(fname, mat, loc=(0, 0, 0)):
    path = os.path.join(ASM_DIR, fname)
    bpy.ops.wm.stl_import(filepath=path, global_scale=MM)
    ob = bpy.context.active_object
    ob.data.materials.clear()
    ob.data.materials.append(mat)
    ob.location = Vector(loc)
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
    parts = {
        "rear": import_stl_part("RearShell_PETG.stl", M_REAR),
        "bezel": import_stl_part("FrontBezel_PETG.stl", M_BEZEL),
        "knob_core": import_stl_part("Knob_Core_PETG.stl", M_KNOB),
        "knob_grip": import_stl_part("Knob_Grip_TPU.stl", M_TPU),
        "btn": import_stl_part("ButtonCap_PETG.stl", M_KNOB),
        "gasket": import_stl_part("ScreenGasket_TPU.stl", M_TPU),
        "clip": import_stl_part("VentClip_PETG.stl", M_CLIP),
        "vg_top": import_stl_part("VentGrip_TPU_Top.stl", M_TPU),
        "vg_bot": import_stl_part("VentGrip_TPU_Bot.stl", M_TPU),
        "vfoot": import_stl_part("VentFoot_TPU.stl", M_TPU),
        "pcb": import_stl_part("Ref_PCB.stl", M_PCB),
        "msp_pcb": import_stl_part("Ref_MSP3525_PCB.stl", M_LCD_PCB),
        "msp_glass": import_stl_part("Ref_MSP3525_Glass.stl", M_GLASS),
        "msp_aa": import_stl_part("Ref_MSP3525_AA.stl", M_SCREEN_AA),
        "msp_back": import_stl_part("Ref_MSP3525_BackComps.stl", M_METAL),
        "enc_body": import_stl_part("Ref_Encoder_Body.stl", M_METAL),
        "enc_bush": import_stl_part("Ref_Encoder_Bushing.stl", M_METAL),
        "enc_shaft": import_stl_part("Ref_Encoder_Shaft.stl", M_METAL),
        "modem": import_stl_part("Ref_Modem_A7670E.stl", M_METAL),
        "gps": import_stl_part("Ref_GPS_Antenna.stl", M_GPS),
        "lte": import_stl_part("Ref_LTE_Antenna.stl", M_LTE),
        "standoffs": import_stl_part("Ref_Standoffs.stl", M_METAL),
    }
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

    # 1. Front 3/4 hero ISO view (Spotify Car Thing look)
    point_camera(cam, (0.14, -0.15, 0.21), (0.0, 0.0, 0.015), lens=50.0)
    render_to(cam, "view_front_iso.png")

    # 2. Rear 3/4 ISO view (flat back, 4 countersunk M3 screws, vents, 4-bolt AC vent clip + TPU grips)
    point_camera(cam, (-0.15, -0.14, -0.19), (0.005, -0.003, -0.010), lens=50.0)
    render_to(cam, "view_rear_iso.png")

    # 3. Exploded assembly view
    orig_locs = {k: ob.location.copy() for k, ob in parts.items()}
    parts["vg_top"].location = Vector((0, 0, -68 * MM))
    parts["vg_bot"].location = Vector((0, 0, -68 * MM))
    parts["vfoot"].location = Vector((0, 0, -68 * MM))
    parts["clip"].location = Vector((0, 0, -34 * MM))
    parts["gps"].location = Vector((0, 0, 12 * MM))
    parts["lte"].location = Vector((0, 0, 12 * MM))
    parts["pcb"].location = Vector((0, 0, 26 * MM))
    parts["enc_body"].location = Vector((0, 0, 26 * MM))
    parts["enc_bush"].location = Vector((0, 0, 26 * MM))
    parts["enc_shaft"].location = Vector((0, 0, 26 * MM))
    parts["modem"].location = Vector((0, 0, 26 * MM))
    parts["standoffs"].location = Vector((0, 0, 26 * MM))
    parts["msp_pcb"].location = Vector((0, 0, 48 * MM))
    parts["msp_glass"].location = Vector((0, 0, 48 * MM))
    parts["msp_aa"].location = Vector((0, 0, 48 * MM))
    parts["msp_back"].location = Vector((0, 0, 48 * MM))
    parts["gasket"].location = Vector((0, 0, 68 * MM))
    parts["bezel"].location = Vector((0, 0, 88 * MM))
    parts["btn"].location = Vector((0, 0, 112 * MM))
    parts["knob_core"].location = Vector((0, 0, 112 * MM))
    parts["knob_grip"].location = Vector((0, 0, 126 * MM))

    point_camera(cam, (0.25, -0.26, 0.24), (0.0, 0.0, 0.035), lens=45.0)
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

    # 4. Cutaway XZ through Y = -5.6 mm (slices encoder axis, MSP3525, J4, GPS pocket, VentClip)
    c1 = apply_cutaway((0.0, -0.150 - 0.0056, 0.0), (0.30, 0.30, 0.20))
    point_camera(cam, (0.0, -0.32, 0.015), (0.0, -0.0056, 0.005), ortho_scale=0.175)
    render_to(cam, "view_section_xz.png")

    for k, ob in parts.items():
        ob.modifiers.clear()
    bpy.data.objects.remove(c1, do_unlink=True)

    # 5. Cutaway YZ through X = +49.0 mm (slices SW3 rotary knob + SW1 captive button + FrontBezel)
    c2 = apply_cutaway((0.150 + 0.049, 0.0, 0.0), (0.30, 0.30, 0.20))
    point_camera(cam, (0.28, 0.0, 0.018), (0.049, 0.0, 0.016), ortho_scale=0.095)
    render_to(cam, "view_section_yz.png")

    print("Rendered all 5 cabin enclosure preview views to", OUT_DIR)


if __name__ == "__main__":
    main()
