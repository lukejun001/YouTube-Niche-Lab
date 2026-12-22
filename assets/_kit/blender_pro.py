"""Near-photoreal 3D shots from free CC0 Poly Haven assets (fetch them first: python assets/_kit/polyhaven.py).

    blender -b -P assets/_kit/blender_pro.py -- --scene pond --engine eevee --still --out test-eevee.png
    blender -b -P assets/_kit/blender_pro.py -- --scene pond --engine cycles --samples 128 --frames 90 --out shots3d/pond

Options (after the `--`):
    --scene pond            what to build (1806 ice harvest on a New England pond)
    --engine eevee|cycles   EEVEE is fast and near-photoreal; Cycles is full ray tracing (slow, best)
    --device auto|gpu|cpu   auto: Metal on a Mac, OptiX/CUDA/HIP/oneAPI elsewhere, else CPU (Cycles only;
                            EEVEE always uses the GPU Blender opened with)
    --samples N             EEVEE anti-aliasing samples / Cycles path samples (denoised)
    --frames N              length of the shot at 30 fps (a slow dolly); --still renders one frame
    --w --h                 output size (default 1920x960, the 2:1 documentary frame)
    --out PATH              a .png for --still, else a folder that gets f_0001.png ... (what docu.py plates read)
    --build                 build the scene and stop (open it with the UI: blender -P ... -- --build)

Prints the device and seconds per frame at the end. Paths are resolved from the folder you run it in.
"""
import math
import os
import random
import sys
import time

import bpy
from mathutils import Vector, noise

KIT = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(KIT, "assets3d")

opt = {"scene": "pond", "engine": "eevee", "device": "auto", "samples": 0, "frames": 90, "w": 1920, "h": 960,
       "out": "plates", "still": False, "build": False}
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv and __name__ == "__main__" else []
i = 0
while i < len(argv):
    k = argv[i].lstrip("-")
    if k in ("still", "build"):
        opt[k] = True
    else:
        i += 1
        opt[k] = type(opt[k])(argv[i]) if isinstance(opt[k], int) else argv[i]
    i += 1
opt["out"] = os.path.abspath(opt["out"])
rng = random.Random(1806)


# ------------------------------------------------------------------------------ helpers
def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def link(obj):
    bpy.context.scene.collection.objects.link(obj)
    return obj


def asset_file(asset, ext=".blend"):
    folder = os.path.join(ASSETS, asset)
    for f in os.listdir(folder):
        if f.endswith(ext):
            return os.path.join(folder, f)
    raise FileNotFoundError(f"{asset}: run python assets/_kit/polyhaven.py first")


def append(asset, names=None):
    """Objects from a Poly Haven .blend (not linked into the scene yet)."""
    path = asset_file(asset)
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        dst.objects = [n for n in src.objects if names is None or n in names]
    return {o.name: o for o in dst.objects if o is not None}


def place(src, loc, rot_z=0.0, scale=1.0, tilt=(0.0, 0.0)):
    """A linked duplicate (shares mesh and materials) placed in the scene."""
    o = src.copy()
    o.location = loc
    o.rotation_euler = (tilt[0], tilt[1], rot_z)
    o.scale = (scale, scale, scale)
    for c in list(o.users_collection):
        c.objects.unlink(o)
    return link(o)


def texture_set(asset):
    """diff / rough / nor_gl / disp image paths of a Poly Haven texture asset."""
    out = {}
    folder = os.path.join(ASSETS, asset)
    for root, _, files in os.walk(folder):
        for f in files:
            for key, tag in (("diff", "diff"), ("diff", "col"), ("rough", "rough"), ("nor_gl", "nor_gl"),
                             ("disp", "disp"), ("arm", "arm")):
                if f"_{tag}_" in f and f.endswith((".jpg", ".png", ".exr")):
                    out[key] = os.path.join(root, f)
    return out


def node(nt, kind, loc=(0, 0), **inputs):
    n = nt.nodes.new(kind)
    n.location = loc
    for k, v in inputs.items():
        if k in n.inputs:
            n.inputs[k].default_value = v
    return n


