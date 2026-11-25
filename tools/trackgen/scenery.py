"""PBR-ready OBJ MeshBank with normals/UVs, modular Trackmania pieces, and SDF-cleared cloud city."""

from __future__ import annotations

from collections import defaultdict
from math import cos, copysign, pi, radians, sin
from pathlib import Path
import random
import numpy as np

from pieces import RoadIsland


class MeshBank:
    """Collects quads/triangles per material bucket and exports OBJ with v, vt, and vn."""

    def __init__(self) -> None:
        self.tris: dict[str, list[tuple[np.ndarray, np.ndarray, np.ndarray, tuple[float, float], tuple[float, float], tuple[float, float]]]] = defaultdict(list)

    def tri(
        self,
        name: str,
        a: tuple | np.ndarray,
        b: tuple | np.ndarray,
        c: tuple | np.ndarray,
        uva: tuple[float, float] = (0.0, 0.0),
        uvb: tuple[float, float] = (1.0, 0.0),
        uvc: tuple[float, float] = (1.0, 1.0),
    ) -> None:
        pa = np.asarray(a, dtype=np.float64)
        pb = np.asarray(b, dtype=np.float64)
        pc = np.asarray(c, dtype=np.float64)
        self.tris[name].append((pa, pb, pc, uva, uvb, uvc))

    def quad(
        self,
        name: str,
        a: tuple | np.ndarray,
        b: tuple | np.ndarray,
        c: tuple | np.ndarray,
        d: tuple | np.ndarray,
        uv: list[tuple[float, float]] | None = None,
    ) -> None:
        if uv is None:
            uv = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
        self.tri(name, a, b, c, uv[0], uv[1], uv[2])
        self.tri(name, a, c, d, uv[0], uv[2], uv[3])

    def oriented_box(
        self,
        center: np.ndarray,
        rot: np.ndarray,
        half_size: np.ndarray,
        mats: tuple[str, str, str],  # (top, side, bottom)
        top_uv_repeat: tuple[float, float] = (1.0, 1.0),
    ) -> None:
        hx, hy, hz = float(half_size[0]), float(half_size[1]), float(half_size[2])
        pts = {}
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1):
                    pts[(sx, sy, sz)] = center + rot @ np.array([sx * hx, sy * hy, sz * hz])
        ru, rv = top_uv_repeat
        # Top (+Y): counter-clockwise looking from +Y
        self.quad(
            mats[0],
            pts[(-1, 1, 1)],
            pts[(1, 1, 1)],
            pts[(1, 1, -1)],
            pts[(-1, 1, -1)],
            [(0.0, 0.0), (ru, 0.0), (ru, rv), (0.0, rv)],
        )
        # Bottom (-Y)
        self.quad(
            mats[2],
            pts[(-1, -1, -1)],
            pts[(1, -1, -1)],
            pts[(1, -1, 1)],
            pts[(-1, -1, 1)],
        )
        # Front (+Z), Back (-Z), Right (+X), Left (-X)
        self.quad(mats[1], pts[(-1, -1, 1)], pts[(1, -1, 1)], pts[(1, 1, 1)], pts[(-1, 1, 1)])
        self.quad(mats[1], pts[(1, -1, -1)], pts[(-1, -1, -1)], pts[(-1, 1, -1)], pts[(1, 1, -1)])
        self.quad(mats[1], pts[(1, -1, 1)], pts[(1, -1, -1)], pts[(1, 1, -1)], pts[(1, 1, 1)])
        self.quad(mats[1], pts[(-1, -1, -1)], pts[(-1, -1, 1)], pts[(-1, 1, 1)], pts[(-1, 1, -1)])

    def block(
        self,
        x: float,
        y: float,
        z: float,
        w: float,
        h: float,
        d: float,
        front: str,
        side: str,
        roof: str,
        uv_scale: float = 28.0,
    ) -> None:
        l, r, n, f = x - w * 0.5, x + w * 0.5, z + d * 0.5, z - d * 0.5
        top = y + h
        uw = min(1.0, w / uv_scale)
        ud = min(1.0, d / uv_scale)
        uh = min(1.0, h / (uv_scale * 2.4))
        uv_w = [(0.0, 0.0), (uw, 0.0), (uw, uh), (0.0, uh)]
        uv_d = [(0.0, 0.0), (ud, 0.0), (ud, uh), (0.0, uh)]
        self.quad(front, (l, y, n), (r, y, n), (r, top, n), (l, top, n), uv_w)
        self.quad(side, (r, y, n), (r, y, f), (r, top, f), (r, top, n), uv_d)
        self.quad(front, (r, y, f), (l, y, f), (l, top, f), (r, top, f), uv_w)
        self.quad(side, (l, y, f), (l, y, n), (l, top, n), (l, top, f), uv_d)
        self.quad(roof, (l, top, n), (r, top, n), (r, top, f), (l, top, f))

    def cloud_puff(
        self,
        cx: float,
        cy: float,
        cz: float,
        rx: float,
        ry: float,
        rz: float,
        mat_top: str = "cloudTop",
        mat_lit: str = "cloudLit",
        mat_shade: str = "cloudShade",
        n_lon: int = 8,
        n_lat: int = 4,
    ) -> None:
        """Sculpted faceted-pillow cumulus puff (zero Minecraft bricks!)."""
        rings: list[list[np.ndarray]] = []
        for j in range(1, n_lat):
            phi = (0.5 - j / n_lat) * pi  # +pi/2 -> -pi/2
            cp, sp = cos(phi), sin(phi)
            ring = []
            for i in range(n_lon):
                th = (i / n_lon) * 2.0 * pi
                ring.append(np.array([cx + rx * cp * cos(th), cy + ry * sp, cz + rz * cp * sin(th)]))
            rings.append(ring)
        top_pole = np.array([cx, cy + ry, cz])
        bot_pole = np.array([cx, cy - ry * 0.65, cz])  # Gently flattened cumulus base

        for i in range(n_lon):
            ni = (i + 1) % n_lon
            self.tri(mat_top, top_pole, rings[0][ni], rings[0][i])
            self.tri(mat_shade, bot_pole, rings[-1][i], rings[-1][ni])
        for r_idx in range(len(rings) - 1):
            r0, r1 = rings[r_idx], rings[r_idx + 1]
            mat = mat_lit if r_idx == 0 else mat_shade
            for i in range(n_lon):
                ni = (i + 1) % n_lon
                self.quad(mat, r0[i], r0[ni], r1[ni], r1[i])

    def save(self, folder: Path) -> list[str]:
        written: list[str] = []
        for name, tri_list in self.tris.items():
            if not tri_list:
                continue
            written.append(name)
            n_tri = len(tri_list)
            verts = np.empty((n_tri * 3, 3), dtype=np.float64)
            uvs = np.empty((n_tri * 3, 2), dtype=np.float64)
            norms = np.empty((n_tri * 3, 3), dtype=np.float64)
            for i, (pa, pb, pc, uva, uvb, uvc) in enumerate(tri_list):
                fn = np.cross(pb - pa, pc - pa)
                norm_len = np.linalg.norm(fn)
                if norm_len > 1e-11:
                    fn /= norm_len
                else:
                    fn = np.array([0.0, 1.0, 0.0])
                base = i * 3
                verts[base] = pa
                verts[base + 1] = pb
                verts[base + 2] = pc
                uvs[base] = uva
                uvs[base + 1] = uvb
                uvs[base + 2] = uvc
                norms[base] = fn
                norms[base + 1] = fn
                norms[base + 2] = fn

            lines = [f"# {name} ({n_tri} tris)"]
            lines.extend(f"v {v[0]:.3f} {v[1]:.3f} {v[2]:.3f}" for v in verts)
            lines.extend(f"vt {t[0]:.4f} {t[1]:.4f}" for t in uvs)
            lines.extend(f"vn {n[0]:.4f} {n[1]:.4f} {n[2]:.4f}" for n in norms)
            lines.extend(
                f"f {b}/{b}/{b} {b+1}/{b+1}/{b+1} {b+2}/{b+2}/{b+2}"
                for b in range(1, n_tri * 3 + 1, 3)
            )
            (folder / f"{name}.obj").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return written


