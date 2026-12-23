"""3D sets and camera moves for "The Man Who Sold Ice to the Tropics" (run through _kit/stage.py).

One idea ties them together: the world is dark and warm, and the ice is the only thing that glows cold.
All of it is reconstruction, not record; the film says so on screen.
"""
import math
import random

from mathutils import Vector

from stage import (box, flat_world, glow, grid, ice, ice_mat, jag, lamp, lantern, material, mesh_object, panel, person,
                   prop, scan, shaft, sky, spot, sun, water_mat)

MOON, FLAME, SUNSET = (.42, .6, 1.0), (1.0, .52, .2), (1.0, .55, .25)


# ------------------------------------------------------------------ shared pieces
def plane(z, x0, x1, y0, y1, mat, nx=1, ny=1, h=None):
    return grid("ground", x0, x1, y0, y1, nx, ny, h or (lambda x, y: z), mat=mat)


def snow_mat():
    return scan("snow_02", .5, (.8, .88, 1.0))


def house(x, y, w, d, h, seed, z=0.0, lit=.3, roof=.55):
    """A brick warehouse: gabled, shuttered, a few windows with a lamp behind them."""
    r = random.Random(seed)
    wall = scan("medieval_red_brick", .5, (.5, .42, .4))
    box("wall", (x, y, z + h / 2), (w, d, h), wall, bevel=.02)
    e = .25
    top = h + w * roof
    v = [(x - w / 2 - e, y - d / 2 - e, z + h - .12), (x, y - d / 2 - e, z + top), (x + w / 2 + e, y - d / 2 - e, z + h - .12),
         (x - w / 2 - e, y + d / 2 + e, z + h - .12), (x, y + d / 2 + e, z + top), (x + w / 2 + e, y + d / 2 + e, z + h - .12)]
    o = mesh_object("roof", v, [(0, 1, 4, 3), (1, 2, 5, 4), (0, 2, 1), (3, 4, 5)], snow_mat())
    for p in o.data.polygons:
        p.use_smooth = False
    frame, dark, warm = material("shutter", (.03, .035, .04), .7), material("pane", (.01, .012, .016), .15), glow("window", (1, .5, .16), 5)
    n, rows = max(2, int(w / 1.7)), max(1, int(h / 2.4))
    for j in range(rows):
        for i in range(n):
            wx, wz = x - w / 2 + w * (i + .5) / n, z + 1.5 + j * 2.4
            on = r.random() < lit
            box("frame", (wx, y - d / 2 - .02, wz), (.95, .1, 1.35), frame, bevel=.01)
            box("pane", (wx, y - d / 2 - .06, wz), (.74, .06, 1.14), warm if on else dark, bevel=0)
            box("bar", (wx, y - d / 2 - .1, wz), (.04, .03, 1.14), frame, bevel=0)
            box("bar", (wx, y - d / 2 - .1, wz + .1), (.74, .03, .04), frame, bevel=0)


def stack(x, y, z, nx, ny, nz, s=(.56, .56, .42), seed=0, drop=.0, gap=.02, mat=None):
    r = random.Random(seed)
    for k in range(nz):
        for j in range(ny):
            for i in range(nx):
                if r.random() < drop * (k + 1) / nz:
                    continue
                ice((x + (i - (nx - 1) / 2) * (s[0] + gap), y + (j - (ny - 1) / 2) * (s[1] + gap), z + k * (s[2] + .006)), s,
                    r.uniform(-2, 2), seed=seed * 97 + k * 31 + j * 7 + i, mat=mat, rough=.012)


def ship(x, y, z, rot, which="dutch_ship_large_01", sails=True):
    r = prop(which, (x, y, z), rot, only=None if sails else ("hull", "rigging"))
    canvas = scan("hessian_230", .5, (1.0, .93, .80))                      # the scan's sails are in rags; these were working ships
    for o in r.children:
        if "sails" in o.name:
            o.data = o.data.copy()
            o.data.materials.clear()
            o.data.materials.append(canvas)
        for m in o.data.materials:                                         # its bolts are painted as mirrors: make them plain dark iron
            b = m and "hull" in m.name and next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if b and b.inputs["Metallic"].links:
                nt, iron = m.node_tree, m.node_tree.nodes.new("ShaderNodeMix")
                iron.data_type = "RGBA"
                nt.links.new(b.inputs["Metallic"].links[0].from_socket, iron.inputs[0])          # the metal map says where the bolts are
                nt.links.new(b.inputs["Base Color"].links[0].from_socket, iron.inputs[6])
                iron.inputs[7].default_value = (.022, .018, .015, 1)
                nt.links.new(iron.outputs[2], b.inputs["Base Color"])
                for k, v in (("Metallic", 0.0), ("Roughness", .82)):
                    for ln in list(b.inputs[k].links):
                        m.node_tree.links.remove(ln)
                    b.inputs[k].default_value = v
    return r


def quay(x0=-22, x1=22, y0=-9, y1=2.0, wet=True):
    plane(0, x0, x1, y0, y1, scan("cobblestone_floor_04", .66, (.62, .66, .74), .34 if wet else None))
    box("kerb", ((x0 + x1) / 2, y1 + .2, -.06), (x1 - x0, .55, .32), scan("castle_brick_07", .4, (.55, .56, .6)), bevel=.03)
    box("wall", ((x0 + x1) / 2, y1 + .3, -1.4), (x1 - x0, .4, 2.6), scan("castle_brick_07", .4, (.4, .42, .45)), bevel=.03)
    r = random.Random(4)
    for i in range(int((x1 - x0) / 5)):
        bx = x0 + 2.5 + i * 5
        box("bollard", (bx, y1 - .25, .32), (.26, .26, .66), scan("old_planks_02", 1.0, (.5, .5, .5)), bevel=.05)
    for _ in range(26):                                                    # trodden snow in patches
        cx, cy, w = r.uniform(x0, x1), r.uniform(y0, y1 - .4), r.uniform(.5, 1.7)
        n = 22
        v = [(cx, cy, .035)] + [(cx + w * math.cos(a * math.tau / n) * r.uniform(.7, 1.1), cy + w * .6 * math.sin(a * math.tau / n) * r.uniform(.7, 1.1),
                                 .004) for a in range(n)]
        mesh_object("snow", v, [(0, i + 1, (i + 1) % n + 1) for i in range(n)], snow_mat())


