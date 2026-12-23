"""Writes episode.json (v6: v5 with some lines read faster and some slower, see PACE) for "The Man Who Sold Ice to the Tropics".

Pacing follows _research/fern-pacing.md: the voice sets something up and stops, the picture answers, and the next line goes on
from there without describing what was just seen. Between those moments sentences run on with short pauses.
One narrator; people who are quoted get their own voice. Every line is checked in sources.md."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_kit"))
import align  # noqa: E402

NOTE = "Reconstruction"


def L(text, say=None, pause=.32, **k):
    return {"text": text, "say": say or text, "pause": pause, **k}


def H(text, say=None, sec=2.0, kind="answer", dip=.4, **k):
    """A line after which the narrator is silent and the pictures go on alone."""
    return L(text, say, hold={"len": sec, "kind": kind, "dip": dip}, **k)


def S(shot, on=None, **k):
    return {"type": "set", "shot": shot, **({"on": on} if on else {}), **k}


def A(shot, after, wait, **k):
    """A shot inside a moment: `wait` seconds after line `after` has ended."""
    return {"type": "set", "shot": shot, "after": after, "wait": wait, **k}


def head(text, on=None, **k):
    return {"kind": "head", "text": text, **({"on": on} if on else {}), **k}


CALM = "Low, calm, intimate documentary narration. Speak like a real person telling a true story to one friend, "
NARRATOR = dict(name="aiden", instructions=CALM + "dry and understated, in a natural, uneven rhythm: quickly through the ordinary parts, then taking time over the words that matter.", seeds=[23, 37, 41, 11])
SPEAKERS = {
    "gazette": dict(name="uncle_fu", instructions="An old newspaperman reading his own notice aloud, dry and matter-of-fact, a little amused.", seeds=[11, 23, 37]),
    "tudor": dict(name="ryan", instructions="A proud, bitter man reading from his own diary. Low, controlled, tired anger.", seeds=[37, 11, 41]),
    "thoreau": dict(name="uncle_fu", instructions="A quiet writer reading his own words aloud, slowly, with wonder.", seeds=[11, 23, 37])}

# How fast each of the narrator's lines is read, against the normal speed (voice "syllables", per second): the background is
# run through, the line that matters is slow. {words: speed} slows down only those words. Quoted people keep their own speed.
PACE = {
    "hook": {0: 1.05, 1: .8, 2: 1.18, 4: 1.12, 5: (1.05, {"behind bars.": .75}), 6: .8},
    "martinique": {0: 1.15, 1: 1.2, 2: .75, 3: .85},
    "prison": {0: 1.1, 1: .9, 2: .82, 3: 1.18},
    "fix": {0: .9, 1: (1.12, {"keep the heat out.": .8}), 2: 1.15, 3: .75, 4: 1.15, 5: 1.2, 6: .92},
    "demand": {0: (1.05, {"so he gives it away.": .82}), 1: 1.12, 2: .88},
    "calcutta": {0: 1.12, 1: .85, 2: 1.1, 3: .78, 4: .78},
    "walden": {0: (1.12, {"makes Frederic Tudor rich.": .85}), 1: 1.15, 2: .95, 3: .95}}

# What the voice is given to read. A comma tells it a new part begins (most are then run over, some become a breath), "..." is a
# hesitation before the words that matter: few of them, or it turns into a mannerism.
SAY = {
    "hook": {0: "A ship is leaving Boston for the Caribbean, and this is what's in the hold.",
             1: "A hundred and thirty tons... of frozen pond.",
             2: "The Boston Gazette runs the story, and feels the need to begin it like this.",
             4: "The man behind it is twenty-two, and his name is Frederic Tudor.",
             5: "This idea will cost him a fortune, and put him... behind bars."},
    "martinique": {0: "He buys the ship himself, and three weeks later, it reaches Martinique.",
                   1: "Some of the ice is already gone, and the rest has nowhere to go, because there's no ice house on the island, and nowhere cold enough to keep it.",
                   2: "All he can do... is stand there.",
                   3: "Forty-five hundred dollars, turned into water."},
    "prison": {0: "He tries again, and the debts pile up.", 1: "In eighteen twelve, he can't pay.", 2: "In eighteen thirteen, he can't pay... again."},
    "fix": {0: "But the thing that's really chasing him... is warm air.",
            1: "Ice melts from the outside in, so the trick was never to make it colder, but to keep the heat out.",
            2: "He tries rice chaff, he tries wood shavings, and then... something the sawmills throw away.",
            4: "In eighteen twenty-five, Nathaniel Wyeth hitches a horse to an ice cutter.",
            5: "Now every block comes out the same size, and matching blocks stack like masonry, with almost no gaps for the air.",
            6: "The cost of cutting a ton falls from thirty cents... to ten."},
    "demand": {2: "One glass at a time, he teaches hot cities to want winter."},
    "calcutta": {0: "Then, in May eighteen thirty-three, he aims for the other side of the world.",
                 2: "In Calcutta, many people are sure it's a hoax.",
                 3: "Then... the ice comes up."},
    "walden": {0: "The ice pays off a debt of a quarter of a million dollars, and it makes Frederic Tudor rich.",
               2: "A writer is living on the shore, and he watches the blocks go, and thinks about where they'll end up."}}

# loud sounds: [seconds into the shot, recording, level against the voice's peak, from second, length]
SLAM, CHAIN, RUN, BARK, THUNDER, CRACK, SLIDE, POUR, SWIRL, HORSE, SNORT, SAW, SCATTER, HIT, SUBDROP, BRAAM = \
    6716, 4592, 2905, 3179, 522, 1769, 1770, 1133, 2171, 5996, 1600, 4898, 6295, 6609, 4222, 4538

scenes = [
    dict(id="hook", chapter="A ship full of frozen pond", fade_in=.5, lead=2.9, open="open", tail=.05, score="mystery", read=[
        H("A ship is leaving Boston for the Caribbean, and this is what's in the hold.", "A ship is leaving Boston for the Caribbean and this is what's in the hold.", sec=2.2, kind="reveal", dip=.35),
        L("A hundred and thirty tons of frozen pond.", pause=.42),
        L("The Boston Gazette runs the story, and feels the need to begin it like this:", "The Boston Gazette runs the story and feels the need to begin it like this.", .4),
        L("'No joke. A vessel has cleared at the Custom House for Martinique with a cargo of ice.'",
          "No joke. A vessel has cleared at the Custom House for Martinique with a cargo of ice.", .6, by="gazette"),
        L("The man behind it is twenty-two, and his name is Frederic Tudor.", "The man behind it is twenty-two and his name is Frederic Tudor.", .18),
        H("This idea will cost him a fortune, and put him behind bars.", "This idea will cost him a fortune and put him behind bars.", sec=1.8, dip=.45),
        H("And then it will make him rich.", sec=5.4, kind="montage", dip=.35)],
         shots=[
             S("dock_carry", move=[0, .8], loud=[[.55, 1785, .8, .2, 2.2]]),
             {"type": "set", "shot": "dock_wide", "t": 1.4, "items": [{"kind": "date", "text": "Boston, 1806", "sub": "February", "delay": .35, "y": 830}], "note": NOTE},
             S("dock_back", "this", lead=.3),
             A("hold_wide", 0, .3, light=[[0, 0], [.25, .06], [1.1, 1.05], [1.5, .95], [2, 1]], loud=[[.15, CRACK, .8, .7, 2.6], [.2, SUBDROP, .4, 0, 2]], move=[0, .7],
               items=[{"kind": "number", "to": 130, "post": " tons", "sub": "of frozen pond", "on": "hundred", "y": 780, "count": .7}]),
             S("dock_ice", "frozen"),
             S("dock_wide", "Boston", at=3, move=[.5, 1]),
             S("type", "No", at=4, hit=True, sfx="boom", items=[{"kind": "date", "text": "Boston Gazette", "sub": "1806", "delay": .5, "y": 850}]),
             S("dock_tudor", "man", at=5, labels=[{"p": [-.63, -3.1, 1.67], "text": "Frederic Tudor", "sub": "aged 22", "on": "name", "dx": -170, "dy": -30}]),
             S("dock_back", "cost", move=[.5, 1]),
             A("cell", 5, .05, light=[[0, 0], [.4, 0], [.46, 1.25], [.8, 1]], shake=[[.42, 15, .5]], loud=[[.24, SLAM, 1.25, .5, 1.6], [.41, HIT, .8, 0, 2.2]], move=[0, .5]),
             S("desk", "then", move=[0, .5]),
             A("sea_storm", 6, .15, flash=[.25], roll=[.5, 5], loud=[[.2, THUNDER, .85, 7.75, 4.0], [.15, BRAAM, .55, 0, 3]], move=[.5, .8]),
             A("chase", 6, 1.15, move=[.2, .7]),
             A("calcutta", 6, 2.05, move=[.4, .8]),
             A("sea_dusk", 6, 2.95, move=[0, .6], loud=[[0, HIT, .7, 0, 2.4]], items=[{"kind": "title", "text": "The Ice King", "sub": "1806 \u2013 1846", "delay": .15, "y": 520, "size": 158}])]),
    dict(id="martinique", chapter="The first voyage", lead=.35, tail=.3, score="voyage", read=[
        L("He buys the ship himself, and three weeks later, it reaches Martinique.", "He buys the ship himself and three weeks later it reaches Martinique.", .5),
        L("Some of the ice is already gone, and the rest has nowhere to go, because there's no ice house on the island and nowhere cold enough to keep it.",
          "Some of the ice is already gone and the rest has nowhere to go, because there's no ice house on the island and nowhere cold enough to keep it.", .7),
        H("All he can do is stand there.", sec=4.0, kind="hush", dip=.0),
        L("Forty-five hundred dollars, turned into water.", "Forty-five hundred dollars turned into water.", .5)],
         shots=[
             S("map1", route={"chart": 1, "span": [0, 1]},
               labels=[{"p": [-.43, .89, .02], "text": "Boston", "delay": .1, "dx": -70, "dy": -46}, {"p": [.043, -.633, .02], "text": "Martinique", "on": "Martinique", "dx": 80, "dy": -50}]),
             S("quay_wide", "Some", at=1, items=[{"kind": "date", "text": "Martinique", "sub": "March 1806", "delay": .3, "y": 830}]),
             S("hold_side", "rest", at=2, move=[0, .5]),
             S("quay_wide", "island", at=2, move=[.5, 1]),
             S("quay_tudor", "All", at=3),
             A("quay_lapse", 2, .0, move=[0, .88], loud=[[.0, 4842, .16, 2, 4.6], [.9, 6793, .30, .5, 3.4]]),
             S("quay_lapse", "Forty-five", at=4, move=[.88, 1], items=[{"kind": "number", "from": 0, "to": 4500, "pre": "$", "on": "Forty-five", "count": 1.3, "y": 875, "size": 150, "sub": "lost"}])]),
    dict(id="prison", chapter="Prison", lead=.35, tail=.0, score="low", read=[
        L("He tries again, and the debts pile up.", "He tries again and the debts pile up.", .19),
        H("In 1812, he can't pay.", "In eighteen twelve he can't pay.", 1.7, dip=.45),
        H("In 1813, he can't pay again.", "In eighteen thirteen he can't pay again.", 1.4, dip=.35),
        L("And in 1815, when he finally sails for Havana, he leaves, in his own words:", "And in eighteen fifteen, when he finally sails for Havana, he leaves, in his own words:", .32),
        H("'Pursued by sheriffs to the very wharf.'", "Pursued by sheriffs to the very wharf.", 2.4, by="tudor", dip=.25)],
         shots=[
             S("desk"),
             S("desk", "1812", at=1, move=[.75, 1], items=[head("1812", "1812", y=850, size=130)]),
             A("cell", 1, .05, light=[[0, 0], [.4, 0], [.46, 1.25], [.8, 1]], shake=[[.42, 15, .5]], loud=[[.24, SLAM, 1.3, .5, 1.6], [.41, HIT, .8, 0, 2.2]], move=[.3, .8],
               items=[{"kind": "date", "text": "Debtors' prison", "sub": "1812", "delay": .6, "y": 850}]),
             S("dock_tudor", "1813", at=2, move=[.4, 1], items=[head("1813", "1813", y=850, size=130)]),
             A("cell_close", 2, .05, light=[[0, 0], [.3, 0], [.36, 1.25], [.7, 1]], shake=[[.32, 18, .5]], loud=[[.14, SLAM, 1.4, .5, 1.6], [.31, HIT, .9, 0, 2.2], [.75, CHAIN, .4, .5, 1.2]]),
             S("sea_dusk", "1815", at=3, move=[.6, 1], items=[head("1815", "1815", y=850, size=130)]),
             S("chase", "pursued", move=[0, .5], roll=[.25, 1.7], items=[{"kind": "quote", "text": "\u201cpursued by sheriffs\nto the very [wharf]\u201d", "on": "pursued", "dur": 1.7, "y": 760, "by": "Frederic Tudor, 1815"}]),
             A("chase_close", 4, .15, roll=[.45, 1.1], loud=[[.0, RUN, 1.0, .2, 3.2], [.35, BARK, .5, 0, 1.0], [1.1, 3178, .35, .3, 1.4]])]),
    dict(id="fix", chapter="Beating warm air", lead=.4, tail=.3, score="idea", read=[
        L("But the thing that's really chasing him is warm air.", pause=.42),
        L("Ice melts from the outside in, so the trick was never to make it colder, but to keep the heat out.",
          "Ice melts from the outside in so the trick was never to make it colder, but to keep the heat out.", .55),
        H("He tries rice chaff, he tries wood shavings, and then, something the sawmills throw away.",
          "He tries rice chaff, he tries wood shavings, and then something the sawmills throw away.", sec=1.6, kind="reveal", dip=.25),
        L("Sawdust.", pause=.6),
        L("In 1825, Nathaniel Wyeth hitches a horse to an ice cutter.", "In eighteen twenty-five Nathaniel Wyeth hitches a horse to an ice cutter.", .45),
        L("Now every block comes out the same size, and matching blocks stack like masonry, with almost no gaps for the air.",
          "Now every block comes out the same size and matching blocks stack like masonry, with almost no gaps for the air.", .3),
        L("The cost of cutting a ton falls from thirty cents to ten.", pause=.4)],
         shots=[
             S("hold_side"),
             S("quay_melt", "melts", at=1, move=[0, .5]),
             S("hold_close", "trick", at=2),
             S("bench_a", "chaff", at=4, labels=[{"p": [-1.33, -.40, .08], "text": "Rice chaff", "on": "chaff", "dx": 60, "dy": -230}]),
             S("bench_b", "shavings", labels=[{"p": [.22, -.42, .14], "text": "Wood shavings", "on": "shavings", "dx": 40, "dy": -260}]),
             S("hold_side", "something", move=[.6, 1]),
             A("bench_c", 2, .2, light=[[0, .0], [.2, .08], [.9, 1.05], [1.4, 1]], loud=[[.15, SCATTER, .45, .05, 1.8]],
               labels=[{"p": [1.12, -.48, .20], "text": "Sawdust", "on": "Sawdust", "dx": -90, "dy": -150}]),
             S("pond_wide", "1825", at=8, items=[{"kind": "date", "text": "New England, 1825", "delay": .2, "y": 860}], note=NOTE),
             {"type": "photo", "src": "ice-plowing-loc.jpg", "on": "hitches", "lead": .2, "note": "Later photograph \u00b7 Library of Congress",
              "loud": [[.5, HORSE, .35, .35, 2.2], [2.0, SNORT, .3, 0, .9]]},
             S("pond_top", "every"),
             S("hold_wide", "stack", move=[.4, 1]),
             S("pond_saw", "cost", items=[{"kind": "number", "from": 30, "to": 10, "post": "\u00a2", "on": "thirty", "count": 1.5, "y": 800, "sub": "to cut a ton"}])]),
    dict(id="demand", chapter="Free ice", lead=.4, tail=.25, score="warm", read=[
        L("One problem is left. Nobody misses a cold drink they've never tasted, so he gives it away.", "One problem is left. Nobody misses a cold drink they've never tasted, so he gives it away.", .19),
        H("Bartenders get free ice for a whole year.", sec=1.1, dip=.1),
        L("One glass at a time, he teaches hot cities to want winter.", "One glass at a time he teaches hot cities to want winter.", .4)],
         shots=[
             S("bar_wide"),
             S("bar_man", "So", at=2, items=[head("Free. For a [year].", "free", y=850, size=96)]),
             A("bar_glass", 1, .1, loud=[[.1, POUR, .9, .42, 1.6], [.8, SWIRL, .35, .2, 1.4]]),
             S("bar_wide", "teaches", move=[.55, 1])]),
    dict(id="calcutta", chapter="Four months to Calcutta", lead=.45, tail=.3, score="voyage2", read=[
        L("Then, in May 1833, he aims for the other side of the world.", "Then in May eighteen thirty-three he aims for the other side of the world.", .4),
        H("A hundred and eighty tons, sixteen thousand miles, four months at sea.", sec=5.2, kind="montage", dip=.3, breath=.4),
        L("In Calcutta, many people are sure it's a hoax.", "In Calcutta many people are sure it's a hoax.", .7),
        H("Then the ice comes up.", sec=2.7, kind="reveal", dip=.65),
        L("A hundred tons of it. Still frozen.", "A hundred tons of it. Still frozen.", .5)],
         shots=[
             S("map2", route={"chart": 2, "span": [0, 1], "draw": [0, .2]}, move=[0, .5],
               labels=[{"p": [-1.486, .834, .02], "text": "Boston", "delay": .3, "dx": 70, "dy": -62}]),
             S("hold_wide", "hundred", move=[0, .4], items=[{"kind": "number", "to": 180, "post": " tons", "on": "hundred", "count": .6, "y": 800}]),
             S("sea_dusk", "Sixteen", at=2, move=[.2, .7], items=[{"kind": "number", "to": 16000, "post": " miles", "on": "Sixteen", "count": .8, "y": 800}]),
             A("map2", 1, .2, move=[.5, 1], route={"chart": 2, "span": [0, 1], "draw": [.2, .62]},
               items=[{"kind": "steps", "steps": ["May", "June", "July"], "each": .55, "sub": "1833", "delay": .05, "y": 850}]),
             A("sea_storm", 1, 1.85, move=[0, .6], roll=[.9, 3.1], flash=[.3, 1.15], loud=[[.25, THUNDER, 1.0, 7.75, 4.5], [0, 5796, .4, .5, 2.4]]),
             A("map2_end", 1, 3.55, move=[.1, 1], route={"chart": 2, "span": [0, 1], "draw": [.66, 1]},
               items=[{"kind": "steps", "steps": ["August", "September"], "each": .8, "sub": "1833", "delay": .05, "y": 850}],
               labels=[{"p": [1.549, .368, .02], "text": "Calcutta", "delay": .95, "dx": -80, "dy": -60}]),
             S("calcutta_shut", "Calcutta", at=4, note=NOTE),
             S("calcutta_doubt", "sure"),
             A("calcutta_ice", 3, .15, light=[[0, 0], [.5, .02], [1.35, 1.1], [1.9, 1]], loud=[[.45, SLIDE, .9, .5, 3.0], [.5, SUBDROP, .45, 0, 2]]),
             S("calcutta", "tons", at=6, move=[.5, 1], items=[{"kind": "number", "to": 100, "post": " tons", "on": "tons", "lead": .35, "count": .5, "y": 800, "sub": "still frozen"}])]),
    dict(id="walden", chapter="Whose pond was it?", lead=.4, tail=4.0, close="end", fade_out=1.8, score="ending", read=[
        L("The ice pays off a debt of a quarter of a million dollars, and it makes Frederic Tudor rich.",
          "The ice pays off a debt of a quarter of a million dollars and it makes Frederic Tudor rich.", .75),
        H("And in the winter of 1846, a hundred men come to cut ice on a pond near Concord, Massachusetts.",
          "And in the winter of eighteen forty-six, a hundred men come to cut ice on a pond near Concord, Massachusetts.", 1.1, dip=.0),
        L("A writer is living on the shore, and he watches the blocks go, and thinks about where they'll end up.",
          "A writer is living on the shore and he watches the blocks go and thinks about where they'll end up.", .8),
        L("The pond is Walden, the writer is Henry David Thoreau, and he writes:", "The pond is Walden, the writer is Henry David Thoreau, and he writes.", .5, breath=.38),
        L("'The pure Walden water is mingled with the sacred water of the Ganges.'", "The pure Walden water is mingled with the sacred water of the Ganges.", .5, by="thoreau")],
         shots=[
             S("desk", move=[.3, 1], items=[{"kind": "number", "from": 0, "to": 250000, "pre": "$", "on": "quarter", "count": 1.6, "y": 850, "size": 150, "sub": "paid off in ice"}]),
             S("dock_ice", "rich"),
             S("pond_wide", "1846", items=[{"kind": "date", "text": "Concord, 1846", "sub": "winter", "delay": .4, "y": 850}], note=NOTE),
             A("pond_top", 1, .05, move=[0, .7], loud=[[.1, SAW, .6, 1.1, 2.0]]),
             S("walden", "writer", at=2),
             S("walden_close", "thinks", labels=[{"p": [-6.8, -7.3, 1.62], "text": "Henry David Thoreau", "on": "Henry", "dx": 120, "dy": -70}]),
             S("walden_ice", "pure", dim=.35, items=[{"kind": "quote", "text": "\u201cThe pure Walden water is mingled\nwith the sacred water of the [Ganges.]\u201d", "on": "pure",
                                                       "dur": 4.6, "x": 960, "anchor": "m", "y": 440, "size": 78, "by": "Henry David Thoreau, Walden, 1854"}])]),
]
for sc in scenes:
    for i, p in PACE.get(sc["id"], {}).items():
        p, within = p if isinstance(p, tuple) else (p, None)
        sc["read"][i].update(pace=p, **({"within": within} if within else {}))
    for i, t in SAY.get(sc["id"], {}).items():
        assert len(t.split()) == len(sc["read"][i]["say"].split()), t
        sc["read"][i]["say"] = t
    sc["type"] = "docu"
    sc["narration"] = " ".join(x["text"] for x in sc["read"])
    timed, k = align.align(sc["narration"], [{"w": w, "start": i, "end": i + 1} for i, w in enumerate(sc["narration"].split())]), 0
    ends = [sum(len(x["text"].split()) for x in sc["read"][: i + 1]) for i in range(len(sc["read"]))]
    for sh in sc["shots"]:                                  # "at" follows from the words: the next place in the script where each is said
        if "after" in sh:
            k = max(k, ends[sh["after"]])
            sh["at"] = timed[min(k, len(timed) - 1)]["sentence"]
        if sh.get("on"):
            j = align.find(timed, sh["on"], k)
            assert j is not None, f"{sc['id']}: {sh['on']!r} is not said after the previous shot"
            first = next(i for i, w in enumerate(timed) if w["sentence"] == timed[j]["sentence"])
            assert align.find(timed, sh["on"], first) == j, f"{sc['id']}: {sh['on']!r} is said earlier in the same sentence"
            sh["at"], k = timed[j]["sentence"], j + 1

md = json.loads((HERE / "episode-v2.json").read_text(encoding="utf-8"))
concept, md = md["concept_id"], md["metadata"]
md["description"] = ("In February 1806 a 22-year-old from Boston put 130 tons of pond ice on a ship and pointed it at the Caribbean. It ruined him. "
                     "Then he worked out how to beat warm air, and in 1833 his ice reached Calcutta.\n\n{chapters}\n\nThe scenes are 3D reconstructions, not "
                     "records of what people or ships looked like. The photograph is from later decades and is labelled.\n\n"
                     "Main sources: Henry David Thoreau, Walden (1854), \"The Pond in Winter\"; the Boston Gazette notice of February 1806; "
                     "The Boston Globe (2018) on Frederic Tudor. Further reading: Gavin Weightman, The Frozen-Water Trade (2003).\n\n"
                     "The narrator and the quoted voices are synthetic (Qwen3-TTS).\n\n{credits}")
md["pinned_comment"] = "Would you have bought ice in 1806?"
ep = dict(title="The Man Who Sold Ice to the Tropics", file="ice-king-v6.mp4", concept_id=concept, status="v6", frame=[1920, 960], crf=17,
          voice=dict(engine="qwen", run_on="natural", breaths=2.2, syllables=4.9, **NARRATOR, speakers=SPEAKERS),
          music=dict(style="score"), mix=dict(music=8.5, amb=13, duck=5, action=7), thumbnails=["ice-king"], scenes=scenes, metadata=md, sync=dict(lead=.22, accent_lead=.1, min_shot=.6))
(HERE / "episode.json").write_text(json.dumps(ep, indent=1, ensure_ascii=False), encoding="utf-8")
print(sum(len(sc["narration"].split()) for sc in scenes), "words,", sum(len(sc["shots"]) for sc in scenes), "shots,",
      sum(1 for sc in scenes for x in sc["read"] if x.get("hold")) + 2, "moments,", round(sum(x["hold"]["len"] for sc in scenes for x in sc["read"] if x.get("hold")) + 2.9 + 4.0, 1), "s of them")
