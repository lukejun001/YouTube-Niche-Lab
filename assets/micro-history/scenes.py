"""The Ice King, v3: a film made of lit 3D sets with people (sets.py), real sound and a period look."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_kit"))
import docu  # noqa: E402
import film  # noqa: E402
from film import film_frame, music_cues, plan, sfx, shot_list, shot_times  # noqa: E402,F401

BG = (0, 0, 0)
docu.EPISODE_DIR = HERE
film.SHOT_DIR = HERE / "shots3d"

SNOW = dict(n=1500, center=(0, 0, 3), size=(26, 26, 9), vel=(.55, -.15, -.95), r=.011, a=.75, focus=7, dof=7, color=(.80, .88, 1.0), sway=.5)
MOTES = dict(n=420, vel=(.03, .01, .02), r=.0028, a=.45, dof=5, color=(1.0, .72, .42), add=True, twinkle=True, sway=.25)
NIGHT = dict(color=(.075, .11, .175), near=7, far=60, max=.82, power=.75, height=16, top=.35)

film.LOOKS = {
    "dock": dict(fog=NIGHT, particles=[SNOW], bloom=.75, flicker=.10),
    "hold": dict(fog=dict(color=(.05, .08, .12), near=3, far=16, max=.4, drift=.15), particles=[{**MOTES, "center": (0, 0, 1.4), "size": (5, 9, 2.6)}], bloom=.7, flicker=.12),
    "type": dict(bloom=.3, flicker=.08),
    "sea_dusk": dict(fog=dict(color=(.55, .34, .22), near=40, far=190, max=.85, height=26, top=.2, drift=.06), bloom=.6),
    "sea_storm": dict(fog=dict(color=(.17, .22, .27), near=16, far=120, max=.92, drift=.18), bloom=.4,
                      particles=[dict(n=2600, center=(-8, -8, 6), size=(34, 34, 18), vel=(7, -2, -16), r=.007, a=.35, focus=10, dof=2, color=(.7, .8, .9), sway=.1)]),
    "map": dict(particles=[{**MOTES, "n": 200, "center": (0, 0, .6), "size": (4, 3, 1.4), "r": .0014}], bloom=.45, flicker=.07),
    "quay": dict(fog=dict(color=(.93, .86, .74), near=10, far=130, max=.55, height=22, top=.2, drift=.03), bloom=.7,
                 particles=[{**MOTES, "n": 260, "center": (0, 0, 1.2), "size": (12, 10, 3), "color": (1, .9, .7), "a": .3}]),
    "desk": dict(particles=[{**MOTES, "center": (0, 0, 1.4), "size": (4, 4, 2)}], bloom=.6, flicker=.12),
    "cell": dict(particles=[{**MOTES, "n": 700, "center": (.8, 0, 1.3), "size": (3.4, 3, 2.8), "color": (.6, .8, 1.0), "a": .55}], bloom=.6),
    "chase": dict(fog={**NIGHT, "near": 4, "far": 34, "max": .9}, particles=[{**SNOW, "n": 2200, "vel": (1.6, -.3, -1.3)}], bloom=.8, flicker=.14),
    "bench": dict(particles=[{**MOTES, "center": (0, 0, .8), "size": (5, 3, 1.8)}], bloom=.55, flicker=.05),
    "pond": dict(fog=dict(color=(.86, .66, .54), near=11, far=62, max=.86, height=20, top=.3, drift=.08), bloom=.6,
                 particles=[{**SNOW, "n": 900, "vel": (.3, 0, -.45), "color": (1, .93, .86), "a": .6}]),
    "bar": dict(particles=[{**MOTES, "center": (0, 0, 1.6), "size": (6, 5, 2.4)}], bloom=.65, flicker=.10,
                fog=dict(color=(.16, .08, .04), near=3, far=14, max=.35, drift=.2)),
    "calcutta": dict(fog=dict(color=(.94, .58, .30), near=9, far=110, max=.8, height=24, top=.25, drift=.06), bloom=.7,
                     particles=[{**MOTES, "n": 700, "center": (0, 2, .8), "size": (14, 12, 4), "color": (1, .75, .4), "a": .5}]),
}
film.LOOKS["walden"] = film.LOOKS["pond"]


# What each place sounds like: Sonniss catalogue numbers (_kit/sounds.py), levels relative to the narrator.
RIGGING, SNOWWIND, WINDGUST, SPLASH, LAP, DRIP, BUNKER, MURMUR, FIRE, OCEAN, CAFE = 6982, 1118, 2390, 2110, 6754, 2913, 1991, 35, 2779, 4847, 906
CALM = {1953, 2779, 1240}      # quill, fireplace, ice block: their sharp ticks sounded like faults in the recording
SOUND = {
    "dock": {"bed": [(RIGGING, .42), (SNOWWIND, .20)]},
    "dock_carry": {"bed": [(RIGGING, .42), (SNOWWIND, .20)], "hit": [(.1, 5617, .35, .3, 2.6)]},
    "dock_ice": {"bed": [(RIGGING, .42), (SNOWWIND, .20)], "hit": [(.0, 1785, .45, .2, 2.0)]},
    "hold": {"bed": [(RIGGING, .30), (BUNKER, .22)], "hit": [(.35, 1769, .40, .7, 2.5)]},
    "type": {"bed": [(FIRE, .10)], "hit": [(.1, 2600, .4, .1, 1.2)]},
    "sea_dusk": {"bed": [(SPLASH, .55), (RIGGING, .25)]},
    "sea_storm": {"bed": [(OCEAN, .75), (SNOWWIND, .30)], "hit": [(.1, 5796, .55, .5, 5.0)]},
    "map": {"bed": [(RIGGING, .22)], "hit": [(.0, 2600, .5, .1, 1.6)]},
    "quay": {"bed": [(LAP, .45)]},
    "quay_melt": {"bed": [(LAP, .25), (DRIP, .60)]},
    "desk": {"bed": [(FIRE, .20)], "hit": [(.25, 1953, .3, .2, 3.0)]},
    "cell": {"bed": [(BUNKER, .50)], "hit": [(.0, 6717, .75, .22, .5), (.5, 4592, .35, .5, 1.6)]},
    "cell_close": {"bed": [(BUNKER, .50)], "hit": [(.0, 6716, .75, .5, 1.8)]},
    "chase": {"bed": [(RIGGING, .30), (SNOWWIND, .35)], "hit": [(.0, 2905, .75, .2, 4.0)]},
    "bench": {"bed": [(FIRE, .28)], "hit": [(.1, 1240, .35, .5, 1.4)]},
    "pond": {"bed": [(WINDGUST, .38)], "hit": [(.4, 4898, .45, 0, 2.2)]},
    "pond_top": {"bed": [(WINDGUST, .38)], "hit": [(.2, 6295, .45, .05, 2.6)]},
    "photo": {"bed": [(WINDGUST, .38)], "hit": [(.05, 5996, .60, .35, 2.4), (1.6, 1600, .35, 0, 1.0)]},
    "bar": {"bed": [(CAFE, .32), (FIRE, .20)]},
    "bar_glass": {"bed": [(CAFE, .32), (FIRE, .20)], "hit": [(.15, 1133, .6, .42, 1.6), (1.5, 2171, .45, .2, 2.0)]},
    "calcutta": {"bed": [(MURMUR, .48), (LAP, .22)]},
    "calcutta_ice": {"bed": [(MURMUR, .40), (LAP, .22)], "hit": [(.0, 1770, .7, .5, 3.0)]},
    "walden": {"bed": [(WINDGUST, .34)], "hit": [(.8, 4898, .22, 0, 2.2)]},
    "walden_ice": {"bed": [(WINDGUST, .30), (LAP, .20)]},
}


def frame(sc, t, dur, cv):                     # the kit's slow path is not used for this episode
    raise NotImplementedError


def background(sc, cv):
    pass


def thumbnail(name, cv):
    """The crowd around the glowing ice, and four words."""
    im = film.film_frame({"id": "thumb", "shots": [{"type": "set", "shot": "calcutta", "move": [.8, .8]}]}, 1.0, 2.0, (1920, 960))
    cv.img.paste(im.resize((round(cv.img.height * 2), cv.img.height)).crop((round(cv.img.height * .12), 0, round(cv.img.height * .12) + cv.img.width, cv.img.height)), (0, 0))
    cv.text((60, cv.h * .16), "SOLD ICE TO INDIA.", 118, (255, 255, 255), "black", anchor="lm")
    cv.text((60, cv.h * .30), "IN 1833.", 118, (150, 214, 255), "black", anchor="lm")