# ------------------------------------------------------------------ sets
def set_dock(mode="load"):
    """Boston, February 1806, before dawn: a ship, a stack of glowing ice, men with lanterns."""
    sky((.10, .13, .20), (.012, .02, .045), .55, clouds=.8, cloud=(.13, .16, .23), seed=6)
    sun(24, 205, 1.5, MOON, 2)
    panel((-14, 9, 13), (0, 0, 0), 2600, MOON, (9, 5))
    quay()
    plane(-1.5, -90, 90, 2.4, 160, water_mat())
    ship(1.5, 8.1, -1.5, 90)
    ship(-34, 30, -1.5, 70, "dutch_ship_medium", sails=False)
    ship(30, 42, -1.5, 110, "dutch_ship_medium", sails=False)
    for i, (x, w, h) in enumerate(((-19, 6, 7), (-12.6, 5.4, 5.2), (13.5, 6, 6.4), (20, 5.6, 5))):
        house(x, -11 if abs(x) > 100 else 60 + i, w * 2.2, 5, h * 1.5, i, -1.4, .35)
    if mode == "load":
        stack(-1.6, -.4, 0, 4, 2, 3, seed=3, drop=.35)
        lamp((-1.6, -.9, 1.9), 15, (.45, .75, 1.0), .5)
        ice((.95, -1.2, 0), rot=18, seed=5)
        ramp = box("ramp", (3.35, 2.5, .62), (1.15, 4.4, .09), scan("old_planks_02", .8, (.6, .55, .5)), rot=(math.radians(17), 0, 0))
        for i in range(8):
            box("cleat", (3.35, .75 + i * .5, .14 + i * .153), (1.1, .06, .05), ramp.data.materials[0], bevel=.005, rot=(math.radians(17), 0, 0))
        w = person("worker_carry", (3.35, 1.9, .42), 180)
        ice((3.35, 2.52, 1.36), (.52, .42, .34), 4, seed=8)
        person("worker_carry", (2.1, -1.3, 0), 118)
        ice((2.62, -1.02, .92), (.42, .5, .34), 28, seed=9)
        person("worker_push", (-3.55, -.75, 0), 95)
        person("worker_lantern", (.55, .85, 0), 215)
        lantern((.18, .12, 1.32), 70)
        person("tudor_look", (-.6, -3.1, 0), 158)
        person("gent_a", (5.6, -2.2, 0), 62)
        person("gent_b", (6.4, -1.5, 0), 40)
        lantern((4.8, .9, 0), 45)
        prop("wine_barrel_01", (6.6, .8, 0), 20)
        prop("wine_barrel_01", (7.35, .5, 0), 70)
        prop("wooden_crate_02", (-5.6, .7, 0), 12)
        prop("wooden_crate_02", (-5.5, .75, .46), 40)
        lantern((-5.5, .75, .93), 38)
    else:                                                                  # 1815: the sheriffs
        person("tudor_run", (-1.2, -1.4, 0), 98)
        person("sheriff_a", (-5.4, -1.9, 0), 97)
        person("sheriff_b", (-6.9, -.9, 0), 95)
        lantern((-6.15, -.98, 1.25), 95)
        person("sheriff_a", (-8.6, -2.3, 0), 92)
        box("ramp", (3.35, 2.5, .62), (1.15, 4.4, .09), scan("old_planks_02", .8, (.6, .55, .5)), rot=(math.radians(17), 0, 0))
        person("worker_lantern", (4.4, .7, 0), 285)
        lantern((3.7, .95, 1.32), 80)
        stack(7.4, .3, 0, 2, 2, 2, seed=6)
        prop("wine_barrel_01", (-3.2, .9, 0), 20)


def set_hold(full=1):
    """Below deck: ice packed like masonry."""
    flat_world((.02, .03, .05), .35)
    wood = scan("dark_wooden_planks", .55, (.62, .52, .45))
    plane(0, -5, 5, -7, 7, scan("old_planks_02", .6, (.5, .43, .36)))
    plane(2.75, -5, 5, -7, 7, wood)
    for s in (-1, 1):
        n = 12
        v, f = [], []
        for j in range(2):
            for i in range(n + 1):
                a = i / n
                v.append((s * (2.5 + 1.25 * math.sin(a * 1.7)), -7 + 14 * j, a * 2.8))
        f = [(i, i + 1, n + 2 + i, n + 1 + i) for i in range(n)]
        mesh_object("hull", v, f, wood)
        for k in range(8):                                                 # ribs
            for i in range(7):
                a = (i + .5) / 7
                box("rib", (s * (2.42 + 1.25 * math.sin(a * 1.7)), -6 + k * 1.7, a * 2.8), (.2, .22, .46), wood, bevel=.02, rot=(0, s * .42 * math.cos(a * 1.7), 0))
    for k in range(8):
        box("beam", (0, -6 + k * 1.7, 2.62), (7.4, .24, .24), wood, bevel=.03)
    for i in range(17):
        box("bulkhead", (-4 + i * .5, 5.75, 1.4), (.48, .12, 2.9), wood, bevel=.012)
    r = random.Random(2)
    stack(-1.05, 4.0, 0, 3, 3, 5, seed=1)
    stack(1.35, 4.35, 0, 4, 3, 5, seed=2, drop=.12)
    stack(2.25, 1.6, 0, 2, 3, 3, seed=5, drop=.35)
    stack(-2.25, .9, 0, 2, 3, 2, seed=7, drop=.3)
    straw = scan("hessian_230", 1.2, (1.0, .74, .42))
    for _ in range(420):                                                   # shavings underfoot
        x, y = r.uniform(-2.7, 2.7), r.uniform(-4, 3)
        jag(box("shaving", (x, y, .015), (r.uniform(.04, .13), .018, .006), straw, bevel=0, rot=(r.uniform(-.3, .3), r.uniform(-.3, .3), r.uniform(0, 6))), .006, _)
    lamp((-.2, 3.0, 1.2), 15, (.45, .75, 1.0), .7)
    lamp((1.8, .6, 1.3), 10, (.45, .75, 1.0), .5)
    person("tudor_resolute", (-.25, .35, 0), 178)
    lantern((.85, -.2, 1.75), 55)
    box("hook", (.85, -.2, 2.35), (.012, .012, .45), material("iron", (.02, .02, .02), .5, Metallic=1.0), bevel=0)
    prop("wooden_ladder", (-1.9, -1.2, 0), 80)


def sea(z, wind, height, mat, seed=1, chop=1.15):
    """Wind-driven waves (Blender's ocean spectrum), three tiles each way."""
    import bpy
    me = bpy.data.meshes.new("sea")
    o = bpy.data.objects.new("sea", me)
    bpy.context.scene.collection.objects.link(o)
    m = o.modifiers.new("ocean", "OCEAN")
    m.geometry_mode, m.repeat_x, m.repeat_y = "GENERATE", 5, 5
    m.resolution = m.viewport_resolution = 13
    m.spatial_size, m.wind_velocity, m.wave_scale, m.choppiness, m.random_seed, m.time = 62, wind, height, chop, seed, 3.0
    m.wave_alignment, m.wave_direction, m.wave_scale_min = .55, math.radians(70), .02
    o.location = (-124, -45, z)
    me.materials.append(mat)
    return o


def set_sea(light="dusk", which="dutch_ship_large_01"):
    """One ship, a great deal of water."""
    if light == "dusk":
        sky((.66, .36, .15), (.03, .06, .13), .85, .12, clouds=.7, cloud=(.74, .36, .20), seed=1)
        sun(5, 158, 2.4, SUNSET, 1.2)
        w = water_mat((.01, .02, .03), .06, 5.0, .08)
    else:
        sky((.20, .27, .33), (.03, .05, .08), .7, .2, clouds=.9, cloud=(.05, .07, .09), seed=4)
        sun(38, -40, 1.1, (.7, .82, 1), 8)
        w = water_mat((.012, .026, .034), .10, 5.0, .12)
    sea(0, 9 if light == "dusk" else 17, .9 if light == "dusk" else 2.6, w)
    o = ship(0, 14, -1.1, 78, which)
    o.rotation_euler[1] = math.radians(4 if light == "dusk" else 9)
    o.rotation_euler[0] = math.radians(0 if light == "dusk" else -4)
    lamp((-13.5, 12, 6.2), 220, FLAME, .2)


