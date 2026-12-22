"""Human figures in period clothes for the 3D scenes: MakeHuman bodies (CC0) dressed, posed and saved once.

    BLENDER_USER_RESOURCES=assets/_kit/figures/blender_user blender -b -P assets/_kit/figures.py -- [--sheet out.png] [names]

Writes figures/people.blend: one joined, already posed mesh per person (so scenes just append a mesh, no rig,
no add-on needed). The top hats, coat skirts, aprons and turbans are modelled here; the packs have no 1800s clothes.
"""
import math
import os
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

KIT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(KIT, "figures", "people.blend")

BLACK, NAVY, BROWN, GREY = (.016, .016, .02), (.02, .03, .055), (.07, .042, .025), (.09, .09, .095)
OLIVE, CREAM, WHITE, RUST = (.05, .05, .03), (.45, .39, .29), (.62, .6, .56), (.16, .05, .025)
SKIN, SKIN_IN = "middleage_caucasian_male", "young_asian_male"

# Limb directions in the figure's own frame: x = its left, y = behind it (it faces -y), z = up.
STAND = dict(ual=(.22, 0, -1), lal=(.1, -.18, -1), uar=(-.22, 0, -1), lar=(-.1, -.18, -1),
             tl=(.09, -.02, -1), cl=(.02, .05, -1), tr=(-.09, .02, -1), cr=(-.02, .05, -1), spine=(0, 0, 1), head=(0, -.04, 1))


def pose(**k):
    return {**STAND, **k}


POSES = {
    "stand": STAND,
    "resolute": pose(ual=(.42, .25, -1), lal=(-.1, .5, -.75), uar=(-.42, .25, -1), lar=(.1, .5, -.75), head=(0, .03, 1)),
    "look": pose(ual=(.25, .05, -1), uar=(-.35, -.35, -.8), lar=(.35, -.75, .55), tl=(.14, -.1, -1), head=(.05, -.12, 1)),
    "carry": pose(ual=(.2, -.35, -1), lal=(-.1, -1, -.1), uar=(-.2, -.35, -1), lar=(.1, -1, -.1),
                  tl=(.1, -.38, -1), cl=(.02, .2, -1), tr=(-.1, .22, -1), cr=(-.02, .5, -1), spine=(0, .1, 1)),
    "push": pose(ual=(.2, -.9, -.35), lal=(0, -1, .1), uar=(-.2, -.9, -.35), lar=(0, -1, .1), spine=(0, -.6, 1),
                 tl=(.1, -.65, -1), cl=(.02, .25, -1), tr=(-.1, .3, -1), cr=(-.02, .75, -1), head=(0, -.45, 1)),
    "saw": pose(ual=(.15, -.75, -.7), lal=(-.25, -.7, -.8), uar=(-.15, -.75, -.7), lar=(.25, -.7, -.8), spine=(0, -.5, 1),
                tl=(.18, -.4, -1), cl=(.02, .25, -1), tr=(-.14, .12, -1), cr=(-.02, .35, -1), head=(0, -.55, 1)),
    "run": pose(ual=(.3, .75, -.6), lal=(.05, -.6, -.75), uar=(-.25, -.7, -.65), lar=(.1, -.85, .5), spine=(0, -.38, 1),
                tl=(.08, -.9, -.6), cl=(.02, .35, -1), tr=(-.08, .55, -1), cr=(-.02, 1, -.35), head=(0, -.25, 1)),
    "chase": pose(ual=(.4, -.8, -.1), lal=(.1, -.95, .4), uar=(-.3, .6, -.7), lar=(0, -.4, -.9), spine=(0, -.3, 1),
                  tl=(.08, .5, -1), cl=(.02, .95, -.45), tr=(-.08, -.75, -.8), cr=(-.02, .15, -1), head=(0, -.2, 1)),
    "lantern": pose(uar=(-.35, -.75, -.25), lar=(-.05, -.8, .5), ual=(.22, .05, -1), head=(0, -.08, 1)),
    "slump": pose(ual=(.22, -.55, -.85), lal=(-.32, -.8, -.42), uar=(-.22, -.55, -.85), lar=(.32, -.8, -.42), spine=(0, -.42, 1),
                  tl=(.2, -1, .02), cl=(.02, -.12, -1), tr=(-.2, -1, .02), cr=(-.02, -.06, -1), head=(0, -.85, 1)),
    "write": pose(ual=(.3, -.5, -.85), lal=(-.3, -.95, .02), uar=(-.3, -.5, -.85), lar=(.35, -.95, .02), spine=(0, -.22, 1),
                  tl=(.14, -1, -.05), cl=(.02, .05, -1), tr=(-.14, -1, -.05), cr=(-.02, .12, -1), head=(0, -.4, 1)),
    "sit": pose(ual=(.25, -.25, -1), lal=(-.05, -.95, -.35), uar=(-.25, -.25, -1), lar=(.05, -.95, -.35), spine=(0, .03, 1),
                tl=(.12, -1, -.05), cl=(.02, -.15, -1), tr=(-.12, -1, -.05), cr=(-.02, .05, -1), head=(0, -.08, 1)),
    "bar": pose(ual=(.4, -.45, -.85), lal=(-.1, -.95, -.25), uar=(-.3, -.6, -.7), lar=(.1, -.95, .15), spine=(0, -.12, 1), head=(0, -.22, 1)),
    "reach": pose(ual=(.25, -.85, .1), lal=(0, -.95, .35), uar=(-.25, .05, -1), spine=(0, -.2, 1), head=(0, -.1, 1)),
    "awe": pose(ual=(.45, -.5, -.7), lal=(.1, -.8, .55), uar=(-.45, -.5, -.7), lar=(-.1, -.8, .55), head=(0, .1, 1)),
    "point": pose(uar=(-.3, -1, .12), lar=(-.12, -1, .15), ual=(.25, .1, -1), head=(-.05, -.05, 1)),
}

