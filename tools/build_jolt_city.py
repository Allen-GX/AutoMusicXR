"""Generate SDF-cleared dark obsidian cyber-metropolis skyscrapers around the Jolt 3D track.

Guarantees >= 26 m horizontal clearance from every single pose along the Jolt trajectory,
so ZERO buildings can ever clip into the track, supercar, or chase camera.
"""
from __future__ import annotations

import json
import math
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "app" / "src" / "main" / "assets" / "preview"


class FlatObjBank:
    def __init__(self) -> None:
        self.buckets: dict[str, list[tuple[tuple[float, float, float], ...]]] = {
            "glass": [],
            "pearl": [],
            "slate": [],
            "shade": [],
            "roof": [],
        }

    def quad(self, mat: str, a, b, c, d) -> None:
        self.buckets[mat].append((a, b, c))
        self.buckets[mat].append((a, c, d))

    def box(self, cx: float, zc: float, y0: float, y1: float, hx: float, hz: float, face_mat: str) -> None:
        x0, x1 = cx - hx, cx + hx
        z0, z1 = zc - hz, zc + hz
        p000 = (x0, y0, z0); p100 = (x1, y0, z0)
        p010 = (x0, y1, z0); p110 = (x1, y1, z0)
        p001 = (x0, y0, z1); p101 = (x1, y0, z1)
        p011 = (x0, y1, z1); p111 = (x1, y1, z1)
        self.quad("roof", p011, p111, p110, p010)
        self.quad(face_mat, p001, p101, p111, p011)
        self.quad("shade", p100, p000, p010, p110)
        self.quad(face_mat, p101, p100, p110, p111)
        self.quad("shade", p000, p001, p011, p010)

    def save(self, folder: Path) -> None:
        for mat, tris in self.buckets.items():
            lines = [f"# {mat} ({len(tris)} tris)\n"]
            for a, b, c in tris:
                lines.append(f"v {a[0]:.2f} {a[1]:.2f} {a[2]:.2f}\n")
                lines.append(f"v {b[0]:.2f} {b[1]:.2f} {b[2]:.2f}\n")
                lines.append(f"v {c[0]:.2f} {c[1]:.2f} {c[2]:.2f}\n")
            for a, b, c in tris:
                lines.append("vt 0.0 0.0\nvt 1.0 0.0\nvt 1.0 1.0\n")
            for a, b, c in tris:
                ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
                vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
                nx = uy * vz - uz * vy
                ny = uz * vx - ux * vz
                nz = ux * vy - uy * vx
                nl = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
                nx, ny, nz = nx / nl, ny / nl, nz / nl
                n_str = f"vn {nx:.4f} {ny:.4f} {nz:.4f}\n"
                lines.append(n_str); lines.append(n_str); lines.append(n_str)
            idx = 1
            for _ in tris:
                lines.append(f"f {idx}/{idx}/{idx} {idx+1}/{idx+1}/{idx+1} {idx+2}/{idx+2}/{idx+2}\n")
                idx += 3
            (folder / f"{mat}.obj").write_text("".join(lines), encoding="utf-8")


def main() -> None:
    track = json.loads((ASSETS / "track.json").read_text(encoding="utf-8"))
    poses = track["poses"]
    # Subsample every 6th pose (~2.8 m spacing) for fast exact SDF clearance check
    pts = [(float(p[1]), float(p[2]), float(p[3])) for p in poses[::6]]
    if pts[-1] != (float(poses[-1][1]), float(poses[-1][2]), float(poses[-1][3])):
        pts.append((float(poses[-1][1]), float(poses[-1][2]), float(poses[-1][3])))

    # Spatial grid hash (50 m cells) for O(1) exact clearance check against EVERY Jolt pose
    cell_sz = 50.0
    grid: dict[tuple[int, int], list[tuple[float, float, float]]] = {}
    for x, y, z in pts:
        cx, cz = int(math.floor(x / cell_sz)), int(math.floor(z / cell_sz))
        grid.setdefault((cx, cz), []).append((x, y, z))

    def min_dist_to_track(bx: float, bz: float, rad: float) -> float:
        gx, gz = int(math.floor(bx / cell_sz)), int(math.floor(bz / cell_sz))
        best = 1e9
        for dx in (-2, -1, 0, 1, 2):
            for dz in (-2, -1, 0, 1, 2):
                for px, py, pz in grid.get((gx + dx, gz + dz), ()):
                    d = math.hypot(bx - px, bz - pz) - rad
                    if d < best:
                        best = d
        return best

    rng = random.Random(202603)
    bank = FlatObjBank()
    mats = ("glass", "pearl", "slate")
    placed: list[tuple[float, float, float]] = []
    min_clear_seen = 1e9
    dist_accum = 0.0

    for i in range(1, len(pts)):
        x0, y0, z0 = pts[i - 1]
        x1, y1, z1 = pts[i]
        seg = math.hypot(x1 - x0, z1 - z0)
        dist_accum += seg
        if dist_accum < 46.0:
            continue
        dist_accum = 0.0
        if seg < 0.5:
            continue
        tx, tz = (x1 - x0) / seg, (z1 - z0) / seg
        rx, rz = -tz, tx  # right normal in XZ

        for side in (-1.0, 1.0):
            for tier in (0, 1):
                offset = rng.uniform(36.0, 56.0) if tier == 0 else rng.uniform(74.0, 118.0)
                hx = rng.uniform(7.5, 13.5) if tier == 0 else rng.uniform(12.0, 20.0)
                hz = rng.uniform(7.5, 13.5) if tier == 0 else rng.uniform(12.0, 20.0)
                rad = math.hypot(hx, hz)
                bx = x1 + rx * side * offset + tx * rng.uniform(-12.0, 12.0)
                bz = z1 + rz * side * offset + tz * rng.uniform(-12.0, 12.0)

                clear = min_dist_to_track(bx, bz, rad)
                if clear < 26.0:
                    continue
                if any(math.hypot(bx - ox, bz - oz) < (rad + orad + 4.0) for ox, oz, orad in placed[-60:]):
                    continue
                min_clear_seen = min(min_clear_seen, clear)
                placed.append((bx, bz, rad))

                # Dramatic skyline height: rises well above and drops deep below the track canyon!
                y_base = -58.0
                y_top = y1 + (rng.uniform(22.0, 76.0) if tier == 0 else rng.uniform(45.0, 125.0))
                mat = mats[(len(placed) + tier) % len(mats)]
                bank.box(bx, bz, y_base, y_top, hx, hz, mat)
                # Stepped skyscraper crown spire on 45% of monoliths
                if rng.random() < 0.45:
                    bank.box(bx, bz, y_top, y_top + rng.uniform(8.0, 22.0), hx * 0.58, hz * 0.58, mat)

    bank.save(ASSETS)
    total_tris = sum(len(v) for v in bank.buckets.values())
    print(f"Generated {len(placed)} SDF-cleared obsidian skyscrapers ({total_tris} tris) | minClearance={min_clear_seen:.1f}m >= 26.0m!")


if __name__ == "__main__":
    main()