def palm(x, y, z, h, seed):
    """A coconut palm: leaning ringed trunk, drooping fronds cut into leaflets."""
    r = random.Random(seed)
    bark, leaf = material("palmbark", (.16, .115, .075), .9), material("palmleaf", (.035, .075, .018), .55)
    lean, a0 = r.uniform(.10, .26) * h, r.uniform(0, 6.28)
    v, f, n, m = [], [], 10, 16
    top = None
    for j in range(m + 1):
        u = j / m
        c = Vector((x + lean * u ** 2 * math.cos(a0), y + lean * u ** 2 * math.sin(a0), z + h * u))
        q = (.17 - .08 * u) * (1 + .07 * (j % 2)) + .10 * max(0, .08 - u) / .08
        v += [(c.x + q * math.cos(i * math.tau / n), c.y + q * math.sin(i * math.tau / n), c.z) for i in range(n)]
        top = c
    f = [(j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i) for j in range(m) for i in range(n)]
    mesh_object("trunk", v, f, bark)
    v, f = [], []
    for k in range(17):
        a, up, ln = k * 2.4 + r.uniform(-.2, .2), r.uniform(-.15, 1.0), r.uniform(1.9, 2.7) * h / 6
        d, side = Vector((math.cos(a), math.sin(a), 0)), Vector((-math.sin(a), math.cos(a), 0))
        for i in range(34):
            u = (i + 1) / 34
            p = top + d * ln * u * (1 - .18 * u) + Vector((0, 0, ln * (up * u * .8 - (.55 + .45 * up) * u ** 2 * 1.15)))
            w = ln * .30 * math.sin(math.pi * min(1, u * .93 + .07)) ** .7
            for sg in (-1, 1):
                tip = p + side * sg * w * .86 + d * w * .55 - Vector((0, 0, w * r.uniform(.25, .55)))
                b = len(v)
                e = d * ln * .017
                v += [tuple(p - e), tuple(p + e), tuple(tip)]
                f.append((b, b + 1, b + 2))
    o = mesh_object("fronds", v, f, leaf)
    for q in o.data.polygons:
        q.use_smooth = False


def hill(x, y, z, rad, h, color, seed, n=90):
    """A far green mountain: ridged, softened by the air in front of it."""
    from mathutils import noise
    m = material(f"hill{seed}", color, 1.0)

    def f(a, b):
        q = math.hypot((a - x) / rad, (b - y) / rad)
        rd = noise.fractal(Vector((a / rad * 2.6, b / rad * 2.6, seed)), 1.0, 2.1, 6)
        return z + h * max(0, 1 - q) ** 1.15 * (1 + .55 * rd) - .2 * (q > 1)
    grid("hill", x - rad, x + rad, y - rad, y + rad, n, n, f, mat=m)


def casa(x, y, w, d, h, rot, seed, z=0.0):
    """A plastered colonial house with a hipped tile roof and louvred shutters."""
    import bpy
    r = random.Random(seed)
    before = set(bpy.data.objects)
    wall = scan("grey_plaster_02", .35, r.choice(((1.5, 1.22, .86), (1.45, 1.35, 1.15), (1.35, .92, .66))))
    tile = scan("medieval_red_brick", 1.4, (1.1, .62, .42))
    sh, dark = material("louvre", (.07, .16, .15), .7), material("pane", (.01, .012, .016), .3)
    box("wall", (0, 0, h / 2), (w, d, h), wall, bevel=.03)
    box("band", (0, 0, h * .52), (w + .08, d + .08, .12), wall, bevel=.01)
    e, t = .45, w * .26
    v = [(-w / 2 - e, -d / 2 - e, h), (w / 2 + e, -d / 2 - e, h), (w / 2 + e, d / 2 + e, h), (-w / 2 - e, d / 2 + e, h),
         (-w / 2 + d * .5, 0, h + t), (w / 2 - d * .5, 0, h + t)]
    o = mesh_object("roof", v, [(0, 1, 5, 4), (1, 2, 5), (2, 3, 4, 5), (3, 0, 4)], tile)
    for p in o.data.polygons:
        p.use_smooth = False
    n = max(2, int(w / 1.9))
    for j in range(2):
        for i in range(n):
            wx, wz = -w / 2 + w * (i + .5) / n, h * (.26 + .49 * j)
            box("pane", (wx, -d / 2 - .02, wz), (.72, .08, 1.35), dark, bevel=0)
            for sg in (-1, 1):
                box("shutter", (wx + sg * .58, -d / 2 - .06, wz), (.38, .05, 1.4), sh, bevel=.006)
    from mathutils import Matrix
    m = Matrix.Translation((x, y, z)) @ Matrix.Rotation(math.radians(rot), 4, "Z")
    bpy.context.view_layer.update()
    for o in set(bpy.data.objects) - before:
        o.matrix_world = m @ o.matrix_world


def ice_saw(x, y, z, rot=0):
    """A pond saw: a long toothed blade held upright by a cross handle."""
    iron, wood = material("sawiron", (.20, .21, .23), .35, Metallic=1.0), scan("old_planks_02", 1.0, (.6, .45, .35))
    a = math.radians(rot)
    v, f, n = [], [], 26
    for i in range(n + 1):
        u = i / n
        w = .11 - .03 * u
        tooth = .022 if i % 2 else 0
        for q in (0, w + tooth):
            v.append((x + math.cos(a) * q, y + math.sin(a) * q, z + 1.0 - 1.35 * u))
    f = [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(n)]
    o = mesh_object("blade", v, f, iron)
    t = o.modifiers.new("t", "SOLIDIFY")
    t.thickness = .008
    for q in o.data.polygons:
        q.use_smooth = False
    box("handle", (x + .04 * math.cos(a), y + .04 * math.sin(a), z + 1.03), (.42, .035, .035), wood, bevel=.012, rot=(0, 0, a + math.pi / 2))


def animate(name, u):
    """Changes inside a set along the camera move. quay_lapse: an afternoon passes, the ice goes and he stays."""
    import bpy
    if name != "quay_lapse":
        return
    for o in bpy.data.objects:
        if o.name.startswith(("ice", "puddle")) or o.type == "LIGHT" and o.data.type == "SUN":
            if "s0" not in o:
                o["s0"], o["r0"] = list(o.scale), list(o.rotation_euler)
            if o.type == "LIGHT":
                o.rotation_euler = (o["r0"][0], o["r0"][1], o["r0"][2] + math.radians(-34 + 76 * u))
            elif o.name.startswith("puddle"):
                o.scale = [o["s0"][0] * (.25 + .8 * u), o["s0"][1] * (.25 + .8 * u), o["s0"][2]]
            else:
                xy, z = 1.16 - .62 * u ** 1.3, 1.75 - 1.62 * u ** .85
                o.scale = [o["s0"][0] * xy, o["s0"][1] * xy, o["s0"][2] * z]


