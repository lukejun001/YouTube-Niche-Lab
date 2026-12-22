"""Listen back to every spoken line and flag takes that say the wrong thing, rush, drag or carry noise at the ends.

    python assets/_kit/takes.py assets/micro-history

Uses the same speech model as the sync check. A flagged line gets another take by giving it a new "seed"
in the script's "read" entry (the line's file name depends on it, so only that line is spoken again).
"""
import difflib
import glob
import json
import os
import re
import sys

import numpy as np

KIT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, KIT)
import align  # noqa: E402
import audio  # noqa: E402

ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()

ALIAS = {"rider": "writer", "frederick": "frederic", "wyatt": "wyeth", "wyath": "wyeth", "thorow": "thoreau", "thorough": "thoreau", "icehouse": "ice house"}   # same sound, other spelling


def spoken(n):
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + (" " + ONES[n % 10] if n % 10 else "")
    if 1100 <= n < 2000:
        return spoken(n // 100) + " " + (spoken(n % 100) if n % 100 > 9 else "oh " + ONES[n % 100] if n % 100 else "hundred")
    if n < 1000:
        return ONES[n // 100] + " hundred" + (" " + spoken(n % 100) if n % 100 else "")
    return spoken(n // 1000) + " thousand" + (" " + spoken(n % 1000) if n % 1000 else "")


def norm(s):
    s = re.sub(r"(\d),(\d)", r"\1\2", s.lower().replace("$", " "))
    s = re.sub(r"\d+", lambda m: " " + spoken(int(m.group())) + " ", s)
    s = re.sub(r"[^a-z ]", "", s.replace("-", " ")).replace("now here", "nowhere").split()
    s = [ALIAS.get(w, w) for w in s]
    return [w for w in s if w not in ("a", "and", "dollars", "dollar", "the")]


def heard(wav):
    """The words the speech model hears, remembered next to the take (a take never changes, a new one gets a new name)."""
    memo = wav[:-4] + ".heard.txt"
    if os.path.exists(memo) and os.path.getmtime(memo) >= os.path.getmtime(wav):
        return open(memo, encoding="utf-8").read()
    said = " ".join(w["w"] if "w" in w else w.get("word", "") for w in align.words(wav))
    with open(memo, "w", encoding="utf-8") as f:
        f.write(said)
    return said


def check(wav, text):
    a = audio.trim(audio.read_wav(wav), keep=.05)
    said = heard(wav)
    m = difflib.SequenceMatcher(None, norm(text), norm(said)).ratio()
    wps = len(text.split()) / max(.3, len(a) / audio.SR)
    flags = []
    if m < .93:
        flags.append("words")
    if len(text.split()) > 4 and not 1.7 < wps < 4.2:
        flags.append(f"pace {wps:.1f}")
    e = np.abs(a[-int(.05 * audio.SR):]).max()
    if e > .25 * np.abs(a).max():
        flags.append("cut off at the end")
    return m, wps, len(a) / audio.SR, said, flags


def main():
    ep = json.load(open(os.path.join(sys.argv[1], "episode.json"), encoding="utf-8"))
    jobs = {}
    for jf in glob.glob(os.path.join(sys.argv[1], "out", "voice", "lines", "jobs*.json")):
        for j in json.load(open(jf, encoding="utf-8")):
            jobs[(j["text"], j["seed"])] = j["out"]
    bad = 0
    for sc in ep["scenes"]:
        for k, ln in enumerate(sc.get("read", [])):
            w = jobs.get((ln["say"], ln.get("seed", 7)))
            if not w or not os.path.exists(w):
                continue
            m, wps, d, said, fl = check(w, ln["say"])
            bad += bool(fl)
            print(f"{'!!' if fl else 'ok'} {sc['id']:10} {k + 1:2} {d:4.1f}s {wps:.1f} w/s match {m:.2f} {', '.join(fl)}" + (f"\n     want: {ln['say']}\n     said: {said}" if fl else ""), flush=True)
    print(f"{bad} line(s) need another take")


if __name__ == "__main__":
    main()
