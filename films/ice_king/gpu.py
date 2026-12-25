"""OpenGL 4.3 renderer for the original Ice King v9 RGB/depth plates."""

from functools import lru_cache
from pathlib import Path
import math

import cv2
import moderngl as gl
import numpy as np

HERE = Path(__file__).parent
SIZE = (1920, 960)
GRID = (120, 60)
DEPTH = (1362, 680)


def uniforms(program, **values):
    for name, value in values.items():
        if isinstance(value, np.ndarray):
            program[name].write(value.T.astype("f4").tobytes())
        else:
            program[name].value = value


def camera_motion(sh, lt):
    dx = dy = angle = 0
    for start, strength, length in sh.get("shake", []):
        elapsed = lt - start
        if 0 <= elapsed < length:
            force = strength * (1 - elapsed / length) ** 2
            dx += force * math.sin(elapsed * 71)
            dy += force * math.sin(elapsed * 93 + 1.3)
    if sh.get("roll"):
        deg, period = sh["roll"]
        angle = deg * math.sin(2 * math.pi * lt / period)
        dy += deg * 5 * math.sin(2 * math.pi * lt / period * 0.7 + 1)
    scale = 1.045 if sh.get("roll") or sh.get("shake") else 1
    mat = cv2.getRotationMatrix2D((960, 480), angle, scale)
    mat[:, 2] += (dx, dy)
    return np.vstack((cv2.invertAffineTransform(mat), [0, 0, 1]))


