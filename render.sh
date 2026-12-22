#!/bin/bash
# Renders the film. Run it, wait, run it again to see how far it is. That is all there is to do.
#   bash render.sh            start in the background, or show progress when it is already running
#   bash render.sh stop       pause (finished shots are kept; start again with: bash render.sh)
#   bash render.sh check      only test this computer (about 2 minutes), in the foreground
cd "$(dirname "$0")" || exit 1
ROOT="$PWD"; WORK="$ROOT/.render"; LOG="$WORK/log.txt"; PID="$WORK/pid"
mkdir -p "$WORK"; echo "*" > "$WORK/.gitignore"
field() { sed -n "s/.*\"$1\": \"\{0,1\}\([^\",]*\)\"\{0,1\},\{0,1\}.*/\1/p" assets/render.json | head -1; }
EP="assets/$(field episode)"
alive() { [ -f "$PID" ] && kill -0 "$(cat "$PID")" 2>/dev/null; }

work() {
  set -e
  ZIP="$WORK/$(field zip)"; SUM="$(field sha256)"
  PY=""
  for p in python3.13 python3.12 python3.11 python3.10 python3 python; do
    if command -v $p >/dev/null 2>&1 && $p -c 'import sys; sys.exit(not (3, 9) <= sys.version_info[:2] <= (3, 14))' 2>/dev/null; then PY=$p; break; fi
  done
  if [ -z "$PY" ]; then echo "STOPPED: Python is missing. On a Mac run: xcode-select --install   then run bash render.sh again."; exit 1; fi
  if [ ! -f "$WORK/venv/ready" ]; then
    echo "- installing the drawing tools"
    rm -rf "$WORK/venv"; $PY -m venv "$WORK/venv"
  fi
  VPY="$WORK/venv/bin/python"; [ -x "$VPY" ] || VPY="$WORK/venv/Scripts/python.exe"
  if [ ! -f "$WORK/venv/ready" ]; then
    "$VPY" -m pip install -q --disable-pip-version-check -r assets/_kit/requirements-render.txt
    mkdir -p "$WORK/tools"
    "$VPY" -c "import imageio_ffmpeg, shutil, sys, os; e = imageio_ffmpeg.get_ffmpeg_exe(); d = os.path.join(sys.argv[1], 'ffmpeg' + ('.exe' if os.name == 'nt' else '')); shutil.copy(e, d); os.chmod(d, 0o755)" "$WORK/tools"
    touch "$WORK/venv/ready"
  fi
  export PATH="$WORK/tools:$PATH" PYTHONUTF8=1
  if [ "$(cat "$EP/render-job/unpacked" 2>/dev/null)" != "$SUM" ]; then
    echo "- downloading the film's files ($(( $(field bytes) / 1000000 )) MB)"
    for i in 1 2 3 4 5 6 7 8; do
      [ -f "$ZIP" ] && [ "$(wc -c < "$ZIP" | tr -d ' ')" -ge "$(field bytes)" ] && break
      curl -fsSL --retry 5 --retry-delay 3 -C - -o "$ZIP" "$(field url)" || sleep 5
    done
    "$VPY" - "$ZIP" "$SUM" "$EP" <<'PYEOF'
import hashlib, os, shutil, sys, zipfile
z, want, ep = sys.argv[1:4]
h = hashlib.sha256()
with open(z, "rb") as f:
    for b in iter(lambda: f.read(1 << 20), b""):
        h.update(b)
if h.hexdigest() != want:
    os.remove(z)
    sys.exit("STOPPED: the download was damaged and has been removed. Run bash render.sh again.")
shutil.rmtree(os.path.join(ep, "render-job"), ignore_errors=True)
zipfile.ZipFile(z).extractall(ep)
open(os.path.join(ep, "render-job", "unpacked"), "w").write(want)
os.remove(z)
PYEOF
  fi
  "$VPY" -u assets/_kit/render_film.py "$EP" "$@"
}

case "$1" in
  check) work --check ;;
  _work) work ;;
  stop)
    if alive; then
      # the whole group this script started, and nothing else
      kill -TERM -- "-$(cat "$PID")" 2>/dev/null || kill "$(cat "$PID")"
      rm -f "$PID"; echo "Paused. Continue with: bash render.sh"
    else echo "Nothing is running."; fi ;;
  "")
    if alive; then echo "STILL RENDERING. Latest:"; tail -n 3 "$LOG"; exit 0; fi
    if [ -f "$LOG" ] && grep -q "^DONE: " "$LOG" && [ -f "$(sed -n 's/^DONE: \(.*\) ([0-9]* frames)$/\1/p' "$LOG" | tail -1)" ] \
       && [ "$(cat "$EP/render-job/unpacked" 2>/dev/null)" = "$(field sha256)" ]; then tail -n 1 "$LOG"; exit 0; fi
    if [ -f "$PID" ] && [ -f "$LOG" ] && ! grep -q "^DONE: " "$LOG"; then echo "The last run stopped early. Its last lines:"; tail -n 5 "$LOG"; echo "Starting again; finished shots are kept."; fi
    AWAKE=""; command -v caffeinate >/dev/null 2>&1 && AWAKE="caffeinate -is"
    set -m                                         # its own process group, so "stop" ends all of it
    nohup $AWAKE bash "$ROOT/render.sh" _work > "$LOG" 2>&1 < /dev/null &
    echo $! > "$PID"
    set +m
    echo "STARTED. It runs by itself. See progress with: bash render.sh" ;;
  *) echo "Use: bash render.sh   (or: bash render.sh stop, bash render.sh check)"; exit 1 ;;
esac
