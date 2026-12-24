"""Writes episode.json (v8): v7 with the narration recorded again. In v7 every line was continued from the recording of the line
before it, which left a hum under the voice and chopped first sounds; now short passages are read in one go (see _kit/ming.py)."""
import json
import runpy
from pathlib import Path

HERE = Path(__file__).resolve().parent
runpy.run_path(str(HERE / "build_v7.py"), run_name="__main__")
ep = json.loads((HERE / "episode.json").read_text(encoding="utf-8"))
ep.update(file="ice-king-v8.mp4", status="v8")
for who in (ep["voice"]["narrator"], *ep["voice"]["speakers"].values()):
    who["read"] = "passages"
(HERE / "episode.json").write_text(json.dumps(ep, indent=1, ensure_ascii=False), encoding="utf-8")
print("v8: the same voices, clean")
