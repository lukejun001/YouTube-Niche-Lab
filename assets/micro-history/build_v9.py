"""Writes episode.json (v9): v8 with the sound of a documentary, after measuring ours against five Fern videos: a calmer melody
(his main narrator moves about 6 semitones, ours moved 11), his tone instead of boom and hardness, music further below the voice,
peaks left alone and a stereo picture. The recordings and the timing are those of v8."""
import json
import runpy
from pathlib import Path

HERE = Path(__file__).resolve().parent
runpy.run_path(str(HERE / "build_v8.py"), run_name="__main__")
ep = json.loads((HERE / "episode.json").read_text(encoding="utf-8"))
ep.update(file="ice-king-v9.mp4", status="v9")
ep["voice"]["tone"] = "documentary"
ep["voice"]["narrator"]["melody"] = .6
ep["mix"].update(music=ep["mix"]["music"] + 2, amb=ep["mix"]["amb"] + 1, duck=ep["mix"]["duck"] + 3, clear=8, width=.3, lufs=-16.0, voice_peaks=1)
(HERE / "episode.json").write_text(json.dumps(ep, indent=1, ensure_ascii=False), encoding="utf-8")
print("v9: calmer, wider, clearer")