def set_quay(lapse=False):
    """Martinique: hot, bright, empty, and nobody to buy."""
    sky((.98, .74, .46), (.10, .30, .55), .85, .16, clouds=.75, cloud=(1.25, 1.05, .82), seed=2)
    sun(33, 128, 5.2, (1.0, .80, .52), .8)
    plane(0, -90, 90, -70, 3.0, scan("coast_sand_01", .16, (1, .86, .66)))
    hill(70, 250, -2, 150, 78, (.10, .16, .09), 3)
    hill(-120, 290, -2, 120, 40, (.12, .17, .12), 5)
    hill(-120, -60, -1, 75, 40, (.07, .12, .045), 7)
    for i, (x, y, w, a) in enumerate(((-21, -9, 9, 72), (-23, -20, 10, 60), (-19, -31, 9, 40), (-33, -3, 9, 85), (17, -14, 9, -35))):
        casa(x, y, w, 6, 6.2, a, i)
    for i, (x, y, h) in enumerate(((-11.5, -3.6, 6.4), (-13.2, -7.2, 7.4), (-9.6, -10.5, 5.6), (-15.5, -1.0, 6.8), (11.0, .6, 6.6), (13.2, -1.6, 7.6), (10.2, -4.2, 5.8), (16.5, 1.4, 7.0))):
        palm(x, y, 0, h, i)
    deck = scan("old_planks_02", .62, (.95, .82, .66))
    r = random.Random(3)
    for i in range(46):
        jag(box("plank", (-6.6 + i * .29, .2, .11), (.27, 6.2, .07), deck, bevel=.008, rot=(0, 0, r.uniform(-.008, .008))), .006, i)
    plane(-.9, -120, 120, 3.0, 190, water_mat((.012, .17, .19), .06, 1.3, .22))
    ship(9, 26, -1.1, 118, "dutch_ship_medium")
    m = ice_mat("ice_hot", .12, (.40, .72, .92))
    wet = material("wet", (.045, .03, .02), .04)
    for k, (x, y, s, sx) in enumerate(((-.2, -.6, .5, 1), (.55, -.35, .42, .9), (.1, .25, .46, 1.1), (-.85, .1, .3, .8), (1.2, .4, .2, .8))):
        b = ice((x, y, .13), (.56 * sx, .54, s), k * 17, m, k, .05)       # shrunken, slumped blocks
        for v in b.data.vertices:
            if v.co.z > 0:
                v.co.x *= .82
                v.co.y *= .8
        sub = b.modifiers.new("soft", "SUBSURF")
        sub.levels = sub.render_levels = 3
    n = 90
    v = [(.1, -.1, .152)] + [(.1 + (1.75 + .34 * math.sin(a * 3 * math.tau / n) + .22 * math.sin(a * 7 * math.tau / n + 1)) * math.cos(a * math.tau / n),
                             -.15 + (1.15 + .22 * math.sin(a * 5 * math.tau / n)) * math.sin(a * math.tau / n), .149) for a in range(n)]
    mesh_object("puddle", v, [(0, i + 1, (i + 1) % n + 1) for i in range(n)], wet)
    person("tudor_resolute", (-1.9, -1.0, .145), 118)
    for x, y, a in ((-5.4, 1.5, 0), (-4.6, 1.9, 40), (-5.0, .8, 80), (4.4, 2.0, 10), (5.2, 1.6, 60)):
        prop("wine_barrel_01", (x, y, .145), a)
    prop("wooden_crate_02", (4.7, .6, .145), 25)
    prop("wooden_crate_02", (3.5, 2.3, .145), 80)
    person("worker_stand", (6.1, .3, 0), 80)
    person("gent_a", (7.0, .1, 0), 285)


def set_cell():
    """Debtors' prison."""
    flat_world((.05, .08, .13), .55)
    stone = scan("castle_brick_07", .42, (.52, .55, .6))
    plane(0, -2.6, 2.6, -4.5, 2.2, scan("cobblestone_floor_04", .5, (.4, .42, .45), .5))
    box("back", (0, 2.35, 1.8), (5.6, .3, 3.8), stone, bevel=0)
    box("l", (-2.55, -1, 1.8), (.3, 7, 3.8), stone, bevel=0)
    # right wall in four pieces around a barred window
    box("r1", (2.55, -2.6, 1.8), (.3, 4.4, 3.8), stone, bevel=0)
    box("r2", (2.55, 1.35, 1.8), (.3, 1.9, 3.8), stone, bevel=0)
    box("r3", (2.55, 0, .95), (.3, 1.0, 2.1), stone, bevel=0)
    box("r4", (2.55, 0, 3.35), (.3, 1.0, .8), stone, bevel=0)
    box("top", (0, -1, 3.7), (5.6, 7, .2), stone, bevel=0)
    iron = material("iron", (.015, .015, .017), .5, Metallic=1.0)
    for i in range(4):
        box("bar", (2.5, -.34 + i * .23, 2.5), (.035, .035, 1.0), iron, bevel=0)
    for i in range(16):                                                    # the door side: bars toward the camera
        box("gate", (-2.4 + i * .32, -3.3, 1.8), (.045, .045, 3.7), iron, bevel=.008)
    for z in (.5, 1.9, 3.2):
        box("gate", (0, -3.3, z), (5, .06, .07), iron, bevel=.008)
    spot((6.6, .1, 6.1), (-.6, .2, .1), 9000, (.62, .78, 1.0), 30, .3, .12)
    shaft((2.4, .3, 2.55), (-.35, 1.08, .02), .34, .75, (.55, .75, 1.0), .42)      # passes behind him, so no sheet cuts through his arms
    panel((-2.2, -2.6, 3.3), (0, .5, .8), 45, MOON, (1.5, 1.5))
    lamp((1.7, -.2, .25), 14, (.6, .78, 1.0), .5)
    prop("old_bed_frame", (-1.75, 1.0, 0), 0)
    prop("wooden_stool_01", (.02, .62, 0), 0, 1.0)
    person("tudor_slump", (0, .55, -.02), 28)
    prop("wooden_bucket_01", (1.5, 1.5, 0), 40)
    prop("wooden_bowl_01", (.95, -.35, 0), 0)
    lamp((-2.6, -5.2, 1.9), 90, FLAME, .1)


def set_desk(mode="write"):
    """A desk at night. `type`: two words of metal type; `write`: the man doing his sums."""
    flat_world((.02, .03, .05), .25)
    wood = scan("dark_wooden_planks", .8, (.6, .46, .38))
    if mode == "type":
        import bpy
        paper = scan("grey_plaster_02", 1.4, (1.0, .88, .68), .9)
        plane(0, -3, 3, -2, 2, paper)
        c = bpy.data.curves.new("t", "FONT")
        c.body, c.align_x, c.align_y, c.size, c.extrude, c.bevel_depth, c.space_character = "\u201cNO JOKE.\u201d", "CENTER", "CENTER", .62, .055, .006, 1.05
        import os
        for f in ("C:/Windows/Fonts/BOD_B.TTF", "C:/Windows/Fonts/georgiab.ttf", "C:/Windows/Fonts/timesbd.ttf"):
            if os.path.exists(f):
                c.font = bpy.data.fonts.load(f)
                break
        o = bpy.data.objects.new("t", c)
        o.location = (0, 0, .055)
        bpy.context.scene.collection.objects.link(o)
        c.materials.append(material("type", (.50, .40, .30), .34, Metallic=.9))
        spot((-2.6, 1.9, 1.15), (0, 0, 0), 420, (1, .62, .32), 62, .8, .05)
        panel((0, 2.2, 1.5), (0, 0, 0), 60, (1, .82, .62), (3.5, .5))
        panel((1.6, -2.4, 1.2), (0, 0, 0), 30, MOON, (2.2, .6))
        return
    plane(0, -5, 5, -4, 3, wood)
    wall = scan("grey_plaster_02", .5, (.34, .40, .38))
    box("wall", (0, 2.2, 1.6), (9, .2, 3.4), wall, bevel=0)
    prop("wooden_table_02", (0, 0, 0), 0, 1.0)
    prop("ArmChair_01", (0, .78, 0), 0)
    person("tudor_write", (0, .72, .05), 0)
    paper = material("paper", (.62, .54, .4), .85)
    r = random.Random(5)
    for i in range(9):
        box("sheet", (r.uniform(-.4, .35), r.uniform(-.26, .1), .806 + i * .0016), (.21, .29, .001), paper, bevel=0, rot=(0, 0, r.uniform(-.5, .5)))
    lantern((.42, .05, .80), 13, kind="wooden_candlestick")
    prop("book_encyclopedia_set_01", (-.62, .22, .80), 0, .8, only=("book1", "book2"))
    prop("GothicCabinet_01", (-2.2, 1.6, 0), 0)
    prop("fancy_picture_frame_01", (1.2, 2.08, 1.75), 0, 1.6)
    prop("mantel_clock_01", (-2.2, 1.5, 2.36), 0, 1.3)
    panel((4.2, .5, 2.6), (0, 0, 1), 60, MOON, (1.2, 1.8))