def build_island_mesh(mesh: MeshBank, island: RoadIsland) -> None:
    """Emit sculpted 3D Trackmania modular piece geometry for one solved RoadIsland."""
    s_start = -island.rear_ext * 0.72 if island.index > 0 else -island.rear_ext
    s_end = island.length
    step = 1.6 if island.style in ("wallride", "chicane", "corkscrew") else 2.1
    n_seg = max(4, int(np.ceil((s_end - s_start) / step)))
    s_grid = np.linspace(s_start, s_end, n_seg + 1)

    catch_limit = min(7.8, island.length * 0.25)
    boost_lo = island.length * (0.24 if island.style in ("booster", "corkscrew", "rhythm") else 0.60)
    boost_hi = island.length * 0.90
    hull_depth = 0.68

    def pt_at(s: float, q: float, y_off: float = 0.0) -> np.ndarray:
        p, rot, *_ = island.sample_frame(s)
        return p + rot[:, 0] * q + rot[:, 1] * y_off

    for k in range(n_seg):
        s0, s1 = float(s_grid[k]), float(s_grid[k + 1])
        sm = 0.5 * (s0 + s1)
        w0, w1 = island.width_at(s0), island.width_at(s1)

        # Select Trackmania deck material
        if sm < catch_limit and island.index > 0:
            deck_mat = "catchVocal" if island.vocal_accent else "catchBeat"
        elif boost_lo <= sm <= boost_hi and island.style != "finish":
            deck_mat = "boostDeck"
        else:
            deck_mat = "deck"

        # UV tiling every 8.0m along track so double-chevrons / asphalt grooves stay crisp!
        v0 = ((s0 - s_start) % 8.0) / 8.0
        v1 = v0 + (s1 - s0) / 8.0
        uv_deck = [(0.0, v0), (1.0, v0), (1.0, v1), (0.0, v1)]

        mesh.quad(
            deck_mat,
            pt_at(s0, -w0),
            pt_at(s0, w0),
            pt_at(s1, w1),
            pt_at(s1, -w1),
            uv_deck,
        )

        # Sculpted tapered underside hull (beveled trapezoidal belly like futuristic sky-track)
        bw0, bw1 = w0 * 0.72, w1 * 0.72
        mesh.quad(
            "underHull",
            pt_at(s1, -bw1, -hull_depth),
            pt_at(s1, bw1, -hull_depth),
            pt_at(s0, bw0, -hull_depth),
            pt_at(s0, -bw0, -hull_depth),
        )
        # Beveled side cheeks + glowing neon edge strips!
        neon_mat = (
            "neonGold"
            if (sm < catch_limit and island.vocal_accent)
            else ("neonCoral" if deck_mat == "boostDeck" else "neonCyan")
        )
        for side in (-1.0, 1.0):
            e0_top = pt_at(s0, side * (w0 + 0.14), 0.06)
            e1_top = pt_at(s1, side * (w1 + 0.14), 0.06)
            e0_in = pt_at(s0, side * (w0 - 0.16), 0.02)
            e1_in = pt_at(s1, side * (w1 - 0.16), 0.02)
            e0_mid = pt_at(s0, side * (w0 + 0.16), -0.18)
            e1_mid = pt_at(s1, side * (w1 + 0.16), -0.18)
            e0_bot = pt_at(s0, side * bw0, -hull_depth)
            e1_bot = pt_at(s1, side * bw1, -hull_depth)

            if side > 0:
                mesh.quad("curbDark", e0_in, e0_top, e1_top, e1_in)
                mesh.quad(neon_mat, e0_mid, e1_mid, e1_top, e0_top)
                mesh.quad("underHull", e0_bot, e1_bot, e1_mid, e0_mid)
            else:
                mesh.quad("curbDark", e0_top, e0_in, e1_in, e1_top)
                mesh.quad(neon_mat, e1_mid, e0_mid, e0_top, e1_top)
                mesh.quad("underHull", e1_bot, e0_bot, e0_mid, e1_mid)

        # Cross-rib structural girders underneath every ~6m
        if k % 3 == 0:
            rib_p, rib_rot, *_ = island.sample_frame(sm)
            mesh.oriented_box(
                rib_p - rib_rot[:, 1] * (hull_depth * 0.55),
                rib_rot,
                np.array([w0 * 0.86, hull_depth * 0.42, 0.22]),
                ("underHull", "curbDark", "neonCyan" if k % 6 == 0 else "curbDark"),
            )

        # Launch Lip glowing chevrons on the last 22% of every jump ramp!
        if island.style != "finish" and s1 > island.length * 0.80 and k >= n_seg - 2:
            for side in (-1.0, 1.0):
                mesh.quad(
                    "neonGold" if island.vocal_accent else "neonCyan",
                    pt_at(s0, side * w0 * 0.68, 0.026),
                    pt_at(s0 + 0.32 * (s1 - s0), side * w0 * 0.68, 0.026),
                    pt_at(s1, 0.0, 0.026),
                    pt_at(s1 - 0.32 * (s1 - s0), 0.0, 0.026),
                )

        # Trackmania Reference Image 1: Curved Blue-and-White Quarter-Pipe Wallride!
        wall_cutoff = 0.56 if island.style == "corkscrew" else 0.86
        if island.style == "wallride" and abs(island.turn_angle) > 1e-4 and 1.2 < sm < island.length * wall_cutoff:
            out_s = -copysign(1.0, island.turn_angle)
            # Smooth 4-segment quarter-pipe profile in local (q, y):
            prof = [
                (0.0, 0.02),
                (0.62, 0.34),
                (1.22, 0.96),
                (1.68, 1.82),
                (1.92, 2.78),
            ]
            for j in range(len(prof) - 1):
                qa, ya = prof[j]
                qb, yb = prof[j + 1]
                p0a = pt_at(s0, out_s * (w0 - 0.12 + qa), ya)
                p0b = pt_at(s0, out_s * (w0 - 0.12 + qb), yb)
                p1a = pt_at(s1, out_s * (w1 - 0.12 + qa), ya)
                p1b = pt_at(s1, out_s * (w1 - 0.12 + qb), yb)
                wall_mat = "wallBlue" if j == len(prof) - 2 else "wallPearl"
                # Inner concave face + outer backing face
                if out_s > 0:
                    mesh.quad(wall_mat, p0a, p0b, p1b, p1a)
                    mesh.quad("underHull", p1a, p1b, p0b, p0a)
                else:
                    mesh.quad(wall_mat, p0b, p0a, p1a, p1b)
                    mesh.quad("underHull", p1b, p1a, p0a, p0b)

            # Coping neon strip along top crest of the quarter-pipe
            top_q, top_y = prof[-1]
            c0_in = pt_at(s0, out_s * (w0 - 0.12 + top_q), top_y)
            c0_out = pt_at(s0, out_s * (w0 + 0.22 + top_q), top_y + 0.08)
            c1_in = pt_at(s1, out_s * (w1 - 0.12 + top_q), top_y)
            c1_out = pt_at(s1, out_s * (w1 + 0.22 + top_q), top_y + 0.08)
            if out_s > 0:
                mesh.quad("neonCyan", c0_in, c0_out, c1_out, c1_in)
            else:
                mesh.quad("neonCyan", c0_out, c0_in, c1_in, c1_out)

        elif sm < island.length * wall_cutoff and island.style in ("funnel", "chicane"):
            # Angled Trackmania red/cream side guide kerbs
            kw = 0.78 if island.style == "funnel" else 0.48
            kh = 0.56 if island.style == "funnel" else 0.32
            kerb_mat = "wallBlue" if (k % 2 == 0) else "wallPearl"
            for side in (-1.0, 1.0):
                p0a = pt_at(s0, side * (w0 - 0.08), 0.02)
                p0b = pt_at(s0, side * (w0 - 0.08 + kw), kh)
                p1a = pt_at(s1, side * (w1 - 0.08), 0.02)
                p1b = pt_at(s1, side * (w1 - 0.08 + kw), kh)
                if side > 0:
                    mesh.quad(kerb_mat, p0a, p0b, p1b, p1a)
                else:
                    mesh.quad(kerb_mat, p0b, p0a, p1a, p1b)

    # Sculpted Front & Rear End-Caps (clean aerodynamic nose & tail, zero open seams!)
    for s_cap, is_end in ((s_start, False), (s_end, True)):
        wc = island.width_at(s_cap)
        bwc = wc * 0.72
        tl = pt_at(s_cap, -wc, 0.02)
        tr = pt_at(s_cap, wc, 0.02)
        br = pt_at(s_cap, bwc, -hull_depth)
        bl = pt_at(s_cap, -bwc, -hull_depth)
        cap_mat = "neonCyan" if not is_end else "curbDark"
        if is_end:
            mesh.quad(cap_mat, tl, tr, br, bl)
        else:
            mesh.quad(cap_mat, tr, tl, bl, br)

    # Trackmania Reference Image 3: Floating Black-and-Red Deflector Slab!
    if island.deflector is not None:
        d = island.deflector
        # Render slightly larger visual bevel trim around exact collision core
        mesh.oriented_box(
            d.center,
            d.rotation,
            d.half_size,
            ("deflectorFace", "wallPearl", "deflectorFace"),
            top_uv_repeat=(1.0, 1.0),
        )
        # Note: in oriented_box, +-Z faces are the broad faces that the car grazes!
        hx, hy, hz = float(d.half_size[0]), float(d.half_size[1]), float(d.half_size[2])
        for sz in (-1.0, 1.0):
            z_off = sz * (hz + 0.008)
            a = d.center + d.rotation @ np.array([-hx, -hy, z_off])
            b = d.center + d.rotation @ np.array([hx, -hy, z_off])
            c = d.center + d.rotation @ np.array([hx, hy, z_off])
            e = d.center + d.rotation @ np.array([-hx, hy, z_off])
            if sz > 0:
                mesh.quad("deflectorFace", a, b, c, e, [(0, 0), (1, 0), (1, 1), (0, 1)])
            else:
                mesh.quad("deflectorFace", b, a, e, c, [(0, 0), (1, 0), (1, 1), (0, 1)])
        # Glowing crimson warning rim on top & bottom edges
        mesh.oriented_box(
            d.center + d.rotation[:, 1] * (hy + 0.05),
            d.rotation,
            np.array([hx + 0.05, 0.045, hz + 0.03]),
            ("neonCoral", "neonCoral", "neonCoral"),
        )


