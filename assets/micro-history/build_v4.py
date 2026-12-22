"""Writes episode.json (v4: four Qwen3 narrators, one per scene) for "The Man Who Sold Ice to the Tropics". Every line of narration is checked in sources.md."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_kit"))
import align  # noqa: E402

NOTE = "Reconstruction"


def L(text, say=None, pause=.34, **k):
    return {"text": text, "say": say or text, "pause": pause, **k}


def S(shot, on=None, **k):
    return {"type": "set", "shot": shot, **({"on": on} if on else {}), **k}


def head(text, on=None, **k):
    return {"kind": "head", "text": text, **({"on": on} if on else {}), **k}


CALM = "Low, calm, intimate documentary narration. Speak like a real person telling a true story to one friend, unhurried, "
READS = {     # the voices the user heard as samples 6, 3, 4 and 5
    "aiden-6": dict(name="aiden", instructions=CALM + "in a steady, flowing rhythm, with quiet tension.", seeds=[23, 37, 41]),
    "aiden-3": dict(name="aiden", instructions=CALM + "with natural pauses and quiet tension.", seeds=[11, 23, 37]),
    "ryan-4": dict(name="ryan", instructions="A serious investigative documentary narrator. Measured pace, deep and controlled voice, dry understatement, "
                                             "slight weight on the important words.", seeds=[37, 11, 41, 53]),
    "fu-5": dict(name="uncle_fu", instructions=CALM + "with natural pauses and quiet tension.", seeds=[11, 23, 37])}
CAST = dict(hook="aiden-6", martinique="ryan-4", prison="fu-5", fix="aiden-3", demand="ryan-4", calcutta="fu-5", walden="aiden-6")


scenes = [
    dict(id="hook", chapter="A ship full of frozen pond", fade_in=.7, lead=1.5, tail=.5, ambience="sea", ambience_level=.8, score="mystery", read=[
        L("February, 1806.", "February, eighteen oh six.", .45),
        L("A ship is leaving Boston for the Caribbean.", pause=.38),
        L("And in its hold: a hundred and thirty tons of frozen pond.", "And in its hold, a hundred and thirty tons, of frozen pond.", .62),
        L("The Boston Gazette runs the story, and feels the need to say: 'No joke.'", "The Boston Gazette runs the story. And feels the need to say, No joke.", .6),
        L("The man behind it is twenty-two years old.", pause=.3),
        L("His name is Frederic Tudor.", pause=.55),
        L("This idea will cost him a fortune, and put him behind bars.", pause=.45),
        L("And then, it will make him rich.", "And then, it will make him rich.", .6)],
         shots=[
             S("dock_wide", items=[{"kind": "date", "text": "Boston, 1806", "sub": "February", "delay": 1.0, "y": 830}], note=NOTE),
             S("dock_carry", "Caribbean"),
             S("hold_wide", "hold", items=[{"kind": "number", "to": 130, "post": " tons", "sub": "of frozen pond", "on": "hundred", "y": 780, "count": .7}]),
             S("dock_ice", "frozen"),
             S("dock_back", "Boston", at=3),
             S("type", "No", at=3, hit=True, sfx="boom", items=[{"kind": "date", "text": "Boston Gazette", "sub": "1806", "delay": .5, "y": 850}]),
             S("dock_tudor", "man", at=4, labels=[{"p": [-.63, -3.1, 1.67], "text": "Frederic Tudor", "sub": "aged 22", "on": "name", "dx": -170, "dy": -30}]),
             S("cell", "cost", at=6, sfx="boom", move=[0, .6]),
             S("calcutta", "then", at=7, move=[.5, 1], lift=True)]),
    dict(id="martinique", chapter="The first voyage", lead=.9, tail=.7, ambience="sea", score="voyage", read=[
        L("He buys the ship himself.", pause=.35),
        L("Three weeks later, it reaches Martinique.", pause=.42),
        L("Some of the ice is gone. The rest has nowhere to go.", pause=.42, speed=.91),
        L("There is no ice house on the island, and nowhere cold enough to keep it.", pause=.42, speed=.9),
        L("So he stands in the heat, and watches forty-five hundred dollars turn into water.", pause=.5)],
         shots=[
             S("sea_dusk"),
             S("map1", "Three", at=1, route={"chart": 1, "span": [0, 1]},
               labels=[{"p": [-.43, .89, .02], "text": "Boston", "delay": .1, "dx": -70, "dy": -46}, {"p": [.043, -.633, .02], "text": "Martinique", "on": "Martinique", "dx": 80, "dy": -50}]),
             S("quay_wide", "Some", at=2, items=[{"kind": "date", "text": "Martinique", "sub": "March 1806", "delay": .3, "y": 830}]),
             S("quay_melt", "rest", at=2, move=[0, .45]),
             S("quay_tudor", "no", at=4),
             S("quay_wide", "Nowhere", at=5, move=[.6, 1]),
             S("quay_melt", "watches", at=6, move=[.4, 1], items=[{"kind": "number", "from": 0, "to": 4500, "pre": "$", "on": "forty-five", "count": 1.9, "y": 800, "sub": "lost"}])]),
    dict(id="prison", chapter="Prison", lead=.8, tail=.8, ambience="wind", ambience_level=.5, score="low", read=[
        L("He tries again, and the debts pile up.", pause=.5),
        L("In 1812, he can't pay. They lock him up.", "In eighteen twelve, he can't pay. They lock him up.", .5),
        L("In 1813, they lock him up again.", "In eighteen thirteen, they lock him up, again.", .7),
        L("And in 1815, when he finally sails for Havana, he leaves, in his own words, 'pursued by sheriffs to the very wharf.'",
          "And in eighteen fifteen, when he finally sails for Havana, he leaves, in his own words, pursued by sheriffs, to the very wharf.", .5)],
         shots=[
             S("desk"),
             S("cell", "1812", at=1, sfx="boom", items=[head("1812", "1812", y=850, size=130)]),
             S("cell_close", "1813", at=3, sfx="boom", items=[head("1813", "1813", y=850, size=130)]),
             S("chase", "1815", at=4, drop=True, items=[head("1815", "1815", y=850, size=130)]),
             S("chase_close", "words", at=4, items=[{"kind": "quote", "text": "\u201cpursued by sheriffs\nto the very [wharf]\u201d", "on": "pursued", "dur": 1.7, "y": 760, "by": "Frederic Tudor, 1815"}])]),
    dict(id="fix", chapter="Beating warm air", lead=.8, tail=.7, ambience="wind", ambience_level=.7, score="idea", read=[
        L("But the thing that's really chasing him is warm air.", pause=.45),
        L("Ice melts from the outside in.", pause=.35),
        L("So the trick was never to make it colder. It's to keep the heat out.", pause=.55),
        L("He tries rice chaff.", pause=.3),
        L("He tries wood shavings.", pause=.35),
        L("And then, something the sawmills throw away: sawdust.", "And then, something the sawmills throw away. Sawdust.", .65),
        L("In 1825, Nathaniel Wyeth hitches a horse to an ice cutter.", "In eighteen twenty-five, Nathaniel Wyeth hitches a horse to an ice cutter.", .4),
        L("Now every block comes out the same size. And matching blocks stack like masonry, with almost no gaps for the air.", pause=.45),
        L("The cost of cutting a ton falls from thirty cents to ten.", pause=.4)],
         shots=[
             S("hold_side"),
             S("quay_melt", "melts", at=1, move=[0, .5]),
             S("hold_close", "trick", at=2),
             S("bench_a", "chaff", at=4, labels=[{"p": [-1.33, -.40, .08], "text": "Rice chaff", "on": "chaff", "dx": 60, "dy": -230}]),
             S("bench_b", "shavings", at=5, labels=[{"p": [.22, -.42, .14], "text": "Wood shavings", "on": "shavings", "dx": 40, "dy": -260}]),
             S("bench_c", "something", at=6, labels=[{"p": [1.12, -.48, .20], "text": "Sawdust", "on": "Sawdust", "dx": -90, "dy": -150}]),
             S("pond_wide", "1825", at=8, items=[{"kind": "date", "text": "New England, 1825", "delay": .2, "y": 860}], note=NOTE),
             {"type": "photo", "src": "ice-plowing-loc.jpg", "on": "horse", "at": 8, "note": "Later photograph \u00b7 Library of Congress"},
             S("pond_top", "every", at=9),
             S("hold_wide", "stack", at=10, move=[.4, 1]),
             S("pond_saw", "cost", at=11, items=[{"kind": "number", "from": 30, "to": 10, "post": "\u00a2", "on": "thirty", "count": 1.5, "y": 800, "sub": "to cut a ton"}])]),
    dict(id="demand", chapter="Free ice", lead=.8, tail=.6, ambience="room", score="warm", read=[
        L("One problem is left. Nobody misses a cold drink they've never tasted.", pause=.5),
        L("So he gives it away.", pause=.35),
        L("Bartenders get free ice for a whole year.", pause=.45),
        L("One glass at a time, he teaches hot cities to want winter.", pause=.5)],
         shots=[
             S("bar_wide"),
             S("bar_man", "So", at=2),
             S("bar_glass", "free", at=3, items=[head("Free. For a [year].", "free", y=850, size=96)]),
             S("bar_wide", "teaches", at=4, move=[.55, 1])]),
    dict(id="calcutta", chapter="Four months to Calcutta", lead=.9, tail=.9, ambience="sea", score="voyage2", read=[
        L("Then, in May 1833, he aims for the other side of the world.", "Then, in May, eighteen thirty-three, he aims for the other side of the world.", .45),
        L("A hundred and eighty tons.", pause=.3),
        L("Sixteen thousand miles.", pause=.3),
        L("Four months at sea, crossing the equator twice.", pause=.7),
        L("In Calcutta, many people are sure it's a hoax.", pause=.55),
        L("Then the ice comes up.", pause=.9),
        L("A hundred tons of it. Still frozen.", "A hundred tons of it. Still, frozen.", .5)],
         shots=[
             S("map2", route={"chart": 2, "span": [0, 1], "anim": [.1, .97]},
               labels=[{"p": [-1.486, .834, .02], "text": "Boston", "delay": .3, "dx": 70, "dy": -62}]),
             S("hold_wide", "hundred", at=1, move=[0, .5], items=[{"kind": "number", "to": 180, "post": " tons", "on": "hundred", "count": .6, "y": 800}]),
             S("sea_storm", "Sixteen", at=2, items=[{"kind": "number", "to": 16000, "post": " miles", "on": "Sixteen", "count": .8, "y": 800, "sub": "four months"}]),
             S("map2_end", "equator", at=3, route={"chart": 2, "span": [0, 1], "anim": [-.9, .8]},
               labels=[{"p": [1.549, .368, .02], "text": "Calcutta", "delay": .3, "dx": -80, "dy": -60}]),
             S("calcutta", "Calcutta", at=4, items=[{"kind": "date", "text": "Calcutta", "sub": "September 1833", "delay": .3, "y": 850}], note=NOTE),
             S("calcutta_men", "hoax", at=4),
             S("calcutta_ice", "Then", at=5, drop=True),
             S("calcutta", "tons", at=6, move=[.5, 1], items=[{"kind": "number", "to": 100, "post": " tons", "on": "tons", "lead": .35, "count": .5, "y": 800, "sub": "still frozen"}])]),
    dict(id="walden", chapter="Whose pond was it?", lead=1.0, tail=3.2, fade_out=1.4, ambience="wind", score="ending", read=[
        L("The ice pays off a debt of a quarter of a million dollars. It makes Frederic Tudor rich.", pause=.75),
        L("And in the winter of 1846, a hundred men come to cut ice on a pond near Concord, Massachusetts.",
          "And in the winter of eighteen forty-six, a hundred men come to cut ice, on a pond near Concord, Massachusetts.", .45),
        L("A writer is living on the shore. He watches the blocks go, and thinks about where they'll end up.", pause=.6),
        L("The pond is Walden. The writer is Henry David Thoreau.", pause=.6),
        L("And he writes: 'The pure Walden water is mingled with the sacred water of the Ganges.'",
          "And he writes, the pure Walden water, is mingled with the sacred water, of the Ganges.", .5)],
         shots=[
             S("desk", move=[.3, 1], items=[{"kind": "number", "from": 0, "to": 250000, "pre": "$", "on": "quarter", "count": 1.6, "y": 850, "size": 150, "sub": "paid off in ice"}]),
             S("dock_ice", "rich", at=1),
             S("pond_top", "1846", at=2, move=[0, .8], items=[{"kind": "date", "text": "Concord, 1846", "sub": "winter", "delay": .4, "y": 850}], note=NOTE),
             S("walden", "writer", at=3),
             S("walden_close", "thinks", at=4, labels=[{"p": [-6.8, -7.3, 1.62], "text": "Henry David Thoreau", "on": "Henry", "dx": 120, "dy": -70}]),
             S("walden_ice", "pure", at=7, dim=.35, items=[{"kind": "quote", "text": "\u201cThe pure Walden water is mingled\nwith the sacred water of the [Ganges.]\u201d", "on": "pure",
                                                       "dur": 4.6, "x": 960, "anchor": "m", "y": 440, "size": 78, "by": "Henry David Thoreau, Walden, 1854"}])]),
]
for sc in scenes:
    sc["type"] = "docu"
    sc["voice"] = READS[CAST[sc["id"]]]
    sc["narration"] = " ".join(x["text"] for x in sc["read"])
    timed, k = align.align(sc["narration"], [{"w": w, "start": i, "end": i + 1} for i, w in enumerate(sc["narration"].split())]), 0
    for sh in sc["shots"]:                                  # "at" follows from the words: the next place in the script where each is said
        if sh.get("on"):
            j = align.find(timed, sh["on"], k)
            assert j is not None, f"{sc['id']}: {sh['on']!r} is not said after the previous shot"
            first = next(i for i, w in enumerate(timed) if w["sentence"] == timed[j]["sentence"])
            assert align.find(timed, sh["on"], first) == j, f"{sc['id']}: {sh['on']!r} is said earlier in the same sentence"
            sh["at"], k = timed[j]["sentence"], j + 1

old = json.loads((HERE / "episode-v2.json").read_text(encoding="utf-8"))
md = old["metadata"]
md["description"] = ("In February 1806 a 22-year-old from Boston put 130 tons of pond ice on a ship and pointed it at the Caribbean. It ruined him. "
                     "Then he worked out how to beat warm air, and in 1833 his ice reached Calcutta.\n\n{chapters}\n\nThe scenes are 3D reconstructions, not "
                     "records of what people or ships looked like. The photograph is from later decades and is labelled.\n\n"
                     "Main sources: Henry David Thoreau, Walden (1854), \"The Pond in Winter\"; the Boston Gazette notice of February 1806; "
                     "The Boston Globe (2018) on Frederic Tudor. Further reading: Gavin Weightman, The Frozen-Water Trade (2003).\n\n"
                     "The narrators are synthetic voices (Qwen3-TTS).\n\n{credits}")
md["pinned_comment"] = "Would you have bought ice in 1806?"
ep = dict(title="The Man Who Sold Ice to the Tropics", file="ice-king-v4.mp4", concept_id=old["concept_id"], status="v4", frame=[1920, 960], crf=17,
          voice=dict(engine="qwen", **READS["aiden-6"]),
          music=dict(style="score"), mix=dict(music=8.5, amb=13, duck=5), thumbnails=["ice-king"], scenes=scenes, metadata=md, sync=dict(lead=.22, accent_lead=.1))
(HERE / "episode.json").write_text(json.dumps(ep, indent=1, ensure_ascii=False), encoding="utf-8")
n = sum(len(sc["narration"].split()) for sc in scenes)
used = sorted({sh["shot"] for sc in scenes for sh in sc["shots"] if sh.get("shot")})
print(n, "words,", sum(len(sc["shots"]) for sc in scenes), "shots,", len(used), "camera moves:", ",".join(used))
