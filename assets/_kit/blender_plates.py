"""Headless Blender: clay-diorama reconstruction shots (untextured figures, haze, depth of field).

    blender -b --python assets/_kit/blender_plates.py -- --scene pond --out assets/micro-history/shots3d/pond --frames 90
    add --still to render one test frame, or open the window with --build to explore the scene:
    blender --python assets/_kit/blender_plates.py -- --scene pond --build

Everything is built from primitives in code, so no downloaded assets are needed.
Scenes: pond (men sawing ice on a frozen pond), ship (a brig in fog at sea).
"""
import math
import random
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
opt = {"scene": "pond", "out": "plates", "frames": 90, "still": False, "build": False, "samples": 24, "w": 1920, "h": 960}
i = 0
while i < len(argv):
    k = argv[i].lstrip("-")
    if k in ("still", "build"):
        opt[k] = True
    else:
        opt[k] = argv[i + 1]
        i += 1
    i += 1
FR = int(opt["frames"])
random.seed(4)

# ---------------------------------------------------------------- reset
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
    try:
        sc.render.engine = eng
        break
    except TypeError:
        continue
sc.render.resolution_x, sc.render.resolution_y = int(opt["w"]), int(opt["h"])
sc.render.fps = 30
sc.frame_start, sc.frame_end = 1, FR
try:
    sc.eevee.taa_render_samples = int(opt["samples"])
except AttributeError:
    pass
for attr, val in (("use_gtao", True), ("use_bloom", True), ("use_soft_shadows", True), ("volumetric_tile_size", "8")):
    try:
        setattr(sc.eevee, attr, val)
    except (AttributeError, TypeError):
        pass
try:
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
except TypeError:
    pass


