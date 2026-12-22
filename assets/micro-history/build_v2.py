"""Builds episode.json (v2) from episode-v1.json: rewritten script with a hook, a promise and a payoff,
archive photos (labelled as later photographs), word-anchored shots, ambience and music drops.
Kept so the edit is reproducible; run from this folder: python build_v2.py"""
import copy
import json

v1 = json.load(open("episode-v1.json", encoding="utf-8"))
o1, c1 = v1["scenes"][0]["shots"], v1["scenes"][1]["shots"]
LATER = "Later photograph"
GRADE = {"saturation": 0.8, "shadows": [0.0, 0.03, 0.045]}


def take(shots, typ, k=0):
    s = copy.deepcopy([x for x in shots if x["type"] == typ][k])
    s.pop("at", None)
    s.pop("on", None)
    return s


def S(at, on=None, base=None, **kw):
    d = {**(base or {}), "at": at, **kw}
    if on:
        d["on"] = on
    return d


carib, mart, world, calc = take(o1, "map", 1), take(o1, "map", 2), take(c1, "map", 0), take(c1, "map", 1)
cork_tudor, evid, icons130 = take(o1, "corkboard"), take(o1, "evidence"), take(o1, "icons")
cork_ins, tline, i180, i100, loss = take(c1, "corkboard"), take(c1, "timeline"), take(c1, "icons", 0), \
    take(c1, "icons", 1), take(o1, "callout")
melts = {**loss, "value": "MELTS", "caption": "the problem with selling ice", "title": "", "label": True}

open_n = ("In the winter of 1806, nobody in Boston thought ice was worth a cent. "
          "Frederic Tudor, twenty-two years old, thought it was worth a fortune. "
          "His plan: cut it, ship it south, and sell it in the Caribbean. "
          "People laughed. "
          "And for years, they were right. "
          "But by the end of his life, ships were carrying his ice halfway around the world, and people called him the Ice King. "
          "So how do you sell something that melts, to people who have never seen it?")
open_shots = [
    S(0, type="photo", file="pond-3d.png", label=True, punch=["Boston"],  move={"from": [0.42, 0.55, 1.18], "to": [0.5, 0.55, 1.0]}),
    S(0, "worth", type="photo", file="ice-harvest-panorama.jpg", style="print", rot=-2.5, label=LATER,
      crop=[0.12, 0.14, 0.86, 0.82]),
    S(1, "Frederic", base=cork_tudor, punch=["twenty-two", "fortune"]),
    S(2, "cut", type="photo", file="ice-sawing-loc.jpg", focus=[0.55, 0.05, 0.95, 0.75], label=LATER,
      move={"from": [0.55, 0.45, 1.05], "to": [0.62, 0.4, 1.2]}, crop=[0.03, 0.03, 0.97, 0.95]),
    S(2, "south", base=carib, punch=["Caribbean"]),
    S(3, "laughed", base=evid),
    S(4, "right", type="bigtext", text="THEY WERE [RIGHT]", color="red", size=130, drop=True),
    S(5, "end", type="timeline", **{**{k: v for k, v in tline.items() if k != "type"},
                                    "nodes": [{"year": "1806", "label": "Laughed at"},
                                              {"year": "1864", "label": "The Ice King"}], "active": 1}),
    S(5, "ships", base=world, punch=["halfway"]),
    S(5, "called", type="bigtext", text="THE [ICE KING]", color="teal", size=150, lift=True),
    S(6, "melts", base=melts),
    S(6, "seen", type="title", text="The Ice King", sub="a micro-history", hit=True),
]

mart_n = ("His first attempt was a disaster. "
          "No captain would carry the cargo, so Tudor bought his own ship, the brig Favorite. "
          "In February 1806, it sailed for Martinique with about 130 tons of ice. "
          "The ice survived the trip. "
          "The business did not. "
          "There was nowhere on the island to store it, and nobody knew what to do with it. "
          "Tudor lost thousands of dollars, and within a few years his debts had landed him in debtors' prison.")
mart_shots = [
    S(0, type="plate", name="ship", label=True, punch=["disaster"]),
    S(1, "captain", type="photo", file="brig-pilot-loc.jpg", label=LATER, crop=[0.04, 0.03, 0.96, 0.9],
      move={"from": [0.45, 0.55, 1.1], "to": [0.47, 0.53, 1.35]}),
    S(1, "Favorite", type="photo", file="brig-pilot-loc.jpg", style="print", rot=2.0, label=LATER,
      crop=[0.04, 0.03, 0.96, 0.9], caption="A brig, like the Favorite"),
    S(2, "Martinique", base=mart),
    S(2, "130", base=icons130),
    S(3, "ice", type="bigtext", text="THE ICE [SURVIVED]", color="teal", size=120),
    S(4, "business", type="bigtext", text="THE BUSINESS DID [NOT]", color="red", size=120, drop=True),
    S(5, "nowhere", type="corkboard", hit=False,
      items=[{"id": "a", "xy": [700, 470], "size": [340, 180], "text": "NOWHERE\nto store it", "rot": -3,
              "tape": "PROBLEM", "on": "nowhere"},
             {"id": "b", "xy": [1220, 470], "size": [340, 180], "text": "NOBODY\nknew what to do with it", "rot": 2,
              "on": "nobody"}],
      strings=[["a", "b"]]),
    S(6, "lost", base=loss, punch=["years"]),
    S(6, "debtors'", type="bigtext", text="DEBTORS' [PRISON]", color="red", size=120, sub="within a few years"),
]

