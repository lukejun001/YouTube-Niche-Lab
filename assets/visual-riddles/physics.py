"""Exact frictionless-bead motion along arbitrary tracks (energy conservation).

A bead released from rest has speed v = sqrt(2 g h) after dropping h. Along a
dense polyline the acceleration on each segment is constant, so the segment
time 2*ds/(v_i + v_i+1) is exact for the polyline. With thousands of points the
result matches the analytic cycloid and straight-line times to well under 1 ms.
"""
import math

import numpy as np

G = 9.81
FINISH = (20.0, -10.0)   # metres: 20 m across, 10 m down


class Track:
    def __init__(self, x, y):
        self.x = np.asarray(x, float)
        self.y = np.asarray(y, float)
        ds = np.hypot(np.diff(self.x), np.diff(self.y))
        self.length = float(ds.sum())
        self.v = np.sqrt(2 * G * np.clip(self.y[0] - self.y, 0, None))
        vs = self.v[:-1] + self.v[1:]
        dt = np.where(vs > 0, 2 * ds / np.maximum(vs, 1e-12), 0.0)
        self.t = np.concatenate([[0.0], np.cumsum(dt)])
        self.T = float(self.t[-1])
        gx, gy = np.gradient(self.x), np.gradient(self.y)
        n = np.hypot(gx, gy)
        self.tx, self.ty = gx / n, gy / n

    def at(self, t):
        t = min(max(t, 0.0), self.T)
        return float(np.interp(t, self.t, self.x)), float(np.interp(t, self.t, self.y))

    def speed(self, t):
        return float(np.interp(min(max(t, 0.0), self.T), self.t, self.v))

    def tangent(self, t):
        t = min(max(t, 0.0), self.T)
        return float(np.interp(t, self.t, self.tx)), float(np.interp(t, self.t, self.ty))

    def index_at(self, t):
        return int(np.searchsorted(self.t, min(max(t, 0.0), self.T)))


def cycloid_theta(ratio):
    """theta_end such that x/|y| == ratio for x=r(th-sin th), y=-r(1-cos th)."""
    lo, hi = 1e-9, 2 * math.pi - 1e-9
    for _ in range(200):
        mid = (lo + hi) / 2
        if (mid - math.sin(mid)) / (1 - math.cos(mid)) > ratio:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


N = 6000
X1, Y1 = FINISH

# A: straight ramp
STRAIGHT = Track(np.linspace(0, X1, N), np.linspace(0, Y1, N))

# B: cycloid (the brachistochrone) through start and finish
THETA_END = cycloid_theta(X1 / -Y1)
R_CYC = -Y1 / (1 - math.cos(THETA_END))
_th = np.linspace(0, THETA_END, N)
CYCLOID = Track(R_CYC * (_th - np.sin(_th)), -R_CYC * (1 - np.cos(_th)))
CYCLOID_ANALYTIC_T = THETA_END * math.sqrt(R_CYC / G)

# C: circular arc ending flat at the finish (Galileo-style arc)
R_ARC = (X1 ** 2 + Y1 ** 2) / (-2 * Y1)          # centre at (X1, Y1 + R)
_a0 = math.atan2(0 - (Y1 + R_ARC), 0 - X1)
_a = np.linspace(_a0, -math.pi / 2, N)
ARC = Track(X1 + R_ARC * np.cos(_a), (Y1 + R_ARC) + R_ARC * np.sin(_a))

TRACKS = {"A": STRAIGHT, "B": CYCLOID, "C": ARC}
STRAIGHT_ANALYTIC_T = math.sqrt(2 * STRAIGHT.length ** 2 / (G * -Y1))

# Tautochrone: a full cycloid valley; beads start at different heights
R_VALLEY = 3.2
VALLEY_CX = math.pi * R_VALLEY
_tv = np.linspace(0, 2 * math.pi, N)
VALLEY_X = R_VALLEY * (_tv - np.sin(_tv))
VALLEY_Y = -R_VALLEY * (1 - np.cos(_tv))
TAUTO_T = math.pi * math.sqrt(R_VALLEY / G)      # time to the bottom from anywhere


class ValleyBead:
    """Bead released at angle theta0 on the valley; oscillates forever."""

    def __init__(self, theta0):
        th = np.linspace(theta0, math.pi, N)
        self.track = Track(R_VALLEY * (th - np.sin(th)), -R_VALLEY * (1 - np.cos(th)))
        self.T = self.track.T
        self.start = (float(self.track.x[0]), float(self.track.y[0]))

    def at(self, t):
        T = self.T
        ph = t % (4 * T)
        if ph <= T:
            return self.track.at(ph)
        if ph <= 2 * T:
            x, y = self.track.at(2 * T - ph)
            return 2 * VALLEY_CX - x, y
        if ph <= 3 * T:
            x, y = self.track.at(ph - 2 * T)
            return 2 * VALLEY_CX - x, y
        return self.track.at(4 * T - ph)


VALLEY_BEADS = [ValleyBead(th) for th in (0.0, 0.95, 1.85)]


if __name__ == "__main__":
    for k, tr in TRACKS.items():
        print(f"{k}: length {tr.length:6.2f} m  time {tr.T:.4f} s  top speed {tr.v[-1]:.2f} m/s")
    print(f"analytic: straight {STRAIGHT_ANALYTIC_T:.4f}  cycloid {CYCLOID_ANALYTIC_T:.4f}  "
          f"(theta {THETA_END:.4f}, r {R_CYC:.3f}, lowest y {-2 * R_CYC if THETA_END > math.pi else min(CYCLOID.y):.2f})")
    print("tautochrone analytic", round(TAUTO_T, 4), "beads", [round(b.T, 4) for b in VALLEY_BEADS])