# name: (pose, outfit, options)
PEOPLE = {}


def _p(name, pose_, outfit="gent", **k):
    PEOPLE[name] = (pose_, outfit, k)


for _n in ("stand", "resolute", "look", "run", "slump", "write"):
    _p("tudor_" + _n, _n, "gent", coat=NAVY, trousers=GREY, hat=None if _n in ("slump", "write") else "top", age=.5, hair="short02")
_p("gent_a", "stand", "gent", coat=BLACK, trousers=GREY, hat="top", age=.65, weight=.62)
_p("gent_b", "point", "gent", coat=BROWN, trousers=OLIVE, hat="top", age=.6)
_p("gent_c", "awe", "gent", coat=GREY, trousers=BLACK, hat="top", age=.7)
_p("sheriff_a", "chase", "gent", coat=BLACK, trousers=BLACK, hat="top", age=.6, weight=.6)
_p("sheriff_b", "lantern", "gent", coat=BROWN, trousers=BLACK, hat="top", age=.62)
_p("worker_carry", "carry", "work", coat=BROWN, trousers=OLIVE, hat="cap")
_p("worker_push", "push", "work", coat=GREY, trousers=BROWN, hat="cap", age=.45)
_p("worker_saw", "saw", "work", coat=RUST, trousers=GREY, hat="cap")
_p("worker_saw2", "saw", "work", coat=NAVY, trousers=BROWN, hat="brim", age=.62)
_p("worker_stand", "stand", "work", coat=OLIVE, trousers=BROWN, hat="cap", age=.6)
_p("worker_lantern", "lantern", "work", coat=NAVY, trousers=OLIVE, hat="cap")
_p("barman", "bar", "vest", coat=(.045, .03, .022), trousers=BLACK, hat=None, apron=True, hair="short02", age=.6)
_p("drinker_a", "sit", "gent", coat=RUST, trousers=GREY, hat=None, tails=False, hair="short04", age=.55)
_p("drinker_b", "reach", "gent", coat=BLACK, trousers=GREY, hat="top", age=.6)
_p("cal_a", "stand", "kurta", coat=CREAM, trousers=CREAM, hat="turban", cloth=RUST, race="indian")
_p("cal_b", "awe", "kurta", coat=WHITE, trousers=CREAM, hat="turban", cloth=WHITE, race="indian", age=.6)
_p("cal_c", "point", "kurta", coat=(.3, .22, .12), trousers=CREAM, hat="turban", cloth=(.05, .09, .14), race="indian")
_p("cal_carry", "carry", "kurta", coat=CREAM, trousers=CREAM, hat="turban", cloth=(.3, .1, .03), race="indian", age=.42)
_p("thoreau", "stand", "gent", coat=BROWN, trousers=GREY, hat="brim", age=.5)
_p("thoreau_sit", "write", "gent", coat=BROWN, trousers=GREY, hat=None, hair="short04", age=.5)


