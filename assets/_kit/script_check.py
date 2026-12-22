"""Check an episode script for the things that make documentaries hold attention.

    python assets/_kit/script_check.py assets/micro-history

Writes <episode>/out/script-check.md. Targets come from the Fern measurements in assets/_research/
(fern-style.md, fern-sync.md): 150-190 words a minute, about one new shot per sentence, median shot
1.2-2.2 s, text arriving with its shot. Exits 0 always: it is advice for a writer, not a gate.

Checks
  hook        the first sentence is short and concrete (a number, date, name or a question)
  promise     within ~20 s the script says what the viewer will find out (a question, "how", "why", "but")
  open loop   a question raised early is answered later (shared key words between the opening and the end)
  payoff      the last scene returns to the opening's key words
  sentences   long sentences (over 28 words) are hard to speak and to cut to
  specifics   numbers, dates and names per minute (concrete details keep attention)
  sources     every number or date in the narration appears in <episode>/sources.md
  shots       seconds per shot and shots per sentence, against Fern's rhythm
  repetition  the same opening word on consecutive sentences
"""
import json
import re
import sys
from pathlib import Path

STOP = set("""a an the and or but if of to in on at by for with from as is was were be been are it its this that these
those he she they them his her their we you i our your not no so than then there here what which who whom when where
why how all any each few more most other some such only own same too very can will just one into over under after before
had has have do did does about up down out off again once""".split())


def sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+", (text or "").strip()) if s]


def key_words(text):
    return {w for w in re.findall(r"[a-z][a-z'-]{3,}", text.lower()) if w not in STOP}


def specifics(s):
    nums = re.findall(r"\b\d[\d,.]*\b", s)
    names = re.findall(r"(?<![.!?]\s)(?<!^)\b[A-Z][a-z]{2,}\b", s)
    return len(nums) + len(names)


def main():
    ep_dir = Path(sys.argv[1]).resolve()
    ep = json.loads((ep_dir / "episode.json").read_text(encoding="utf-8"))
    tl_path = ep_dir / "out" / "timeline.json"
    tl = json.loads(tl_path.read_text(encoding="utf-8")) if tl_path.exists() else None
    scenes = [sc for sc in ep["scenes"] if sc.get("narration")]
    all_sents = [s for sc in scenes for s in sentences(sc["narration"])]
    words = sum(len(s.split()) for s in all_sents)
    voice_s = sum(sc["voice_len"] for sc in tl["scenes"]) if tl else words / 2.7
    total_s = tl["total"] if tl else voice_s
    notes, good = [], []

    first = all_sents[0] if all_sents else ""
    if len(first.split()) <= 18 and (specifics(first) or first.endswith("?")):
        good.append(f"Hook: the first sentence is short and concrete (\"{first[:70]}\").")
    else:
        notes.append(f"Hook: make the first sentence shorter (now {len(first.split())} words) and concrete: a "
                     "number, a date, a name, or a question.")

    # promise / open loop: what the first ~20 s set up
    opening, t = [], 0.0
    for s in all_sents:
        opening.append(s)
        t += len(s.split()) / max(1e-6, words / voice_s)
        if t > 20:
            break
    open_text = " ".join(opening)
    if re.search(r"\?|\b(how|why|but|until|what happened)\b", open_text, re.I):
        good.append("Promise: the opening raises a question or a turn within about 20 s.")
    else:
        notes.append("Promise: in the first 20 s, say what the viewer will find out: pose the question (how "
                     "did..., why did...) or set up a turn (but...).")
    end_text = scenes[-1]["narration"] if scenes else ""
    shared = key_words(open_text) & key_words(end_text)
    if len(shared) >= 2:
        good.append(f"Payoff: the ending returns to the opening's words ({', '.join(sorted(shared)[:6])}).")
    else:
        notes.append("Payoff: the last scene should answer the opening question in its own words; right now the "
                     f"ending shares {len(shared)} key word(s) with the first 20 s.")

    long = [s for s in all_sents if len(s.split()) > 28]
    for s in long:
        notes.append(f"Long sentence ({len(s.split())} words), split it: \"{s[:90]}...\"")
    avg = words / max(1, len(all_sents))

    spm = sum(specifics(s) for s in all_sents) / max(1e-6, voice_s / 60)
    (good if spm >= 8 else notes).append(f"Specifics: {spm:.1f} numbers/dates/names per minute "
                                         f"({'good' if spm >= 8 else 'aim for 8+'}).")

    src = ep_dir / "sources.md"
    src_text = src.read_text(encoding="utf-8") if src.exists() else ""
    unsourced = sorted({n for s in all_sents for n in re.findall(r"\b\d[\d,.]*\d\b|\b\d\b", s)
                        if n.strip(".,") not in src_text})
    if unsourced:
        notes.append(f"Sources: these numbers are not in sources.md yet: {', '.join(unsourced)}.")
    elif src_text:
        good.append("Sources: every number in the narration appears in sources.md.")

    wpm = words / max(1e-6, voice_s / 60)
    (good if 145 <= wpm <= 195 else notes).append(f"Pace: {wpm:.0f} words a minute (Fern 146-191).")

    if tl and tl["scenes"] and "shots" in tl["scenes"][0]:
        starts = sorted([s["start"] for sc in tl["scenes"] for s in sc.get("shots", [])] +
                        [p for sc in tl["scenes"] for s in sc.get("shots", []) for p in s.get("punches", [])])
        bounds = starts + [total_s]
        lens = sorted(b - a for a, b in zip(bounds, bounds[1:]) if b > a)
        med = lens[len(lens) // 2] if lens else 0
        per_sent = len(starts) / max(1, len(all_sents))
        msg = (f"Shots (cuts and punch-ins): median {med:.1f} s, {per_sent:.1f} per sentence "
               "(Fern: median about 1.2 s measured frame by frame; 1.2-2.2 s with the analyzer's coarser cut detector).")
        ok = med <= 2.0 and per_sent >= 1.0
        (good if ok else notes).append(msg + ("" if ok else " Add shots or punch-ins: a new image or framing "
                                                          "for each new idea."))
        static = [s for sc in tl["scenes"] for s in sc.get("shots", []) if s["type"] in ("bigtext", "title")]
        if len(static) > 0.3 * max(1, len(starts)):
            notes.append(f"Variety: {len(static)} of {len(starts)} shots are text cards. Fern uses text cards "
                         "sparingly; show the thing instead (photo, footage, map, 3D) and keep text for the "
                         "few lines that must land.")

    # short parallel pairs ("The ice survived. The business did not.") are deliberate rhythm, not repetition
    reps = [(a.split()[0], b[:50]) for a, b in zip(all_sents, all_sents[1:])
            if a.split() and b.split() and a.split()[0].lower() == b.split()[0].lower()
            and not (len(a.split()) <= 6 and len(b.split()) <= 6)]
    for wd, s in reps:
        notes.append(f"Repetition: two sentences in a row start with \"{wd}\" (\"{s}...\").")

    md = [f"# Script check: {ep.get('title', ep_dir.name)}", "",
          f"{len(all_sents)} sentences, {words} words, average {avg:.1f} words a sentence, "
          f"{voice_s:.0f} s of narration.", "", "## Working", ""] + [f"- {g}" for g in good] + \
         ["", "## To improve", ""] + ([f"- {n}" for n in notes] or ["- Nothing flagged."])
    out = ep_dir / "out"
    out.mkdir(exist_ok=True)
    (out / "script-check.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"{len(good)} working, {len(notes)} to improve -> out/script-check.md")


if __name__ == "__main__":
    main()
