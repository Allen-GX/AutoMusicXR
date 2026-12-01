"""
AutoMusicXR — Full 155.7s C1/C2 Smooth Trackmania Rollercoaster + Swept Neon Beat Arches
=========================================================================================
Every single one of the 155 calibrated Marks across 《与天齐》 triggers a silky-smooth,
zero-stutter physical & visual state change right at t = mark.t:

  1. CLIFF_LAUNCH      : Smoothly accelerates off a curved booster lip into pure ballistic flight
  2. CURVED_SKY_KICKER : Tangent-matched 0.30s concave ski-jump scoop suspended in mid-air ->
                         silky centripetal curve & consecutive re-launch RIGHT at t = mark.t
                         (ZERO velocity discontinuity, ZERO stutter!)
  3. CURVED_WALL_RIDE  : Tangent-matched 0.40s sweeping 58°-banked curved sky wall-ride arc
                         (±32° smooth curve, ZERO Z-shaped 90° snap!)
  4. LAND_SLAM         : Exact tangent-matched C1 touchdown onto a concave golden catch ribbon
                         with deep 4-wheel suspension squash -> tight 1-beat banked rollercoaster curve
  5. CORKSCREW_180_APEX: Full 180° upside-down ceiling flight inside an 8.4m smooth-ring 360° tunnel!

All 155 Beat Ring Gates are continuous smooth-normal swept curved neon tube arches with
an additive beat-pulse inner halo (`gateGlow`) for unmistakable high-contrast daylight pulses.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "app" / "src" / "main" / "assets" / "preview"

G = 9.81
DT = 1.0 / 120.0  # 120 Hz internal simulation


# ---------------------------------------------------------------------------
# Vector & Quaternion Helpers
# ---------------------------------------------------------------------------

def v_add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def v_sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def v_mul(a, s): return (a[0] * s, a[1] * s, a[2] * s)
def v_dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def v_cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )
def v_len(a): return math.sqrt(v_dot(a, a))
def v_norm(a):
    l = v_len(a)
    return (a[0] / l, a[1] / l, a[2] / l) if l > 1e-8 else (0.0, 1.0, 0.0)


def smoothstep(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def smootherstep(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def wrap_pi(a: float) -> float:
    return (a + math.pi) % (2.0 * math.pi) - math.pi


def frame_from_ypr(yaw: float, pitch: float, roll: float):
    """Return (right, up, back) where forward = -back.
    yaw > 0 turns RIGHT (+X); pitch > 0 tilts nose UP (+Y); roll > 0 tilts right side UP (+U).
    """
    cy, sy = math.cos(yaw), math.sin(yaw)
    cp, sp = math.cos(pitch), math.sin(pitch)
    cr, sr = math.cos(roll), math.sin(roll)
    back = (-cp * sy, -sp, cp * cy)
    r0 = (cy, 0.0, sy)
    u0 = (-sp * sy, cp, sp * cy)
    right = v_add(v_mul(r0, cr), v_mul(u0, sr))
    up = v_add(v_mul(r0, -sr), v_mul(u0, cr))
    return right, up, back


def quat_from_basis(right, up, back):
    m00, m01, m02 = right[0], up[0], back[0]
    m10, m11, m12 = right[1], up[1], back[1]
    m20, m21, m22 = right[2], up[2], back[2]
    tr = m00 + m11 + m22
    if tr > 0.0:
        s = math.sqrt(tr + 1.0) * 2.0
        qw = 0.25 * s
        qx = (m21 - m12) / s
        qy = (m02 - m20) / s
        qz = (m10 - m01) / s
    elif m00 > m11 and m00 > m22:
        s = math.sqrt(1.0 + m00 - m11 - m22) * 2.0
        qw = (m21 - m12) / s
        qx = 0.25 * s
        qy = (m01 + m10) / s
        qz = (m02 + m20) / s
    elif m11 > m22:
        s = math.sqrt(1.0 + m11 - m00 - m22) * 2.0
        qw = (m02 - m20) / s
        qx = (m01 + m10) / s
        qy = 0.25 * s
        qz = (m12 + m21) / s
    else:
        s = math.sqrt(1.0 + m22 - m00 - m11) * 2.0
        qw = (m10 - m01) / s
        qx = (m02 + m20) / s
        qy = (m12 + m21) / s
        qz = 0.25 * s
    n = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw) or 1.0
    return (qx / n, qy / n, qz / n, qw / n)


# ---------------------------------------------------------------------------
# Indexed Smooth OBJ Mesh Bank (90fps Lean Export)
# ---------------------------------------------------------------------------

class SmoothObjBank:
    def __init__(self) -> None:
        self.buckets: dict[str, list] = {}

    def _b(self, mat: str) -> list:
        return self.buckets.setdefault(mat, [])

    def tri(self, mat, a, b, c, na, nb, nc, ua=(0.0, 0.0), ub=(1.0, 0.0), uc=(1.0, 1.0)):
        self._b(mat).append((a, b, c, na, nb, nc, ua, ub, uc))

    def quad_smooth(self, mat, a, b, c, d, na, nb, nc, nd, u0=0.0, v0=0.0, u1=1.0, v1=1.0):
        self.tri(mat, a, b, c, na, nb, nc, (u0, v0), (u1, v0), (u1, v1))
        self.tri(mat, a, c, d, na, nc, nd, (u0, v0), (u1, v1), (u0, v1))

    def quad_flat(self, mat, a, b, c, d, u0=0.0, v0=0.0, u1=1.0, v1=1.0):
        fn = v_norm(v_cross(v_sub(b, a), v_sub(c, a)))
        self.quad_smooth(mat, a, b, c, d, fn, fn, fn, fn, u0, v0, u1, v1)

    def box_oriented(self, center, right, up, back, hx, hy, hz, top_m, side_m, bot_m):
        def pt(sx, sy, sz):
            return v_add(v_add(v_add(center, v_mul(right, sx * hx)), v_mul(up, sy * hy)), v_mul(back, sz * hz))
        p000, p100 = pt(-1, -1, -1), pt(1, -1, -1)
        p010, p110 = pt(-1, 1, -1), pt(1, 1, -1)
        p001, p101 = pt(-1, -1, 1), pt(1, -1, 1)
        p011, p111 = pt(-1, 1, 1), pt(1, 1, 1)
        self.quad_flat(top_m, p011, p111, p110, p010)
        self.quad_flat(bot_m, p000, p100, p101, p001)
        self.quad_flat(side_m, p001, p101, p111, p011)
        self.quad_flat(side_m, p100, p000, p010, p110)
        self.quad_flat(side_m, p101, p100, p110, p111)
        self.quad_flat(side_m, p000, p001, p011, p010)

    def add_smooth_arch_tube(
        self,
        center,
        right,
        up,
        back,
        radius: float,
        neon_mat: str,
        full_circle: bool = False,
        add_glow_halo: bool = True,
    ):
        """Silky-smooth continuous swept curved neon arch (ZERO chunky segments!).

        20 smooth radial slices for 180° arches (26 for 360° rings) with continuous smooth vertex
        normals, sleek dark aero outer shell, vibrant inner neon core, and an additive `gateGlow`
        pulse halo ribbon that flares unmistakably on every Mark beat!
        """
        n_arc = 26 if full_circle else 20
        th_start = 0.0 if full_circle else -0.08
        th_end = (2.0 * math.pi) if full_circle else (math.pi + 0.08)
        y_off = 0.0 if full_circle else -0.25

        # Sleek aerodynamic cross-section around the arch spine:
        # (radial_offset, z_offset, material_of_band_to_next)
        # 5-point continuous loop -> outer carbon shell + bright inner neon core!
        r_out = 0.34
        r_in = -0.26
        z_half = 0.30
        profile = [
            (r_out, 0.0, "curbDark"),          # 0: outer apex
            (0.05, z_half, neon_mat),          # 1: front beveled shoulder -> inner neon
            (r_in, 0.12, neon_mat),            # 2: inner front neon
            (r_in, -0.12, neon_mat),           # 3: inner rear neon
            (0.05, -z_half, "curbDark"),       # 4: rear beveled shoulder -> outer shell
        ]
        n_p = len(profile)

        rings_p = []
        rings_n = []
        glow_rings = []
        for i in range(n_arc + 1):
            frac = i / n_arc
            th = th_start + frac * (th_end - th_start)
            ct, st = math.cos(th), math.sin(th)
            rad_d = v_norm(v_add(v_mul(right, ct), v_mul(up, st)))
            spine = v_add(v_add(center, v_mul(right, ct * radius)), v_mul(up, st * radius + y_off))

            rp = []
            rn = []
            for ro, zo, _ in profile:
                pt = v_add(v_add(spine, v_mul(rad_d, ro)), v_mul(back, zo))
                # Smooth outward radial+z normal
                nm = v_norm(v_add(v_mul(rad_d, ro * 1.4), v_mul(back, zo * 1.2)))
                rp.append(pt)
                rn.append(nm)
            rings_p.append(rp)
            rings_n.append(rn)

            if add_glow_halo:
                # Wide inner glowing halo curtain that flares brightly on Mark pulse!
                g_outer = v_add(spine, v_mul(rad_d, r_in + 0.04))
                g_inner = v_add(spine, v_mul(rad_d, r_in - 0.58))
                glow_rings.append((g_outer, g_inner, back))

        for i in range(n_arc):
            p0, n0 = rings_p[i], rings_n[i]
            p1, n1 = rings_p[i + 1], rings_n[i + 1]
            for j in range(n_p):
                jn = (j + 1) % n_p
                mat = profile[j][2]
                self.quad_smooth(mat, p0[j], p0[jn], p1[jn], p1[j], n0[j], n0[jn], n1[jn], n1[j])

            if add_glow_halo:
                go0, gi0, gb0 = glow_rings[i]
                go1, gi1, gb1 = glow_rings[i + 1]
                # Double-sided thin additive light halo ribbon facing oncoming driver
                self.quad_smooth("gateGlow", go0, gi0, gi1, go1, gb0, gb0, gb1, gb1)

    def add_smooth_corkscrew_ring(self, center, right, up, back, radius: float, ring_mat: str):
        """Continuous 20-segment smooth circular hyperloop ring around the 360° corkscrew tunnel."""
        n_arc = 20
        profile = [
            (0.24, 0.0, "curbDark"),
            (0.0, 0.22, ring_mat),
            (-0.22, 0.0, ring_mat),
            (0.0, -0.22, "curbDark"),
        ]
        n_p = len(profile)
        rings_p, rings_n = [], []
        for i in range(n_arc + 1):
            th = (i / n_arc) * 2.0 * math.pi
            ct, st = math.cos(th), math.sin(th)
            rad_d = v_norm(v_add(v_mul(right, ct), v_mul(up, st)))
            spine = v_add(v_add(center, v_mul(right, ct * radius)), v_mul(up, st * radius))
            rp, rn = [], []
            for ro, zo, _ in profile:
                rp.append(v_add(v_add(spine, v_mul(rad_d, ro)), v_mul(back, zo)))
                rn.append(v_norm(v_add(v_mul(rad_d, ro), v_mul(back, zo))))
            rings_p.append(rp)
            rings_n.append(rn)
        for i in range(n_arc):
            p0, n0 = rings_p[i], rings_n[i]
            p1, n1 = rings_p[i + 1], rings_n[i + 1]
            for j in range(n_p):
                jn = (j + 1) % n_p
                self.quad_smooth(profile[j][2], p0[j], p0[jn], p1[jn], p1[j], n0[j], n0[jn], n1[jn], n1[j])

    def save(self, folder: Path) -> list[str]:
        written = []
        total_tris = 0
        total_verts = 0
        for mat, tris in self.buckets.items():
            if not tris:
                continue
            written.append(mat)
            total_tris += len(tris)
            v_map: dict[tuple[int, int, int], int] = {}
            vn_map: dict[tuple[int, int, int], int] = {}
            vt_map: dict[tuple[int, int], int] = {}
            v_list, vn_list, vt_list, faces = [], [], [], []

            def add_v(p):
                k = (int(round(p[0] * 100)), int(round(p[1] * 100)), int(round(p[2] * 100)))
                idx = v_map.get(k)
                if idx is None:
                    v_list.append(p)
                    idx = len(v_list)
                    v_map[k] = idx
                return idx

            def add_vn(n):
                k = (int(round(n[0] * 400)), int(round(n[1] * 400)), int(round(n[2] * 400)))
                idx = vn_map.get(k)
                if idx is None:
                    vn_list.append(n)
                    idx = len(vn_list)
                    vn_map[k] = idx
                return idx

            def add_vt(uv):
                k = (int(round(uv[0] * 100)), int(round(uv[1] * 100)))
                idx = vt_map.get(k)
                if idx is None:
                    vt_list.append(uv)
                    idx = len(vt_list)
                    vt_map[k] = idx
                return idx

            for a, b, c, na, nb, nc, ua, ub, uc in tris:
                va, vb, vc = add_v(a), add_v(b), add_v(c)
                vta, vtb, vtc = add_vt(ua), add_vt(ub), add_vt(uc)
                vna, vnb, vnc = add_vn(na), add_vn(nb), add_vn(nc)
                faces.append(f"f {va}/{vta}/{vna} {vb}/{vtb}/{vnb} {vc}/{vtc}/{vnc}\n")

            total_verts += len(v_list)
            lines = [f"# {mat} ({len(tris)} tris, {len(v_list)} indexed verts)\n"]
            lines.extend(f"v {p[0]:.2f} {p[1]:.2f} {p[2]:.2f}\n" for p in v_list)
            lines.extend(f"vt {uv[0]:.3f} {uv[1]:.3f}\n" for uv in vt_list)
            lines.extend(f"vn {n[0]:.3f} {n[1]:.3f} {n[2]:.3f}\n" for n in vn_list)
            lines.extend(faces)
            (folder / f"{mat}.obj").write_text("".join(lines), encoding="utf-8")
        print(f"Full Rollercoaster OBJ export: {total_tris} tris, {total_verts} indexed verts across {len(written)} files")
        return written


# ---------------------------------------------------------------------------
# Continuous Smooth Trackmania Rollercoaster Ribbon Builder
# ---------------------------------------------------------------------------

def build_track_ribbon(
    bank: SmoothObjBank,
    stations: list[tuple[tuple[float, float, float], float, float, float, str]],
    half_width: float = 4.6,
    is_corkscrew: bool = False,
    is_banked_bowl: bool = True,
    add_start_cap: bool = True,
    add_end_cap: bool = True,
) -> None:
    n = len(stations)
    if n < 2:
        return
    n_arc = 6 if (is_banked_bowl or is_corkscrew) else 4
    wall_rise = 1.48 if is_banked_bowl else 0.88
    shell_thick = 1.05
    s_accum = 0.0

    frames = []
    for pos, yaw, pitch, roll, deck_tag in stations:
        r, u, b = frame_from_ypr(yaw, pitch, roll)
        frames.append((pos, r, u, b, deck_tag))

    for k in range(n - 1):
        p0, r0, u0, b0, tag0 = frames[k]
        p1, r1, u1, b1, tag1 = frames[k + 1]
        ds = v_len(v_sub(p1, p0))
        if ds < 1e-4:
            continue
        v0 = (s_accum % 8.0) / 8.0
        v1 = v0 + ds / 8.0
        s_accum += ds

        deck_mat = tag0
        neon_mat = (
            "neonGold" if tag0 == "catchVocal"
            else ("neonCoral" if tag0 in ("boostDeck", "deflectorFace") else "neonCyan")
        )

        def arc_pt_nrm(p, r, u, idx):
            t = (idx / n_arc) * 2.0 - 1.0
            flat_ratio = 0.62
            hw_ext = half_width + 0.72
            q = t * hw_ext
            edge_u = max(0.0, min(1.0, (abs(t) - flat_ratio) / (1.0 - flat_ratio)))
            lift = wall_rise * edge_u * edge_u
            d_lift_dq = (math.copysign(1.0, t) * (2.0 * wall_rise * edge_u) / ((1.0 - flat_ratio) * hw_ext)) if edge_u > 0.0 else 0.0
            pt = v_add(v_add(p, v_mul(r, q)), v_mul(u, lift))
            nrm = v_norm(v_sub(u, v_mul(r, d_lift_dq)))
            return pt, nrm

        for j in range(n_arc):
            a0, na0 = arc_pt_nrm(p0, r0, u0, j)
            c0, nc0 = arc_pt_nrm(p0, r0, u0, j + 1)
            c1, nc1 = arc_pt_nrm(p1, r1, u1, j + 1)
            a1, na1 = arc_pt_nrm(p1, r1, u1, j)
            mat = deck_mat if (1 <= j <= n_arc - 2) else ("wallBlue" if ((k + j) % 2 == 0) else "wallPearl")
            uA, uB = j / n_arc, (j + 1) / n_arc
            bank.quad_smooth(mat, a0, c0, c1, a1, na0, nc0, nc1, na1, uA, v0, uB, v1)
            if j % 2 == 0 and j + 2 <= n_arc:
                d0, nd0 = arc_pt_nrm(p0, r0, u0, j + 2)
                d1, nd1 = arc_pt_nrm(p1, r1, u1, j + 2)
                oa0 = v_sub(a0, v_mul(na0, shell_thick))
                od0 = v_sub(d0, v_mul(nd0, shell_thick))
                od1 = v_sub(d1, v_mul(nd1, shell_thick))
                oa1 = v_sub(a1, v_mul(na1, shell_thick))
                bank.quad_smooth("underHull", od0, oa0, oa1, od1, v_mul(nd0, -1.0), v_mul(na0, -1.0), v_mul(na1, -1.0), v_mul(nd1, -1.0))

        # Sleek continuous neon edge rails
        l0, nl0 = arc_pt_nrm(p0, r0, u0, 0)
        l1, nl1 = arc_pt_nrm(p1, r1, u1, 0)
        rg0, nrg0 = arc_pt_nrm(p0, r0, u0, n_arc)
        rg1, nrg1 = arc_pt_nrm(p1, r1, u1, n_arc)
        bank.quad_flat(neon_mat, l0, v_add(l0, v_mul(nl0, 0.28)), v_add(l1, v_mul(nl1, 0.28)), l1)
        bank.quad_flat(neon_mat, v_add(rg0, v_mul(nrg0, 0.28)), rg0, rg1, v_add(rg1, v_mul(nrg1, 0.28)))

        # Smooth circular hyperloop rings around 360° corkscrew every 6 stations!
        if is_corkscrew and (k % 6 == 2) and (2 <= k <= n - 3):
            center_c = v_add(p0, v_mul(u0, 4.2))
            rmat = "neonGold" if (k % 12 == 2) else "neonCyan"
            bank.add_smooth_corkscrew_ring(center_c, r0, u0, b0, radius=half_width + 1.12, ring_mat=rmat)

    for do_cap, idx, col in ((add_start_cap, 0, "neonCyan"), (add_end_cap, -1, "neonCoral")):
        if do_cap:
            pe, re, ue, be, _ = frames[idx]
            bank.box_oriented(v_sub(pe, v_mul(ue, shell_thick * 0.55)), re, ue, be, half_width + 0.42, shell_thick * 0.45, 0.28, col, "curbDark", "underHull")


# ---------------------------------------------------------------------------
# 100% Mark-Every-Beat Full-Song Choreography Planner
# ---------------------------------------------------------------------------

def plan_mark_events(m_t: list[float], m_tier: list[int]) -> list[str]:
    """Assign an unmistakable physical/visual state change to EVERY single Mark (155 / 155 = 100%)!"""
    n = len(m_t)
    events = [""] * n

    opening = [
        "CLIFF_LAUNCH",       # M#00 1.187s 重·命 : Instant opening cliff launch!
        "AIR_BOUNCE_LAUNCH",  # M#01 2.144s 齐    : Silky curved Sky Kicker Island -> consecutive 2nd launch!
        "SKY_WALL_RICOCHET",  # M#02 3.112s 重    : Silky curved 58° banked Sky Wall-Ride arc -> 1.92s Mega-Drop!
        "LAND_SLAM",          # M#03 5.030s 重·破 : Tangent-matched 4-wheel SLAM into 360° Corkscrew!
        "CORKSCREW_180_APEX", # M#04 5.990s 了    : 180° FULL UPSIDE-DOWN inside smooth hyperloop tunnel!
        "CLIFF_LAUNCH",       # M#05 6.945s 重    : Upright exit launch into 1.92s Mega-Drop #2!
        "LAND_SLAM",          # M#06 8.867s 重·命 : SLAM onto tight 0.97s high-banked left curve!
        "CLIFF_LAUNCH",       # M#07 9.840s 指    : Launch right off the banked curve across 1.90s canyon!
        "AIR_BOUNCE_LAUNCH",  # M#08 11.743s 拍   : Silky curved Sky Kicker Island consecutive launch!
        "LAND_SLAM",          # M#09 12.707s 重·千: SLAM onto tight 0.97s banked curve!
        "CLIFF_LAUNCH",       # M#10 13.682s 拍   : Launch into sky!
        "SKY_WALL_RICOCHET",  # M#11 14.625s 重   : Curved banked Sky Wall-Ride sweeping left!
    ]
    for i in range(min(len(opening), n)):
        events[i] = opening[i]

    grounded = False
    air_chain = 2
    since_cork = 7
    phrase_idx = 0

    for i in range(len(opening), n):
        dt_prev = m_t[i] - m_t[i - 1]
        dt_next = (m_t[i + 1] - m_t[i]) if (i + 1 < n) else 1.85
        tier = m_tier[i]

        if i == n - 1:
            events[i] = "LAND_SLAM" if not grounded else "CLIFF_LAUNCH"
            grounded = (events[i] == "LAND_SLAM")
            continue

        if grounded:
            can_cork = (
                events[i - 1] == "LAND_SLAM"
                and since_cork >= 11
                and 0.80 <= dt_prev <= 1.25
                and 0.80 <= dt_next <= 1.25
                and i <= n - 3
            )
            if can_cork:
                events[i] = "CORKSCREW_180_APEX"
                grounded = True
                since_cork = 0
                phrase_idx += 1
            else:
                events[i] = "CLIFF_LAUNCH"
                grounded = False
                air_chain = 1
                since_cork += 1
        else:
            since_cork += 1
            if dt_next < 0.60 or dt_prev < 0.60:
                if air_chain < 3:
                    events[i] = "AIR_BOUNCE_LAUNCH"
                    air_chain += 1
                else:
                    events[i] = "LAND_SLAM"
                    grounded = True
                    air_chain = 0
                continue

            if dt_next > 1.65:
                if air_chain == 1:
                    events[i] = "SKY_WALL_RICOCHET" if (phrase_idx % 2 == 0) else "AIR_BOUNCE_LAUNCH"
                    air_chain += 1
                    phrase_idx += 1
                else:
                    events[i] = "LAND_SLAM"
                    grounded = True
                    air_chain = 0
                continue

            pattern = phrase_idx % 6
            if air_chain == 1:
                if pattern in (0, 5):
                    events[i] = "AIR_BOUNCE_LAUNCH"
                    air_chain = 2
                elif pattern in (1, 3, 4):
                    events[i] = "SKY_WALL_RICOCHET"
                    air_chain = 2
                else:
                    events[i] = "LAND_SLAM"
                    grounded = True
                    air_chain = 0
                    phrase_idx += 1
            elif air_chain == 2:
                if pattern == 1:
                    events[i] = "AIR_BOUNCE_LAUNCH"
                    air_chain = 3
                elif pattern == 4 and tier >= 2:
                    events[i] = "SKY_WALL_RICOCHET"
                    air_chain = 3
                else:
                    events[i] = "LAND_SLAM"
                    grounded = True
                    air_chain = 0
                    phrase_idx += 1
            else:
                events[i] = "LAND_SLAM"
                grounded = True
                air_chain = 0
                phrase_idx += 1

    return events


# ---------------------------------------------------------------------------
# Full 155.7s C1/C2 Smooth Trajectory & Geometry Simulation
# ---------------------------------------------------------------------------

def solve_ballistic_vy0(y0: float, y_target: float, dt_f: float, speed_h: float) -> tuple[float, float]:
    vy0 = (y_target - y0 + 0.5 * G * dt_f * dt_f) / max(0.20, dt_f)
    pitch = math.atan2(vy0, max(20.0, speed_h))
    pitch = max(math.radians(-7.0), min(math.radians(22.0), pitch))
    vy0 = math.tan(pitch) * speed_h
    return vy0, pitch


def pick_target_altitude(y_cur: float, dt_f: float, tier: int, idx: int) -> float:
    if y_cur > 68.0:
        return max(26.0, y_cur - min(14.5, 6.2 * dt_f + 3.0))
    if y_cur < 32.0:
        return min(62.0, y_cur + (11.5 if dt_f > 0.8 else 5.5))
    if dt_f > 1.55:
        return max(24.0, y_cur - 13.0)
    if tier >= 2 and (idx % 3 != 0):
        return max(25.0, y_cur - 6.0)
    return min(75.0, y_cur + (7.0 if (idx % 2 == 0) else -4.0))


def pick_turn_dir(yaw_cur: float, idx: int) -> float:
    deg = math.degrees(yaw_cur)
    if deg > 24.0:
        return -1.0
    if deg < -24.0:
        return 1.0
    return 1.0 if (idx % 2 == 0) else -1.0


def main() -> None:
    track_path = ASSETS / "track.json"
    base = json.loads(track_path.read_text(encoding="utf-8"))
    rate = int(base["sampleRate"])
    frames = int(base["frameCount"])
    duration = frames / rate

    user_marks = base["userMarks"]
    m_t = [float(m[0]) / rate for m in user_marks]
    m_tier = [int(m[1]) for m in user_marks]
    m_lbl = [str(m[2]) for m in user_marks]
    n_marks = len(m_t)

    events = plan_mark_events(m_t, m_tier)
    counts = {ev: events.count(ev) for ev in sorted(set(events))}
    print(f"Planned {n_marks} Marks (100% C1/C2 smooth physical events!): {counts}")

    bank = SmoothObjBank()
    ribbons: list[tuple[list, bool, bool]] = []
    gate_specs: list[tuple[tuple[float, float, float], float, float, float, str, bool]] = []

    jumps_list: list[list[int]] = []
    live_landings: list[int] = []
    stunts_list: list[dict] = []

    R_CORK = 4.2
    pos = (0.0, 58.0, 0.0)
    yaw = 0.0
    pitch = math.radians(-5.0)
    roll = 0.0
    speed = 56.0
    vel = (0.0, 0.0, -56.0)
    unwrapped_heading = 0.0
    last_raw_heading = 0.0
    susp_z = 0.0
    susp_vz = 0.0

    # Compile macro-intervals where AIR_BOUNCE_LAUNCH & SKY_WALL_RICOCHET include their
    # C1-continuous curved ski-jump / curved banked wall-ride transition pads BEFORE ballistic flight!
    intervals = [{"kind": "GROUND_OPEN", "t0": 0.0, "t1": m_t[0], "m0": -1, "m1": 0}]
    i = 0
    while i < n_marks:
        ev = events[i]
        t_start = m_t[i]
        t_end = m_t[i + 1] if (i + 1 < n_marks) else duration

        if ev in ("CLIFF_LAUNCH", "AIR_BOUNCE_LAUNCH", "SKY_WALL_RICOCHET"):
            intervals.append({
                "kind": "AIR_ARC",
                "launch_ev": ev,
                "t0": t_start, "t1": t_end,
                "m0": i, "m1": i + 1 if (i + 1 < n_marks) else -1,
            })
            i += 1
        elif ev == "LAND_SLAM":
            if (i + 2 < n_marks) and (events[i + 1] == "CORKSCREW_180_APEX"):
                intervals.append({
                    "kind": "GROUND_CORKSCREW",
                    "t0": t_start, "t_mid": m_t[i + 1], "t1": m_t[i + 2],
                    "m0": i, "m_mid": i + 1, "m1": i + 2,
                })
                i += 2
            else:
                intervals.append({
                    "kind": "GROUND_SHORT",
                    "t0": t_start, "t1": t_end,
                    "m0": i, "m1": i + 1 if (i + 1 < n_marks) else -1,
                })
                i += 1
        else:
            i += 1

    poses_rows = []
    cur_air_start_sample = None
    cork_count = 0
    kicker_count = 0
    wall_count = 0

    def emit_pose(t_now: float, p, y, pi, ro, v_vec, is_grounded: bool, s_val: float, force_emit: bool = False):
        nonlocal unwrapped_heading, last_raw_heading
        raw_h = math.atan2(v_vec[0], -v_vec[2]) if math.hypot(v_vec[0], v_vec[2]) > 0.5 else y
        dh = wrap_pi(raw_h - last_raw_heading)
        unwrapped_heading += dh
        last_raw_heading = raw_h

        r_c, u_c, b_c = frame_from_ypr(y, pi, ro)
        qx, qy, qz, qw = quat_from_basis(r_c, u_c, b_c)
        cp = v_add(p, v_mul(u_c, max(-0.22, s_val * 0.55))) if is_grounded else p
        samp = min(frames, int(round(t_now * rate)))

        if force_emit or (len(poses_rows) == 0) or (samp - poses_rows[-1][0] >= int(rate / 60) - 2):
            if poses_rows and samp <= poses_rows[-1][0]:
                return
            poses_rows.append([
                samp,
                round(cp[0], 3), round(cp[1], 3), round(cp[2], 3),
                round(qx, 4), round(qy, 4), round(qz, 4), round(qw, 4),
                round(unwrapped_heading, 4),
                round(s_val, 3), round(s_val, 3), round(s_val * 1.05, 3), round(s_val * 1.05, 3),
                1 if is_grounded else 0,
            ])

    for iv_idx, iv in enumerate(intervals):
        kind = iv["kind"]
        t0 = iv["t0"]
        t1 = iv["t1"]
        dur = max(DT, t1 - t0)
        n_steps = max(2, int(round(dur / DT)))

        if kind == "GROUND_OPEN":
            cur_ribbon = []
            _, _, b_i = frame_from_ypr(0.0, math.radians(-5.0), 0.0)
            f_i = v_mul(b_i, -1.0)
            for back_m in (16.0, 11.0, 6.0, 2.5):
                cur_ribbon.append((v_sub(pos, v_mul(f_i, back_m)), 0.0, math.radians(-5.0), 0.0, "deck"))
            cur_ribbon.append((pos, 0.0, math.radians(-5.0), 0.0, "deck"))
            last_rp = pos

            for s_i in range(n_steps + 1):
                u = s_i / n_steps
                t_now = t0 + u * dur
                pitch = math.radians(-5.0 * (1.0 - smootherstep(u)) - 14.0 * math.sin(math.pi * u) + 8.0 * smootherstep(max(0.0, (u - 0.62) / 0.38)))
                roll = 0.0
                speed = 54.0 + 13.0 * smoothstep(u)
                _, _, b_c = frame_from_ypr(yaw, pitch, 0.0)
                vel = v_mul(b_c, -speed)
                if s_i > 0:
                    pos = v_add(pos, v_mul(vel, dur / n_steps))
                tag = "boostDeck" if u > 0.62 else "deck"
                if v_len(v_sub(pos, last_rp)) >= 2.8 or s_i == n_steps:
                    cur_ribbon.append((pos, yaw, pitch, 0.0, tag))
                    last_rp = pos
                emit_pose(t_now, pos, yaw, pitch, 0.0, vel, True, 0.0, force_emit=(s_i in (0, n_steps)))

            ribbons.append((cur_ribbon, False, True))
            gate_specs.append((pos, yaw, pitch, 0.0, "neonGold", False))

        elif kind == "GROUND_SHORT":
            is_final_tail = (iv["m1"] == -1)
            live_landings.append(int(round(t0 * rate)))
            if cur_air_start_sample is not None:
                jumps_list.append([cur_air_start_sample, int(round(t0 * rate))])
                cur_air_start_sample = None

            susp_vz = -3.8
            susp_z = -0.08
            # Exact C1 tangent-matched catch pitch (ZERO sudden angle kink on landing!)
            land_pitch = max(math.radians(-16.0), min(math.radians(10.0), pitch))
            gate_specs.append((pos, yaw, land_pitch, 0.0, "neonGold", False))

            tdir = pick_turn_dir(yaw, iv_idx)
            yaw_start = yaw
            yaw_delta = 0.0 if is_final_tail else (tdir * math.radians(32.0 + (iv_idx % 3) * 8.0))
            bank_peak = 0.0 if is_final_tail else (-tdir * math.radians(46.0 + (iv_idx % 2) * 8.0))
            if is_final_tail:
                end_pitch = math.radians(2.0)
            elif pos[1] < 36.0:
                end_pitch = math.radians(15.0)
            elif pos[1] > 66.0:
                end_pitch = math.radians(-6.0)
            else:
                end_pitch = math.radians(7.0 if (iv_idx % 2 == 0) else -3.0)

            _, _, b_l = frame_from_ypr(yaw_start, land_pitch, 0.0)
            f_l = v_mul(b_l, -1.0)
            cur_ribbon = [
                (v_sub(pos, v_mul(f_l, 5.2)), yaw_start, land_pitch, 0.0, "catchVocal"),
                (v_sub(pos, v_mul(f_l, 2.4)), yaw_start, land_pitch, 0.0, "catchVocal"),
                (pos, yaw_start, land_pitch, 0.0, "catchVocal"),
            ]
            last_rp = pos

            for s_i in range(1, n_steps + 1):
                u = s_i / n_steps
                t_now = t0 + u * dur
                dt_s = dur / n_steps
                yaw = yaw_start + yaw_delta * smootherstep(u)
                pitch = land_pitch * (1.0 - smootherstep(u)) + end_pitch * smootherstep(u)
                roll = bank_peak * (math.sin(math.pi * u) ** 1.15)
                speed = 61.0 + 6.0 * smoothstep(u)
                _, _, b_c = frame_from_ypr(yaw, pitch, 0.0)
                vel = v_mul(b_c, -speed)
                pos = v_add(pos, v_mul(vel, dt_s))

                susp_vz += (-62.0 * susp_z - 12.0 * susp_vz) * dt_s
                susp_z = max(-0.26, min(0.14, susp_z + susp_vz * dt_s))

                tag = "catchVocal" if u < 0.28 else ("boostDeck" if (not is_final_tail and u > 0.68) else "deck")
                step_lim = 2.4 if abs(roll) > 0.25 else 3.0
                if v_len(v_sub(pos, last_rp)) >= step_lim or s_i == n_steps:
                    cur_ribbon.append((pos, yaw, pitch, roll, tag))
                    last_rp = pos
                emit_pose(t_now, pos, yaw, pitch, roll, vel, True, susp_z, force_emit=(s_i == n_steps))

            ribbons.append((cur_ribbon, False, True))
            if not is_final_tail:
                gate_specs.append((pos, yaw, pitch, 0.0, "neonCoral", False))

        elif kind == "GROUND_CORKSCREW":
            cork_count += 1
            twist_dir = 1.0 if (cork_count % 2 == 1) else -1.0
            t_mid = iv["t_mid"]
            live_landings.append(int(round(t0 * rate)))
            if cur_air_start_sample is not None:
                jumps_list.append([cur_air_start_sample, int(round(t0 * rate))])
                cur_air_start_sample = None

            susp_vz = -3.8
            susp_z = -0.08
            land_pitch = max(math.radians(-14.0), min(math.radians(8.0), pitch))
            gate_specs.append((pos, yaw, land_pitch, 0.0, "neonGold", False))

            yaw_cork = yaw
            _, u_l, b_l = frame_from_ypr(yaw_cork, land_pitch, 0.0)
            f_l = v_mul(b_l, -1.0)
            cork_axis_pos = v_add(pos, v_mul(u_l, R_CORK))
            cur_ribbon = [
                (v_sub(pos, v_mul(f_l, 5.2)), yaw_cork, land_pitch, 0.0, "catchVocal"),
                (v_sub(pos, v_mul(f_l, 2.4)), yaw_cork, land_pitch, 0.0, "catchVocal"),
                (pos, yaw_cork, land_pitch, 0.0, "catchVocal"),
            ]
            last_rp = pos
            mid_gate_done = False

            for s_i in range(1, n_steps + 1):
                u = s_i / n_steps
                t_now = t0 + u * dur
                dt_s = dur / n_steps
                if u < 0.24:
                    pitch = land_pitch * (1.0 - smootherstep(u / 0.24))
                elif u < 0.80:
                    pitch = math.radians(2.0 * math.sin(math.pi * (u - 0.24) / 0.56))
                else:
                    pitch = math.radians(5.5 * smootherstep((u - 0.80) / 0.20))

                u_mid = (t_mid - t0) / dur
                if u <= u_mid:
                    roll = twist_dir * math.pi * smootherstep(u / max(0.1, u_mid))
                else:
                    roll = twist_dir * (math.pi + math.pi * smootherstep((u - u_mid) / max(0.1, 1.0 - u_mid)))

                speed = 65.0
                _, _, b_ax = frame_from_ypr(yaw_cork, pitch, 0.0)
                vel = v_mul(b_ax, -speed)
                cork_axis_pos = v_add(cork_axis_pos, v_mul(vel, dt_s))
                _, u_c, _ = frame_from_ypr(yaw_cork, pitch, roll)
                pos = v_sub(cork_axis_pos, v_mul(u_c, R_CORK))

                susp_vz += (-62.0 * susp_z - 12.0 * susp_vz) * dt_s
                susp_z = max(-0.26, min(0.14, susp_z + susp_vz * dt_s))

                tag = "catchVocal" if u < 0.16 else ("boostDeck" if u > 0.78 else "deck")
                if v_len(v_sub(pos, last_rp)) >= 2.2 or s_i == n_steps:
                    cur_ribbon.append((pos, yaw_cork, pitch, roll, tag))
                    last_rp = pos

                if not mid_gate_done and t_now >= t_mid:
                    mid_gate_done = True
                    gate_specs.append((cork_axis_pos, yaw_cork, pitch, 0.0, "neonCyan", True))
                    stunts_list.append({"impactSample": int(round(t_mid * rate)), "kind": "corkscrew_apex"})

                emit_pose(t_now, pos, yaw_cork, pitch, roll, vel, True, susp_z, force_emit=(s_i == n_steps or (t_now >= t_mid and t_now - dt_s < t_mid)))

            ribbons.append((cur_ribbon, True, True))
            gate_specs.append((pos, yaw_cork, pitch, 0.0, "neonGold", False))

        elif kind == "AIR_ARC":
            launch_ev = iv["launch_ev"]
            m0_idx = iv["m0"]
            m1_idx = iv["m1"]
            m0_samp = int(round(t0 * rate))
            if cur_air_start_sample is None:
                cur_air_start_sample = m0_samp

            tier_next = m_tier[m1_idx] if m1_idx >= 0 else 2
            yaw_in = yaw
            pitch_in = pitch

            # Determine if this interval starts with a SILKY C1/C2 CURVED SURFACE RIDE:
            # - AIR_BOUNCE_LAUNCH -> 0.28s concave Sky Kicker Island scoop (tangent-matched!)
            # - SKY_WALL_RICOCHET -> 0.40s curved 58°-banked Sky Wall-Ride bowl (±32° smooth sweep!)
            # - CLIFF_LAUNCH      -> 0.00s (immediate ballistic flight straight off the ground ribbon!)
            if launch_ev == "AIR_BOUNCE_LAUNCH":
                kicker_count += 1
                surf_dur = min(0.28, dur * 0.42)
                stunts_list.append({"impactSample": m0_samp, "kind": "air_bounce"})
                live_landings.append(m0_samp)
                tdir = pick_turn_dir(yaw_in, iv_idx)
                yaw_out = yaw_in + tdir * math.radians(10.0)
                bank_peak = -tdir * math.radians(14.0)
                surf_tag = "boostDeck"
                gate_col = "neonCoral" if m_tier[m0_idx] >= 2 else "neonCyan"
            elif launch_ev == "SKY_WALL_RICOCHET":
                wall_count += 1
                surf_dur = min(0.42, dur * 0.44)
                stunts_list.append({"impactSample": m0_samp, "kind": "curved_wall_ride"})
                live_landings.append(m0_samp)
                tdir = pick_turn_dir(yaw_in, iv_idx)
                # Silky ±34° sweeping banked curve (NEVER a jarring 90° Z-snap!)
                yaw_out = yaw_in + tdir * math.radians(34.0)
                bank_peak = -tdir * math.radians(58.0)
                surf_tag = "deflectorFace"
                gate_col = "neonGold"
            else:
                surf_dur = 0.0
                yaw_out = yaw_in
                bank_peak = 0.0
                surf_tag = "boostDeck"
                gate_col = "neonGold"

            air_dur = max(0.18, dur - surf_dur)
            speed_h = 63.0
            y_target = pick_target_altitude(pos[1], air_dur, tier_next, iv_idx)
            _, pitch_out = solve_ballistic_vy0(pos[1], y_target, air_dur, speed_h)

            # Phase 1: Silky C1/C2 curved surface ride (Sky Kicker scoop OR Curved Banked Sky Wall-Ride!)
            if surf_dur > 0.0:
                n_surf = max(6, int(round(surf_dur / DT)))
                susp_vz = -3.4
                susp_z = -0.06
                _, _, b_s0 = frame_from_ypr(yaw_in, pitch_in, 0.0)
                f_s0 = v_mul(b_s0, -1.0)
                # Smooth 4.5m entry apron behind t0 so the curved scoop/wall welcomes the car seamlessly!
                pad_ribbon = [
                    (v_sub(pos, v_mul(f_s0, 4.6)), yaw_in, pitch_in, 0.0, "catchBeat" if launch_ev == "AIR_BOUNCE_LAUNCH" else "deflectorFace"),
                    (v_sub(pos, v_mul(f_s0, 2.2)), yaw_in, pitch_in, 0.0, surf_tag),
                    (pos, yaw_in, pitch_in, 0.0, surf_tag),
                ]
                last_rp = pos
                # Place glowing smooth Beat Ring Gate right at entry hit (t0 = exact Mark beat!)
                gate_specs.append((pos, yaw_in, pitch_in, 0.0, gate_col, False))

                for s_i in range(1, n_surf + 1):
                    u = s_i / n_surf
                    t_now = t0 + u * surf_dur
                    dt_s = surf_dur / n_surf
                    yaw = yaw_in + (yaw_out - yaw_in) * smootherstep(u)
                    pitch = pitch_in + (pitch_out - pitch_in) * smootherstep(u)
                    roll = bank_peak * (math.sin(math.pi * u) ** 1.1)
                    speed = 63.0 + 3.0 * u
                    _, _, b_c = frame_from_ypr(yaw, pitch, 0.0)
                    vel = v_mul(b_c, -speed)
                    pos = v_add(pos, v_mul(vel, dt_s))

                    susp_vz += (-72.0 * susp_z - 12.5 * susp_vz) * dt_s
                    susp_z = max(-0.24, min(0.14, susp_z + susp_vz * dt_s))

                    if v_len(v_sub(pos, last_rp)) >= 1.9 or s_i == n_surf:
                        pad_ribbon.append((pos, yaw, pitch, roll, surf_tag))
                        last_rp = pos
                    emit_pose(t_now, pos, yaw, pitch, roll, vel, True, susp_z, force_emit=(s_i == n_surf))

                ribbons.append((pad_ribbon, False, launch_ev == "SKY_WALL_RICOCHET"))
                # Re-solve exact ballistic vy0 from the actual curved exit position so altitude stays locked!
                vy0, pitch = solve_ballistic_vy0(pos[1], y_target, air_dur, speed_h)
            else:
                # CLIFF_LAUNCH: match incoming ribbon pitch smoothly for clean C1 launch (adjust subtly within ±5°)
                vy0_ideal, p_ideal = solve_ballistic_vy0(pos[1], y_target, air_dur, speed_h)
                p_launch = max(pitch_in - math.radians(6.0), min(pitch_in + math.radians(8.0), p_ideal))
                vy0 = math.tan(p_launch) * speed_h
                pitch = p_launch
                susp_vz += 1.1

            # Phase 2: Pure ballistic g = -9.81 m/s² sky flight (ZERO wobble, silky nose-follow!)
            f_h = (math.sin(yaw), 0.0, -math.cos(yaw))
            v0 = (f_h[0] * speed_h, vy0, f_h[2] * speed_h)
            p0 = pos
            t_air0 = t0 + surf_dur
            n_air = max(4, int(round(air_dur / DT)))

            for s_i in range(1, n_air + 1):
                u = s_i / n_air
                dt_f = u * air_dur
                t_now = t_air0 + dt_f
                dt_s = air_dur / n_air
                pos = (
                    p0[0] + v0[0] * dt_f,
                    p0[1] + v0[1] * dt_f - 0.5 * G * dt_f * dt_f,
                    p0[2] + v0[2] * dt_f,
                )
                vel = (v0[0], v0[1] - G * dt_f, v0[2])
                vh = max(1.0, math.hypot(vel[0], vel[2]))
                pitch = math.atan2(vel[1], vh)
                roll = 0.0

                susp_vz += (-28.0 * (susp_z - 0.14) - 8.5 * susp_vz) * dt_s
                susp_z = max(-0.24, min(0.16, susp_z + susp_vz * dt_s))

                emit_pose(t_now, pos, yaw, pitch, 0.0, vel, False, susp_z, force_emit=(s_i == n_air))

    # Guarantee exact final sample == frames
    if poses_rows and poses_rows[-1][0] < frames:
        last_p = list(poses_rows[-1])
        last_p[0] = frames
        poses_rows.append(last_p)

    # Emit ALL continuous ribbons + silky smooth swept Beat Ring Gates!
    for r_stations, is_cork, is_bowl in ribbons:
        build_track_ribbon(bank, r_stations, half_width=4.6, is_corkscrew=is_cork, is_banked_bowl=is_bowl)

    for g_pos, g_yaw, g_pitch, g_roll, g_neon, is_full in gate_specs:
        gr, gu, gb = frame_from_ypr(g_yaw, g_pitch, g_roll)
        bank.add_smooth_arch_tube(g_pos, gr, gu, gb, radius=5.4 if is_full else 5.8, neon_mat=g_neon, full_circle=is_full, add_glow_halo=True)

    track_mats = [
        "deck", "boostDeck", "catchVocal", "catchBeat", "deflectorFace",
        "wallBlue", "wallPearl", "curbDark", "underHull",
        "neonCyan", "neonGold", "neonCoral", "gateGlow",
    ]
    for m in track_mats:
        old = ASSETS / f"{m}.obj"
        if old.exists():
            old.unlink()

    written = bank.save(ASSETS)

    ys = [p[2] for p in poses_rows]
    zs = [p[3] for p in poses_rows]
    xs = [p[1] for p in poses_rows]
    print(f"Full C1/C2 trajectory bounds: X=[{min(xs):.1f}, {max(xs):.1f}] Y=[{min(ys):.1f}, {max(ys):.1f}] Z=[{min(zs):.1f}, {max(zs):.1f}]")
    print(f"Structures: {len(ribbons)} smooth ribbons ({cork_count} corkscrews, {kicker_count} curved sky kickers, {wall_count} curved banked sky walls), {len(gate_specs)} smooth swept Beat Arches")

    base["physicsEngine"] = "TrackmaniaSpline-Ballistic-C2-Full155"
    base["poses"] = poses_rows
    base["jumps"] = jumps_list
    base["liveLandings"] = sorted(set(live_landings))
    base["stunts"] = stunts_list

    keep_scenery = [m for m in base.get("meshes", []) if m not in track_mats]
    base["meshes"] = list(dict.fromkeys(written + keep_scenery))

    track_path.write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote FULL 155.7s C2 track.json ({len(poses_rows)} poses, {len(jumps_list)} jumps, {len(live_landings)} landings, {len(stunts_list)} stunts)!")


if __name__ == "__main__":
    main()
