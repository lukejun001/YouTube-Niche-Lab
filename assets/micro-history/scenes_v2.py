"""The Ice King: documentary-style pilot built on the kit's docu shot library."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_kit"))
import docu  # noqa: E402
from docu import BG, frame, music_cues, plan, post, sfx, shot_list, shot_times  # noqa: E402,F401
from canvas import alpha, font  # noqa: E402

docu.EPISODE_DIR = HERE

BOSTON = (-71.06, 42.36)
MARTINIQUE = (-61.02, 14.64)
CALCUTTA = (88.36, 22.57)


def background(sc, cv):
    pass


def thumbnail(name, cv):
    """Documentary-style thumbnail: map route plus one big claim."""
    sh = {"type": "map", "view": [-40, 20, 150], "fills": {"USA": "teal", "IND": "amber"},
          "routes": [{"points": [BOSTON, (-40, 20), (-25, 0), (-15, -20), (12, -36), (40, -30), (62, -8), (80, 6), CALCUTTA],
                      "color": "ink", "anim": [0, 0.0001]}],
          "pins": [{"lon": BOSTON[0], "lat": BOSTON[1], "color": "teal", "delay": -1},
                   {"lon": CALCUTTA[0], "lat": CALCUTTA[1], "color": "amber", "delay": -1}]}
    docu.s_map(sh, 5.0, 5.0, cv)
    cv.rect((0, 0, cv.w, cv.h), fill=(0, 0, 0, 110))
    docu.ice_block(cv, (930, 400), 170, 0.15)
    if name == "ice-king":
        cv.text((60, 120), "HE SOLD ICE", 96, (238, 240, 242), "black", anchor="lm")
        cv.text((60, 225), "TO THE TROPICS", 96, docu.AMBER, "black", anchor="lm")
    else:
        cv.text((60, 120), "4 MONTHS AT SEA", 96, (238, 240, 242), "black", anchor="lm")
        cv.text((64, 225), "with a ship full of ice", 52, docu.AMBER, "bold", anchor="lm")