class Renderer:
    def __init__(self, film):
        self.film = film
        self.ctx = ctx = gl.create_standalone_context(require=430)
        ctx.gc_mode = "auto"
        self.project, self.scene, self.finish = [
            ctx.compute_shader((HERE / (name + ".glsl")).read_text(encoding="utf-8-sig"))
            for name in ("project", "scene", "finish")
        ]
        self.surface = ctx.texture(DEPTH, 1, dtype="u4")
        self.empty = np.full(DEPTH[::-1], 9000, "f4")
        self.picture = ctx.texture(SIZE, 4, dtype="f2")
        self.output = ctx.texture(SIZE, 4)
        self.route = ctx.texture(SIZE, 1)
        self.dust = ctx.texture(SIZE, 3)
        self.picture.repeat_x = self.picture.repeat_y = False
        self.surface.bind_to_image(0)
        self.picture.bind_to_image(1)
        self.output.bind_to_image(2)
        self.blank = ctx.texture((1, 1), 4, bytes(4))

    @lru_cache(maxsize=5)
    def key(self, folder, k):
        stem = Path(folder) / f"k{k:02d}"
        image = cv2.cvtColor(cv2.imread(str(stem) + ".png"), cv2.COLOR_BGR2RGB)
        z = np.load(str(stem) + "_z.npy").astype("f4")
        assert z.shape == DEPTH[::-1] == image.shape[:2]
        depth = self.ctx.texture(DEPTH, 1, cv2.erode(z, np.ones((3, 3), "u1")), dtype="f4")
        depth.filter = gl.NEAREST, gl.NEAREST
        rgb = self.ctx.texture(DEPTH, 3, image)
        for tex in (depth, rgb):
            tex.repeat_x = tex.repeat_y = False
        return depth, rgb

    def geometry(self, s, u, time):
        m, a, b, weight = s.matrix(u)
        f = s.meta["lens"] / s.meta["sensor"] * DEPTH[0]
        self.surface.write(self.empty)
        keys = [self.key(s.folder, k) for k in (a, b)]
        for k, (depth, _) in zip((a, b), keys):
            depth.use(0)
            uniforms(self.project, camera=np.linalg.inv(m) @ s.mats[k], focal=f)
            self.project.run(86, 43)
        self.ctx.memory_barrier()
        for i, (depth, rgb) in enumerate(keys):
            depth.use(i)
            rgb.use(i + 2)
        fog = s.fx.get("fog", {})
        pulse = (
            0.4 * math.sin(time * 9.1)
            + 0.35 * math.sin(time * 5.3 + 1)
            + 0.25 * math.sin(time * 17.7)
        )
        uniforms(
            self.scene,
            a=np.linalg.inv(s.mats[a]) @ m,
            b=np.linalg.inv(s.mats[b]) @ m,
            world=m,
            focal=f,
            overlap=s.over,
            blend=weight,
            flicker=pulse * s.fx.get("flicker", 0),
            phase=time * 0.12,
            drift=fog.get("drift", 0.12),
            air=(*fog.get("color", (0, 0, 0)), fog.get("max", 0)),
            limits=(
                fog.get("near", 0),
                fog.get("far", 1) - fog.get("near", 0),
                fog.get("power", 1),
                fog.get("height", 0),
            ),
            haze=(fog.get("top", 0.25), 0, 0),
        )
        self.scene.run(*GRID)
        self.ctx.memory_barrier()
        if s.fx.get("particles"):
            # Use the kit's 3D wind, depth occlusion and focus model at plate resolution.
            z = np.frombuffer(self.surface.read(), "f4").reshape(DEPTH[::-1])
            layer = np.zeros((*z.shape, 3), "f4")
            for spec in s.fx["particles"]:
                layer = s._particles(layer, z, m, time, spec, *DEPTH)
            h, w = [round(x / s.over / 2) for x in z.shape]
            y, x = z.shape[0] // 2, z.shape[1] // 2
            self.dust.write(
                cv2.resize(
                    cv2.convertScaleAbs(layer[y - h : y + h, x - w : x + w], alpha=235), SIZE
                )
            )

    def draw_route(self, s, u, route, f):
        chart = self.film._chart(route["chart"])["route"]
        start, end = route.get("draw", (0, 1))
        if "draw" not in route:
            f = min(1, max(0, (f - 0.08) / 0.77))
        stop = (start + (end - start) * f * f * (3 - 2 * f)) * (len(chart) - 1)
        k = int(stop)
        points = list(chart[: k + 1])
        if k + 1 < len(chart):
            points.append(np.array(chart[k]) * (1 - stop + k) + np.array(chart[k + 1]) * (stop - k))
        xy = s.project(u, [((x - 0.5) * 4, (y - 0.5) * 2, 0.022) for x, y in points])
        pts = np.int32(np.array(xy)[:, :2] * 16)
        line = np.zeros(SIZE[::-1], "u1")
        cv2.polylines(line, [pts], False, 255, 6, cv2.LINE_AA, 4)
        cv2.circle(line, tuple(pts[-1]), 160, 255, -1, cv2.LINE_AA, 4)
        self.route.write(line)
        self.route.build_mipmaps()

    def frame(self, sc, t, dur, overlay):
        sh, lt, sd, idx = self.film.shot_at(sc, t, dur)
        if sh["type"] == "photo":
            clean = dict(sc, _text="", shots=[dict(shot, note="") for shot in sc["shots"]])
            return self.film.film_frame(clean, t, dur, SIZE).convert("RGBA").tobytes()
        s = self.film._shot(sh["shot"], SIZE)
        u = self.film.move_at(sh, lt, sd)
        self.geometry(s, u, t + idx * 7)
        if sh.get("route"):
            self.draw_route(s, u, sh["route"], lt / sd)
        self.picture.build_mipmaps()
        self.picture.use(0)
        self.dust.use(2)
        self.route.use(3)
        img, x, y, alpha, shade = overlay
        tex = self.blank
        if img is not None:
            tex = self.ctx.texture(img.size, 4, img.tobytes())
            tex.repeat_x = tex.repeat_y = False
            tex.build_mipmaps()
        tex.use(1)
        fade = 1.0
        if sc.get("fade_in"):
            fade = min(fade, t / sc["fade_in"])
        if sc.get("fade_out"):
            fade = min(fade, (dur - t) / sc["fade_out"])
        flash = sum(
            math.exp(-(lt - p - d) * 9) * a
            for p in sh.get("flash", [])
            for d, a in ((0, 0.7), (0.13, 1))
            if lt >= p + d
        )
        light = float(np.interp(lt, *zip(*sh["light"]))) ** 1.3 if sh.get("light") else 1
        light *= 1 - sh.get("dim", 0) * self.film.ease(lt / 0.4)
        uniforms(
            self.finish,
            motion=camera_motion(sh, lt),
            typeRect=(x, y, *tex.size),
            bloom=s.fx.get("bloom", 0.35),
            fade=max(0, fade) ** 1.4,
            light=light,
            flash=flash,
            seed=(int(t * 24) * 0.618) % 1,
            opacity=alpha,
            shade=shade,
            hasRoute=bool(sh.get("route")),
            hasDust=bool(s.fx.get("particles")),
        )
        self.finish.run(*GRID)
        self.ctx.memory_barrier()
        if img is not None:
            tex.release()
        return self.output.read()