def image_node(nt, path, color=True, loc=(0, 0), vector=None):
    n = nt.nodes.new("ShaderNodeTexImage")
    n.location = loc
    n.image = bpy.data.images.load(path, check_existing=True)
    if not color:
        n.image.colorspace_settings.name = "Non-Color"
    if vector is not None:
        nt.links.new(vector, n.inputs["Vector"])
    return n


def material(name, base=(0.5, 0.5, 0.5), rough=0.5, **extra):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*base, 1)
    p.inputs["Roughness"].default_value = rough
    for k, v in extra.items():
        if k in p.inputs:
            p.inputs[k].default_value = v
    return m


def scanned_material(name, asset, scale=1.0, tint=None):
    """A Poly Haven texture set as a material, with box-free UVs from object position."""
    t = texture_set(asset)
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    coord = node(nt, "ShaderNodeTexCoord", (-1100, 0))
    mapping = node(nt, "ShaderNodeMapping", (-900, 0))
    mapping.inputs["Scale"].default_value = (scale, scale, scale)
    nt.links.new(coord.outputs["Object"], mapping.inputs["Vector"])
    v = mapping.outputs["Vector"]
    if "diff" in t:
        d = image_node(nt, t["diff"], True, (-600, 300), v)
        col = d.outputs["Color"]
        if tint:
            mix = node(nt, "ShaderNodeMix", (-300, 300))
            mix.data_type = "RGBA"
            mix.blend_type = "MULTIPLY"
            mix.inputs[0].default_value = 1.0
            nt.links.new(col, mix.inputs[6])
            mix.inputs[7].default_value = (*tint, 1)
            col = mix.outputs[2]
        nt.links.new(col, p.inputs["Base Color"])
    if "rough" in t:
        r = image_node(nt, t["rough"], False, (-600, 0), v)
        nt.links.new(r.outputs["Color"], p.inputs["Roughness"])
    if "nor_gl" in t:
        n = image_node(nt, t["nor_gl"], False, (-600, -300), v)
        nm = node(nt, "ShaderNodeNormalMap", (-300, -300), Strength=1.0)
        nt.links.new(n.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], p.inputs["Normal"])
    return m


