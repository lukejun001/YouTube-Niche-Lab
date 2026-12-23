"""Lit 3D sets with people, for documentary shots. An episode's sets.py builds each set with these helpers.

    blender -b -P assets/_kit/stage.py -- --sets assets/<ep>/sets.py --shot dock_wide --out <folder> [options]

    --shot a,b,c        which shots (names in SHOTS of sets.py); shots that share a set reuse it
    --test              one frame per shot, at --scale, into <out>/<shot>.png
    --scale 0.5         fraction of 1920x960 (+6% overscan)
    --samples 64        Cycles samples (denoised)
    --engine cycles|eevee

A shot is a camera move. Only a few views along the move are ray traced (about two per second); every view also
gets a depth map and its camera, and warp.py turns those into 30 fps with true parallax. Fog, snow, dust and
glow are added there from depth, so nothing here needs slow volumetrics.
"""
import importlib.util
import json
import math
import os
import random
import sys
import time

import bpy
import numpy as np
from mathutils import Matrix, Vector

KIT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, KIT)
import blender_pro as bp                                                  # noqa: E402
from blender_pro import (append, asset_file, box, grid, hdri_world, image_node, material,  # noqa: E402,F401
                         mesh_object, node, scanned_material, sun)

W, H, OVER = 1920, 960, 1.06
JUNK = ("Sphere", "Plane", "wdg_", "LOD1", "LOD2", "LOD3")
_lib, _people = {}, {}


# ------------------------------------------------------------------ placing things
def root(loc, rot=0.0, scale=1.0, tilt=(0, 0)):
    e = bpy.data.objects.new("root", None)
    bpy.context.scene.collection.objects.link(e)
    e.location, e.rotation_euler, e.scale = loc, (tilt[0], tilt[1], math.radians(rot)), (scale,) * 3
    return e


def prop(name, loc=(0, 0, 0), rot=0.0, scale=1.0, only=None, tilt=(0, 0)):
    """A Poly Haven prop (all its parts, or those whose name contains `only`), sharing meshes between copies."""
    if name not in _lib:
        _lib[name] = [o for o in append(name).values() if o.type == "MESH" and not o.name.startswith(JUNK[:3])
                      and not o.name.split(".")[0].endswith(JUNK[3:])]
    r = root(loc, rot, scale, tilt)
    for s in _lib[name]:
        if only and not any(k in s.name for k in ([only] if isinstance(only, str) else only)):
            continue
        o = s.copy()
        m = s.matrix_basis.copy()
        o.parent = r
        o.matrix_parent_inverse = Matrix()
        o.matrix_basis = m
        bpy.context.scene.collection.objects.link(o)
    return r


def person(name, loc=(0, 0, 0), rot=0.0, scale=1.0):
    """A posed figure from figures/people.blend. It faces -y; rot turns it anticlockwise (degrees)."""
    if name not in _people:
        with bpy.data.libraries.load(os.path.join(KIT, "figures", "people.blend")) as (src, dst):
            if name not in src.objects:
                raise KeyError(f"{name} not in people.blend: {sorted(src.objects)}")
            dst.objects = [name]
        _people[name] = dst.objects[0]
        if name.startswith("cal_"):                             # the pack's skins are all light: warm brown for Bengal
            tone = {"a": (.40, .24, .15), "b": (.50, .31, .20), "c": (.33, .19, .115)}.get(name[4:5], (.42, .26, .16))
            for m in dst.objects[0].data.materials:
                if m and m.name.startswith("Human.") and not m.name.startswith(("Human.low", "Human.eyebrow")):
                    nt = m.node_tree
                    p = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
                    src = p.inputs["Base Color"].links[0].from_socket
                    mul = nt.nodes.new("ShaderNodeVectorMath")
                    mul.operation = "MULTIPLY"
                    mul.inputs[1].default_value = tone
                    nt.links.new(src, mul.inputs[0])
                    nt.links.new(mul.outputs[0], p.inputs["Base Color"])
                    p.inputs["Roughness"].default_value = .5
    o = _people[name].copy()
    o.location, o.rotation_euler, o.scale = loc, (0, 0, math.radians(rot)), (scale,) * 3
    bpy.context.scene.collection.objects.link(o)
    return o


# ------------------------------------------------------------------ light
def lamp(loc, power, color=(1.0, .56, .24), size=.05):
    d = bpy.data.lights.new("lamp", "POINT")
    d.energy, d.color, d.shadow_soft_size = power, color, size
    o = bpy.data.objects.new("lamp", d)
    o.location = loc
    bpy.context.scene.collection.objects.link(o)
    return o


