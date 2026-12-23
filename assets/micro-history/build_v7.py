"""Writes episode.json (v7): v6 with new voices (Ming-3.0-TTS). Script, shots and moments are those of build_v6.py; its speed
table is not used: the narrator goes on from his own last sentence and keeps his own speed (see _kit/ming.py)."""
import json
import runpy
from pathlib import Path

HERE = Path(__file__).resolve().parent
runpy.run_path(str(HERE / "build_v6.py"), run_name="__main__")
ep = json.loads((HERE / "episode.json").read_text(encoding="utf-8"))
ep.update(file="ice-king-v7.mp4", status="v7")
ep["voice"]["narrator"] = dict(engine="ming", name="UK_George", seeds=[11, 23])
ep["voice"]["speakers"] = {
    "gazette": dict(engine="ming", seeds=[11], design="An American man in his sixties with a deep, gravelly, resonant voice. He reads aloud from an old newspaper, dry and matter-of-fact, slightly amused."),
    "tudor": dict(engine="ming", seeds=[11, 23], name="US_James"),
    "thoreau": dict(engine="ming", seeds=[11, 23], design="An American man in his late twenties with a soft, warm, thoughtful voice. He speaks slowly and quietly, with wonder, like reading from his own journal.")}
next(s for s in ep["scenes"] if s["id"] == "prison")["read"][3]["pause"] = .5      # room before Tudor speaks
old = "The narrator and the quoted voices are synthetic (Qwen3-TTS)."
assert old in ep["metadata"]["description"]
ep["metadata"]["description"] = ep["metadata"]["description"].replace(old, "The narrator and the quoted voices are synthetic (Ming-3.0-TTS).")
(HERE / "episode.json").write_text(json.dumps(ep, indent=1, ensure_ascii=False), encoding="utf-8")
print("v7: George, and new voices for the quotes")