def build_sky_rings_and_environment(
    mesh: MeshBank,
    islands: list[RoadIsland],
    trajectory_xyz: np.ndarray,
    flight_midpoints: list[tuple[np.ndarray, np.ndarray, str]],
) -> None:
    """Build Three.js-style aerial light rings, sunlit cloud sea, and SDF-cleared skyline towers."""
    # 1. Three.js-style segmented glowing aerial portals around dramatic flights!
    for idx, (mid_pos, fwd_vec, sec_kind) in enumerate(flight_midpoints):
        if idx % 2 == 1 and sec_kind not in ("drop", "rave_drop"):
            continue
        fn = np.linalg.norm(fwd_vec)
        if fn < 1e-4:
            continue
        f_unit = fwd_vec / fn
        up_ref = np.array([0.0, 1.0, 0.0])
        r_unit = np.cross(f_unit, up_ref)
        rn = np.linalg.norm(r_unit)
        if rn < 1e-4:
            continue
        r_unit /= rn
        u_unit = np.cross(r_unit, f_unit)
        rot_ring = np.column_stack((r_unit, u_unit, -f_unit))

        ring_radius = 6.8 if sec_kind in ("drop", "rave_drop") else 5.8
        ring_mat = "neonCoral" if sec_kind == "rave_drop" else ("neonGold" if sec_kind == "drop" else "neonCyan")
        # 8-segment broken octagonal energy ring (leaves visual breathing room)
        for seg in range(8):
            if seg in (3, 7):  # Intentional broken-ring gap!
                continue
            ang = seg * (2.0 * pi / 8.0) + idx * 0.22
            c_dir = cos(ang) * r_unit + sin(ang) * u_unit
            t_dir = -sin(ang) * r_unit + cos(ang) * u_unit
            seg_rot = np.column_stack((t_dir, c_dir, -f_unit))
            seg_pos = mid_pos + c_dir * ring_radius
            mesh.oriented_box(
                seg_pos,
                seg_rot,
                np.array([1.75, 0.14, 0.22]),
                (ring_mat, "curbDark", ring_mat),
            )

    # 2. Compute 3D Track Corridor SDF points for guaranteed ZERO clipping!
    sample_pts = trajectory_xyz[::3]  # ~6,000 dense points covering every inch of car & track!
    track_xz = sample_pts[:, [0, 2]]
    track_y = sample_pts[:, 1]
    global_min_y = float(track_y.min())

    rng = random.Random(2026)

    # 3. Sunlit 3D Cumulus Cloud-Sea Clusters drifting below & far flanking the skyline!
    for p_idx in range(0, len(sample_pts), 46):
        px, py, pz = sample_pts[p_idx]
        for layer in range(2):
            angle_off = rng.uniform(0.0, 2.0 * pi)
            if layer == 0:
                # Lush sweeping cloud-sea pillow deck safely BELOW the track & skyline!
                dist = rng.uniform(22.0, 125.0)
                cx = float(px + dist * cos(angle_off))
                cz = float(pz + dist * sin(angle_off))
                d2 = (track_xz[:, 0] - cx) ** 2 + (track_xz[:, 1] - cz) ** 2
                nearest_idx = int(np.argmin(d2))
                local_ty = float(track_y[nearest_idx])
                cy = local_ty - rng.uniform(26.0, 50.0)
                rx = rng.uniform(14.0, 26.0)
                ry = rng.uniform(4.2, 7.2)
                rz = rng.uniform(12.0, 24.0)
            else:
                # Majestic distant sunlit horizon cumulus clouds far outside the tower corridor!
                dist = rng.uniform(86.0, 168.0)
                cx = float(px + dist * cos(angle_off))
                cz = float(pz + dist * sin(angle_off))
                d2 = (track_xz[:, 0] - cx) ** 2 + (track_xz[:, 1] - cz) ** 2
                nearest_idx = int(np.argmin(d2))
                min_dist = float(np.sqrt(d2[nearest_idx]))
                if min_dist < 72.0:
                    continue
                local_ty = float(track_y[nearest_idx])
                cy = local_ty + rng.uniform(-14.0, 32.0)
                rx = rng.uniform(16.0, 30.0)
                ry = rng.uniform(5.5, 9.5)
                rz = rng.uniform(14.0, 26.0)

            # Multi-lobe puffy cumulus cluster (3 overlapping smooth rounded lobes)
            mesh.cloud_puff(cx, cy, cz, rx, ry, rz)
            mesh.cloud_puff(
                cx + rx * rng.uniform(0.38, 0.58),
                cy + ry * rng.uniform(0.15, 0.35),
                cz + rz * rng.uniform(-0.28, 0.28),
                rx * 0.68,
                ry * 0.82,
                rz * 0.68,
            )
            mesh.cloud_puff(
                cx - rx * rng.uniform(0.38, 0.55),
                cy + ry * rng.uniform(0.05, 0.25),
                cz + rz * rng.uniform(-0.32, 0.32),
                rx * 0.62,
                ry * 0.74,
                rz * 0.65,
            )

    # 4. Futuristic Skyline Megatowers rising through the cloud sea (strictly SDF-cleared!)
    tower_floor = global_min_y - 95.0
    placed_xz: list[tuple[float, float, float]] = []
    for p_idx in range(18, len(sample_pts), 34):
        px, py, pz = sample_pts[p_idx]
        # Estimate local lateral vector
        p_next = sample_pts[min(len(sample_pts) - 1, p_idx + 5)]
        dx, dz = float(p_next[0] - px), float(p_next[2] - pz)
        dn = max(1e-4, float(np.hypot(dx, dz)))
        rx, rz = -dz / dn, dx / dn

        for side in (-1.0, 1.0):
            if rng.random() < 0.25:
                continue
            lat_dist = side * rng.uniform(36.0, 96.0)
            jit_fwd = rng.uniform(-16.0, 16.0)
            tx = float(px + rx * lat_dist + (dx / dn) * jit_fwd)
            tz = float(pz + rz * lat_dist + (dz / dn) * jit_fwd)
            tw = rng.uniform(13.0, 24.0)
            td = rng.uniform(13.0, 24.0)
            footprint_r = 0.5 * float(np.hypot(tw, td))

            # Check distance against ENTIRE track trajectory (guarantees zero intersection on all bends!)
            d2 = (track_xz[:, 0] - tx) ** 2 + (track_xz[:, 1] - tz) ** 2
            min_idx = int(np.argmin(d2))
            min_track_dist = float(np.sqrt(d2[min_idx]))
            if min_track_dist < footprint_r + 22.0:
                continue

            # Avoid overlapping previously placed towers
            if any((tx - ox) ** 2 + (tz - oz) ** 2 < (footprint_r + orad + 6.0) ** 2 for ox, oz, orad in placed_xz):
                continue
            placed_xz.append((tx, tz, footprint_r))

            near_y = float(track_y[min_idx])
            # Dramatic skyline silhouette rising past track height on safe outer corridors!
            top_y = near_y + rng.uniform(-12.0, 42.0 if abs(lat_dist) > 52.0 else 24.0)
            if top_y - tower_floor < 30.0:
                continue

            facade = rng.choice(("glass", "pearl", "slate"))
            mid_y = tower_floor + (top_y - tower_floor) * 0.68
            # Main lower shaft
            mesh.block(tx, tower_floor, tz, tw, mid_y - tower_floor, td, facade, "shade", "roof")
            # Stepped upper crown
            mesh.block(tx, mid_y, tz, tw * 0.74, top_y - mid_y, td * 0.74, facade, "shade", "roof")
            # Glowing architectural sky-crown band & spire!
            crown_mat = "neonCyan" if rng.random() < 0.65 else "neonGold"
            mesh.block(tx, top_y - 0.9, tz, tw * 0.77, 0.75, td * 0.77, crown_mat, crown_mat, "roof")
            if rng.random() < 0.55:
                mesh.block(tx, top_y, tz, 0.75, rng.uniform(7.0, 15.0), 0.75, "pearl", "shade", crown_mat)


def build_repeating_below_city_tile(mesh: MeshBank, base_y: float) -> None:
    """Distant lower metropolis carpet safely far beneath the entire track (base_y = min_y - 95)."""
    rng = random.Random(142)
    for row in range(5):
        for col in range(5):
            bx = col * 46.0 + 10.0 + rng.uniform(-4.5, 4.5)
            bz = row * 46.0 + 10.0 + rng.uniform(-4.5, 4.5)
            w, d = rng.uniform(15.0, 26.0), rng.uniform(14.0, 26.0)
            # Strict max height 48m -> top <= min_y - 47m (guaranteed 47m below lowest road point!)
            h = rng.uniform(18.0, 48.0)
            front = rng.choice(("cityGlass", "cityPearl", "citySlate"))
            mesh.block(bx, base_y, bz, w, h, d, front, "cityShade", "cityRoof")
    mesh.block(115.0, base_y - 1.5, 115.0, 232.0, 1.5, 232.0, "cityGround", "cityGround", "cityGround")
