"""Word timings read back from audio with a local speech model (NVIDIA Parakeet TDT 0.6B v3).

    words(wav)            -> [{"w", "start", "end"}]  what the model heard, in seconds (cached next to the wav)
    align(text, heard)    -> one timed entry per whitespace word of `text` (the script), with
                             "matched": False where the time was interpolated between neighbours
    find(timed, word, from_index=0) -> index of the next script word equal to `word`

Needs `pip install onnx-asr`. The model (~640 MB) is read from the Hugging Face cache when it is there
(the lab's stt.py puts it there); otherwise it is downloaded once, which needs `huggingface_hub`.
Token times come in 80 ms steps, so expect about +-0.08 s.
"""
import difflib
import glob
import json
import os
import re
from pathlib import Path

MODEL = "nemo-parakeet-tdt-0.6b-v3"
_HUB = os.path.expanduser("~/.cache/huggingface/hub")
_CACHE = {}


def available():
    try:
        import onnx_asr  # noqa: F401
        return True
    except ImportError:
        return False


def _snapshot(repo):
    hits = glob.glob(os.path.join(_HUB, f"models--istupakov--{repo}", "snapshots", "*"))
    return hits[0] if hits else None


def _model():
    if "m" not in _CACHE:
        import onnx_asr
        m = onnx_asr.load_model(MODEL, _snapshot("parakeet-tdt-0.6b-v3-onnx"), quantization="int8")
        vad = onnx_asr.load_vad("silero", _snapshot("silero-vad-onnx"))
        _CACHE["m"] = m.with_vad(vad).with_timestamps()
    return _CACHE["m"]


def words(wav, cache=True):
    """Words the speech model hears in `wav`, with start/end seconds."""
    wav = Path(wav)
    side = wav.with_suffix(".words.json")
    stamp = f"{wav.stat().st_size}:{int(wav.stat().st_mtime)}"
    if cache and side.exists():
        data = json.loads(side.read_text(encoding="utf-8"))
        if data.get("stamp") == stamp:
            return data["words"]
    out = []
    for seg in _model().recognize(str(wav), channel="mean"):
        ends = getattr(seg, "end_timestamps", None) or []
        cur = None
        for k, (tok, t) in enumerate(zip(seg.tokens, seg.timestamps)):
            t0 = seg.start + t
            t1 = seg.start + (ends[k] if k < len(ends) else t + 0.08)
            if tok.startswith(" ") or cur is None:
                if cur and cur["w"].strip():
                    out.append(cur)
                cur = {"w": tok.strip(), "start": round(t0, 3), "end": round(t1, 3)}
            else:
                cur["w"] += tok
                cur["end"] = round(t1, 3)
        if cur and cur["w"].strip():
            out.append(cur)
    # a word lasts at least until its last token ends; never past the next word's start
    for a, b in zip(out, out[1:]):
        a["end"] = round(min(max(a["end"], a["start"] + 0.08), b["start"]), 3)
    if cache:
        side.write_text(json.dumps({"stamp": stamp, "words": out}, indent=0), encoding="utf-8")
    return out


# ------------------------------------------------------------------------------ matching
_ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen " \
        "sixteen seventeen eighteen nineteen".split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def _two(n):
    return [_ONES[n]] if n < 20 else [_TENS[n // 10]] + ([_ONES[n % 10]] if n % 10 else [])


def _cardinal(n):
    if n < 100:
        return _two(n)
    if n < 1000:
        return [_ONES[n // 100], "hundred"] + (_cardinal(n % 100) if n % 100 else [])
    if n < 1_000_000:
        return _cardinal(n // 1000) + ["thousand"] + (_cardinal(n % 1000) if n % 1000 else [])
    return [str(n)]


def _number(s):
    n = int(s)
    if 1100 <= n <= 2099 and n % 100 and len(s) == 4:          # years: eighteen oh six
        lo = n % 100
        return _two(n // 100) + (["oh", _ONES[lo]] if lo < 10 else _two(lo))
    return _cardinal(n)


def norm(word):
    """Comparable tokens for one written word: lowercase, no punctuation, digits spelled out."""
    out = []
    for part in re.split(r"[\s\-\u2013\u2014/]+", word.lower()):
        part = re.sub(r"[^a-z0-9']", "", part).strip("'")
        if not part:
            continue
        if part.isdigit():
            out += _number(part)
        elif re.fullmatch(r"\d+(st|nd|rd|th|s)", part):
            out += _number(re.match(r"\d+", part).group())
        else:
            out.append(part)
    return out


def align(text, heard):
    """Give every whitespace word of `text` a start/end from the heard words."""
    script = text.split()
    a, a_owner = [], []
    for i, w in enumerate(script):
        for t in norm(w):
            a.append(t)
            a_owner.append(i)
    b, b_owner = [], []
    for j, h in enumerate(heard):
        for t in norm(h["w"]):
            b.append(t)
            b_owner.append(j)
    times = [None] * len(script)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    pairs = []
    for op, a0, a1, b0, b1 in sm.get_opcodes():
        # equal runs, and same-length substitutions (a name the model spelled differently)
        if op == "equal" or (op == "replace" and a1 - a0 == b1 - b0):
            pairs += zip(range(a0, a1), range(b0, b1))
    for ka, kb in pairs:
        i, j = a_owner[ka], heard[b_owner[kb]]
        if times[i] is None:
            times[i] = [j["start"], j["end"]]
        else:
            times[i][1] = max(times[i][1], j["end"])
    out = [{"w": w, "start": None, "end": None, "matched": times[i] is not None} for i, w in enumerate(script)]
    for i, t in enumerate(times):
        if t:
            out[i]["start"], out[i]["end"] = t
    # interpolate unmatched runs between the nearest matched neighbours, by character length
    end_all = heard[-1]["end"] if heard else 0.0
    i = 0
    while i < len(out):
        if out[i]["matched"]:
            i += 1
            continue
        j = i
        while j < len(out) and not out[j]["matched"]:
            j += 1
        t0 = out[i - 1]["end"] if i > 0 else (heard[0]["start"] if heard else 0.0)
        t1 = out[j]["start"] if j < len(out) else end_all
        span = sum(len(out[k]["w"]) for k in range(i, j)) or 1
        t = t0
        for k in range(i, j):
            d = (t1 - t0) * len(out[k]["w"]) / span
            out[k]["start"], out[k]["end"] = round(t, 3), round(t + d, 3)
            t += d
        i = j
    sent = 0
    for k, o in enumerate(out):
        o["sentence"] = sent
        if re.search(r"[.!?][\"')\]]*$", o["w"]):
            sent += 1
    return out


def find(timed, word, from_index=0):
    """Index of the first script word at or after from_index whose tokens start with `word`'s tokens."""
    want = norm(word)
    for k in range(from_index, len(timed)):
        got = norm(timed[k]["w"])
        if got[: len(want)] == want:
            return k
        # a multi-word anchor such as "debtors' prison"
        joined = []
        for m in range(k, min(k + len(want), len(timed))):
            joined += norm(timed[m]["w"])
        if joined[: len(want)] == want:
            return k
    return None