def mesh_object(name, verts, faces, mat=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    o = link(bpy.data.objects.new(name, me))
    if mat:
        o.data.materials.append(mat)
    for poly in me.polygons:
        poly.use_smooth = True
    return o


def grid(name, x0, x1, y0, y1, nx, ny, height, keep=None, mat=None):
    """A height-field grid; keep(x, y) -> False drops that cell (holes)."""
    verts, faces, idx = [], [], {}
    for j in range(ny + 1):
        for i in range(nx + 1):
            x = x0 + (x1 - x0) * i / nx
            y = y0 + (y1 - y0) * j / ny
            idx[i, j] = len(verts)
            verts.append((x, y, height(x, y)))
    for j in range(ny):
        for i in range(nx):
            cx = x0 + (x1 - x0) * (i + 0.5) / nx
            cy = y0 + (y1 - y0) * (j + 0.5) / ny
            if keep and not keep(cx, cy):
                continue
            faces.append((idx[i, j], idx[i + 1, j], idx[i + 1, j + 1], idx[i, j + 1]))
    return mesh_object(name, verts, faces, mat)


def box(name, loc, size, mat, bevel=0.02, rot=(0, 0, 0)):
    """A box from plain mesh data: operators refresh the whole scene on every call, which made big sets take minutes."""
    x, y, z = (q / 2 for q in size)
    v = [(-x, -y, -z), (-x, -y, z), (-x, y, -z), (-x, y, z), (x, -y, -z), (x, -y, z), (x, y, -z), (x, y, z)]
    f = [(0, 1, 3, 2), (2, 3, 7, 6), (6, 7, 5, 4), (4, 5, 1, 0), (2, 6, 4, 0), (7, 3, 1, 5)]
    uv = [(0, 0), (0, 1), (1, 1), (1, 0)]
    me = bpy.data.meshes.new(name)
    me.from_pydata(v, [], f)
    lay = me.uv_layers.new(name="UVMap")
    for i, q in enumerate(lay.data):
        q.uv = uv[i % 4]
    me.materials.append(mat)
    me.polygons.foreach_set("use_smooth", [True] * 6)
    o = bpy.data.objects.new(name, me)
    o.location, o.rotation_euler = loc, rot
    bpy.context.scene.collection.objects.link(o)
    if bevel:
        b = o.modifiers.new("bevel", "BEVEL")
        b.width = bevel
        b.segments = 3
    return o


# ------------------------------------------------------------------------------ people
def tube(a, b, r0, r1, mat, verts=12):
    a, b = Vector(a), Vector(b)
    d = b - a
    bpy.ops.mesh.primitive_cone_add(vertices=verts, radius1=r0, radius2=r1, depth=d.length,
                                    location=(a + b) / 2)
    o = bpy.context.active_object
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = d.to_track_quat("Z", "Y")
    o.data.materials.append(mat)
    return o


def ball(c, r, mat, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=10, radius=r, location=c)
    o = bpy.context.active_object
    o.scale = scale
    o.data.materials.append(mat)
    return o


def worker(base, facing, coat, pose="saw", hat="brim", t=0.0):
    """A labourer in a long wool coat; built to read well small in frame and in haze."""
    x, y, z = base
    f = facing
    def at(dx, dy, dz):        # local (side, forward, up) -> world
        return (x + dx * math.cos(f) - dy * math.sin(f), y + dx * math.sin(f) + dy * math.cos(f), z + dz)
    M = MATS
    parts = []
    bend = {"saw": 0.45, "pole": 0.22, "stand": 0.06}[pose]
    hip = at(0, 0, 0.95)
    neck = at(0, bend * 0.9, 1.55 - bend * 0.25)
    for side in (-1, 1):                                                   # legs and boots
        parts.append(tube(at(side * 0.11, 0.02, 0.06), at(side * 0.1, 0, 0.92), 0.075, 0.09, M["trousers"]))
        parts.append(ball(at(side * 0.11, 0.07, 0.06), 0.085, M["boots"], (0.9, 1.5, 0.6)))
    parts.append(tube(at(0, bend * 0.2, 0.55), at(0, bend * 0.75, 1.5 - bend * 0.25), 0.27, 0.19, coat, 16))
    parts.append(ball(at(0, bend * 0.8, 1.45 - bend * 0.25), 0.2, coat, (1.25, 0.9, 0.75)))  # shoulders
    parts.append(ball(at(0, bend * 0.95, 1.55 - bend * 0.25), 0.11, M["scarf"], (1.1, 1.1, 0.6)))
    head = at(0, bend * 1.05 + 0.02, 1.7 - bend * 0.28)
    parts.append(ball(head, 0.105, M["skin"], (0.9, 1.0, 1.1)))
    hx, hy, hz = head
    if hat == "brim":
        parts.append(tube((hx, hy, hz + 0.07), (hx, hy, hz + 0.09), 0.2, 0.2, M["hat"], 20))
        parts.append(tube((hx, hy, hz + 0.08), (hx, hy, hz + 0.23), 0.11, 0.1, M["hat"], 16))
    else:
        parts.append(ball((hx, hy, hz + 0.07), 0.115, M["cap"], (1, 1, 0.8)))
    # arms reach for the tool; the saw stroke moves the hands up and down
    stroke = 0.12 * math.sin(t * 2.4) if pose == "saw" else 0.0
    hands = {"saw": at(0, 0.55, 0.75 + stroke), "pole": at(0.15, 0.5, 1.05), "stand": at(0, 0.18, 0.95)}[pose]
    for side in (-1, 1):
        sh = at(side * 0.24, bend * 0.8, 1.42 - bend * 0.25)
        hv = Vector(hands) + Vector(at(side * 0.08, 0, 0)) - Vector(at(0, 0, 0))
        el = (Vector(sh) + hv) / 2 + Vector((0, 0, -0.08))
        parts.append(tube(sh, el, 0.07, 0.06, coat))
        parts.append(tube(el, hv, 0.06, 0.05, coat))
        parts.append(ball(hv, 0.045, M["gloves"]))
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()
    o = bpy.context.active_object
    o.name = "worker"
    bpy.ops.object.shade_smooth()
    return o, hands


# ------------------------------------------------------------------------------ world, light, camera
def hdri_world(asset, strength=1.0, rot=0.0):
    w = bpy.data.worlds.new("world")
    bpy.context.scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = nt.nodes["Background"]
    bg.inputs["Strength"].default_value = strength
    coord = node(nt, "ShaderNodeTexCoord", (-800, 0))
    mp = node(nt, "ShaderNodeMapping", (-600, 0))
    mp.inputs["Rotation"].default_value = (0, 0, rot)
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.location = (-350, 0)
    env.image = bpy.data.images.load(asset_file(asset, ".hdr"), check_existing=True)
    nt.links.new(coord.outputs["Generated"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], env.inputs["Vector"])
    nt.links.new(env.outputs["Color"], bg.inputs["Color"])


def haze(center, size, density, color=(0.78, 0.84, 0.92), anisotropy=0.35):
    """Bounded volume: an infinite world volume renders black here, so the fog lives in a big box."""
    m = bpy.data.materials.new("haze")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.remove(nt.nodes["Principled BSDF"])
    vol = node(nt, "ShaderNodeVolumePrincipled", (-300, 0), Density=density, Anisotropy=anisotropy)
    vol.inputs["Color"].default_value = (*color, 1)
    nt.links.new(vol.outputs[0], nt.nodes["Material Output"].inputs["Volume"])
    bpy.ops.mesh.primitive_cube_add(size=1, location=center)
    o = bpy.context.active_object
    o.name = "haze"
    o.scale = size
    o.data.materials.append(m)
    o.visible_shadow = False
    return o


def sun(elev_deg, azim_deg, energy, color=(1.0, 0.88, 0.74), angle_deg=1.5):
    d = bpy.data.lights.new("sun", "SUN")
    d.energy = energy
    d.color = color
    d.angle = math.radians(angle_deg)
    o = link(bpy.data.objects.new("sun", d))
    o.rotation_euler = (math.radians(90 - elev_deg), 0, math.radians(azim_deg))
    return o


def camera(loc0, loc1, target, lens=55, fstop=2.4, focus=None, frames=90):
    cd = bpy.data.cameras.new("cam")
    cd.lens = lens
    cd.sensor_width = 36
    cam = link(bpy.data.objects.new("cam", cd))
    bpy.context.scene.camera = cam
    tgt = link(bpy.data.objects.new("target", None))
    tgt.location = target
    c = cam.constraints.new("TRACK_TO")
    c.target = tgt
    c.track_axis = "TRACK_NEGATIVE_Z"
    c.up_axis = "UP_Y"
    cd.dof.use_dof = True
    cd.dof.aperture_fstop = fstop
    cd.dof.focus_distance = focus or (Vector(target) - Vector(loc0)).length
    for f, loc in ((1, loc0), (frames, loc1)):
        cam.location = loc
        cam.keyframe_insert("location", frame=f)
    return cam


# ------------------------------------------------------------------------------ the pond
MATS = {}
CHANNEL_Y = 15.5            # the open-water channel the crew is cutting, across the view


def frost(m, scale, strength):
    """Bumpy, frosted surface for cut ice."""
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    n = node(nt, "ShaderNodeTexNoise", (-600, -400), Scale=scale, Detail=12.0, Roughness=0.7)
    b = node(nt, "ShaderNodeBump", (-300, -400), Strength=strength)
    nt.links.new(n.outputs["Fac"], b.inputs["Height"])
    nt.links.new(b.outputs["Normal"], p.inputs["Normal"])


def scene_pond():
    hdri_world("winter_lake_01", strength=0.9, rot=math.radians(205))
    snow = scanned_material("snow_bank", "snow_02", scale=0.35)
    MATS.update(
        coat_brown=material("coat_brown", (0.10, 0.07, 0.05), 0.92, **{"Sheen Weight": 0.4}),
        coat_grey=material("coat_grey", (0.09, 0.09, 0.10), 0.92, **{"Sheen Weight": 0.4}),
        coat_navy=material("coat_navy", (0.04, 0.05, 0.08), 0.9, **{"Sheen Weight": 0.4}),
        trousers=material("trousers", (0.07, 0.06, 0.05), 0.9),
        boots=material("boots", (0.03, 0.025, 0.02), 0.5),
        scarf=material("scarf", (0.28, 0.08, 0.06), 0.95),
        skin=material("skin", (0.62, 0.43, 0.34), 0.55, **{"Subsurface Weight": 0.15}),
        hat=material("hat", (0.04, 0.035, 0.03), 0.7),
        cap=material("cap", (0.2, 0.17, 0.12), 0.95),
        gloves=material("gloves", (0.13, 0.09, 0.06), 0.8),
        water=material("water", (0.01, 0.015, 0.02), 0.03, **{"IOR": 1.33}),
        iron=material("iron", (0.18, 0.18, 0.19), 0.35, **{"Metallic": 1.0}),
    )
    ice_clear = material("ice", (0.55, 0.7, 0.8), 0.06, **{"Transmission Weight": 0.85, "IOR": 1.31,
                                                          "Coat Weight": 0.3})
    ice_block = material("ice_block", (0.62, 0.8, 0.92), 0.16, **{"Transmission Weight": 0.88, "IOR": 1.31,
                                                                 "Subsurface Weight": 0.08})
    frost(ice_block, 5.0, 0.22)
    for m in (ice_clear, ice_block):
        for attr, val in (("use_raytrace_refraction", True), ("use_screen_refraction", True)):
            if hasattr(m, attr):
                setattr(m, attr, val)
    # pond ice: snow-covered except a swept working strip along the channel
    pond_ice = scanned_material("pond_ice", "snow_02", scale=0.5)
    nt = pond_ice.node_tree
    out = nt.nodes["Material Output"]
    snow_bsdf = nt.nodes["Principled BSDF"]
    for l in list(snow_bsdf.inputs["Roughness"].links):              # snow is never glossy
        nt.links.remove(l)
    snow_bsdf.inputs["Roughness"].default_value = 0.8
    bare = node(nt, "ShaderNodeBsdfPrincipled", (0, -500), Roughness=0.16, IOR=1.31)
    bare.inputs["Base Color"].default_value = (0.09, 0.13, 0.16, 1)
    if "Coat Weight" in bare.inputs:
        bare.inputs["Coat Weight"].default_value = 0.25
    coord = node(nt, "ShaderNodeTexCoord", (-1100, -700))
    bump_n = node(nt, "ShaderNodeTexNoise", (-500, -1200), Scale=3.0, Detail=10.0)
    nt.links.new(coord.outputs["Object"], bump_n.inputs["Vector"])
    bump = node(nt, "ShaderNodeBump", (-250, -1200), Strength=0.25)
    nt.links.new(bump_n.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bare.inputs["Normal"])
    sep = node(nt, "ShaderNodeSeparateXYZ", (-900, -700))
    nt.links.new(coord.outputs["Object"], sep.inputs[0])
    # swept zone: |y - 9.5| < ~5 m, softened, then broken up by noise
    dist = node(nt, "ShaderNodeMath", (-700, -700))
    dist.operation = "SUBTRACT"
    nt.links.new(sep.outputs["Y"], dist.inputs[0])
    dist.inputs[1].default_value = CHANNEL_Y
    ab = node(nt, "ShaderNodeMath", (-550, -700))
    ab.operation = "ABSOLUTE"
    nt.links.new(dist.outputs[0], ab.inputs[0])
    ramp_in = node(nt, "ShaderNodeMapRange", (-400, -700))
    ramp_in.inputs["From Min"].default_value = 2.2
    ramp_in.inputs["From Max"].default_value = 5.0
    nt.links.new(ab.outputs[0], ramp_in.inputs["Value"])
    nz = node(nt, "ShaderNodeTexNoise", (-700, -950), Scale=0.15, Detail=8.0, Roughness=0.65)
    nt.links.new(coord.outputs["Object"], nz.inputs["Vector"])
    add = node(nt, "ShaderNodeMath", (-250, -800))
    add.operation = "MULTIPLY"
    nt.links.new(ramp_in.outputs["Result"], add.inputs[0])
    nr = node(nt, "ShaderNodeMapRange", (-450, -950))
    nr.inputs["From Min"].default_value = 0.36
    nr.inputs["From Max"].default_value = 0.52
    nt.links.new(nz.outputs["Fac"], nr.inputs["Value"])
    nt.links.new(nr.outputs["Result"], add.inputs[1])
    mixs = node(nt, "ShaderNodeMixShader", (300, 0))
    nt.links.new(add.outputs[0], mixs.inputs["Fac"])
    nt.links.new(bare.outputs[0], mixs.inputs[1])
    nt.links.new(snow_bsdf.outputs[0], mixs.inputs[2])
    nt.links.new(mixs.outputs[0], out.inputs["Surface"])

    # terrain: a flat frozen pond in a bowl of snowy banks
    cx, cy, R = 0.0, 24.0, 30.0

    def ground(x, y):
        r = math.hypot((x - cx) * 0.85, y - cy)
        bank = max(0.0, r - R)
        h = 3.2 * (1 - math.exp(-bank / 9.0)) + 0.6 * noise.noise(Vector((x * 0.06, y * 0.06, 0.3)))
        return -0.25 + h if bank > 0 else -0.25
    grid("banks", -90, 90, -30, 110, 120, 100, ground, mat=snow)
    channel = lambda x, y: not (CHANNEL_Y - 0.9 < y < CHANNEL_Y + 0.9 and -30 < x < 24)  # noqa: E731
    ice = grid("pond_ice", -40, 40, -12, 60, 160, 144, lambda x, y: 0.0,
               keep=lambda x, y: channel(x, y) and math.hypot((x - cx) * 0.85, y - cy) < R + 1.5, mat=pond_ice)
    sol = ice.modifiers.new("thick", "SOLIDIFY")
    sol.thickness = 0.32
    sol.offset = -1
    ice.data.materials.append(material("ice_rim", (0.05, 0.09, 0.12), 0.18, **{"Subsurface Weight": 0.3}))
    sol.material_offset_rim = 1
    grid("water", -30, 24, CHANNEL_Y - 1.1, CHANNEL_Y + 1.1, 60, 4,
         lambda x, y: -0.12 + 0.01 * noise.noise(Vector((x * 1.7, y * 1.7, 0))), mat=MATS["water"])

    # trees on the banks: Poly Haven fir saplings (6-9 m) scaled into a forest edge
    firs = append("fir_sapling_medium", [f"fir_sapling_medium_{k}_LOD1" for k in "abc"] +
                  [f"fir_sapling_medium_{k}_LOD2" for k in "abc"])
    near = [firs[f"fir_sapling_medium_{k}_LOD1"] for k in "abc"]
    far = [firs[f"fir_sapling_medium_{k}_LOD2"] for k in "abc"]
    small = list(append("fir_sapling").values())
    placed = 0
    for _ in range(900):
        a = rng.uniform(math.radians(-10), math.radians(190))
        r = R + rng.uniform(3, 30)
        x, y = cx + math.cos(a) * r / 0.85, cy + math.sin(a) * r
        if y < 4:
            continue
        dist_cam = math.hypot(x, y)
        src = rng.choice(near if dist_cam < 45 else far)
        place(src, (x, y, ground(x, y) - 0.2), rng.uniform(0, 6.28), rng.uniform(1.2, 1.9))
        placed += 1
        if placed > 260:
            break
    for _ in range(40):                                                    # young firs at the shoreline
        a = rng.uniform(math.radians(15), math.radians(165))
        r = R + rng.uniform(0.5, 4)
        x, y = cx + math.cos(a) * r / 0.85, cy + math.sin(a) * r
        place(rng.choice(small), (x, y, ground(x, y) - 0.05), rng.uniform(0, 6.28), rng.uniform(1.5, 3.0))

    # foreground: the morning's cut blocks stacked on the ice (right third), tools, a bucket (left)
    blocks = [((0.62, 5.6, 0.0), (0.62, 0.52, 0.58)), ((1.32, 5.55, 0.0), (0.66, 0.55, 0.56)),
              ((0.98, 5.6, 0.57), (0.6, 0.5, 0.55))]
    for k, ((x, y, z), (sx, sy, sz)) in enumerate(blocks):
        rz = rng.uniform(-0.08, 0.08)
        box(f"block{k}", (x, y, z + sz / 2), (sx, sy, sz), ice_block, 0.04, (0, 0, rz))
        box(f"blocksnow{k}", (x + rng.uniform(-0.04, 0.04), y, z + sz + 0.012), (sx * 0.85, sy * 0.8, 0.025),
            snow, 0.012, (0, 0, rz))
    for x, y, rz in ((4.6, 6.0, 0.4), (-2.4, 8.5, -0.3), (5.6, 9.2, 1.2), (-5.0, 11.8, 0.7)):
        box("block", (x, y, 0.28), (0.62, 0.52, 0.56), ice_block, 0.04, (0, 0, rz))
    axe = append("wooden_axe")["wooden_axe"]
    place(axe, (0.12, 5.25, 0.3), 0.5, 1.0, tilt=(0.3, 0.2))
    saw = append("handsaw_wood")["handsaw_wood"]
    place(saw, (-0.5, 4.4, 0.03), 1.0, 1.4, tilt=(0, math.radians(90)))
    bucket = append("wooden_bucket_01")
    for o in bucket.values():
        place(o, (-1.7 + o.location.x, 4.8 + o.location.y, o.location.z), 0.3)
    crate = append("wooden_crate_01")
    for o in crate.values():
        place(o, (2.4 + o.location.x, 4.8 + o.location.y, o.location.z), 0.25)
    stump = append("tree_stump_01")["tree_stump_01"]
    place(stump, (-9.5, 13.5, -0.25), 1.0, 1.0)
    boulder = append("boulder_01", ["boulder_01_LOD1"])["boulder_01_LOD1"]
    for x, y, s in ((-22, 44, 2.2), (14, 47, 1.6), (-12, 50, 1.4)):
        place(boulder, (x, y, ground(x, y) - 0.3), rng.uniform(0, 6.28), s)

    # the crew along the channel, small in frame
    c = CHANNEL_Y
    WORKERS.extend([                                                      # near edge: sawing; far edge: poling
        ((-5.4, c - 1.3, 0), math.radians(8), MATS["coat_brown"], "saw", "brim"),
        ((-3.6, c - 1.25, 0), math.radians(-6), MATS["coat_grey"], "saw", "cap"),
        ((6.8, c + 1.4, 0), math.radians(200), MATS["coat_navy"], "pole", "brim"),
        ((10.5, c - 1.6, 0), math.radians(40), MATS["coat_brown"], "stand", "cap"),
        ((-10.5, c + 1.5, 0), math.radians(165), MATS["coat_grey"], "pole", "cap"),
    ])
    for x in (-7.5, -1.0, 3.0, 8.5, 13.0):                                # cut blocks floating in the channel
        box("float", (x, c, -0.08), (0.9, 0.7, 0.42), ice_block, 0.03, (0, 0, rng.uniform(-0.1, 0.1)))

    haze((0, 40, 6), (180, 130, 16), 0.0065)
    sun(9, 125, 4.5, color=(1.0, 0.82, 0.62))
    return camera((-1.8, -2.4, 1.0), (-0.6, -2.1, 1.05), (1.2, 14.0, 0.9), lens=55, fstop=2.8,
                  focus=6.2, frames=opt["frames"])


WORKERS = []
POLES = []


def build_workers(t):
    for o in [o for o in bpy.data.objects if o.name.startswith(("worker", "tool"))]:
        bpy.data.objects.remove(o, do_unlink=True)
    for k, (base, facing, coat, pose, hat) in enumerate(WORKERS):
        _, hands = worker(base, facing, coat, pose, hat, t + k * 0.7)
        if pose == "saw":                                                 # long ice saw into the channel
            tube(hands, (hands[0] + 0.1, CHANNEL_Y - 0.3, -0.6), 0.015, 0.015, MATS["iron"], 6).name = "tool"
        elif pose == "pole":                                              # pike pole guiding blocks
            tube(hands, (hands[0] + 1.6 * math.cos(facing + 1.57), hands[1] + 1.6 * math.sin(facing + 1.57),
                         -0.1), 0.02, 0.02, MATS["trousers"], 6).name = "tool"


# ------------------------------------------------------------------------------ engine and device
def setup_render():
    sc = bpy.context.scene
    sc.render.resolution_x, sc.render.resolution_y = opt["w"], opt["h"]
    sc.render.resolution_percentage = 100
    sc.render.fps = 30
    sc.frame_start, sc.frame_end = 1, opt["frames"]
    sc.render.image_settings.file_format = "PNG"
    for vt in ("AgX", "Filmic"):
        try:
            sc.view_settings.view_transform = vt
            break
        except TypeError:
            pass
    for look in ("AgX - Medium High Contrast", "AgX - Base Contrast", "Medium High Contrast", "None"):
        try:
            sc.view_settings.look = look
            break
        except TypeError:
            pass
    sc.view_settings.exposure = 0.15
    device = "GPU (EEVEE)"
    if opt["engine"] == "cycles":
        sc.render.engine = "CYCLES"
        c = sc.cycles
        c.samples = opt["samples"] or 128
        c.use_denoising = True
        c.use_adaptive_sampling = True
        c.max_bounces = 8
        c.volume_bounces = 1
        if hasattr(c, "volume_step_rate"):
            c.volume_step_rate = 4.0
        device = pick_cycles_device(sc)
    else:
        for name in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
            try:
                sc.render.engine = name
                break
            except TypeError:
                pass
        e = sc.eevee
        e.taa_render_samples = opt["samples"] or 64
        for attr, val in (("use_raytracing", True), ("volumetric_end", 140.0), ("volumetric_tile_size", "4"),
                          ("volumetric_samples", 96), ("use_volumetric_shadows", True), ("use_shadows", True),
                          ("shadow_ray_count", 2), ("shadow_step_count", 8), ("use_gtao", True),
                          ("fast_gi_method", "GLOBAL_ILLUMINATION")):
            if hasattr(e, attr):
                try:
                    setattr(e, attr, val)
                except (TypeError, ValueError):
                    pass
        if hasattr(e, "ray_tracing_options"):
            e.ray_tracing_options.resolution_scale = "1"
        try:
            import gpu
            device = f"GPU (EEVEE): {gpu.platform.renderer_get()}"
        except Exception:
            pass
    return device


def pick_cycles_device(sc):
    want = opt["device"]
    if want == "cpu":
        sc.cycles.device = "CPU"
        return "CPU"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    order = ["METAL"] if sys.platform == "darwin" else ["OPTIX", "CUDA", "HIP", "ONEAPI"]
    for kind in order:
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.refresh_devices() if hasattr(prefs, "refresh_devices") else prefs.get_devices()
        gpus = [d for d in prefs.devices if d.type == kind]
        if gpus:
            for d in prefs.devices:
                d.use = d.type == kind
            sc.cycles.device = "GPU"
            return f"GPU ({kind}): " + ", ".join(d.name for d in gpus)
    sc.cycles.device = "CPU"
    if want == "gpu":
        print("! no supported GPU found for Cycles; rendering on the CPU")
    return "CPU"


# ------------------------------------------------------------------------------ run
def main():
    reset()
    {"pond": scene_pond}[opt["scene"]]()
    build_workers(0.0)
    device = setup_render()
    if opt["build"]:
        print("scene built; not rendering (--build)")
        return
    sc = bpy.context.scene
    frames = [1] if opt["still"] else list(range(1, opt["frames"] + 1))
    if not opt["still"]:
        os.makedirs(opt["out"], exist_ok=True)
    times = []
    for f in frames:
        sc.frame_set(f)
        build_workers(f / 30.0)                 # saw strokes and pole moves
        path = opt["out"] if opt["still"] else os.path.join(opt["out"], f"f_{f:04d}.png")
        if opt["still"] and not path.lower().endswith(".png"):
            os.makedirs(path, exist_ok=True)
            path = os.path.join(path, f"{opt['scene']}-{opt['engine']}.png")
        sc.render.filepath = path
        t0 = time.time()
        bpy.ops.render.render(write_still=True)
        times.append(time.time() - t0)
        print(f"frame {f}: {times[-1]:.1f} s -> {path}", flush=True)
    print(f"device: {device}")
    print(f"engine: {opt['engine']}, {opt['w']}x{opt['h']}, samples {opt['samples'] or 'default'}")
    print(f"seconds per frame: {sum(times) / len(times):.1f} (over {len(times)} frame(s))")


if __name__ == "__main__":
    main()
