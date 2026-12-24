# Render the film on a Mac

Everything is prepared: the voices, music, sound, 3D views and lettering are already made. The Mac only draws the pictures and joins them to the sound. No Blender, fonts, accounts or keys are needed.

In Terminal, once:

```bash
git clone -b fix/windows-ledger-close https://github.com/lukejun001/YouTube-Niche-Lab.git
cd YouTube-Niche-Lab
```

Then:

```bash
bash render.sh
```

It starts in the background and keeps the Mac awake. Run the same command again to see how far it is. When it says `DONE:`, the film is at the path on that line (`assets/micro-history/out/ice-king-v8.mp4`).

| Command | What it does |
|---|---|
| `bash render.sh` | Start, continue after a stop, or show progress |
| `bash render.sh stop` | Pause; finished shots are kept |
| `bash render.sh check` | Only test that this Mac draws the film correctly |

If it says Python is missing, run `xcode-select --install`, then start again. Keep the lid open: a closed MacBook sleeps even while it works.

For a newer version of the film, get it first, then start as above:

```bash
git pull
```

## With opencode or another small model

Open it in the `YouTube-Niche-Lab` folder and paste this:

> Run `bash render.sh`, tell me it started, and stop. Do not edit files or run anything else. When I ask how it is going, run `bash render.sh` again and show me the last lines.

## A new version of the film

On the PC: `render.py <episode> --mix`, then `pack.py <episode>`, then upload the zip as a GitHub release and put its address in [`render.json`](render.json).
