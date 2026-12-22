"""Record the script lines that have no take yet, and with --fix keep re-recording lines that takes.py flags.

    python assets/_kit/retake.py assets/micro-history --fix 4

--fix N: up to N rounds. Each round listens to every line and gives flagged ones a new seed (and a steadier reading if they rush).
The choices are kept in <episode>/takes.json, so a rebuilt script keeps its good takes; the best take of each line wins.
"""
import hashlib
import json
import os
import subprocess
import sys

KIT = os.path.dirname(os.path.abspath(__file__))


sys.path.insert(0, KIT)


def job(cfg, sid, ln, lines):                                 # same recipe and file name as audio.tts_chatterbox
    j = {"text": ln["say"], "recipe": cfg["recipe"], "exaggeration": ln.get("ex", cfg.get("exaggeration", .5)),
         "cfg": ln.get("cfg", cfg.get("cfg", .4)), "temperature": cfg.get("temperature", .7), "seed": ln.get("seed", 7)}
    h = hashlib.sha1(json.dumps(j, sort_keys=True).encode()).hexdigest()[:12]
    j["out"] = os.path.join(lines, f"{sid}-{h}.wav")
    return j


def main():
    import takes
    d = os.path.abspath(sys.argv[1])
    rounds = int(sys.argv[sys.argv.index("--fix") + 1]) if "--fix" in sys.argv else 0
    epf, tkf, lines = os.path.join(d, "episode.json"), os.path.join(d, "takes.json"), os.path.join(d, "out", "voice", "lines")
    ep = json.load(open(epf, encoding="utf-8"))
    chosen = json.load(open(tkf, encoding="utf-8")) if os.path.exists(tkf) else {}
    best, all_lines = {}, [(sc["id"], ln) for sc in ep["scenes"] for ln in sc.get("read", [])]
    for rnd in range(rounds + 1):
        todo = [j for j in (job(ep["voice"], sid, ln, lines) for sid, ln in all_lines) if not os.path.exists(j["out"])]
        if todo:
            print(f"round {rnd}: speaking {len(todo)} line(s)", flush=True)
            jf = os.path.join(lines, f"jobs-retake{rnd}.json")
            with open(jf, "w", encoding="utf-8") as f:
                json.dump(todo, f)
            subprocess.run([os.path.join(KIT, ".venv-tts", "Scripts" if os.name == "nt" else "bin", "python"), "-u",
                            os.path.join(KIT, "narrator.py"), jf], check=True, stderr=subprocess.DEVNULL)
        if not rounds:
            break
        flagged = []
        for sid, ln in all_lines:
            m, wps, _, said, fl = takes.check(job(ep["voice"], sid, ln, lines)["out"], ln["say"])
            score = m - .1 * sum(not x.startswith("words") for x in fl)
            pick = {k: ln[k] for k in ("seed", "cfg") if k in ln}
            if ln["say"] not in best or score > best[ln["say"]][0]:
                best[ln["say"]] = (score, pick, fl)
            if fl and best[ln["say"]][2]:
                flagged.append((ln, wps))
                print(f"  {', '.join(fl)}: {said}", flush=True)
        print(f"round {rnd}: {len(flagged)} still flagged", flush=True)
        if not flagged or rnd == rounds:
            break
        for ln, wps in flagged:
            ln["seed"] = ln.get("seed", 7) + 101
            if wps > 4.2:
                ln["cfg"] = .3                                 # lower = slower, steadier
    if rounds:
        ep = json.load(open(epf, encoding="utf-8"))              # the script may have been rebuilt meanwhile
        for sc in ep["scenes"]:
            for ln in sc.get("read", []):                      # every line gets its best take
                if ln["say"] not in best:
                    continue
                score, pick, fl = best[ln["say"]]
                for k in ("seed", "cfg"):
                    ln.pop(k, None)
                ln.update(pick)
                if pick:
                    chosen[ln["say"]] = pick
                if fl:
                    print("best take still flagged:", ", ".join(fl), "|", ln["say"], flush=True)
        for path, data in ((tkf, chosen), (epf, ep)):
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()