fix_n = ("So he went after the real enemy: melting. "
         "He tried straw. He tried wood shavings. Then he tried sawdust, a waste product from the sawmills. "
         "Packed in sawdust, the ice lasted far longer. "
         "Then came a second breakthrough, a horse-drawn ice cutter developed by his supplier, Nathaniel Wyeth. "
         "It scored the ice into a grid of identical blocks, and identical blocks pack together with almost no gaps. "
         "Cheaper to cut. Slower to melt.")
fix_shots = [
    S(0, type="photo", file="minnesota-ice-harvest.jpg", crop=[0.06, 0.07, 0.5, 0.9], label=LATER, punch=["enemy"], 
      move={"from": [0.5, 0.6, 1.0], "to": [0.45, 0.65, 1.25]}),
    S(1, "straw", base=cork_ins, punch=["sawmills"]),
    S(4, "Packed", type="photo", file="minnesota-ice-harvest.jpg", style="print", crop=[0.03, 0.02, 0.97, 0.98],
      rot=1.8, label=LATER, caption="Ice blocks in a later harvest"),
    S(5, "second", type="photo", file="pond-3d.png", label=True, punch=["breakthrough"], 
      move={"from": [0.5, 0.55, 1.0], "to": [0.55, 0.6, 1.15]}),
    S(5, "horse-drawn", type="photo", file="ice-plowing-loc.jpg", punch=["supplier"],  focus=[0.55, 0.4, 0.95, 0.85], label=LATER,
      move={"from": [0.6, 0.55, 1.05], "to": [0.66, 0.55, 1.3]}, crop=[0.02, 0.02, 0.98, 0.93]),
    S(5, "Nathaniel", type="photo", file="ice-plow.jpg", style="print", rot=-1.5, crop=[0.12, 0.08, 0.86, 0.86],
      caption="An ice plow", label=LATER),
    S(6, "grid", type="photo", file="ice-sawing-loc.jpg", label=LATER, punch=["identical"],  crop=[0.03, 0.03, 0.97, 0.95],
      move={"from": [0.22, 0.86, 1.7], "to": [0.3, 0.84, 1.9]}),
    S(6, "pack", type="icons", icon="ice", count=120, cols=20, number="NO GAPS", caption="identical blocks pack tight"),
    S(7, "Cheaper", type="bigtext", text="CHEAPER TO CUT. SLOWER TO [MELT].", color="amber", size=100, max_wait=2.5),
]

calc_n = ("In 1833, he tried something no one had ever attempted. "
          "A four-month voyage to Calcutta, crossing the equator twice. "
          "About 180 tons of ice left Boston. "
          "Roughly 100 tons arrived. "
          "In a city that had never had natural ice, it sold. "
          "Tudor didn't invent ice. He invented the idea that it was worth buying.")
calc_shots = [
    S(0, base=tline, punch=["attempted"]),
    S(1, "voyage", base=world),
    S(1, "crossing", type="photo", file="brig-pilot-loc.jpg", label=LATER, crop=[0.04, 0.03, 0.96, 0.9],
      move={"from": [0.47, 0.6, 2.2], "to": [0.5, 0.58, 1.8]}),
    S(2, "180", base=i180),
    S(3, "Roughly", base=i100),
    S(4, "city", base=calc, punch=["natural"]),
    S(4, "sold", type="bigtext", text="IT [SOLD]", color="teal", size=160, drop=True),
    S(5, "invent", type="photo", file="ice-harvest-panorama.jpg", style="print", rot=1.2, label=LATER, punch=["idea"], 
      crop=[0.12, 0.14, 0.86, 0.82]),
    S(6, "worth", type="title", text="The Ice King", sub="Frederic Tudor, 1783-1864", hit=True),
]


def say(t):
    for a, b in (("1806", "eighteen oh six"), ("1833", "eighteen thirty-three"), ("130", "a hundred and thirty"),
                 ("180", "a hundred and eighty"), ("100", "a hundred")):
        t = t.replace(a, b)
    return t


ep = copy.deepcopy(v1)
ep["music"] = {**ep.get("music", {}), "level": 0.12}
ep["status"] = "style test v2: rewritten with hook, promise and payoff; archive photos; word-synced"
ep["scenes"] = [
    {"id": "open", "type": "docu", "chapter": "Ice that was worth nothing", "fade_in": True, "grade": GRADE,
     "ambience": "wind", "narration": open_n, "say": say(open_n), "shots": open_shots},
    {"id": "martinique", "type": "docu", "chapter": "The first voyage", "grade": GRADE, "ambience": "sea",
     "narration": mart_n, "say": say(mart_n), "shots": mart_shots},
    {"id": "fix", "type": "docu", "chapter": "Beating the melt", "grade": GRADE, "ambience": "wind",
     "ambience_level": 0.6, "narration": fix_n, "say": say(fix_n), "shots": fix_shots},
    {"id": "calcutta", "type": "docu", "chapter": "Ice for India", "fade_out": True, "tail": 2.8, "grade": GRADE,
     "ambience": "sea", "narration": calc_n, "say": say(calc_n), "shots": calc_shots},
]
ep["metadata"]["description"] = (
    "In 1806, pond ice in Boston was worth nothing. Frederic Tudor shipped it to Martinique and lost everything. "
    "Then he beat the melt, and in 1833 sent a ship of it to Calcutta, four months away.\n\n{chapters}\n\n"
    "Sources: see sources.md in the episode folder. Reconstructions are labelled as abstract visualisations; "
    "archive photographs from later decades are labelled as later photographs.\n\n{credits}")
json.dump(ep, open("episode.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
print("ok", sum(len(s["shots"]) for s in ep["scenes"]), "shots")