def pile(x, y, r0, h, mat, n, seed, piece, z=0.0):
    """A heap of loose material: a mound plus thousands of loose pieces on it."""
    r = random.Random(seed)
    k = 48
    v = [(x, y, z + h)]
    f = []
    for j in range(1, 11):
        q = j / 10
        for i in range(k):
            a = i * math.tau / k
            v.append((x + r0 * q * math.cos(a) * (1 + .05 * math.sin(a * 5 + seed)), y + r0 * q * math.sin(a) * (1 + .05 * math.sin(a * 4)),
                      z + h * (1 - q ** 2.2) + r.uniform(-.006, .006)))
    f = [(0, i + 1, (i + 1) % k + 1) for i in range(k)]
    for j in range(9):
        for i in range(k):
            a, b = 1 + j * k + i, 1 + j * k + (i + 1) % k
            f.append((a, a + k, b + k, b))
    mound = mesh_object("pile", v, f, mat)
    vv, ff = [], []
    for _ in range(n):
        a, q = r.uniform(0, math.tau), math.sqrt(r.random()) * 1.12
        cx, cy = x + r0 * q * math.cos(a) * (1 + .05 * math.sin(a * 5 + seed)), y + r0 * q * math.sin(a) * (1 + .05 * math.sin(a * 4))   # same outline as the mound
        cz = z + max(0, h * (1 - min(1, q) ** 2.2)) + piece[2] * .6 + .006
        yaw, tip, l, w = r.uniform(0, 6.28), r.uniform(-.7, .7), piece[0] * r.uniform(.4, 1.3), piece[1] * r.uniform(.5, 1.2)
        ux, uy, wx, wy = math.cos(yaw) * l, math.sin(yaw) * l, -math.sin(yaw) * w, math.cos(yaw) * w
        s = len(vv)
        vv += [(cx - ux - wx, cy - uy - wy, cz - l * tip * .5), (cx + ux - wx, cy + uy - wy, cz + l * tip * .5),
               (cx + ux + wx, cy + uy + wy, cz + l * tip * .5 + piece[2]), (cx - ux + wx, cy - uy + wy, cz - l * tip * .5 + piece[2])]
        ff.append((s, s + 1, s + 2, s + 3))
    o = mesh_object("bits", vv, ff, mat)
    for p in o.data.polygons:
        p.use_smooth = False


def set_bench():
    """The experiment: the same block in three kinds of rubbish."""
    flat_world((.03, .035, .05), .3)
    plane(0, -5, 5, -3, 4, scan("dark_wooden_planks", .8, (.6, .5, .42)))
    box("wall", (0, 3.2, 1.5), (12, .2, 4), scan("medieval_red_brick", .5, (.35, .3, .3)), bevel=0)
    chaff = material("chaff", (.40, .27, .11), .8)
    shave = material("shave", (.50, .27, .10), .75)
    dust = material("dust", (.46, .25, .09), .95)
    panel((0, 1.2, 3.4), (0, 3.1, 1.2), 90, FLAME, (6, .6))
    panel((-3, -3, 3), (0, 0, 0), 50, MOON, (3, 3))
    for i, (x, w, m, n, pc, hh) in enumerate(((-1.55, .30, chaff, 15000, (.012, .004, .005), .13),
                                            (0, .40, shave, 4200, (.034, .009, .014), .17), (1.55, .56, dust, 34000, (.0055, .0045, .004), .25))):
        pile(x, 0, .62, hh, m, n, i, pc)
        ice((x, 0, hh * .55), (w, w, w * .78), 14 + i * 9, seed=i, rough=.035 - i * .013)
    for i in range(3):
        spot((-1.55 + i * 1.55, -.9, 2.6), (-1.55 + i * 1.55, 0, .2), 95, (1, .72, .42), 34, .5, .06)
    prop("wooden_crate_02", (-3.3, 1.2, 0), 30)
    prop("wine_barrel_01", (3.3, 1.5, 0))
    lantern((2.9, .6, 0), 14)
    prop("rusted_spade_01", (2.45, 1.0, .02), 20)


def set_pond(mode="cut"):
    """A New England pond in January. `walden`: the same work, seen from a cabin on the shore."""
    sky((.82, .60, .46), (.16, .26, .42), .75, .16, clouds=.6, cloud=(1.0, .70, .52), seed=8)
    sun(7, 140, 3.0, (1.0, .66, .38), 1.2)
    snow, w = snow_mat(), water_mat((.01, .03, .045), .05, 2.5, .08)
    surf = scan("snow_field_aerial", .05, (.62, .76, .95), .32)
    import random as R
    r = R.Random(9)
    ch = [(-9, 9, 5.0, 8.6), (-1.5, 2.2, 1.6, 5.0)]                        # open water where ice has been taken

    def solid(x, y):
        return not any(a < x < b and c < y < d for a, b, c, d in ch)
    grid("ice", -45, 45, -12, 50, 300, 206, lambda x, y: .0, keep=solid, mat=surf)
    plane(-.16, -10, 10, 1, 9.2, w)
    for a, b, c, d in ch:
        for q in range(int((b - a) / .6)):
            ice((a + .3 + q * .6, d + .02, -.36), (.6, .06, .36), seed=q)
            if not (c > 4 and -1.5 < a + .3 + q * .6 < 2.2):
                ice((a + .3 + q * .6, c - .02, -.36), (.6, .06, .36), seed=q + 50)
    for i in range(11):                                                    # floating blocks
        ice((r.uniform(-8, 8), r.uniform(5.5, 8.1), -.34), (.6, .6, .42), r.uniform(0, 90), seed=i, tilt=(r.uniform(-.04, .04), r.uniform(-.04, .04)))
    for i in range(3):
        ice((.3 + r.uniform(-.8, .9), 2.3 + i * .95, -.34), (.6, .6, .42), r.uniform(-20, 20), seed=i + 20)
    groove = material("groove", (.10, .20, .28), .4)
    for i in range(23):                                                    # the scored grid
        box("g", (-7 + i * .62, -1.9, .003), (.035, 5.4, .006), groove, bevel=0)
    for j in range(9):
        box("g", (-.2, -4.6 + j * .62, .004), (14, .035, .006), groove, bevel=0)
    stack(5.1, 2.2, 0, 4, 2, 3, seed=11, drop=.3)
    for i in range(70):                                                    # the far shore
        x = -44 + i * 1.28 + r.uniform(-.6, .6)
        prop("fir_sapling", (x, 27 + r.uniform(-1, 9), -.1), r.uniform(0, 360), r.uniform(5.2, 9.5), only=("fir_sapling_a", "fir_sapling_b")[i % 2])
    grid("shore", -50, 50, 24, 60, 60, 24, lambda x, y: max(0, (y - 25) * .16) + .25 * math.sin(x * .4) * min(1, max(0, y - 25) / 4), mat=snow)
    person("worker_saw", (-3.4, 4.4, 0), 180)
    ice_saw(-3.4, 5.05, 0, 90)
    person("worker_saw2", (-5.6, 4.5, 0), 160)
    person("worker_push", (2.7, 4.3, 0), 60)
    person("worker_push", (3.2, 1.0, 0), 40)
    person("worker_stand", (6.6, 3.6, 0), 60)
    person("worker_carry", (4.0, 1.0, 0), 300)
    if mode == "cut":
        person("worker_saw2", (.4, -1.9, 0), 78)                           # sawing along the scored lines
        ice_saw(1.02, -1.78, 0, 0)
        ice((1.9, -2.6, 0), rot=6, seed=71)
        ice((2.6, -2.1, 0), rot=-12, seed=72)
        person("worker_stand", (5.6, -2.4, 0), 250)
    else:
        person("thoreau", (-6.8, -7.3, 0), 160)
        wood = scan("old_planks_02", .7, (.6, .52, .45))
        box("cabin", (-10.6, -4.4, 1.3), (3.2, 4.2, 2.6), wood)
        mesh_object("roof", [(-12.5, -6.8, 2.5), (-10.6, -6.8, 4.1), (-8.7, -6.8, 2.5), (-12.5, -2.0, 2.5), (-10.6, -2.0, 4.1), (-8.7, -2.0, 2.5)],
                    [(0, 1, 4, 3), (1, 2, 5, 4), (0, 2, 1), (3, 4, 5)], snow)
        box("win", (-8.98, -4.2, 1.5), (.05, .8, .8), glow("window", (1, .5, .16), 7), bevel=0)
        for q in (0, 1):
            box("bar", (-8.94, -4.2, 1.5), (.05, .05 if q else .8, .8 if q else .05), material("sash", (.05, .04, .03)), bevel=0)
        lamp((-8.2, -4.2, 1.5), 60, FLAME, .3)
        box("chimney", (-11.4, -3.0, 3.9), (.6, .6, 1.4), scan("medieval_red_brick", .8))
        grid("bank", -24, -4.6, -14, 1, 40, 30, lambda x, y: .02 + .5 * max(0, min(1, (-5.4 - x) / 4)) * .12, mat=snow)
        for x, y, q in ((-14.6, -1, 8), (-13.4, 2.4, 7), (-4.1, -9.6, 5.2), (-16, -6, 9)):
            prop("fir_sapling", (x, y, 0), q * 40, q, only="fir_sapling_a")


