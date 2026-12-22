"""Narration with Chatterbox (MIT, local, CPU) in voices that are safe to use.

Runs inside .venv-tts, not the normal Python:
    .venv-tts/Scripts/python narrator.py jobs.json      # [{"text","out","voice","exaggeration","cfg","temperature","seed","takes"}]

A voice is a recipe, not a person: one or more reference clips from VCTK (recorded for voice cloning,
CC BY 4.0) whose speaker fingerprints are blended, so the result belongs to nobody. See VOICES.
"""
import json
import os
import sys
import time

KIT = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault("OMP_NUM_THREADS", "6")
import numpy as np                                                       # noqa: E402
import soundfile as sf                                                   # noqa: E402
import torch                                                             # noqa: E402

VCTK = os.path.join(KIT, "tts", "vctk")
MODEL = os.path.join(KIT, "tts", "model")
# name -> [(vctk speaker, weight), ...]; the first one also gives the rhythm and accent
VOICES = {"harbour": [["p326", 0.6], ["p254", 0.4]]}       # a blend of two VCTK speakers: nobody's real voice


def stream_weights(module, path):
    """Copy a .safetensors file into a module one tensor at a time (peak memory = one tensor)."""
    kinds = {"F32": np.float32, "F16": np.float16, "I64": np.int64, "I32": np.int32, "BOOL": np.bool_, "U8": np.uint8}
    target = dict(module.state_dict(keep_vars=True))
    missing = set(target)
    with open(path, "rb") as f, torch.no_grad():
        n = int.from_bytes(f.read(8), "little")
        head = json.loads(f.read(n))
        for name, info in head.items():
            if name == "__metadata__" or name not in target:
                continue
            lo, hi = info["data_offsets"]
            f.seek(8 + n + lo)
            a = np.frombuffer(bytearray(f.read(hi - lo)), kinds[info["dtype"]]).reshape(info["shape"])
            target[name].copy_(torch.from_numpy(a))
            missing.discard(name)
    return missing


def slim(t3):
    """8-bit weights in the token model (2 GB -> about 0.6 GB, faster on a CPU), layer by layer, and no
    attention maps: the English model never reads them, but keeping them costs memory at every step."""
    import gc
    from chatterbox.models.t3.inference.t3_hf_backend import T3HuggingfaceBackend
    for layer in t3.tfmr.layers:
        torch.ao.quantization.quantize_dynamic(layer, {torch.nn.Linear}, dtype=torch.qint8, inplace=True)
        gc.collect()
    plain = T3HuggingfaceBackend.forward

    def forward(self, *a, **k):
        k["output_attentions"] = False
        return plain(self, *a, **k)
    T3HuggingfaceBackend.forward = forward


def load_model():
    """Chatterbox with streamed weights: the stock loader needs twice the memory."""
    from chatterbox.tts import ChatterboxTTS, EnTokenizer, S3Gen, T3, VoiceEncoder
    parts = []
    for cls, name in ((VoiceEncoder, "ve"), (T3, "t3_cfg"), (S3Gen, "s3gen")):
        net = cls()
        miss = stream_weights(net, os.path.join(MODEL, name + ".safetensors"))
        print(f"{name} loaded, {len(miss)} not in file {sorted(miss)[:3]}", flush=True)
        net.eval()
        if name == "t3_cfg":
            slim(net)
        parts.append(net)
    ve, t3, s3 = parts
    return ChatterboxTTS(t3, s3, ve, EnTokenizer(os.path.join(MODEL, "tokenizer.json")), "cpu")


def _ref(spk):
    if os.path.exists(spk):
        return spk
    return os.path.join(VCTK, f"{spk}_023.wav")


def condition(m, recipe, exaggeration):
    """Prepare the voice: rhythm and room from the first reference, fingerprint blended over all of them."""
    embs, xvec, first = [], [], None
    for spk, w in recipe:
        m.prepare_conditionals(_ref(spk), exaggeration=exaggeration)
        embs.append(m.conds.t3.speaker_emb * w)
        xvec.append(m.conds.gen["embedding"] * w)
        first = first or m.conds
    total = sum(w for _, w in recipe)
    e = sum(embs) / total
    first.t3.speaker_emb = e / e.norm(dim=-1, keepdim=True)
    first.gen["embedding"] = sum(xvec) / total
    m.conds = first
    return first


def run(jobs):
    t = time.time()
    m = load_model()
    print(f"model ready in {time.time() - t:.0f}s", flush=True)
    cache = {}
    for j in jobs:
        rec = j.get("recipe") or VOICES[j["voice"]]
        ex = j.get("exaggeration", 0.5)
        key = json.dumps([rec, ex])
        if key not in cache:
            cache[key] = condition(m, rec, ex)
        m.conds = cache[key]
        for k in range(j.get("takes", 1)):
            out = j["out"] if j.get("takes", 1) == 1 else j["out"][:-4] + f"_{k}.wav"
            if os.path.exists(out) and not j.get("force"):
                continue
            t = time.time()
            torch.manual_seed(j.get("seed", 7) + k * 101)
            wav = m.generate(j["text"], exaggeration=ex, cfg_weight=j.get("cfg", 0.5),
                             temperature=j.get("temperature", 0.8))
            a = wav.squeeze(0).numpy().astype(np.float32)
            sf.write(out, a, m.sr)
            print(f"{os.path.basename(out)}: {len(a) / m.sr:.1f}s of speech in {time.time() - t:.0f}s", flush=True)


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        run(json.load(f))