def mat(name, color, rough=0.6, metal=0.0, transmission=0.0, alpha=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    for key in ("Transmission Weight", "Transmission"):
        if key in b.inputs:
            b.inputs[key].default_value = transmission
            break
    return m


def add(obj, material=None, smooth=True):
    if material:
        obj.data.materials.append(material)
    if smooth and hasattr(obj.data, "polygons"):
        for p in obj.data.polygons:
            p.use_smooth = True
    return obj


def cube(loc, scale, material, bevel=0.03, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(location=loc, rotation=rot)
    o = bpy.context.object
    o.scale = scale
    if bevel:
        m = o.modifiers.new("bevel", "BEVEL")
        m.width, m.segments = bevel, 3
    return add(o, material, smooth=False)


def sphere(loc, r, material, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(location=loc, radius=r, segments=32, ring_count=16)
    o = bpy.context.object
    o.scale = scale
    return add(o, material)


def cyl(loc, r, depth, material, rot=(0, 0, 0), verts=24):
    bpy.ops.mesh.primitive_cylinder_add(location=loc, radius=r, depth=depth, rotation=rot, vertices=verts)
    return add(bpy.context.object, material)


def limb(a, b, r, material):
    a, b = Vector(a), Vector(b)
    d = b - a
    o = cyl((a + b) / 2, r, d.length, material)
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(d.normalized())
    sphere(a, r, material)
    sphere(b, r, material)
    return o


def figure(base, facing, material, pose="saw", hat=None):
    """Clay mannequin built from primitives; facing is radians around Z."""
    bx, by, bz = base
    ca, sa = math.cos(facing), math.sin(facing)

    def P(x, y, z):  # local (x forward, y left) to world
        return (bx + x * ca - y * sa, by + x * sa + y * ca, bz + z)

    lean = 0.18 if pose == "saw" else 0.0
    hip, chest = P(0, 0, 0.95), P(lean, 0, 1.45)
    torso = limb(hip, chest, 0.17, material)
    sphere(P(lean * 1.2, 0, 1.78), 0.13, material, scale=(1, 0.95, 1.1))
    if hat:
        cyl(P(lean * 1.2, 0, 1.9), 0.15, 0.06, hat)
        cyl(P(lean * 1.2, 0, 1.97), 0.1, 0.12, hat)
    for side in (1, -1):
        limb(P(0, 0.11 * side, 0.92), P(0.05 * side if pose == "saw" else 0, 0.13 * side, 0.48), 0.075, material)
        limb(P(0.05 * side if pose == "saw" else 0, 0.13 * side, 0.48), P(0.02, 0.14 * side, 0.06), 0.065, material)
        sh = P(lean, 0.2 * side, 1.42)
        if pose == "saw":
            hand = P(0.55, 0.06 * side, 0.85)
            limb(sh, P(0.3, 0.2 * side, 1.12), 0.06, material)
            limb(P(0.3, 0.2 * side, 1.12), hand, 0.055, material)
        else:
            limb(sh, P(0.02, 0.24 * side, 1.08), 0.06, material)
            limb(P(0.02, 0.24 * side, 1.08), P(0.05, 0.25 * side, 0.78), 0.055, material)
    return torso


def world(color=(0.55, 0.6, 0.66), strength=0.6, fog=0.03, fog_color=(0.7, 0.75, 0.8)):
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes["Background"].inputs[0].default_value = (*color, 1)
    nt.nodes["Background"].inputs[1].default_value = strength
    if fog:   # bounded haze volume (an infinite world volume renders black in EEVEE here)
        bpy.ops.mesh.primitive_cube_add(location=(0, 0, 10), size=1)
        box = bpy.context.object
        box.scale = (90, 90, 20)
        m = bpy.data.materials.new("haze")
        m.use_nodes = True
        nodes = m.node_tree.nodes
        nodes.remove(nodes.get("Principled BSDF"))
        pv = nodes.new("ShaderNodeVolumePrincipled")
        pv.inputs["Density"].default_value = fog
        pv.inputs["Color"].default_value = (*fog_color, 1)
        if "Anisotropy" in pv.inputs:
            pv.inputs["Anisotropy"].default_value = 0.3
        m.node_tree.links.new(pv.outputs[0], nodes["Material Output"].inputs["Volume"])
        box.data.materials.append(m)


def sun(rot, energy, color, angle=0.15):
    bpy.ops.object.light_add(type="SUN", rotation=rot)
    l = bpy.context.object
    l.data.energy, l.data.color, l.data.angle = energy, color, angle
    return l


def camera(loc0, loc1, target, lens=40, fstop=2.2, focus=None):
    bpy.ops.object.camera_add(location=loc0)
    cam = bpy.context.object
    sc.camera = cam
    cam.data.lens = lens
    bpy.ops.object.empty_add(location=target)
    tgt = bpy.context.object
    c = cam.constraints.new("TRACK_TO")
    c.target, c.track_axis, c.up_axis = tgt, "TRACK_NEGATIVE_Z", "UP_Y"
    cam.data.dof.use_dof = True
    cam.data.dof.aperture_fstop = fstop
    if focus is not None:
        cam.data.dof.focus_distance = focus
    else:
        cam.data.dof.focus_object = tgt
    cam.location = loc0
    cam.keyframe_insert("location", frame=1)
    cam.location = loc1
    cam.keyframe_insert("location", frame=FR)
    for fc in (cam.animation_data.action.fcurves if hasattr(cam.animation_data.action, "fcurves") else []):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
    return cam


# ---------------------------------------------------------------- scenes
def scene_pond():
    clay = mat("clay", (0.62, 0.6, 0.58), 0.55)
    dark = mat("coat", (0.16, 0.15, 0.15), 0.7)
    ice = mat("ice", (0.72, 0.86, 0.95), 0.08, transmission=0.5)
    ice_sheet = mat("pond", (0.62, 0.72, 0.8), 0.12)
    water = mat("water", (0.03, 0.05, 0.07), 0.04)
    snow = mat("snow", (0.92, 0.93, 0.95), 0.8)
    pine = mat("pine", (0.12, 0.16, 0.15), 0.85)
    wood = mat("wood", (0.33, 0.22, 0.14), 0.7)
    bpy.ops.mesh.primitive_plane_add(size=120)
    add(bpy.context.object, ice_sheet)
    cube((0.4, 1.6, 0.0), (6.0, 0.35, 0.01), water, bevel=0)      # open channel
    for x in range(-5, 6):                                         # cut grid lines
        cube((x * 1.1, -1.2, 0.006), (0.015, 3.0, 0.004), water, bevel=0)
    for y in range(-4, 2):
        cube((0, y * 0.9 - 0.4, 0.006), (6.0, 0.015, 0.004), water, bevel=0)
    for k in range(14):                                            # stacked blocks on a sled
        cube((-3.2 + (k % 4) * 0.62, 3.3 + (k // 4 % 2) * 0.62, 0.3 + (k // 8) * 0.52), (0.28, 0.28, 0.24), ice, bevel=0.04)
    cube((-2.3, 3.6, 0.04), (1.5, 0.8, 0.04), wood)
    for i, (x, y, f, hat) in enumerate(((0.4, 0.4, math.radians(90), True), (1.9, -0.3, math.radians(110), False),
                                        (-1.0, -0.9, math.radians(70), True))):
        figure((x, y, 0), f, clay, "saw", hat=dark if hat else None)
        cube((x + 0.1, y + 0.6, 0.6), (0.02, 0.5, 0.06), wood, rot=(math.radians(-40), 0, 0))  # saw
    for _ in range(70):                                            # pine forest around the pond
        a = random.uniform(0, 2 * math.pi)
        r = random.uniform(16, 32)
        x, y, h = math.cos(a) * r, math.sin(a) * r + 6, random.uniform(4, 9)
        bpy.ops.mesh.primitive_cone_add(location=(x, y, h / 2), radius1=h * 0.28, depth=h, vertices=10)
        add(bpy.context.object, pine, smooth=False)
    for _ in range(30):
        a = random.uniform(0, 2 * math.pi)
        r = random.uniform(10, 15)
        sphere((math.cos(a) * r, math.sin(a) * r + 4, 0), random.uniform(1.2, 2.8), snow, scale=(1.6, 1, 0.35))
    world((0.5, 0.56, 0.64), 0.7, fog=0.012, fog_color=(0.72, 0.78, 0.86))
    sun((math.radians(72), 0, math.radians(-35)), 2.2, (1.0, 0.86, 0.72), 0.2)
    camera((4.6, -3.6, 1.15), (4.0, -3.0, 1.05), (1.0, 0.2, 1.2), lens=55, fstop=1.4)


def scene_ship():
    clay = mat("clay", (0.58, 0.55, 0.5), 0.6)
    sail = mat("sail", (0.78, 0.76, 0.72), 0.8)
    sea = mat("sea", (0.05, 0.08, 0.1), 0.18)
    ice = mat("ice", (0.72, 0.86, 0.95), 0.08, transmission=0.4)
    bpy.ops.mesh.primitive_plane_add(size=400)
    o = bpy.context.object
    add(o, sea)
    try:
        oc = o.modifiers.new("ocean", "OCEAN")
        oc.geometry_mode = "DISPLACE"
        oc.wave_scale, oc.choppiness, oc.resolution, oc.size = 1.2, 0.8, 10, 2.0
        oc.time = 0.0
        oc.keyframe_insert("time", frame=1)
        oc.time = FR / 30 * 0.6
        oc.keyframe_insert("time", frame=FR)
    except (AttributeError, TypeError, RuntimeError):
        pass
    hull = cube((0, 0, 0.7), (4.6, 1.0, 0.75), clay, bevel=0.35)    # hull
    cube((4.9, 0, 0.85), (0.9, 0.9, 0.6), clay, bevel=0.2, rot=(0, 0, math.radians(45)))  # bow
    cube((-3.3, 0, 1.55), (0.9, 0.85, 0.25), clay, bevel=0.08)     # quarterdeck
    for x, h in ((1.6, 9.0), (-1.2, 10.5)):
        cyl((x, 0, 1.3 + h / 2), 0.09, h, clay)
        for k, (z, w) in enumerate(((3.2, 1.5), (5.4, 1.25), (7.4, 0.9))):
            if z + 1.3 > h + 0.6:
                continue
            s = cube((x + 0.15, 0, 1.3 + z), (0.03, w, 0.95 - 0.15 * k), sail, bevel=0.0)
            bend = s.modifiers.new("billow", "SIMPLE_DEFORM")
            bend.deform_method, bend.angle, bend.deform_axis = "BEND", math.radians(25), "Z"
            cyl((x + 0.05, 0, 1.3 + z + 1.15 - 0.15 * k), 0.04, w * 2.1, clay, rot=(math.radians(90), 0, 0))
    cyl((5.2, 0, 1.8), 0.05, 3.2, clay, rot=(0, math.radians(65), 0))  # bowsprit
    for k in range(6):
        cube((0.2 + (k % 3) * 0.55, -0.25 + (k // 3) * 0.5, 1.55), (0.22, 0.2, 0.18), ice, bevel=0.03)
    world((0.26, 0.3, 0.34), 0.8, fog=0.02, fog_color=(0.55, 0.6, 0.65))
    sun((math.radians(80), 0, math.radians(-90)), 2.5, (1.0, 0.85, 0.7), 0.3)
    camera((24, -19, 1.4), (20.5, -21.5, 1.6), (0.5, 0, 4.6), lens=35, fstop=5.6)


{"pond": scene_pond, "ship": scene_ship}[opt["scene"]]()

import os  # noqa: E402
out = os.path.abspath(opt["out"]).rstrip("/\\")   # relative to the shell's folder, not the drive root
sc.render.image_settings.file_format = "PNG"
if opt["build"]:            # open in the Blender window to look around; nothing is rendered
    print("built scene", opt["scene"])
elif opt["still"]:
    sc.frame_set(FR // 2)
    sc.render.filepath = out + "_still.png"
    bpy.ops.render.render(write_still=True)
else:
    sc.render.filepath = out + "/f_"
    bpy.ops.render.render(animation=True)
print("done", out)