def set_bar():
    """Free ice for a year."""
    flat_world((.03, .025, .03), .25)
    wood = scan("dark_wooden_planks", .8, (.75, .48, .33), .3)
    plane(0, -6, 6, -5, 4, scan("old_planks_02", .6, (.5, .36, .28)))
    red = scan("grey_plaster_02", .5, (.42, .20, .13))
    box("wall", (0, 3.0, 1.9), (12, .2, 4.2), red, bevel=0)
    for x in (-5.2, 5.2):
        box("wall", (x, -1, 1.9), (.2, 8.4, 4.2), red, bevel=0)
    box("counter", (0, .3, .52), (5.4, .62, 1.04), wood, bevel=.02)
    box("top", (0, .28, 1.07), (5.6, .78, .06), wood, bevel=.015)
    for j in range(3):
        box("shelf", (0, 2.75, 1.15 + j * .5), (4.8, .3, .04), wood, bevel=.005)
    r = random.Random(8)
    gl = [material(f"bottle{i}", c, .06) for i, c in enumerate(((.01, .06, .025), (.10, .035, .008), (.02, .025, .05), (.14, .08, .02)))]
    for j in range(3):
        for i in range(23):
            if r.random() < .16:
                continue
            x, h = -2.25 + i * .2 + r.uniform(-.03, .03), r.uniform(.2, .3)
            tube_((x, 2.72, 1.17 + j * .5), h, r.uniform(.036, .05), r.choice(gl))
    person("barman", (.15, 1.05, .06), 0)
    person("drinker_b", (-1.35, -.62, 0), 158)
    prop("wooden_stool_01", (1.3, -.55, 0), 0, 1.5)
    person("drinker_a", (1.3, -.62, .20), 196)
    person("gent_a", (2.6, -.9, 0), 210)
    for x, y in ((-.95, .12), (.62, .06), (1.28, .1)):
        goblet(x, y, 1.10)
    ice((-.18, .3, 1.10), (.42, .32, .24), 12, seed=4)
    for i in range(9):
        ice((.18 + r.uniform(-.1, .16), .12 + r.uniform(-.08, .12), 1.10), (.055, .05, .045), r.uniform(0, 90), seed=i, rough=.002, bevel=.007)
    lantern((-2.1, .35, 1.10), 14, kind="wooden_candlestick", scale=1.2)
    lantern((2.2, .4, 1.10), 14, kind="wooden_candlestick", scale=1.2)
    lamp((0, 1.4, 2.7), 60, FLAME, .15)
    lamp((-1.5, -2.6, 2.6), 26, FLAME, .3)
    lamp((-.05, .05, 1.55), 3.5, (.45, .75, 1.0), .12)
    panel((-4, -4.5, 3), (0, 0, 1), 130, (1, .7, .5), (3, 3))


def tube_(loc, h, r0, mat):
    n = 14
    prof = [(r0, 0), (r0, h * .58), (r0 * .75, h * .68), (r0 * .32, h * .76), (r0 * .32, h), (r0 * .1, h)]
    v = [(loc[0] + q * math.cos(i * math.tau / n), loc[1] + q * math.sin(i * math.tau / n), loc[2] + z) for q, z in prof for i in range(n)]
    f = [(k * n + i, k * n + (i + 1) % n, (k + 1) * n + (i + 1) % n, (k + 1) * n + i) for k in range(len(prof) - 1) for i in range(n)]
    return mesh_object("bottle", v, f, mat)


def goblet(x, y, z, scale=.72):
    prop("brass_goblets", (x - .0, y + .1 * scale, z), 0, scale, only="brass_goblet_01")
    r = random.Random(int(x * 100))
    for i in range(5):
        ice((x + r.uniform(-.02, .02), y + r.uniform(-.02, .02), z + (.215 + i * .012) * scale), (.045, .045, .04), r.uniform(0, 90), seed=i,
            rough=.002, bevel=.006, tilt=(r.uniform(-.5, .5), r.uniform(-.5, .5)))


