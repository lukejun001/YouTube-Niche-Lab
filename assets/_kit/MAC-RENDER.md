# Rendering the 3D shots on your MacBook (M3 Pro)

The scene script is [`blender_pro.py`](blender_pro.py). It builds an 1806 ice harvest on a frozen pond from free CC0 Poly Haven assets and renders it on the Mac's GPU. This PC has no usable GPU for it, so the Mac does the real renders.

## 1. Install Blender

Download **Blender 5.3** for **macOS Apple Silicon** from [blender.org/download](https://www.blender.org/download/). It needs the same major version as this PC, which runs 5.3.1. Drag it into Applications.

## 2. Copy the kit

Copy the whole `assets/_kit` folder to the Mac, for example to `~/video-kit`. It includes `assets3d/` (about 141 MB of models, textures and the sky image). If `assets3d/` is missing, run `python3 polyhaven.py` inside the folder to download it again.

Then open Terminal and go to the folder:

```bash
cd ~/video-kit
B=/Applications/Blender.app/Contents/MacOS/Blender
```

## 3. One-frame tests (about a minute each)

```bash
$B -b -P blender_pro.py -- --scene pond --engine eevee --still --out test-eevee-mac.png
$B -b -P blender_pro.py -- --scene pond --engine cycles --samples 128 --still --out test-cycles-mac.png
```

Each one ends with three lines like these:

```
device: GPU (METAL): Apple M3 Pro
engine: cycles, 1920x960, samples 128
seconds per frame: 41.3 (over 1 frame(s))
```

## 4. The full shot (3 seconds, 90 frames)

Use whichever engine you liked better in the tests. EEVEE is much faster.

```bash
$B -b -P blender_pro.py -- --scene pond --engine eevee --frames 90 --out pond
```

This writes `pond/f_0001.png` … `f_0090.png`. Copy that folder back to `assets/micro-history/shots3d/pond` on the PC, and the video kit uses it automatically.

## 5. What to send back

- The `device:` line and the `seconds per frame:` line from both tests.
- The two test images (`test-eevee-mac.png`, `test-cycles-mac.png`).
- Anything that looks wrong in them.

With those numbers I can work out how long a whole video's 3D shots will take on your Mac.

## Options

| Option | What it does |
|---|---|
| `--engine eevee` / `cycles` | Fast near-photoreal / full ray tracing (slow, best quality) |
| `--samples N` | Quality: EEVEE default 64, Cycles default 128 (denoised) |
| `--w 1920 --h 960` | Output size (2:1 documentary frame) |
| `--device cpu` | Force the CPU (Cycles only; to compare) |
| `--build` | Build the scene without rendering, e.g. `$B -P blender_pro.py -- --build` to look around it in Blender |