def panel(loc, target, power, color=(.55, .72, 1.0), size=(2, 2)):
    d = bpy.data.lights.new("panel", "AREA")
    d.energy, d.color, d.shape, d.size, d.size_y = power, color, "RECTANGLE", size[0], size[1]
    o = bpy.data.objects.new("panel", d)
    o.location = loc
    o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.collection.objects.link(o)
    return o


def spot(loc, target, power, color=(1, .8, .6), angle=40, blend=.6, size=.1):
    d = bpy.data.lights.new("spot", "SPOT")
    d.energy, d.color, d.spot_size, d.spot_blend, d.shadow_soft_size = power, color, math.radians(angle), blend, size
    o = bpy.data.objects.new("spot", d)
    o.location = loc
    o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.collection.objects.link(o)
    return o


def shaft(a, b, w0, w1, color=(.6, .78, 1.0), strength=.35):
    """A visible beam of light from a to b: soft-edged additive sheets facing the camera side, free to trace."""
    m = bpy.data.materials.new("shaft")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.remove(nt.nodes["Principled BSDF"])
    e, tr, add, at = (nt.nodes.new(k) for k in ("ShaderNodeEmission", "ShaderNodeBsdfTransparent", "ShaderNodeAddShader", "ShaderNodeVertexColor"))
    at.layer_name = "beam"
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = strength / 3
    e.inputs[0].default_value = (*color, 1)
    nt.links.new(at.outputs[0], mul.inputs[0])
    nt.links.new(mul.outputs[0], e.inputs[1])
    nt.links.new(e.outputs[0], add.inputs[0])
    nt.links.new(tr.outputs[0], add.inputs[1])
    nt.links.new(add.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    a, b = Vector(a), Vector(b)
    d = (b - a).normalized()
    up = d.cross(Vector((0, 1, 0))).normalized()               # sheets lie across the view (cameras look along y)
    nx, ny = 24, 20
    for k in range(3):
        off = Vector((0, (k - 1) * .16, 0))
        v, f, c = [], [], []
        for j in range(ny + 1):
            u = j / ny
            w = w0 + (w1 - w0) * u
            for i in range(nx + 1):
                q = i / nx * 2 - 1
                v.append(a + (b - a) * u + up * q * w * 1.25 + off)
                streak = .82 + .18 * math.sin(q * 9 + k * 2) * math.sin(q * 4 + 1)
                c.append(max(0, 1 - q * q) ** 1.6 * streak * min(1, u * 6 + .3) * (1 - u) ** .8)
        for j in range(ny):
            for i in range(nx):
                s = j * (nx + 1) + i
                f.append((s, s + 1, s + nx + 2, s + nx + 1))
        o = mesh_object("shaft", v, f, m)
        lay = o.data.color_attributes.new("beam", "FLOAT_COLOR", "POINT")
        for i, x in enumerate(c):
            lay.data[i].color = (x, x, x, 1)
        o.visible_shadow = o.visible_diffuse = o.visible_glossy = False
        o["no_depth"] = 1


def flat_world(color, strength=1.0):
    w = bpy.data.worlds.new("w")
    bpy.context.scene.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (*color, 1)
    w.node_tree.nodes["Background"].inputs[1].default_value = strength


def sky(low, high, strength=1.0, mid=.18, clouds=0.0, cloud=(1, 1, 1), seed=0.0):
    """A smooth horizon-to-zenith gradient sky: cleaner than a photo when buildings hide most of it."""
    w = bpy.data.worlds.new("w")
    bpy.context.scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    tc, sep, rmp = (nt.nodes.new(k) for k in ("ShaderNodeTexCoord", "ShaderNodeSeparateXYZ", "ShaderNodeValToRGB"))
    nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    nt.links.new(sep.outputs["Z"], rmp.inputs[0])
    rmp.color_ramp.elements[0].color, rmp.color_ramp.elements[0].position = (*low, 1), 0.0
    rmp.color_ramp.elements[1].color, rmp.color_ramp.elements[1].position = (*high, 1), .7
    e = rmp.color_ramp.elements.new(mid)
    e.color = (*[a * .55 + b * .45 for a, b in zip(low, high)], 1)
    out = rmp.outputs[0]
    if clouds:                                                  # long layered cloud banks, flattened toward the horizon
        dv, nz, cr, mx = (nt.nodes.new(k) for k in ("ShaderNodeCombineXYZ", "ShaderNodeTexNoise", "ShaderNodeValToRGB", "ShaderNodeMix"))
        add = nt.nodes.new("ShaderNodeMath")
        add.operation, add.inputs[1].default_value = "ADD", .10
        nt.links.new(sep.outputs["Z"], add.inputs[0])
        for i, ax in enumerate("XY"):
            d = nt.nodes.new("ShaderNodeMath")
            d.operation = "DIVIDE"
            nt.links.new(sep.outputs[ax], d.inputs[0])
            nt.links.new(add.outputs[0], d.inputs[1])
            nt.links.new(d.outputs[0], dv.inputs[i])
        dv.inputs[2].default_value = seed
        nz.inputs["Scale"].default_value, nz.inputs["Detail"].default_value, nz.inputs["Roughness"].default_value = .85, 9, .58
        nz.inputs["Distortion"].default_value = .35
        cr.color_ramp.elements[0].position, cr.color_ramp.elements[1].position = .46, .74
        cr.color_ramp.elements[1].color = (clouds,) * 3 + (1,)
        mx.data_type = "RGBA"
        nt.links.new(dv.outputs[0], nz.inputs["Vector"])
        nt.links.new(nz.outputs["Fac"], cr.inputs[0])
        nt.links.new(cr.outputs[0], mx.inputs[0])
        nt.links.new(out, mx.inputs[6])
        mx.inputs[7].default_value = (*cloud, 1)
        out = mx.outputs[2]
    nt.links.new(out, nt.nodes["Background"].inputs[0])
    nt.nodes["Background"].inputs[1].default_value = strength


def glow(name, color, strength):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Emission Color"].default_value = (*color, 1)
    p.inputs["Emission Strength"].default_value = strength
    return m


def lantern(loc, power=60, rot=0, kind="wooden_lantern_01", scale=1.0, color=(1.0, .5, .18)):
    """A lantern with a visible flame that really lights the set."""
    prop(kind, loc, rot, scale)
    h = {"wooden_lantern_01": .2, "Lantern_01": .13, "vintage_oil_lamp": .2, "wooden_candlestick": .27}[kind] * scale
    k = 12
    prof = [(.0, -.012), (.0065, -.006), (.0085, .003), (.0066, .014), (.0032, .027), (.0, .041)]      # a teardrop, not a bulb
    v = [(q * scale * math.cos(i * math.tau / k), q * scale * math.sin(i * math.tau / k), z * scale) for q, z in prof for i in range(k)]
    f = mesh_object("flame", v, [(j * k + i, j * k + (i + 1) % k, (j + 1) * k + (i + 1) % k, (j + 1) * k + i) for j in range(len(prof) - 1) for i in range(k)],
                    bpy.data.materials.get("flame") or glow("flame", (1, .42, .10), 16))
    f.location = (loc[0], loc[1], loc[2] + h)
    f.visible_shadow = False
    return lamp((loc[0], loc[1], loc[2] + h + .01), power, color, .03 * scale)


# ------------------------------------------------------------------ materials
def ice_mat(name="ice", strength=.35, color=(.42, .74, .95), clear=(.75, .9, 1.0)):
    """Pond ice that carries its own cold light: the one luminous thing in every frame."""
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    tc0, oi = node(nt, "ShaderNodeTexCoord"), node(nt, "ShaderNodeObjectInfo")
    tc = node(nt, "ShaderNodeVectorMath")                      # every block is cut from another place in the ice: its own clouds and cracks
    tc.operation = "MULTIPLY_ADD"
    tc.inputs[1].default_value = (41.3, 67.9, 23.1)
    nt.links.new(oi.outputs["Random"], tc.inputs[0])
    nt.links.new(tc0.outputs["Object"], tc.inputs[2])
    n1 = node(nt, "ShaderNodeTexNoise", Scale=2.6, Detail=9.0, Roughness=.68, Distortion=1.1)
    n2 = node(nt, "ShaderNodeTexVoronoi", Scale=2.3)
    n2.feature = "DISTANCE_TO_EDGE"
    n3 = node(nt, "ShaderNodeTexNoise", Scale=38.0, Detail=4.0)
    n4 = node(nt, "ShaderNodeTexNoise", Scale=2.1, Detail=5.0)            # bends the fractures ...
    n5 = node(nt, "ShaderNodeTexNoise", Scale=1.7, Detail=2.0)            # ... and leaves most of the block clear
    for n in (n1, n3, n4, n5):
        nt.links.new(tc.outputs[0], n.inputs["Vector"])
    add = node(nt, "ShaderNodeVectorMath")
    add.operation = "MULTIPLY_ADD"
    add.inputs[1].default_value = (.7, .7, .7)
    nt.links.new(n4.outputs["Color"], add.inputs[0])
    nt.links.new(tc.outputs[0], add.inputs[2])
    nt.links.new(add.outputs[0], n2.inputs["Vector"])
    crack = node(nt, "ShaderNodeMapRange")
    crack.inputs["From Max"].default_value = .012
    crack.inputs["To Min"].default_value, crack.inputs["To Max"].default_value = 1.0, 0.0
    nt.links.new(n2.outputs["Distance"], crack.inputs["Value"])
    ramp = node(nt, "ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = .36, .72
    ramp.color_ramp.elements[0].color = (*[c * .28 for c in color], 1)
    ramp.color_ramp.elements[1].color = (*clear, 1)
    nt.links.new(n1.outputs["Fac"], ramp.inputs[0])
    mix = node(nt, "ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs[7].default_value = (.93, .98, 1, 1)
    mul = node(nt, "ShaderNodeMath")
    mul.operation = "MULTIPLY"
    patch = node(nt, "ShaderNodeMapRange")
    patch.inputs["From Min"].default_value, patch.inputs["From Max"].default_value = .5, .68
    nt.links.new(n5.outputs["Fac"], patch.inputs["Value"])
    nt.links.new(patch.outputs[0], mul.inputs[1])
    nt.links.new(crack.outputs[0], mul.inputs[0])
    nt.links.new(mul.outputs[0], mix.inputs[0])
    nt.links.new(ramp.outputs[0], mix.inputs[6])
    nt.links.new(mix.outputs[2], p.inputs["Base Color"])
    nt.links.new(mix.outputs[2], p.inputs["Emission Color"])
    p.inputs["Emission Strength"].default_value = strength
    p.inputs["Roughness"].default_value = .16
    p.inputs["Coat Weight"].default_value = .6
    p.inputs["Coat Roughness"].default_value = .06
    b = node(nt, "ShaderNodeBump", Strength=.32, Distance=.02)
    nt.links.new(n3.outputs["Fac"], b.inputs["Height"])
    nt.links.new(b.outputs["Normal"], p.inputs["Normal"])
    return m


def water_mat(color=(.006, .012, .018), rough=.07, scale=1.6, strength=.25):
    m = material("water", color, rough)
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    p.inputs["IOR"].default_value = 1.33
    tc = node(nt, "ShaderNodeTexCoord")
    n = node(nt, "ShaderNodeTexNoise", Scale=scale, Detail=6.0, Roughness=.6)
    b = node(nt, "ShaderNodeBump", Strength=strength, Distance=.25)
    nt.links.new(tc.outputs["Object"], n.inputs["Vector"])
    nt.links.new(n.outputs["Fac"], b.inputs["Height"])
    nt.links.new(b.outputs["Normal"], p.inputs["Normal"])
    return m


def scan(asset, scale=1.0, tint=None, rough=None):
    """Scanned texture projected from all sides (no UVs needed); scale = repeats per metre."""
    key = f"{asset}_{scale}_{tint}"
    m = bpy.data.materials.get(key)
    if m:
        return m
    m = scanned_material(key, asset, scale, tint)
    for n in m.node_tree.nodes:
        if n.type == "TEX_IMAGE":
            n.projection, n.projection_blend = "BOX", .25
        if n.type == "NORMAL_MAP":
            n.inputs["Strength"].default_value = .6
    if rough is not None:
        p = m.node_tree.nodes["Principled BSDF"]
        for l in list(p.inputs["Roughness"].links):
            m.node_tree.links.remove(l)
        p.inputs["Roughness"].default_value = rough
    return m


def jag(o, amount, seed=0, z=True):
    """Knock a machined box out of true, so hand-cut things look hand cut."""
    r = random.Random(seed)
    for v in o.data.vertices:
        v.co += Vector((r.uniform(-1, 1), r.uniform(-1, 1), r.uniform(-1, 1) if z else 0)) * amount
    return o


def ice(loc, size=(.56, .56, .42), rot=0.0, mat=None, seed=0, rough=.02, tilt=(0, 0), bevel=.022):
    """One cut block; loc is the middle of its base."""
    o = box("ice", (loc[0], loc[1], loc[2] + size[2] / 2), size, mat or ice_mat(), bevel=bevel,
            rot=(tilt[0], tilt[1], math.radians(rot)))
    return jag(o, rough, seed)


# ------------------------------------------------------------------ camera, render, depth
def look_matrix(loc, target, roll=0.0):
    q = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y")
    return Matrix.Translation(loc) @ q.to_matrix().to_4x4() @ Matrix.Rotation(math.radians(roll), 4, "Z")


def depth_pass(path):
    """Distance along the view axis per pixel (sky = 1000): one sharp, unlit sample per pixel, without depth of field."""
    import OpenImageIO as oiio
    sc = bpy.context.scene
    vl = bpy.context.view_layer
    cd = sc.camera.data
    ghosts = [o for o in sc.objects if o.get("no_depth") and not o.hide_render]
    im = sc.render.image_settings
    keep = (sc.cycles.samples, sc.cycles.use_denoising, cd.dof.use_dof, sc.cycles.max_bounces, sc.cycles.use_adaptive_sampling, sc.render.filepath,
            im.media_type if hasattr(im, "media_type") else None, im.file_format, im.color_depth, im.color_mode)
    sc.cycles.samples, sc.cycles.use_denoising, cd.dof.use_dof, sc.cycles.max_bounces, sc.cycles.use_adaptive_sampling = 1, False, False, 0, False
    vl.use_pass_z = True
    for o in ghosts:
        o.hide_render = True
    if keep[6] is not None:
        im.media_type = "MULTI_LAYER_IMAGE"
    im.file_format, im.color_depth = "OPEN_EXR_MULTILAYER", "32"
    sc.render.filepath = path + ".exr"
    bpy.ops.render.render(write_still=True)
    for o in ghosts:
        o.hide_render = False
    vl.use_pass_z = False
    sc.cycles.samples, sc.cycles.use_denoising, cd.dof.use_dof, sc.cycles.max_bounces, sc.cycles.use_adaptive_sampling, sc.render.filepath = keep[:6]
    if keep[6] is not None:
        im.media_type = keep[6]
    im.file_format, im.color_mode, im.color_depth = keep[7], keep[9], keep[8]
    f = oiio.ImageInput.open(path + ".exr")
    try:
        k = 0
        while f.seek_subimage(k, 0):
            sp = f.spec()
            hit = [i for i, n in enumerate(sp.channelnames) if n.lower().endswith((".z", "depth.v")) or n == "Z"]
            if hit:
                z = f.read_image(k, 0, hit[0], hit[0] + 1, "float")
                return np.minimum(np.asarray(z, np.float32).reshape(sp.height, sp.width), 1000.0)
            k += 1
        raise RuntimeError("no depth in " + path)
    finally:
        f.close()
        os.remove(path + ".exr")


def depth_map(cam, w, h):
    """Distance along the view axis per pixel, by casting rays (sky = 1000)."""
    dg = bpy.context.evaluated_depsgraph_get()
    sc = bpy.context.scene
    m = cam.matrix_world
    fr = cam.data.view_frame(scene=sc)
    tr, br, bl, tl = [v / -v.z for v in fr]
    o, rm = m.translation, m.to_3x3()
    out = np.full((h, w), 1000.0, np.float32)
    fwd = rm @ Vector((0, 0, -1))
    ghosts = [o for o in sc.objects if o.get("no_depth")]
    for o in ghosts:
        o.hide_viewport = True
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ray = sc.ray_cast
    for j in range(h):
        y = tl.y + (bl.y - tl.y) * (j + .5) / h
        for i in range(w):
            d = rm @ Vector((tl.x + (tr.x - tl.x) * (i + .5) / w, y, -1))
            hit, p, *_ = ray(dg, o, d)
            if hit:
                out[j, i] = (p - o).dot(fwd)
    for g in ghosts:
        g.hide_viewport = False
    return out


def setup(engine, samples, scale):
    sc = bpy.context.scene
    r = sc.render
    r.resolution_x, r.resolution_y = int(W * OVER * scale / 2) * 2, int(H * OVER * scale / 2) * 2
    r.resolution_percentage = 100
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.color_depth = "8"
    sc.view_settings.view_transform = "AgX"
    try:
        sc.view_settings.look = "AgX - Medium High Contrast"
    except TypeError:
        pass
    if engine == "cycles":
        r.engine = "CYCLES"
        c = sc.cycles
        c.device = "CPU"
        c.samples, c.use_adaptive_sampling, c.adaptive_threshold = samples, True, .04
        c.use_denoising, c.denoiser = True, "OPENIMAGEDENOISE"
        c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transmission_bounces = 5, 3, 3, 4
        c.sample_clamp_indirect = 4.0
        c.caustics_reflective = c.caustics_refractive = False
        c.use_light_tree = True
        r.use_persistent_data = True
    else:
        for n in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
            try:
                r.engine = n
                break
            except TypeError:
                pass
        sc.eevee.taa_render_samples = samples
        sc.eevee.use_raytracing = True


def main():
    a = sys.argv[sys.argv.index("--") + 1:]
    opt = dict(sets="", shot="", out="", scale=1.0, samples=64, engine="cycles", test=False, nodepth=False, at=.4)
    i = 0
    while i < len(a):
        k = a[i].lstrip("-")
        if isinstance(opt[k], bool):
            opt[k] = True
        else:
            i += 1
            opt[k] = type(opt[k])(a[i])
        i += 1
    spec = importlib.util.spec_from_file_location("sets", os.path.abspath(opt["sets"]))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["stage"] = sys.modules["__main__"]
    spec.loader.exec_module(mod)
    out = os.path.abspath(opt["out"])
    names = [n for n in mod.SHOTS if not opt["shot"] or n in opt["shot"].split(",")]
    current = None
    for name in sorted(names, key=lambda n: (mod.SHOTS[n]["set"], str(mod.SHOTS[n].get("args", "")), list(mod.SHOTS).index(n))):
        s = mod.SHOTS[name]
        key = (s["set"], json.dumps(s.get("args", {}), sort_keys=True))
        if key != current:
            bpy.ops.wm.read_factory_settings(use_empty=True)
            _lib.clear()
            _people.clear()
            t = time.time()
            getattr(mod, "set_" + s["set"])(**s.get("args", {}))
            current = key
            print(f"set {s['set']} built in {time.time() - t:.0f}s", flush=True)
        setup(opt["engine"], opt["samples"], opt["scale"])
        sc = bpy.context.scene
        sc.view_settings.exposure = s.get("exposure", 0.0)
        cd = bpy.data.cameras.new(name)
        cd.lens, cd.sensor_width, cd.clip_end = s.get("lens", 40), 36 * OVER, 3000
        cam = bpy.data.objects.new(name, cd)
        sc.collection.objects.link(cam)
        sc.camera = cam
        cd.dof.use_dof = bool(s.get("fstop"))
        cd.dof.aperture_fstop = s.get("fstop") or 8
        p0, p1 = Vector(s["cam"][0]), Vector(s["cam"][1])
        t0 = Vector(s["look"][0] if isinstance(s["look"][0], (tuple, list)) else s["look"])
        t1 = Vector(s["look"][1] if isinstance(s["look"][0], (tuple, list)) else s["look"])
        n = 1 if opt["test"] else s.get("keys", 4)
        folder = out if opt["test"] else os.path.join(out, name)
        os.makedirs(folder, exist_ok=True)
        meta = dict(lens=cd.lens, sensor=cd.sensor_width, w=sc.render.resolution_x, h=sc.render.resolution_y, over=OVER, keys=[])
        for k in range(n):
            u = opt["at"] if opt["test"] else (k / (n - 1) if n > 1 else 0)
            loc, tgt = p0.lerp(p1, u), t0.lerp(t1, u)
            cam.matrix_world = look_matrix(loc, tgt, s.get("roll", 0))
            cd.dof.focus_distance = (Vector(s["focus"]) - loc).length if s.get("focus") else (tgt - loc).length
            if hasattr(mod, "animate"):                     # something in the set changes along the move (a time lapse)
                mod.animate(name, u)
            bpy.context.view_layer.update()
            f = os.path.join(folder, f"{name}.png" if opt["test"] else f"k{k:02d}.png")
            meta["keys"].append(dict(u=u, m=[list(r) for r in cam.matrix_world]))
            if os.path.exists(f) and not opt["test"]:
                continue
            t = time.time()
            if not opt["nodepth"] and not opt["test"]:
                np.save(f[:-4] + "_z.npy", depth_pass(f[:-4]).astype(np.float16))
            td = time.time() - t
            sc.render.filepath = f[:-4] + ".tmp.png"
            bpy.ops.render.render(write_still=True)
            os.replace(sc.render.filepath, f)
            print(f"{name} {k + 1}/{n}: {time.time() - t:.0f}s (depth {td:.0f}s)", flush=True)
        if not opt["test"]:
            with open(os.path.join(folder, "shot.json"), "w") as fp:
                json.dump(meta, fp)


if __name__ == "__main__":
    main()