def set_calcutta(shut=False):
    """The Ganges, September 1833: a crowd, a hoax that isn't one. shut: the crate is still closed."""
    sky((1.0, .50, .16), (.10, .20, .38), .95, .26, clouds=.7, cloud=(1.2, .66, .34), seed=3)
    sun(16, 62, 4.6, (1.0, .62, .30), 1.0)
    stone = scan("castle_brick_07", .35, (.62, .46, .34))
    for i in range(9):
        box("step", (0, -7 + i * -.55 + 5.5, -.18 * (8 - i) + .72), (40, .6 + 0, .2), stone, bevel=.015)
    plane(-.72, -20, 20, -1.7, 5.6, scan("dark_wooden_planks", .5, (.95, .78, .6)))
    plane(-1.5, -160, 160, 5.6, 260, water_mat((.05, .045, .03), .1, 1.1, .2))
    ship(3, 11.8, -1.5, 92)
    ship(-40, 60, -1.5, 60, "dutch_ship_medium")
    ship(36, 80, -1.5, 130, "dutch_ship_medium")
    for i, (x, w, h) in enumerate(((-26, 8, 9), (-17, 6, 6), (24, 9, 8), (33, 6, 11))):
        o = box("house", (x, 118 + i * 5, h), (w * 2.2, 9, h * 2.6), scan("grey_plaster_02", .2, (1, .8, .6)))
    # the opened crate of ice, straw and sawdust spilling out
    z = -.72
    crate = scan("old_planks_02", .8, (.85, .66, .5))
    for x, y, a, b in ((0, 2.06, 2.5, .07), (0, 3.62, 2.5, .07), (-1.22, 2.84, .07, 1.6), (1.22, 2.84, .07, 1.6)):
        box("side", (x, y, z + .27), (a, b, .54), crate, bevel=.01)
    if shut:
        for i in range(8):
            jag(box("lid", (-1.09 + i * .312, 2.84, z + .58), (.30, 1.68, .06), crate, bevel=.008, rot=(0, 0, .01 * (-1) ** i)), .005, i)
        for y in (2.35, 3.33):
            box("batten", (0, y, z + .64), (2.5, .14, .05), crate, bevel=.008)
    else:
        stack(0, 2.84, z + .08, 4, 2, 2, (.54, .62, .44), seed=3)
        ice((-.2, 2.8, z + .98), (.56, .6, .42), 24, seed=9)
        pile(-1.9, 1.7, .7, .16, material("dust", (.60, .36, .15), .95), 5000, 3, (.012, .006, .004), z)
        lamp((0, 1.5, 1.5), 9, (.45, .78, 1.0), .6)
        lamp((-.2, 3.2, .75), 4, (.45, .78, 1.0), .5)
    ppl = [("cal_a", -2.1, 3.1, 100), ("cal_b", -1.75, 2.0, 135), ("cal_c", 1.95, 2.3, 235), ("cal_b", 2.15, 3.3, 275), ("cal_a", 1.2, 1.15, 200),
           ("gent_c", -.75, .95, 170), ("cal_c", -2.9, 2.4, 115), ("cal_a", -3.2, 3.6, 95), ("cal_b", 3.0, 2.2, 245), ("cal_a", 3.3, 3.5, 265),
           ("cal_c", -1.6, .55, 160), ("cal_b", 2.3, .75, 215), ("gent_a", 3.9, 2.8, 262), ("cal_a", .35, .35, 184), ("cal_b", -4.1, 2.8, 100)]
    for n, x, y, a in ppl:
        person(n, (x, y, z), a, random.Random(x).uniform(.95, 1.03))
    person("worker_stand", (.55, 4.35, z), 8)
    person("worker_lantern", (-.55, 4.4, z), 350)


def set_map(route=1):
    """A chart on a captain's table; the ship is a model, the route is lit."""
    import os
    import bpy
    flat_world((.03, .035, .05), .3)
    here = os.path.dirname(os.path.abspath(__file__))
    m = bpy.data.materials.new("chart")
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    im = nt.nodes.new("ShaderNodeTexImage")
    im.image = bpy.data.images.load(os.path.join(here, "media", f"chart{route}.png"))
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nt.links.new(tc.outputs["Generated"], im.inputs["Vector"])
    nt.links.new(im.outputs["Color"], p.inputs["Base Color"])
    p.inputs["Roughness"].default_value = .8
    asp = im.image.size[0] / im.image.size[1]
    hw = 1.0 * asp
    n, k = 60, 40
    grid("chart", -hw, hw, -1, 1, n, k, lambda x, y: .006 + .012 * math.sin(x * 2.3 + 1) * math.sin(y * 2.1) + .05 * max(0, abs(x) - hw + .12) ** 1, mat=m)
    plane(-.03, -6, 6, -4, 4, scan("dark_wooden_planks", 1.0, (.5, .38, .3), .4))
    spot((-1.9, 1.7, 2.4), (.1, 0, 0), 190, (1, .66, .36), 62, .8, .08)
    lantern((-hw + .12, .78, .02), 5, kind="wooden_candlestick")
    prop("seadogs_compass", (hw - .35, -.72, .02) if route == 1 else (-hw + .42, -.62, .02), 30, 2.0)
    prop("book_encyclopedia_set_01", (hw + .1, .5, -.02), 25, 1.0, only=("book17", "book18"))
    import json
    with open(os.path.join(here, "media", f"chart{route}.json")) as f:
        info = json.load(f)
    x, y = info["ship"]
    k = min(range(len(info["route"])), key=lambda i: (info["route"][i][0] - x) ** 2 + (info["route"][i][1] - y) ** 2)
    p, q = info["route"][max(0, k - 4)], info["route"][min(len(info["route"]) - 1, k + 4)]
    course = math.atan2((q[1] - p[1]) * 2, (q[0] - p[0]) * 2 * hw)              # the bow (model's -y) points along the route
    x += (.17 if route == 1 else -.16) / (2 * hw)                             # beside the lit line, which is drawn on top afterwards
    s = prop("dutch_ship_medium", ((x - .5) * 2 * hw, (y - .5) * 2, .012), math.degrees(course) + 90, .013)
    lamp(((x - .5) * 2 * hw + .1, (y - .5) * 2 - .16, .3), .5, (1, .8, .6), .03)