def cloth_mat(name, color, rough=.88, scale=420.0):
    m = bpy.data.materials.new(name)
    m.use_fake_user = True                                  # the add-on purges unused data between imports
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Roughness"].default_value = rough
    if "Sheen Weight" in p.inputs:
        p.inputs["Sheen Weight"].default_value = .25
        p.inputs["Sheen Roughness"].default_value = .5
    tc, n, b = (nt.nodes.new(k) for k in ("ShaderNodeTexCoord", "ShaderNodeTexNoise", "ShaderNodeBump"))
    n.inputs["Scale"].default_value = scale
    n.inputs["Detail"].default_value = 3
    b.inputs["Strength"].default_value = .25
    b.inputs["Distance"].default_value = .004
    nt.links.new(tc.outputs["Object"], n.inputs["Vector"])
    nt.links.new(n.outputs["Fac"], b.inputs["Height"])
    nt.links.new(b.outputs["Normal"], p.inputs["Normal"])
    return m


def lathe(name, prof, mat, seg=40, sx=1.0, sy=1.0):
    v, f = [], []
    for r, z in prof:
        for i in range(seg):
            a = 2 * math.pi * i / seg
            v.append((r * sx * math.cos(a), r * sy * math.sin(a), z))
    for k in range(len(prof) - 1):
        for i in range(seg):
            j = (i + 1) % seg
            f.append((k * seg + i, k * seg + j, (k + 1) * seg + j, (k + 1) * seg + i))
    f.append(tuple((len(prof) - 1) * seg + i for i in range(seg)))
    me = bpy.data.meshes.new(name)
    me.from_pydata(v, [], f)
    me.shade_smooth()
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    return o


def hat(kind, mat, cloth=None):
    if kind == "top":
        return lathe("hat", [(.092, .0), (.155, -.004), (.163, .012), (.155, .008), (.099, .012), (.094, .05), (.095, .10),
                             (.103, .15), (.105, .156), (.1, .16), (.02, .16)], mat, sy=1.17)
    if kind == "brim":
        return lathe("hat", [(.092, .0), (.17, -.012), (.178, -.004), (.17, .0), (.1, .012), (.094, .05), (.085, .085),
                             (.05, .097), (.01, .098)], mat, sy=1.17)
    if kind == "cap":
        o = lathe("hat", [(.1, -.012), (.108, .01), (.125, .035), (.122, .055), (.09, .073), (.02, .08)], mat, sy=1.15)
        for q in o.data.vertices:
            if q.co.y < -.05 and q.co.z < .02:
                q.co.y -= .05
                q.co.z -= .012
        return o
    if kind == "turban":
        prof = [(.09, -.012)]
        for k in range(30):                                  # a full, round wrap with shallow folds
            th = math.radians(-60 + 148 * k / 29)
            r0 = .130 * math.cos(th) ** .55 if th > 0 else .130 - .026 * (th / 1.047) ** 2
            prof.append((r0 + .0028 * math.sin(k * 2.1) * min(1, (29 - k) / 5), .034 + (.064 if th > 0 else .048) * math.sin(th)))
        o = lathe("hat", prof + [(.012, .099)], cloth or mat, sy=1.12)
        for q in o.data.vertices:
            q.co.z += .07 * q.co.x
        return o


def aim(rig, bone, d):
    """Point a pose bone along direction d (rig space), keeping its roll."""
    pb = rig.pose.bones[bone]
    bpy.context.view_layer.update()
    m = pb.matrix.copy()
    cur = m.to_3x3() @ Vector((0, 1, 0))
    q = cur.rotation_difference(Vector(d).normalized())
    head = m.to_translation()
    pb.matrix = Matrix.Translation(head) @ (q.to_matrix() @ m.to_3x3()).to_4x4()
    bpy.context.view_layer.update()


