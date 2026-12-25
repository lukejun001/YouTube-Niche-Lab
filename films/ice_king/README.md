# The Ice King · v10

This edit uses the original Ice King v9 camera data, depth maps, scene artwork,
timed narration and finished stereo mix. The edit replaces animated counters
with stable figures and compares the cargo loaded in Boston with the ice that
reached Calcutta. The sidecar and switchable English track share the same
word timing. Seven chapters follow the original scene boundaries.

## Render on Windows

Use Python 3.12, an OpenGL 4.3 GPU, FFmpeg and ffprobe on PATH, GitHub CLI,
and the Windows fonts Bodoni MT Bold, Bodoni MT Italic and Bahnschrift.
Run in PowerShell at the repository root. The following commands assume
a fresh staging directory. Keep the unpacked pack and the film out of Git.

```powershell
$env:Path = "$PWD\.venv\Scripts;$env:Path"
$stage = "ephemeral/ice-king-v10"
$episode = "$stage/assets/micro-history"
New-Item -ItemType Directory -Path $stage -Force | Out-Null
git fetch origin tag ice-king-v9
git archive -o "$stage/source.tar" ice-king-v9 assets
tar -xf "$stage/source.tar" -C $stage
gh release download ice-king-v9 -p ice-king-v9-render.zip --dir $stage
$zip = "$stage/ice-king-v9-render.zip"
$hash = "853f4b7f4bade6008806925914971f5144155b43a7017ee3c1d25d30524faa5f"
if ((Get-FileHash $zip).Hash -ne $hash) { throw "Unexpected v9 pack" }
tar -xf $zip -C $episode
.venv\Scripts\python.exe -m pip install -r "$stage/assets/_kit/requirements-render.txt" moderngl==5.13.0
.venv\Scripts\python.exe "$stage/assets/_kit/render_film.py" $episode --check
.venv\Scripts\python.exe films/ice_king/cut.py $episode "$stage/proof" --preview
```

Review `proof/preview.jpg` before running the full encode.

```powershell
.venv\Scripts\python.exe films/ice_king/cut.py $episode "$stage/out"
```

The GPU path reprojects two adjacent views through their depth maps. It
uses its own fog, glow and grading passes, so the v9 reference check
applies to the input kit only. The v10 renderer checks the output geometry,
frame count, audio duration, subtitle language and chapter count, then
decodes the entire picture and sound before replacing the MP4.

The scene reconstructions are illustrative. See the
[episode source notes](https://github.com/lukejun001/YouTube-Niche-Lab/blob/ice-king-v9/assets/micro-history/sources.md)
for the historical references, photograph credit and synthetic voice details.
No search API calls or new voice or music generation are needed.
