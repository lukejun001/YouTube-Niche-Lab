"""Turn the few ray-traced views of a shot (stage.py) into any frame of the camera move, with real parallax.

For a frame between two rendered views: both depth maps are projected into the new camera, the nearest surface
wins, and each pixel is then looked up in whichever of the two pictures actually saw it. Fog, light bloom, snow,
dust and embers are added here, in depth, so they sit inside the scene and not on top of it.

    s = Shot("shots3d/dock_wide"); img = s.frame(u, t)      # u 0..1 along the move, t seconds; float RGB 0..1
"""
import json
import math
import os

import cv2
import numpy as np

FAR = 1000.0
BLURS = (2, 3, 4, 6, 8, 11, 15, 20)                         # lens blur radii (pixels) handled as steps


def _disc(r):
    n = 2 * math.ceil(r * 1.25) + 1
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n, n))


def _k(meta, w, h):
    f = meta["lens"] / meta["sensor"] * w
    return f, w / 2, h / 2


class Shot:
    def __init__(self, folder, size=(1920, 960), fx=None, dof=None):
        with open(os.path.join(folder, "shot.json")) as f:
            self.meta = json.load(f)
        self.folder, self.size, self.fx, self.dof = folder, size, fx or {}, dof        # dof: (f-number, [focus distance per view])
        self.us = [k["u"] for k in self.meta["keys"]]
        self.mats = [np.array(k["m"], np.float64) for k in self.meta["keys"]]
        self.cache = {}
        self.over = self.meta.get("over", 1.06)
        self.full = (round(size[0] * self.over / 2) * 2, round(size[1] * self.over / 2) * 2)
        self.parts = {}

    def key(self, i):
        if i not in self.cache:
            for k in [k for k in self.cache if abs(k - i) > 1]:
                del self.cache[k]
            img = cv2.cvtColor(cv2.imread(os.path.join(self.folder, f"k{i:02d}.png")), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
            if img.shape[1] < self.full[0]:                 # rendered smaller: enlarge once, then restore edge contrast
                img = cv2.resize(img, self.full, interpolation=cv2.INTER_LANCZOS4)
                img = np.clip(img + .55 * (img - cv2.GaussianBlur(img, (0, 0), 1.3)), 0, 1)
            z = np.load(os.path.join(self.folder, f"k{i:02d}_z.npy")).astype(np.float32)
            z = cv2.erode(z, np.ones((3, 3), np.uint8))        # mixed edge pixels and thin ropes travel with the nearer thing
            h, w = z.shape
            f, cx, cy = _k(self.meta, w, h)
            if self.dof:                                        # an out-of-focus thing spills over its own outline, onto what is behind it, by its blur
                blur = .5 * self.meta["lens"] / 1000 / self.dof[0] * np.abs(1 / z - 1 / self.dof[1][i]) * f
                own = z
                for r in BLURS:
                    if (blur >= r).any():
                        z = np.minimum(z, cv2.erode(np.where(blur >= r, own, FAR * 9).astype(np.float32), _disc(r)))
            o = np.argsort(-z.ravel(), kind="stable")          # far to near, once per view: nearer points then simply overwrite
            d = z.ravel()[o]
            pts = np.stack([((o % w) + .5 - cx).astype(np.float32) / f * d, -((o // w) + .5 - cy).astype(np.float32) / f * d, -d], 0).astype(np.float32)
            self.cache[i] = (img, z, pts)
        return self.cache[i]

    def matrix(self, u):
        """Camera at u: position and direction interpolated between the rendered views."""
        j = min(max(int(np.searchsorted(self.us, u)) - 1, 0), max(0, len(self.us) - 2))
        if len(self.us) == 1:
            return self.mats[0], 0, 0, 0.0
        w = (u - self.us[j]) / (self.us[j + 1] - self.us[j])
        a, b = self.mats[j], self.mats[j + 1]
        m = a * (1 - w) + b * w
        z = m[:3, 2] / np.linalg.norm(m[:3, 2])
        x = m[:3, 0] - z * (m[:3, 0] @ z)
        x /= np.linalg.norm(x)
        m[:3, 0], m[:3, 1], m[:3, 2] = x, np.cross(z, x), z
        return m, j, j + 1, float(w)

    def _splat(self, p, src, dst, w, h):
        """Points of camera src (sorted far to near) as a depth map of camera dst: the nearest surface wins."""
        f, cx, cy = _k(self.meta, w, h)
        rel = np.linalg.inv(dst) @ src
        q = rel[:3, :3].astype(np.float32) @ p
        q += rel[:3, 3:4].astype(np.float32)
        nz = -q[2]
        ok = nz > .02
        if not ok.all():
            q, nz = q[:, ok], nz[ok]
        k = f / nz
        iu, iv = np.floor(q[0] * k + (cx - .5)).astype(np.int32), np.floor(cy - .5 - q[1] * k).astype(np.int32)
        ok = (iu >= 0) & (iu < w - 1) & (iv >= 0) & (iv < h - 1)
        base, val = iv[ok] * w + iu[ok], nz[ok]
        out = np.full(h * w + w + 2, FAR * 9, np.float32)
        for off in (0, 1, w, w + 1):
            tmp = np.full(out.shape, FAR * 9, np.float32)
            tmp[base + off] = val
            np.minimum(out, tmp, out)
        return out[: h * w].reshape(h, w)

    def _lookup(self, img, zk, zt, src, dst, W, H):
        """Colour of each target pixel in picture `img` of camera src, and how surely it was visible there."""
        f, cx, cy = _k(self.meta, W, H)
        if "ray" not in self.parts:
            xs, ys = self._grid(W, H)
            self.parts["ray"] = np.stack([(xs - cx) / f, -(ys - cy) / f, -np.ones_like(xs)], -1).astype(np.float32)
        rel = (np.linalg.inv(src) @ dst).astype(np.float32)
        q = cv2.transform(self.parts["ray"], rel[:3, :3])      # threaded: ray directions turned into the other camera
        qz = np.maximum(-(q[..., 2] * zt + rel[2, 3]), .02)
        k = f / qz
        mx, my = (q[..., 0] * zt + rel[0, 3]) * k + (cx - .5), (cy - .5) - (q[..., 1] * zt + rel[1, 3]) * k
        col = cv2.remap(img, mx, my, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        k = zk.shape[1] / W
        seen = cv2.remap(zk, (mx + .5) * k - .5, (my + .5) * k - .5, cv2.INTER_NEAREST, borderMode=cv2.BORDER_REPLICATE)
        err = np.abs(seen - qz) / np.maximum(qz, .1)
        inside = ((mx > 0) & (mx < W - 1) & (my > 0) & (my < H - 1)).astype(np.float32)
        return col, np.clip(1.6 - err * 22, 0.0, 1.0) * inside

    def _grid(self, W, H):
        if "g" not in self.parts:
            ys, xs = np.mgrid[0:H, 0:W].astype(np.float32)
            self.parts["g"] = (xs + .5, ys + .5)
        return self.parts["g"]

    def raw(self, u):
        m, a, b, w = self.matrix(u)
        ia, za, pa = self.key(a)
        H, W = ia.shape[:2]
        if a == b or w < 1e-4:
            return ia, cv2.resize(za, (W, H), interpolation=cv2.INTER_NEAREST), m
        ib, zb, pb = self.key(b)
        if w > 1 - 1e-4:
            return ib, cv2.resize(zb, (W, H), interpolation=cv2.INTER_NEAREST), m
        h, wd = za.shape
        zt = np.minimum(self._splat(pa, self.mats[a], m, wd, h), self._splat(pb, self.mats[b], m, wd, h))
        hole = zt > FAR * 8
        if hole.any():                                     # uncovered background: continue what lies behind
            zt[hole] = 0
            fill = cv2.dilate(zt, np.ones((7, 7), np.uint8))
            zt[hole] = np.where(fill[hole] > 0, fill[hole], FAR)
        zt = cv2.dilate(cv2.medianBlur(zt, 3), np.ones((3, 3), np.uint8))       # undo the one-pixel growth of the splat
        zt = cv2.resize(zt, (W, H), interpolation=cv2.INTER_NEAREST)
        ca, va = self._lookup(ia, za, zt, self.mats[a], m, W, H)
        cb, vb = self._lookup(ib, zb, zt, self.mats[b], m, W, H)
        wa, wb = (1 - w) * (va + 1e-3), w * (vb + 1e-3)
        s = wa / (wa + wb)
        s = cv2.blur(s, (3, 3))[..., None]
        return np.clip(ca * s + cb * (1 - s), 0, 1), zt, m

    # -------------------------------------------------------------- air
    def _particles(self, img, z, m, t, spec, W, H):
        """Snow, dust, embers or ash: points in the scene's own space, hidden behind nearer things."""
        n, seed = spec.get("n", 500), spec.get("seed", 1)
        r = np.random.RandomState(seed)
        c, ext = np.array(spec["center"], np.float32), np.array(spec["size"], np.float32)
        p = r.rand(n, 3).astype(np.float32)
        vel = np.array(spec.get("vel", (0, 0, -1)), np.float32) * (.6 + .8 * r.rand(n, 1))
        ph = r.rand(n, 3) * 6.28
        sway = spec.get("sway", .15) * np.sin(t * (.6 + r.rand(n, 3)) + ph)
        p = (np.mod(p + (vel * t + sway) / ext, 1) - .5) * ext + c
        q = np.linalg.inv(m)[:3, :3] @ p.T + np.linalg.inv(m)[:3, 3:4]
        d = -q[2]
        f, cx, cy = _k(self.meta, W, H)
        ok = d > .25
        x, y, d, i = q[0][ok] / d[ok] * f + cx, -q[1][ok] / d[ok] * f + cy, d[ok], np.nonzero(ok)[0]
        ok = (x > 1) & (x < W - 2) & (y > 1) & (y < H - 2)
        x, y, d, i = x[ok], y[ok], d[ok], i[ok]
        vis = z[y.astype(int), x.astype(int)] > d
        layer = np.zeros((H, W), np.float32)
        focus, size = spec.get("focus", 4.0), spec.get("r", .008)
        order = np.argsort(-d)
        for k in order:
            if not vis[k]:
                continue
            blur = abs(1 / d[k] - 1 / focus) * spec.get("dof", 9)
            rad = size * f / d[k] * (.6 + .8 * ((i[k] * 7919) % 101) / 101) + blur
            a = spec.get("a", .8) * min(1.0, (max(.8, size * f / d[k]) / max(rad, .8)) ** 1.5)
            tw = 1 if not spec.get("twinkle") else .55 + .45 * math.sin(t * 5 + i[k])
            cv2.circle(layer, (int(x[k] * 16), int(y[k] * 16)), max(int(rad * 16), 10), float(a * tw), -1, cv2.LINE_AA, 4)
        layer = cv2.GaussianBlur(layer, (0, 0), 1.1)[..., None]
        col = np.array(spec.get("color", (.9, .95, 1.0)), np.float32)
        return img + layer * (col - img * .6) if not spec.get("add") else img + layer * col

    def project(self, u, points):
        """Scene points -> output pixels (x, y, distance) for the camera at u."""
        m, *_ = self.matrix(min(max(u, 0), 1))
        inv = np.linalg.inv(m)
        f, cx, cy = _k(self.meta, *self.full)
        out = []
        for p in points:
            q = inv[:3, :3] @ np.array(p, float) + inv[:3, 3]
            d = max(-q[2], .01)
            out.append((q[0] / d * f + cx - (self.full[0] - self.size[0]) / 2, -q[1] / d * f + cy - (self.full[1] - self.size[1]) / 2, -q[2]))
        return out

    def _outline(self, z, u):
        """(depth with true outlines, lens blur in pixels) at the size of the depth pictures; None when all is sharp.

        Depth reaches past a blurred thing's outline by its blur (see key); for the haze that reach is taken back."""
        H, W = z.shape
        w = self.key(min(range(len(self.us)), key=lambda i: abs(self.us[i] - u)))[1].shape[1]
        z = cv2.resize(z, (w, round(H * w / W)), interpolation=cv2.INTER_NEAREST)
        focus = float(np.interp(u, self.us, self.dof[1]))
        coc = .5 * self.meta["lens"] / 1000 / self.dof[0] * np.abs(1 / np.maximum(z, .05) - 1 / focus) * self.meta["lens"] / self.meta["sensor"] * w
        if coc.max() < 1.5:
            return None
        true = z.copy()
        for r in BLURS:
            on = coc >= r
            if on.any():
                true = np.where(on, cv2.dilate(z, _disc(r)), true)
        return true, coc

    @staticmethod
    def _soften(a, coc):
        """Haze seen through the lens: a blurred outline needs an equally blurred edge in the haze, or it gets a pale rim."""
        H, W = a.shape
        h, w = coc.shape
        a = cv2.resize(a, (w, h), interpolation=cv2.INTER_NEAREST)
        out, last = a.copy(), 0
        for r in (1.5, 3, 5, 8, 12, 18):
            if coc.max() < last:
                break
            m = (coc >= r * .5).astype(np.float32)          # sharp things nearby keep out of the blur
            b = cv2.GaussianBlur(a * m, (0, 0), r * .55) / np.maximum(cv2.GaussianBlur(m, (0, 0), r * .55), 1e-3)
            k = np.clip((coc - last) / (r - last), 0, 1)
            out, last = out * (1 - k) + b * k, r
        mix = cv2.blur(np.clip(coc - .7, 0, 1).astype(np.float32), (3, 3))
        return cv2.resize(out.astype(np.float32), (W, H)), cv2.resize(mix, (W, H))

    def frame(self, u, t=0.0):
        """The finished picture at output size, float RGB."""
        img, z, m = self.raw(min(max(u, 0), 1))
        H, W = img.shape[:2]
        fx = self.fx
        fog = fx.get("fog")
        if fog:                                            # {"color", "near", "far", "max", "height"?}
            seen, lens = z, self._outline(z.astype(np.float32), u) if self.dof else None
            z = z.astype(np.float32) if lens is None else np.where(cv2.resize(lens[1], (W, H), interpolation=cv2.INTER_NEAREST) >= 2,
                                                                   cv2.resize(lens[0], (W, H), interpolation=cv2.INTER_NEAREST), z).astype(np.float32)
            a = np.clip((z - fog["near"]) / (fog["far"] - fog["near"]), 0, 1)
            if fog.get("power", 1.0) != 1.0:
                a = cv2.pow(a, fog["power"])
            a *= fog.get("max", .8)
            if fog.get("height"):                          # fog that lies on the ground: world height of each pixel
                f, cx, cy = _k(self.meta, W, H)
                gx, gy = (np.arange(W, dtype=np.float32) + .5 - cx) / f, (np.arange(H, dtype=np.float32) + .5 - cy) / f
                r0, r1, r2, r3 = (float(q) for q in m[2])
                wz = z * (r0 * gx[None] - r1 * gy[:, None] - r2) + r3
                a *= np.clip(1 - (wz - fog.get("floor", 0)) / fog["height"], fog.get("top", .25), 1)
            drift = fog.get("drift", .12)
            if drift:
                if "cloud" not in self.parts:
                    r = np.random.RandomState(3)
                    c = sum(cv2.resize(r.rand(4 * 2 ** o, 8 * 2 ** o).astype(np.float32), (W * 2, H), interpolation=cv2.INTER_CUBIC) / 2 ** o
                            for o in range(4))
                    self.parts["cloud"] = (c - c.min()) / (c.max() - c.min())
                c = self.parts["cloud"]
                sh = int(t * 26) % W
                a = a * (1 - drift * 2 + 4 * drift * c[:, sh:sh + W])
            a = np.clip(a, 0, 1).astype(np.float32)
            soft = self._soften(a, lens[1]) if lens else None
            a = cv2.blur(cv2.dilate(a, np.ones((3, 3), np.uint8)), (3, 3))        # the haze wraps edges by a pixel: no dark outlines
            if soft is not None:
                a = a * (1 - soft[1]) + soft[0] * soft[1]
            a = np.clip(a, 0, 1)[..., None]
            img = img * (1 - a) + np.array(fog["color"], np.float32) * a
            z = seen
        for p in fx.get("particles", []):
            img = self._particles(img, z, m, t, p, W, H)
        fl = fx.get("flicker", 0)                          # lamplight breathing: only the warm part of the picture moves
        if fl:
            warm = np.clip((img[..., 0] - img[..., 2]) * 2.2, 0, 1)[..., None]
            img = img * (1 + warm * fl * (math.sin(t * 9.1) * .4 + math.sin(t * 5.3 + 1) * .35 + math.sin(t * 17.7) * .25))
        b = fx.get("bloom", .35)
        if b:
            s = cv2.resize(np.clip(img, 0, 2), (W // 4, H // 4), interpolation=cv2.INTER_AREA)
            hi = np.clip(s - .55, 0, None) * 1.6
            g = cv2.GaussianBlur(hi, (0, 0), 5) * .5 + cv2.GaussianBlur(hi, (0, 0), 18) * .35 + cv2.GaussianBlur(hi, (0, 0), 48) * .25
            img = img + cv2.resize(g, (W, H)) * b
        w, h = self.size
        x0, y0 = (W - round(W / self.over)) // 2, (H - round(H / self.over)) // 2
        img = img[y0:H - y0, x0:W - x0]
        if img.shape[1] != w or img.shape[0] != h:
            img = cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA if img.shape[1] > w else cv2.INTER_CUBIC)
        return np.clip(img, 0, 1)
