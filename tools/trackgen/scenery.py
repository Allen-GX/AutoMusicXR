"""Batched geometry for the elevated road, its furniture and the daylight city."""

from collections import defaultdict
from pathlib import Path
from math import cos, sin
import numpy as np
import random


class MeshBank:
    def __init__(self):
        self.parts = defaultdict(list)
        self.deck_uv = []

    def quad(self, name, a, b, c, d):
        self.parts[name].append((a, b, c, d))

    def block(self, x, y, z, w, h, depth, front, side, roof):
        l, r, n, f = x - w / 2, x + w / 2, z + depth / 2, z - depth / 2
        top = y + h
        self.quad(front, (l, y, n), (r, y, n), (r, top, n), (l, top, n))
        self.quad(side, (r, y, n), (r, y, f), (r, top, f), (r, top, n))
        self.quad(front, (r, y, f), (l, y, f), (l, top, f), (r, top, f))
        self.quad(side, (l, y, f), (l, y, n), (l, top, n), (l, top, f))
        self.quad(roof, (l, top, n), (r, top, n), (r, top, f), (l, top, f))

    def save(self, folder: Path):
        for name, faces in self.parts.items():
            with (folder / (name + ".obj")).open("w") as out:
                for i, face in enumerate(faces):
                    for x, y, z in face:
                        out.write(f"v {x:.3f} {y:.3f} {z:.3f}\n")
                    a = 1 + i * 4
                    facades = {
                        "glass",
                        "pearl",
                        "slate",
                        "shade",
                        "towerGlass",
                        "towerDark",
                    }
                    if name == "deck" or name in facades:
                        if name == "deck":
                            uv = self.deck_uv[i]
                        else:
                            a0, b0, c0, _ = face
                            w = min(1, np.hypot(b0[0] - a0[0], b0[2] - a0[2]) / 32)
                            h = min(1, abs(c0[1] - b0[1]) / 90)
                            uv = [(0, 0), (w, 0), (w, h), (0, h)]
                        for u, v in uv:
                            out.write(f"vt {u:.5f} {v:.5f}\n")
                        ids = [f"{n}/{n}" for n in range(a, a + 4)]
                    else:
                        ids = [str(n) for n in range(a, a + 4)]
                    out.write(
                        f"f {ids[0]} {ids[1]} {ids[2]}\nf {ids[0]} {ids[2]} {ids[3]}\n"
                    )


def edge(p, lateral, lift=0):
    _, x, y, z, heading, _, bank, *_ = p
    return (
        x + lateral * cos(heading) * cos(bank),
        y + lateral * sin(bank) + lift,
        z + lateral * sin(heading) * cos(bank),
    )


def landmarks(mesh, poses):
    """Tapered glass towers rise through track height, clear of all other bends."""
    path = np.array([(p[1], p[3]) for p in poses[::4]])
    rng = random.Random(419)
    for i, p in enumerate(poses[280::376]):
        side = -1 if i % 2 else 1
        offset = side * rng.uniform(30, 55)
        x, z = p[1] + offset * cos(p[4]), p[3] + offset * sin(p[4])
        w, d = rng.uniform(10, 19), rng.uniform(12, 21)
        if (
            np.min((path[:, 0] - x) ** 2 + (path[:, 1] - z) ** 2)
            < (np.hypot(w, d) / 2 + 7) ** 2
        ):
            continue
        top = rng.uniform(9, 30)
        for tier, (base, end, factor) in enumerate(
            ((-80, -13, 1), (-13, top - 6, 0.86), (top - 6, top, 0.62))
        ):
            tw, td = w * factor, d * factor
            mesh.block(
                x, base, z, tw, end - base, td, "towerGlass", "towerDark", "towerCap"
            )
            for y in np.arange(base + 1, end - 0.2, 2.5):
                mesh.block(
                    x,
                    y,
                    z,
                    tw + 0.12,
                    0.22,
                    td + 0.12,
                    "mullion",
                    "towerDark",
                    "towerCap",
                )
            for sign in (-1, 1):
                mesh.block(
                    x + sign * tw * 0.48,
                    base,
                    z,
                    tw * 0.035,
                    end - base,
                    td * 1.02,
                    "towerCap",
                    "mullion",
                    "towerCap",
                )
            if tier == 2:
                mesh.block(
                    x,
                    end - 0.4,
                    z,
                    tw + 1,
                    0.55,
                    td + 1,
                    "copper",
                    "copper",
                    "towerCap",
                )
        if i % 3:
            mesh.block(
                x,
                top,
                z,
                0.38,
                7 if i % 2 else 12,
                0.38,
                "mullion",
                "towerDark",
                "towerCap",
            )