CH = dict(mode="chase")
SHOTS = {
    # 1. the hook
    "dock_wide": dict(set="dock", cam=((-9.5, -10.5, 1.5), (-6.8, -8.9, 1.75)), look=((1.2, 2, 2.7), (1.0, 2, 2.3)), lens=30, keys=5),
    "dock_ice": dict(set="dock", cam=((-4.1, -3.9, .62), (-3.2, -3.8, .8)), look=((-1.3, 0, .75), (-1.0, 0, .8)), lens=44, fstop=2.2, keys=5),
    "dock_carry": dict(set="dock", cam=((5.7, -4.6, 1.0), (4.9, -4.3, 1.15)), look=((2.3, 0, 1.2), (2.5, .5, 1.3)), lens=42, fstop=2.4, keys=5),
    "dock_tudor": dict(set="dock", cam=((1.35, -4.35, 1.42), (.95, -4.25, 1.46)), look=((-.85, -2.8, 1.55), (-.85, -2.85, 1.56)), lens=50, fstop=1.8,
                       focus=(-.6, -3.1, 1.6), keys=5),
    "dock_back": dict(set="dock", cam=((.9, -6.4, 1.5), (.45, -5.7, 1.55)), look=((-.7, -1.5, 1.45), (-.75, -1.5, 1.5)), lens=46, fstop=2.2,
                      focus=(-.6, -3.1, 1.6), keys=5),
    "hold_wide": dict(set="hold", cam=((-.5, -5.6, 1.5), (-.3, -4.4, 1.45)), look=(0, 3, 1.2), lens=30, keys=5),
    "hold_close": dict(set="hold", cam=((1.35, .75, 1.0), (.95, .95, 1.1)), look=((-.1, 3.0, 1.0), (-.25, 3.0, 1.05)), lens=36, fstop=2.8, keys=5),
    "hold_side": dict(set="hold", cam=((-1.9, -1.6, 1.15), (-1.55, -1.3, 1.2)), look=((.1, .6, 1.4), (0, .6, 1.4)), lens=42, fstop=2.0,
                      focus=(-.25, .35, 1.6), keys=5),
    "type": dict(set="desk", args=dict(mode="type"), cam=((-1.1, -2.3, 1.35), (-.7, -2.1, 1.25)), look=((-.22, 0, 0), (-.12, 0, 0)), lens=29, fstop=4, keys=3),
    # 2. Martinique
    "sea_dusk": dict(set="sea", cam=((-16, -30, 2.2), (-12, -28.5, 2.6)), look=((0, 14, 9), (0, 14, 9)), lens=34, keys=4),
    "map1": dict(set="map", args=dict(route=1), cam=((.35, -1.95, 2.1), (.05, -1.8, 1.95)), look=((-.12, .08, 0), (-.15, .05, 0)), lens=32, fstop=5.6, keys=4),
    "quay_wide": dict(set="quay", cam=((-6.6, -7.8, 1.0), (-5.6, -7.5, 1.15)), look=((.6, 1, 1.6), (.4, 1, 1.5)), lens=32, keys=4),
    "quay_melt": dict(set="quay", cam=((1.9, -2.9, .5), (1.45, -2.65, .6)), look=((0, 0, .3), (0, 0, .3)), lens=46, fstop=2.4, keys=5),
    "quay_lapse": dict(set="quay", args=dict(lapse=True), cam=((2.62, -2.62, .58), (2.44, -2.52, .56)), look=((-.62, -.35, .80), (-.62, -.35, .78)), lens=30, fstop=5,
                       focus=(.1, -.3, .3), keys=9),
    "quay_tudor": dict(set="quay", cam=((1.7, .5, .75), (1.5, .75, .85)), look=((-1.4, -.8, 1.0), (-1.5, -.85, 1.1)), lens=32, fstop=3.2, keys=5),
    # 3. debt
    "desk": dict(set="desk", cam=((-1.5, -2.5, 1.35), (-1.1, -2.25, 1.3)), look=(.05, .3, 1.0), lens=42, fstop=2.8, keys=5),
    "cell": dict(set="cell", cam=((-1.54, -5.4, 1.25), (-1.26, -4.7, 1.3)), look=((.25, .5, 1.3), (.25, .5, 1.2)), lens=30, keys=4),
    "cell_close": dict(set="cell", cam=((-1.7, -1.8, .75), (-1.35, -1.7, .82)), look=(.05, .5, .85), lens=46, fstop=2.4, keys=4),
    "chase": dict(set="dock", args=CH, cam=((1.7, -5.9, .55), (.9, -5.8, .65)), look=((-3.2, -1.2, 1.25), (-2.9, -1.2, 1.25)), lens=34, keys=5),
    "chase_close": dict(set="dock", args=CH, cam=((1.2, -1.7, 1.05), (.75, -1.65, 1.1)), look=((-4, -1.5, 1.5), (-4, -1.5, 1.52)), lens=44, fstop=2.0,
                        focus=(-1.2, -1.4, 1.3), keys=5),
    # 4. the fix
    "bench_a": dict(set="bench", cam=((-2.1, -1.9, .68), (-1.85, -1.8, .64)), look=(-1.55, 0, .20), lens=48, fstop=3.2, keys=3),
    "bench_b": dict(set="bench", cam=((-.5, -1.9, .68), (-.2, -1.8, .64)), look=(0, 0, .23), lens=48, fstop=3.2, keys=3),
    "bench_c": dict(set="bench", cam=((.75, -2.2, .62), (1.2, -1.95, .62)), look=((1.4, 0, .30), (1.55, 0, .32)), lens=44, fstop=3.2, keys=4),
    "pond_wide": dict(set="pond", cam=((-8.5, -10.5, 2.3), (-7.0, -9.8, 2.45)), look=((.8, 3, .9), (.8, 3, .8)), lens=32, keys=4),
    "pond_saw": dict(set="pond", cam=((-1.7, -5.0, .75), (-1.1, -4.8, .82)), look=((1.6, -1.2, .9), (1.8, -1.2, .9)), lens=38, fstop=3.2, keys=5),
    "pond_top": dict(set="pond", cam=((-1.0, -5.5, 6.5), (-.4, -4.4, 7.0)), look=((0, .8, 0), (.2, 1.2, 0)), lens=30, keys=4),
    # 5. demand
    "bar_wide": dict(set="bar", cam=((-2.7, -3.9, 1.6), (-2.1, -3.75, 1.6)), look=(.1, .6, 1.25), lens=33, fstop=5, keys=4),
    "bar_man": dict(set="bar", cam=((-.75, -1.15, 1.42), (-.55, -1.05, 1.42)), look=(.1, .9, 1.36), lens=40, fstop=2.4, focus=(.1, .8, 1.4), keys=3),
    "bar_glass": dict(set="bar", cam=((1.0, -.82, 1.38), (.84, -.84, 1.35)), look=((.45, .12, 1.22), (.42, .12, 1.22)), lens=48, fstop=2.8, keys=5),
    # 6. Calcutta
    "map2": dict(set="map", args=dict(route=2), cam=((-.35, -2.05, 2.45), (.12, -2.0, 2.36)), look=((-.1, -.08, 0), (0, -.06, 0)), lens=26, fstop=5.6, keys=4),
    "map2_end": dict(set="map", args=dict(route=2), cam=((.6, -1.7, 1.5), (1.05, -1.45, 1.35)), look=((.75, -.1, 0), (1.12, 0, 0)), lens=32, fstop=5.6, keys=4),
    "sea_storm": dict(set="sea", args=dict(light="storm"), cam=((-13, -24, 1.9), (-9.5, -22.5, 2.3)), look=((0, 14, 8), (0, 14, 8)), lens=34, keys=4),
    "calcutta": dict(set="calcutta", cam=((-5.4, -5.0, 1.5), (-4.4, -4.5, 1.5)), look=((.4, 3, .5), (.3, 3, .5)), lens=32, keys=4),
    "calcutta_ice": dict(set="calcutta", cam=((.62, .92, .66), (.28, 1.12, .58)), look=((-.1, 3, .16), (-.1, 3, .22)), lens=27, fstop=3.2, keys=6),
    "calcutta_men": dict(set="calcutta", cam=((2.0, 5.0, .55), (1.75, 4.9, .6)), look=((-1.6, .9, .55), (-1.5, .9, .55)), lens=36, fstop=3.2, keys=4),
    "calcutta_shut": dict(set="calcutta", args=dict(shut=True), cam=((-5.4, -5.0, 1.5), (-4.4, -4.5, 1.5)), look=((.4, 3, .5), (.3, 3, .5)), lens=32, keys=3),
    "calcutta_doubt": dict(set="calcutta", args=dict(shut=True), cam=((2.0, 5.0, .55), (1.75, 4.9, .6)), look=((-1.6, .9, .55), (-1.5, .9, .55)), lens=36, fstop=3.2, keys=3),
    # 7. Walden
    "walden": dict(set="pond", args=dict(mode="walden"), cam=((-8.6, -12.6, 1.75), (-8.1, -11.4, 1.8)), look=((-4.2, 0, 1.3), (-4.1, 0, 1.3)), lens=34, keys=4),
    "walden_close": dict(set="pond", args=dict(mode="walden"), cam=((-7.9, -9.6, 1.5), (-7.6, -9.3, 1.52)), look=((-4.2, -1, 1.25), (-4.0, -1, 1.25)), lens=42,
                         fstop=2.6, focus=(-6.8, -7.3, 1.5), keys=4),
    "walden_ice": dict(set="pond", args=dict(mode="walden"), cam=((-1.9, .75, .42), (-1.5, .95, .36)), look=((1.2, 5.4, -.1), (1.2, 5.6, -.1)), lens=30, fstop=4, keys=6),
}

EXPOSURE = {"dock": .9, "hold": .5, "sea": .3, "quay": 0.0, "cell": .6, "desk": .5, "bench": .4, "pond": .1, "bar": .55, "calcutta": .1, "map": 1.0}
for _s in SHOTS.values():
    _s.setdefault("exposure", EXPOSURE[_s["set"]])