def waistline(top, z):
    """Centre and half-widths of the dressed torso at height z, from the posed jacket itself."""
    e = top.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = e.to_mesh()
    idx = {g.index for g in top.vertex_groups if g.name.startswith(("spine", "pelvis", "thigh"))}
    c = [e.matrix_world @ v.co for v in me.vertices if sum(g.weight for g in v.groups if g.group in idx) > .6]     # no sleeves
    e.to_mesh_clear()
    c = [v for v in c if abs(v.z - z) < .035]
    mid = sorted(v.x for v in c)[len(c) // 2]
    c = [v for v in c if abs(v.x - mid) < .23]                    # leave the arms out
    x0, x1, y0, y1 = min(v.x for v in c), max(v.x for v in c), min(v.y for v in c), max(v.y for v in c)
    return Vector(((x0 + x1) / 2, (y0 + y1) / 2, z)), min(.19, (x1 - x0) / 2), min(.15, (y1 - y0) / 2)


def leg_tree(objs):
    """The posed trouser legs (no sleeves), for cloth to rest on."""
    from mathutils.bvhtree import BVHTree
    dg = bpy.context.evaluated_depsgraph_get()
    vs, fs = [], []
    for o in objs:
        e = o.evaluated_get(dg)
        me = e.to_mesh()
        idx = {g.index for g in o.vertex_groups if g.name.startswith(("thigh", "calf", "pelvis"))}
        leg = [sum(g.weight for g in v.groups if g.group in idx) > .5 for v in me.vertices]
        n = len(vs)
        vs += [e.matrix_world @ v.co for v in me.vertices]
        fs += [[n + i for i in p.vertices] for p in me.polygons if all(leg[i] for i in p.vertices)]
        e.to_mesh_clear()
    return BVHTree.FromPolygons(vs, fs) if fs else None


def drape(v, n, rows, tree, gap=.016):
    """Push a skirt grid (rows + 1 rings of n points) out until no leg pokes through, then smooth the push."""
    push = [[0.0] * n for _ in range(rows + 1)]
    dirs = []
    for r in range(rows + 1):
        ring = [Vector(p) for p in v[r * n:(r + 1) * n]]
        mid = sum(ring, Vector()) / n
        row = []
        for i, p in enumerate(ring):
            d = p - mid
            d.z = 0
            dist = d.length
            d.normalize()
            row.append(d)
            hit = tree.ray_cast(mid + d * .7, -d, .7)[0]
            if hit is not None:
                push[r][i] = max(0.0, (hit - mid).length + gap - dist)
        dirs.append(row)
    for r in range(1, rows + 1):                               # cloth hangs: a lower ring keeps most of the push above it
        push[r] = [max(a, b * .97) for a, b in zip(push[r], push[r - 1])]
    push = [[x * min(1, r / 3) for x in q] for r, q in enumerate(push)]      # sewn on at the waist
    for _ in range(3):                                         # widen before smoothing, so smoothing never uncovers the leg
        push = [[max(q[max(0, i - 1):i + 2]) for i in range(n)] for q in push]
    for _ in range(4):
        push = [[sum(q[max(0, i - 1):i + 2]) / len(q[max(0, i - 1):i + 2]) for i in range(n)] for q in push]
    return [tuple(Vector(p) + dirs[k // n][k % n] * push[k // n][k % n]) for k, p in enumerate(v)]


def skirt(rig, mat, top, length, front_gap, flare=1.0, legs=None):
    """The lower half of a frock coat: starts on the jacket's own waist and follows the thighs."""
    pb = rig.pose.bones
    c, rx, ry = waistline(top, pb["spine_01"].head.z + .05)
    tl = (pb["thigh_l"].tail - pb["thigh_l"].head).normalized()
    tr = (pb["thigh_r"].tail - pb["thigh_r"].head).normalized()
    seated = tl.z > -.35 and tr.z > -.35
    if seated:
        front_gap = max(front_gap, 88)                              # tails only: the front falls open
    fwd, bk = min(0, tl.y, tr.y), max(0, tl.y, tr.y)
    seg, rows, v, f = 72, 16, [], []
    for r in range(rows + 1):
        u = r / rows
        for i in range(seg + 1):
            a = math.radians(front_gap + (360 - 2 * front_gap) * i / seg)      # 0 = front (-y)
            x, y = math.sin(a), -math.cos(a)
            side = tl if x > 0 else tr
            fold = 1 + .035 * u * math.sin(a * 8 + 1) + .02 * u * math.sin(a * 17)
            hip = .022 * math.sin(min(1, u * 2.2) * math.pi / 2)
            tuck = .006 if u > .1 else -.010 + .16 * u               # the waist seam lies under the jacket
            px = x * (rx + tuck + hip + .035 * u * flare) * fold
            py = y * (ry + tuck + hip * 1.4 + .035 * u * flare) * fold
            if seated:
                m = Vector((0, (.02 + .10 * u) * max(0, y), -length * (.9 * u)))
                m.z = max(m.z, -.12 - .02 * math.sin(a * 6)) if y > .2 else max(m.z, -.09)
            else:
                lean = (-fwd * -1 * .75 * max(0, -y) if y < 0 else bk * .7 * y) + side.y * .35 * abs(x)
                m = Vector((side.x * .3 * abs(x), lean, -1)) * length * u
            v.append((c.x + px + m.x, c.y + py + m.y, c.z + m.z))
    n = seg + 1
    tree = leg_tree(legs) if legs and not seated else None
    if tree:
        v = drape(v, n, rows, tree)
    for r in range(rows):
        for i in range(seg):
            f.append((r * n + i, r * n + i + 1, (r + 1) * n + i + 1, (r + 1) * n + i))
    me = bpy.data.meshes.new("skirt")
    me.from_pydata(v, [], f)
    me.materials.append(mat)
    o = bpy.data.objects.new("skirt", me)
    bpy.context.collection.objects.link(o)
    if front_gap == 0:                                         # a tunic is closed in front
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=.003)
        bm.to_mesh(me)
        bm.free()
    s = o.modifiers.new("t", "SOLIDIFY")
    s.thickness = .007
    me.shade_smooth()
    return o


def recolor(obj, mat_for):
    """Replace the pack's modern materials: pick by height and by the texture's own shade."""
    me = obj.data
    names = [m.name if m else "" for m in me.materials]
    me.materials.clear()
    mats = mat_for(obj, names)
    for m in mats["all"]:
        me.materials.append(m)
    if mats.get("split"):
        for p in me.polygons:
            p.material_index = mats["split"](p)
    else:
        for p in me.polygons:
            p.material_index = 0


def person(name, HS, LS, TS):
    pose_name, outfit, o = PEOPLE[name]
    data = LS.get_user_data()
    md = TS.get_default_macro_info_dict()
    md.update(gender=1.0, age=o.get("age", .52), muscle=.56, weight=o.get("weight", .5), height=o.get("height", .52), proportions=.6)
    md["race"] = dict(asian=.3, caucasian=.45, african=.25) if o.get("race") else dict(asian=0.0, caucasian=1.0, african=0.0)
    before = set(bpy.data.objects)
    body = HS.create_human(macro_detail_dict=md)
    rig = HS.add_builtin_rig(body, "game_engine")
    skin = SKIN_IN if o.get("race") else (SKIN if o.get("age", .5) < .6 else "old_caucasian_male")
    sd = os.path.join(data, "skins", skin)
    HS.set_character_skin(os.path.join(sd, next(f for f in os.listdir(sd) if f.endswith(".mhmat"))), body, skin_type="MAKESKIN")

    def add(folder, a, kind):
        try:
            return HS.add_mhclo_asset(os.path.join(data, folder, a, a + ".mhclo"), body, asset_type=kind, subdiv_levels=0)
        except Exception as e:
            print("!", name, a, e)

    coat, legs = cloth_mat(name + "_coat", o["coat"]), cloth_mat(name + "_legs", o["trousers"])
    linen, leather = cloth_mat("linen", WHITE, .8), cloth_mat("leather", (.02, .014, .01), .45)
    if outfit in ("gent", "vest"):
        top = add("clothes", "male_elegantsuit01", "Clothes")
    elif outfit == "work":
        top = add("clothes", "toigo_male_suit_tie_and_jacket", "Clothes")
    else:
        top = add("clothes", "toigo_fisherman_sweater", "Clothes")
        lo = add("clothes", "toigo_wool_pants", "Clothes")
        recolor(lo, lambda ob, n: dict(all=[legs]))
    boots = add("clothes", "shoes02", "Clothes")
    if outfit in ("shirt", "kurta"):                         # low shoes: the tops came through the trouser ends
        bm = bmesh.new()
        bm.from_mesh(boots.data)
        bmesh.ops.delete(bm, geom=[q for q in bm.verts if q.co.z > .085], context="VERTS")
        bm.to_mesh(boots.data)
        bm.free()
    recolor(boots, lambda ob, n: dict(all=[leather]))
    add("eyes", "low-poly", "Eyes")
    add("eyebrows", "eyebrow001", "Eyebrows")
    wig = None
    if o.get("hair") or o.get("hat") in ("top", "brim", "cap"):
        wig = add("hair", o.get("hair", "short02"), "Hair")
    if outfit in ("gent", "work", "vest"):
        H = max(v.co.z for v in body.data.vertices)
        # cut the cloth along clean lines first, so the shirt front and the hem have straight edges
        lapel = [((s * .030, 0, .70 * H), Vector((1, 0, -s * .16)).normalized()) for s in (-1, 1)]
        arms = []
        if outfit == "vest":                                 # shirtsleeves: a straight armhole seam where the waistcoat ends
            for sd_ in "lr":
                b = rig.data.bones["upperarm_" + sd_]
                arms.append((b.head_local + (b.tail_local - b.head_local) * .12, (b.tail_local - b.head_local).normalized()))
            gi = {g.index for g in top.vertex_groups if g.name.startswith(("upperarm", "lowerarm", "hand"))}
        bm = bmesh.new()
        bm.from_mesh(top.data)
        for co, no in arms + lapel + [((0, 0, .70 * H), Vector((0, 0, 1))), ((0, 0, .47 * H), Vector((0, 0, 1)))]:
            bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=co, plane_no=no, dist=1e-5)
        bm.to_mesh(top.data)
        bm.free()

        def cut(ob, n):
            wz = .575 * H
            hem = .47 * H

            def f(p):
                c = p.center
                if arms and any((c - co).dot(no) > 0 for co, no in arms):
                    w = [sum(g.weight for g in ob.data.vertices[i].groups if g.group in gi) for i in p.vertices]
                    if sum(w) / len(w) > .35:
                        return 2
                if c.z < hem or (c.z < wz and abs(c.x) < .2 and False):
                    return 1
                if abs(c.x) < .030 + .16 * (c.z - .70 * H) and c.y < 0 and c.z > .70 * H and p.normal.y < -.15:
                    return 2
                return 0
            return dict(all=[coat, legs, linen], split=f)
        recolor(top, cut)
    else:
        recolor(top, lambda ob, n: dict(all=[coat]))
    P = POSES[pose_name]
    chain = [("spine_01", "spine", .45), ("spine_02", "spine", .75), ("spine_03", "spine", 1.0), ("neck_01", "head", .6), ("head", "head", 1.0),
             ("upperarm_l", "ual", 1), ("lowerarm_l", "lal", 1), ("hand_l", "lal", 1), ("upperarm_r", "uar", 1), ("lowerarm_r", "lar", 1),
             ("hand_r", "lar", 1), ("thigh_l", "tl", 1), ("calf_l", "cl", 1), ("thigh_r", "tr", 1), ("calf_r", "cr", 1)]
    flat = {}
    for b in ("foot_l", "foot_r"):
        flat[b] = (rig.data.bones[b].tail_local - rig.data.bones[b].head_local)
    for bone, key, w in chain:
        d = Vector(P[key]).normalized()
        if w < 1:
            d = (Vector((0, 0, 1)) * (1 - w) + d * w).normalized()
        aim(rig, bone, d)
    for side in "lr":
        d = flat["foot_" + side].copy()
        c = Vector(P["c" + side]).normalized()
        if c.z > -.8:                                   # trailing leg: toes point down
            d = (d.normalized() + Vector((0, c.y * .3, -1.1))).normalized()
        aim(rig, "foot_" + side, d)
        for fg, curl in (("index", .5), ("middle", .6), ("ring", .7), ("pinky", .8)):
            for k in ("01", "02", "03"):
                pb = rig.pose.bones.get(f"{fg}_{k}_{side}")
                if pb:
                    pb.rotation_mode = "XYZ"
                    pb.rotation_euler = (curl, 0, 0)
    bpy.context.view_layer.update()
    extra = []
    if outfit in ("gent", "kurta") and o.get("tails", True):
        extra.append(skirt(rig, coat, top, .46 if outfit == "gent" else .5, 20 if outfit == "gent" else 0,
                           legs=[top] if outfit == "gent" else [lo]))
    if o.get("apron"):
        ap = skirt(rig, linen, top, .62, 105, .2)
        c, _, _ = waistline(top, rig.pose.bones["spine_01"].head.z + .05)
        for q in ap.data.vertices:                         # an apron is a back panel turned to the front
            q.co.y = 2 * c.y - q.co.y + .075
        extra.append(ap)
    if o.get("hat"):
        dark = tuple(min(1, x * .7) for x in o["coat"])
        h = hat(o["hat"], cloth_mat(name + "_hat", (.012, .012, .014) if o["hat"] == "top" else dark, .5 if o["hat"] == "top" else .9),
                cloth_mat(name + "_turban", o.get("cloth", WHITE)))
        pb = rig.pose.bones["head"]
        rest = rig.data.bones["head"]
        rel = pb.matrix @ rest.matrix_local.inverted()
        rig.data.pose_position = "REST"                      # this person's own head (age, height and weight are shape keys)
        bpy.context.view_layer.update()
        ev = body.evaluated_get(bpy.context.evaluated_depsgraph_get())
        me = ev.to_mesh(preserve_all_data_layers=True, depsgraph=bpy.context.evaluated_depsgraph_get())
        gi = body.vertex_groups["body"].index
        crown = max((v.co for v in me.vertices if any(g.group == gi for g in v.groups)), key=lambda c: c.z).copy()
        ev.to_mesh_clear()
        rig.data.pose_position = "POSE"
        bpy.context.view_layer.update()
        base = Vector((0, (rest.head_local.y + crown.y) / 2 + .004, crown.z - dict(top=.050, brim=.052, cap=.040, turban=.076)[o["hat"]]))
        h.matrix_world = rel @ Matrix.Translation(base) @ Matrix.Rotation(math.radians(-5), 4, "X")
        extra.append(h)
        if wig:                                              # no hair through the hat
            line = base.z + .012
            bm = bmesh.new()
            bm.from_mesh(wig.data)
            bmesh.ops.delete(bm, geom=[q for q in bm.verts if q.co.z > line], context="VERTS")
            bm.to_mesh(wig.data)
            bm.free()
    # bake pose + modifiers, join to one mesh
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    old = [x for x in bpy.data.objects if x not in before]
    parts = [x for x in old if x.type == "MESH"]
    baked = []
    for x in parts:
        me = bpy.data.meshes.new_from_object(x.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
        me.transform(x.matrix_world)
        b = bpy.data.objects.new("b", me)
        baked.append(b)
    for x in old:
        bpy.data.objects.remove(x, do_unlink=True)
    for b in baked:
        bpy.context.collection.objects.link(b)
    bpy.ops.object.select_all(action="DESELECT")
    for b in baked:
        b.select_set(True)
    bpy.context.view_layer.objects.active = baked[0]
    bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    low = min(v.co.z for v in ob.data.vertices)
    ob.data.transform(Matrix.Translation((0, 0, -low)))
    ob.name = ob.data.name = name
    ob.data.shade_smooth()
    finish(ob)
    if o.get("race"):
        tan(ob)
    return ob


def tan(ob, tint=(.58, .39, .27)):
    """A deeper skin tone: the pack has no Indian skin, so its lighter one is multiplied down."""
    for m in ob.data.materials:
        if not m or not m.name.startswith("Human.") or any(k in m.name for k in ("eyebrow", "low-poly", "short")):
            continue
        nt = m.node_tree
        for p in [n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"]:
            i = p.inputs["Base Color"]
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
            mix.inputs[0].default_value = 1
            mix.inputs[7].default_value = (*tint, 1)
            if i.is_linked:
                nt.links.new(i.links[0].from_socket, mix.inputs[6])
            else:
                mix.inputs[6].default_value = i.default_value
            nt.links.new(mix.outputs[2], i)


def finish(ob):
    """After joining: switch the texture map on again, and remove skin and trouser legs that show through the clothes."""
    from mathutils.bvhtree import BVHTree
    me = ob.data
    if me.uv_layers:                                       # joining onto a part without one (the hat) turns it off: blank skin, no eyes or hair
        me.uv_layers[0].active = me.uv_layers[0].active_render = True
    names = [m.name if m else "" for m in me.materials]
    cloth = {i for i, n in enumerate(names) if n.endswith("_coat") or n.startswith("linen")}
    legs = {i for i, n in enumerate(names) if n.endswith("_legs")}
    body = {i for i, n in enumerate(names) if n.startswith("Human.body")}
    co = [v.co.copy() for v in me.vertices]

    def tree(mats):
        fs = [tuple(p.vertices) for p in me.polygons if p.material_index in mats]
        return BVHTree.FromPolygons(co, fs) if fs else None

    over, coat = tree(cloth | legs), tree({i for i in cloth if names[i].endswith("_coat")})
    hose = tree(legs)
    neck = max((co[i].z for p in me.polygons if p.material_index in cloth for i in p.vertices), default=0) - .09

    def through(t, c, n, depth):                           # just outside a piece of cloth that faces the same way
        hit = t.ray_cast(c + n * .001, -n, depth)
        return hit[0] is not None and hit[1].dot(n) > .2

    def covered(c, n):                                     # the inside of the cloth is right in front of it
        hit = over.ray_cast(c, n, .05)
        return hit[0] is not None and hit[1].dot(n) > .2

    skin = [p for p in me.polygons if p.material_index in body and over and p.center.z < neck]
    gone = {p.index for p in skin if through(over, p.center, p.normal, .015)}
    for _ in range(2):                                     # and the hidden skin around each spot; wrists inside the cuffs stay
        near = {v for i in gone for v in me.polygons[i].vertices}
        gone |= {p.index for p in skin if p.index not in gone and near & set(p.vertices) and covered(p.center, p.normal)}
    gone = sorted(gone | {p.index for p in me.polygons if p.material_index in legs and coat and through(coat, p.center, p.normal, .035)}
                  | {p.index for p in me.polygons if names[p.material_index].startswith("leather") and hose and p.center.z > .07 and through(hose, p.center, p.normal, .03)})
    if gone:
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.faces.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[bm.faces[i] for i in gone], context="FACES")
        bm.to_mesh(me)
        bm.free()
    return len(gone)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    sheet = None
    if "--sheet" in argv:
        k = argv.index("--sheet")
        sheet = os.path.abspath(argv[k + 1])
        del argv[k:k + 2]
    update = "--update" in argv                            # rebuild only the named figures, keep the others in the library
    argv = [a for a in argv if a != "--update"]
    names = argv or list(PEOPLE)
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    from bl_ext.user_default.mpfb.services import HumanService, LocationService, TargetService
    made = []
    for n in names:
        try:
            made.append(person(n, HumanService, LocationService, TargetService))
            print("made", n, len(made[-1].data.vertices), flush=True)
        except Exception:
            import traceback
            traceback.print_exc()
    for im in bpy.data.images:                             # small textures: faces are never close-ups
        if max(im.size) > 1024:
            k = 1024 / max(im.size)
            im.scale(int(im.size[0] * k), int(im.size[1] * k))
            im.pack()
    if update and len(made) == len(names):
        with bpy.data.libraries.load(OUT, link=False) as (src, dst):
            dst.objects = [n for n in src.objects if n in PEOPLE and n not in names]
        made += dst.objects
    if len(made) == len(PEOPLE):
        bpy.data.libraries.write(OUT + ".new", set(made), fake_user=True, compress=True)
        os.replace(OUT + ".new", OUT)                      # a render may be reading the library
        print("wrote", OUT, os.path.getsize(OUT) // 2 ** 20, "MB")
    if sheet:
        cols = 9
        for i, o in enumerate(made):
            o.location = ((i % cols) * 1.25, 0, -(i // cols) * 2.15)
            o.rotation_euler.z = math.radians(35)
            o.color = (.75, .75, .75, 1)
        rows = (len(made) - 1) // cols + 1
        sc = bpy.context.scene
        cd = bpy.data.cameras.new("c")
        cam = bpy.data.objects.new("c", cd)
        sc.collection.objects.link(cam)
        sc.camera = cam
        cd.type = "ORTHO"
        n = min(cols, len(made))
        cd.ortho_scale = max(n * 1.25, 2.2)
        cam.location = ((n - 1) * .625, -12, 1.0 - (rows - 1) * 1.075)
        cam.rotation_euler = (math.pi / 2, 0, 0)
        sc.render.engine = "BLENDER_WORKBENCH"
        sc.display.shading.light = "STUDIO"
        sc.display.shading.color_type = "OBJECT"
        sc.display.shading.show_cavity = True
        sc.render.resolution_x = 1800
        sc.render.resolution_y = int(1800 * rows * 2.15 / cd.ortho_scale)
        sc.view_settings.exposure = 1.5
        sc.render.filepath = sheet
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()
