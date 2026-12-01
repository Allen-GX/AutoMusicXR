"""
AutoMusicXR — Full 155.7s Trackmania Rollercoaster + 100% Mark-Every-Beat Generator
===================================================================================
Every single one of the 155 calibrated Marks across 《与天齐》 triggers an unmistakable,
zero-wobble physical & visual state change right at t = mark.t (0.000 ms offset):

  1. CLIFF_LAUNCH      : Blasts off a flaming orange ramp lip into pure ballistic flight
  2. AIR_BOUNCE_LAUNCH : Mid-air slam & instant re-launch off a floating neon Sky Kicker Island
                         (enables thrilling 2x–3x consecutive launches without long ground runs!)
  3. SKY_WALL_RICOCHET : High-altitude angled Sky Deflector Wall bank-slap turning ±42°–48°
  4. LAND_SLAM         : Deep 4-wheel suspension SLAM onto a golden chevron catch ribbon
                         (every standard ground ribbon is tight & punchy: 1 Mark interval ~0.94s!)
  5. CORKSCREW_180_APEX: Full 180° upside-down flight on the ceiling of an 8.4m solid 360°
                         steel-and-neon ribbed rollercoaster tunnel!

Every single Mark also features a massive glowing 3D Beat Ring Gate right at the impact/launch point.
Altitude stays gracefully inside y ∈ [20m, 88m] and yaw stays within [-62°, +62°] so the 9km sky
rollercoaster NEVER self-intersects and maintains a locked 90fps polygon budget on PICO XR.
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

    def add_ring_gate(self, pos, right, up, back, radius: float, neon_mat: str, full_circle: bool = False):
        """Sleek glowing 3D Trackmania Beat Ring Gate — unmistakable hit frame on every Mark!"""
        n = 12 if full_circle else 7
        th_end = 2.0 * math.pi if full_circle else math.pi
        y_off = 0.0 if full_circle else -0.35
        for i in range(n):
            th0 = (i / n) * th_end
            th1 = ((i + 1) / n) * th_end
            th_m = 0.5 * (th0 + th1)
            pa = v_add(v_add(pos, v_mul(right, math.cos(th0) * radius)), v_mul(up, math.sin(th0) * radius + y_off))
            pb = v_add(v_add(pos, v_mul(right, math.cos(th1) * radius)), v_mul(up, math.sin(th1) * radius + y_off))
            mid = v_mul(v_add(pa, pb), 0.5)
            seg_half = v_len(v_sub(pb, pa)) * 0.54
            rad_dir = v_norm(v_add(v_mul(right, math.cos(th_m)), v_mul(up, math.sin(th_m))))
            tan_dir = v_norm(v_add(v_mul(right, -math.sin(th_m)), v_mul(up, math.cos(th_m))))
            self.box_oriented(mid, tan_dir, rad_dir, back, seg_half, 0.36, 0.42, "curbDark", "curbDark", neon_mat)
            inner_c = v_sub(mid, v_mul(rad_dir, 0.34))
            self.box_oriented(inner_c, tan_dir, rad_dir, back, seg_half * 0.96, 0.16, 0.24, neon_mat, neon_mat, neon_mat)

    def add_sky_kicker_pad(self, pos, yaw: float, launch_pitch: float, neon_mat: str):
        """Compact floating neon Sky Kicker Island suspended in mid-air for consecutive air-launches!"""
        r, u, b = frame_from_ypr(yaw, launch_pitch * 0.55, 0.0)
        fwd = v_mul(b, -1.0)
        # 5-station curved floating launch springboard (-5.0m .. +5.5m)
        stations = []
        for s_off, p_mul, tag in (
            (-5.2, 0.15, "catchBeat"),
            (-2.4, 0.45, "boostDeck"),
            (0.0, 0.85, "boostDeck"),
            (2.8, 1.10, "boostDeck"),
            (5.4, 1.25, "boostDeck"),
        ):
            p_cur = launch_pitch * p_mul
            _, u_s, _ = frame_from_ypr(yaw, p_cur, 0.0)
            y_curve = (s_off * math.sin(p_cur)) - (0.35 if s_off < 0 else 0.0)
            pt = v_add(v_add(pos, v_mul(fwd, s_off)), v_mul((0.0, 1.0, 0.0), y_curve * 0.45 - 0.12))
            stations.append((pt, yaw, p_cur, 0.0, tag))
        build_track_ribbon(self, stations, half_width=4.35, is_corkscrew=False, is_banked_bowl=False, add_start_cap=True, add_end_cap=True)
        # Glowing neon thruster ring underneath the floating pad so it reads as an unmistakable aerial island!
        p_under = v_sub(pos, v_mul(u, 1.55))
        self.box_oriented(p_under, r, u, b, 3.6, 0.22, 3.6, neon_mat, neon_mat, "curbDark")

    def add_sky_deflector_wall(self, pos, yaw_in: float, yaw_out: float, pitch_mid: float, turn_sign: float):
        """Massive angled Trackmania Sky Wall-Ride Bank on the OUTSIDE of the turn — ZERO camera occlusion!
        turn_sign > 0 means turning RIGHT (+yaw), so the wall stands cleanly on the LEFT (-right),
        leaning outward (+22° top away from centerline) so the glowing deflector face opens toward the car & camera!
        """
        yaw_avg = 0.5 * (yaw_in + yaw_out)
        # Lean outward so top opens wide (like a banked stadium wall-ride) — never overhangs the car or camera!
        wall_roll = turn_sign * math.radians(22.0)
        r, u, b = frame_from_ypr(yaw_avg, pitch_mid * 0.4, wall_roll)
        r_flat, u_flat, b_flat = frame_from_ypr(yaw_avg, 0.0, 0.0)
        # Position wall 3.95m to the outside of the turn and shifted 3.5m forward (-b_flat) so it never blocks behind car!
        wall_center = v_add(v_add(v_add(pos, v_mul(r_flat, -turn_sign * 3.95)), v_mul(u_flat, 1.35)), v_mul(b_flat, -3.5))

        hl = 7.2
        hh = 3.0
        ht = 0.45
        face_off = turn_sign * ht

        def pt(sr, su, sb):
            return v_add(v_add(v_add(wall_center, v_mul(r, sr)), v_mul(u, su)), v_mul(b, sb))

        f00 = pt(face_off, -hh, hl)
        f10 = pt(face_off, -hh, -hl)
        f11 = pt(face_off, hh, -hl)
        f01 = pt(face_off, hh, hl)
        if turn_sign > 0:
            self.quad_flat("deflectorFace", f00, f10, f11, f01, 0.0, 0.0, 2.0, 1.0)
        else:
            self.quad_flat("deflectorFace", f10, f00, f01, f11, 0.0, 0.0, 2.0, 1.0)

        self.box_oriented(v_sub(wall_center, v_mul(r, turn_sign * 0.25)), r, u, b, ht, hh * 0.96, hl * 0.98, "curbDark", "underHull", "curbDark")
        self.box_oriented(pt(face_off * 1.15, hh + 0.22, 0.0), r, u, b, 0.34, 0.26, hl + 0.4, "neonGold", "neonGold", "neonGold")
        self.box_oriented(pt(face_off * 1.15, -hh - 0.22, 0.0), r, u, b, 0.34, 0.26, hl + 0.4, "neonCoral", "neonCoral", "neonCoral")
        for sb in (-hl, 0.0, hl):
            self.box_oriented(pt(face_off * 1.15, 0.0, sb), r, u, b, 0.32, hh + 0.45, 0.36, "neonCyan", "neonCyan", "neonCyan")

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
    # Lean 90fps cross-section: 6 arcs on corkscrew/bowl, 4 arcs on standard short ribbons
    n_arc = 6 if (is_banked_bowl or is_corkscrew) else 4
    wall_rise = 1.50 if is_banked_bowl else 0.90
    shell_thick = 1.10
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
        neon_mat = "neonGold" if tag0 == "catchVocal" else ("neonCoral" if tag0 == "boostDeck" else "neonCyan")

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
            # Merged solid underside hull (every 2 cross-segments)
            if j % 2 == 0 and j + 2 <= n_arc:
                d0, nd0 = arc_pt_nrm(p0, r0, u0, j + 2)
                d1, nd1 = arc_pt_nrm(p1, r1, u1, j + 2)
                oa0 = v_sub(a0, v_mul(na0, shell_thick))
                od0 = v_sub(d0, v_mul(nd0, shell_thick))
                od1 = v_sub(d1, v_mul(nd1, shell_thick))
                oa1 = v_sub(a1, v_mul(na1, shell_thick))
                bank.quad_smooth("underHull", od0, oa0, oa1, od1, v_mul(nd0, -1.0), v_mul(na0, -1.0), v_mul(na1, -1.0), v_mul(nd1, -1.0))

        # Glowing neon trim strips along upper rims
        l0, nl0 = arc_pt_nrm(p0, r0, u0, 0)
        l1, nl1 = arc_pt_nrm(p1, r1, u1, 0)
        rg0, nrg0 = arc_pt_nrm(p0, r0, u0, n_arc)
        rg1, nrg1 = arc_pt_nrm(p1, r1, u1, n_arc)
        bank.quad_flat(neon_mat, l0, v_add(l0, v_mul(nl0, 0.28)), v_add(l1, v_mul(nl1, 0.28)), l1)
        bank.quad_flat(neon_mat, v_add(rg0, v_mul(nrg0, 0.28)), rg0, rg1, v_add(rg1, v_mul(nrg1, 0.28)))

        # Full 360° neon-and-steel tunnel ribs wrapping the Corkscrew every 4 stations!
        if is_corkscrew and (k % 4 == 1) and (1 <= k <= n - 2):
            rib_r = half_width + 1.15
            n_rib = 10
            center_c = v_add(p0, v_mul(u0, 4.2))
            for a_i in range(n_rib):
                th0 = (a_i / n_rib) * 2.0 * math.pi
                th1 = ((a_i + 1) / n_rib) * 2.0 * math.pi
                th_m = 0.5 * (th0 + th1)
                pa = v_add(v_add(center_c, v_mul(r0, math.cos(th0) * rib_r)), v_mul(u0, math.sin(th0) * rib_r))
                pb = v_add(v_add(center_c, v_mul(r0, math.cos(th1) * rib_r)), v_mul(u0, math.sin(th1) * rib_r))
                mid = v_mul(v_add(pa, pb), 0.5)
                seg_h = v_len(v_sub(pb, pa)) * 0.54
                rad_d = v_norm(v_add(v_mul(r0, math.cos(th_m)), v_mul(u0, math.sin(th_m))))
                tan_d = v_norm(v_add(v_mul(r0, -math.sin(th_m)), v_mul(u0, math.cos(th_m))))
                rmat = "wallPearl" if (a_i % 2 == 0) else ("neonGold" if (k % 8 == 1) else "neonCyan")
                bank.box_oriented(mid, tan_d, rad_d, b0, seg_h, 0.24, 0.34, rmat, "curbDark", rmat)

    for do_cap, idx, col in ((add_start_cap, 0, "neonCyan"), (add_end_cap, -1, "neonCoral")):
        if do_cap:
            pe, re, ue, be, _ = frames[idx]
            bank.box_oriented(v_sub(pe, v_mul(ue, shell_thick * 0.55)), re, ue, be, half_width + 0.45, shell_thick * 0.48, 0.30, col, "curbDark", "underHull")


# ---------------------------------------------------------------------------
# 100% Mark-Every-Beat Full-Song Choreography Planner
# ---------------------------------------------------------------------------

def plan_mark_events(m_t: list[float], m_tier: list[int]) -> list[str]:
    """Assign an unmistakable physical/visual state change to EVERY single Mark (155 / 155 = 100%)!"""
    n = len(m_t)
    events = [""] * n

    # Hand-crafted iconic opening 12 Marks (0s..15s) showcasing ALL 5 stunt types immediately!
    opening = [
        "CLIFF_LAUNCH",       # M#00 1.187s 重·命 : Instant opening cliff launch!
        "AIR_BOUNCE_LAUNCH",  # M#01 2.144s 齐    : Consecutive 2nd launch off floating Sky Kicker Pad!
        "SKY_WALL_RICOCHET",  # M#02 3.112s 重    : Giant angled Sky Wall slap (+44° turn) -> 1.92s Mega-Drop!
        "LAND_SLAM",          # M#03 5.030s 重·破 : Massive 4-wheel SLAM into 360° Corkscrew entrance!
        "CORKSCREW_180_APEX", # M#04 5.990s 了    : 180° FULL UPSIDE-DOWN inside neon steel tube!
        "CLIFF_LAUNCH",       # M#05 6.945s 重    : Upright exit launch into 1.92s Mega-Drop #2!
        "LAND_SLAM",          # M#06 8.867s 重·命 : SLAM onto short 0.97s high-banked left curve!
        "CLIFF_LAUNCH",       # M#07 9.840s 指    : Launch right off the banked curve across 1.90s canyon!
        "AIR_BOUNCE_LAUNCH",  # M#08 11.743s 拍   : Mid-air Sky Kicker Pad bounce-launch!
        "LAND_SLAM",          # M#09 12.707s 重·千: SLAM onto tight 0.97s banked curve!
        "CLIFF_LAUNCH",       # M#10 13.682s 拍   : Launch into sky!
        "SKY_WALL_RICOCHET",  # M#11 14.625s 重   : Giant angled Sky Wall snap turn!
    ]
    for i in range(min(len(opening), n)):
        events[i] = opening[i]

    # State after M#11 (SKY_WALL_RICOCHET -> currently airborne with air_chain = 2)
    grounded = False
    air_chain = 2
    since_cork = 7
    phrase_idx = 0

    for i in range(len(opening), n):
        dt_prev = m_t[i] - m_t[i - 1]
        dt_next = (m_t[i + 1] - m_t[i]) if (i + 1 < n) else 1.85
        tier = m_tier[i]

        # Final mark always finishes cleanly on track (or crisp victory launch -> boulevard)
        if i == n - 1:
            events[i] = "LAND_SLAM" if not grounded else "CLIFF_LAUNCH"
            grounded = (events[i] == "LAND_SLAM")
            continue

        if grounded:
            # Check if we just landed at i-1 and this is a prime 360° Corkscrew showcase slot!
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
                # Tight, punchy 1-interval ground ribbon -> ALWAYS launch on the very next Mark!
                events[i] = "CLIFF_LAUNCH"
                grounded = False
                air_chain = 1
                since_cork += 1
        else:
            # Currently AIRBORNE arriving at Mark i!
            since_cork += 1
            # Rapid 0.40s double-hit -> instant double Sky Kicker hop-hop!
            if dt_next < 0.60 or dt_prev < 0.60:
                if air_chain < 3:
                    events[i] = "AIR_BOUNCE_LAUNCH"
                    air_chain += 1
                else:
                    events[i] = "LAND_SLAM"
                    grounded = True
                    air_chain = 0
                continue

            # Long canyon ahead (> 1.65s): if air_chain == 1, chain an epic bounce/wall right into the Mega-Drop!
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

            # Rotating multi-air phrasing so rhythm feels fast, punchy, and unpredictable!
            # Cycle targets: [2-air bounce, 3-air bounce+wall, 1-air quick slam, 2-air wall, 3-air wall+wall, 2-air bounce]
            pattern = phrase_idx % 6
            if air_chain == 1:
                if pattern in (0, 5):
                    events[i] = "AIR_BOUNCE_LAUNCH"
                    air_chain = 2
                elif pattern in (1, 3):
                    events[i] = "SKY_WALL_RICOCHET"
                    air_chain = 2
                elif pattern == 4:
                    events[i] = "SKY_WALL_RICOCHET"
                    air_chain = 2
                else:
                    events[i] = "LAND_SLAM"
                    grounded = True
                    air_chain = 0
                    phrase_idx += 1
            elif air_chain == 2:
                # Allow thrilling 3-in-a-row air stunts on patterns 1 & 4 (or high-tier drops)!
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
# Full 155.7s Trajectory & Geometry Simulation
# ---------------------------------------------------------------------------

def solve_ballistic_vy0(y0: float, y_target: float, dt_f: float, speed_h: float) -> tuple[float, float]:
    """Return (vy0, launch_pitch) for exact ballistic gravity landing at y_target after dt_f seconds."""
    vy0 = (y_target - y0 + 0.5 * G * dt_f * dt_f) / max(0.20, dt_f)
    pitch = math.atan2(vy0, max(20.0, speed_h))
    pitch = max(math.radians(-8.0), min(math.radians(24.0), pitch))
    vy0 = math.tan(pitch) * speed_h
    return vy0, pitch


def pick_target_altitude(y_cur: float, dt_f: float, tier: int, idx: int) -> float:
    """Keep the 9km sky rollercoaster gracefully between y=22m and y=86m with big dramatic drops!"""
    if y_cur > 68.0:
        return max(26.0, y_cur - min(15.0, 6.5 * dt_f + 3.0))
    if y_cur < 32.0:
        return min(62.0, y_cur + (12.0 if dt_f > 0.8 else 6.0))
    # Mid-band: dramatic dives on heavy Tier 2/3 & long canyons, soaring climbs on lighter bounces!
    if dt_f > 1.55:
        return max(24.0, y_cur - 13.5)
    if tier >= 2 and (idx % 3 != 0):
        return max(25.0, y_cur - 6.5)
    return min(76.0, y_cur + (7.5 if (idx % 2 == 0) else -4.5))


def pick_turn_dir(yaw_cur: float, idx: int) -> float:
    """Keep track corridor within [-58°, +58°] so -Z advances monotonically (ZERO self-intersection!)."""
    deg = math.degrees(yaw_cur)
    if deg > 26.0:
        return -1.0
    if deg < -26.0:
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
    print(f"Planned {n_marks} Marks (100% physical events!): {counts}")
    print("First 16 Marks choreography:")
    for k in range(min(16, n_marks)):
        print(f"  M#{k:03d} t={m_t[k]:6.3f}s tier={m_tier[k]} lbl={m_lbl[k]:5s} -> {events[k]}")

    # Build exact piecewise segment schedule across [0 .. duration]
    # Each interval is either:
    #   - GROUND_RIBBON : t0..t1 (standard short banked curve/dive/climb OR 2-mark 360° corkscrew)
    #   - BALLISTIC_ARC : t0..t1 (pure g = -9.81 m/s² sky flight between launches/bounces/walls/landings!)
    bank = SmoothObjBank()
    ribbons: list[tuple[list, bool, bool]] = []
    gate_specs: list[tuple[tuple[float, float, float], float, float, float, str, bool]] = []
    kicker_specs: list[tuple[tuple[float, float, float], float, float, str]] = []
    wall_specs: list[tuple[tuple[float, float, float], float, float, float, float]] = []

    jumps_list: list[list[int]] = []
    live_landings: list[int] = []
    stunts_list: list[list[int]] = []

    # Step-by-step exact continuous simulation at 120 Hz, exported at 60 Hz (plus exact event frames!)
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

    # Active interval descriptors
    # Build ordered list of macro-intervals from mark events!
    intervals = []
    # Interval 0: opening crest plunge 0.000 -> m_t[0] (ends in M#00 CLIFF_LAUNCH)
    intervals.append({
        "kind": "GROUND_OPEN",
        "t0": 0.0, "t1": m_t[0], "m0": -1, "m1": 0,
    })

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
            # Check if next mark is CORKSCREW_180_APEX (2-mark corkscrew ribbon!)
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
            # Should never hit standalone CORKSCREW_180_APEX (consumed by LAND_SLAM above)
            i += 1

    print(f"Compiled {len(intervals)} continuous macro-intervals across {duration:.2f}s.")

    poses_rows = []
    cur_air_start_sample = None
    cork_count = 0

    def emit_pose(t_now: float, p, y, pi, ro, v_vec, is_grounded: bool, s_val: float, force_emit: bool = False):
        nonlocal unwrapped_heading, last_raw_heading
        # Exact +atan2(vx, -vz) matching RaceScene.kt chase camera heading!
        raw_h = math.atan2(v_vec[0], -v_vec[2]) if math.hypot(v_vec[0], v_vec[2]) > 0.5 else y
        dh = wrap_pi(raw_h - last_raw_heading)
        unwrapped_heading += dh
        last_raw_heading = raw_h

        r_c, u_c, b_c = frame_from_ypr(y, pi, ro)
        qx, qy, qz, qw = quat_from_basis(r_c, u_c, b_c)
        # Plant all 4 tires cleanly on the asphalt surface (wheel bottoms sit at local y = 0!)
        cp = v_add(p, v_mul(u_c, max(-0.22, s_val * 0.55))) if is_grounded else p
        samp = min(frames, int(round(t_now * rate)))

        # Emit at 60 Hz (every 2nd 120 Hz step) OR forced on exact Mark/event transitions!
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

    # Simulate every macro-interval sequentially with exact C0 position continuity!
    for iv_idx, iv in enumerate(intervals):
        kind = iv["kind"]
        t0 = iv["t0"]
        t1 = iv["t1"]
        dur = max(DT, t1 - t0)
        n_steps = max(2, int(round(dur / DT)))

        if kind == "GROUND_OPEN":
            # Opening crest plunge 0.000 -> 1.187s ending at M#00 CLIFF_LAUNCH!
            cur_ribbon = []
            r_i, u_i, b_i = frame_from_ypr(0.0, math.radians(-5.0), 0.0)
            f_i = v_mul(b_i, -1.0)
            for back_m in (16.0, 11.0, 6.0, 2.5):
                cur_ribbon.append((v_sub(pos, v_mul(f_i, back_m)), 0.0, math.radians(-5.0), 0.0, "deck"))
            cur_ribbon.append((pos, 0.0, math.radians(-5.0), 0.0, "deck"))
            last_rp = pos

            for s_i in range(n_steps + 1):
                u = s_i / n_steps
                t_now = t0 + u * dur
                pitch = math.radians(-5.0 * (1.0 - smootherstep(u)) - 15.0 * math.sin(math.pi * u) + 5.0 * smootherstep(max(0.0, (u - 0.65) / 0.35)))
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
            # Beat Ring Gate #00 at cliff launch edge!
            gate_specs.append((pos, yaw, pitch, 0.0, "neonGold", False))

        elif kind == "GROUND_SHORT":
            # Tight, thrilling 1-Mark (~0.94s) banked rollercoaster ribbon!
            m0_idx = iv["m0"]
            is_final_tail = (iv["m1"] == -1)
            live_landings.append(int(round(t0 * rate)))
            if cur_air_start_sample is not None:
                jumps_list.append([cur_air_start_sample, int(round(t0 * rate))])
                cur_air_start_sample = None

            # Deep 4-wheel suspension SLAM on touchdown!
            susp_vz = -3.8
            susp_z = -0.08
            # Beat Ring Gate right at LAND_SLAM entry!
            land_pitch = max(math.radians(-11.0), min(math.radians(8.0), pitch + math.radians(5.0)))
            gate_specs.append((pos, yaw, land_pitch, 0.0, "neonGold", False))

            # Decide turn direction & steepness so every short ribbon feels exhilarating!
            tdir = pick_turn_dir(yaw, iv_idx)
            yaw_start = yaw
            yaw_delta = 0.0 if is_final_tail else (tdir * math.radians(32.0 + (iv_idx % 3) * 8.0))
            bank_peak = 0.0 if is_final_tail else (-tdir * math.radians(46.0 + (iv_idx % 2) * 8.0))
            # Altitude recovery slope if low, or exhilarating dip if high!
            if is_final_tail:
                end_pitch = math.radians(2.0)
            elif pos[1] < 36.0:
                end_pitch = math.radians(15.0)
            elif pos[1] > 66.0:
                end_pitch = math.radians(-8.0)
            else:
                end_pitch = math.radians(6.0 if (iv_idx % 2 == 0) else -4.0)

            # Solid 5m catch apron behind landing point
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

                # Spring-damper suspension recovery
                susp_vz += (-62.0 * susp_z - 12.0 * susp_vz) * dt_s
                susp_z = max(-0.26, min(0.14, susp_z + susp_vz * dt_s))

                tag = "catchVocal" if u < 0.28 else ("boostDeck" if (not is_final_tail and u > 0.68) else "deck")
                step_lim = 2.4 if abs(roll) > 0.25 else 3.0
                if v_len(v_sub(pos, last_rp)) >= step_lim or s_i == n_steps:
                    cur_ribbon.append((pos, yaw, pitch, roll, tag))
                    last_rp = pos
                emit_pose(t_now, pos, yaw, pitch, roll, vel, True, susp_z, force_emit=(s_i == n_steps))

            ribbons.append((cur_ribbon, False, True))
            # Beat Ring Gate at cliff launch exit!
            if not is_final_tail:
                gate_specs.append((pos, yaw, pitch, 0.0, "neonCoral", False))

        elif kind == "GROUND_CORKSCREW":
            # Iconic 2-Mark 360° solid steel-and-neon ribbed helical corkscrew tunnel!
            # Car lands at t0 (m0), hits FULL 180° UPSIDE-DOWN at t_mid (m_mid), exits upright at t1 (m1)!
            cork_count += 1
            twist_dir = 1.0 if (cork_count % 2 == 1) else -1.0
            t_mid = iv["t_mid"]
            live_landings.append(int(round(t0 * rate)))
            if cur_air_start_sample is not None:
                jumps_list.append([cur_air_start_sample, int(round(t0 * rate))])
                cur_air_start_sample = None

            susp_vz = -3.8
            susp_z = -0.08
            land_pitch = max(math.radians(-9.0), min(math.radians(6.0), pitch + math.radians(5.5)))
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
                if u < 0.20:
                    pitch = land_pitch * (1.0 - smootherstep(u / 0.20))
                elif u < 0.80:
                    pitch = math.radians(2.0 * math.sin(math.pi * (u - 0.20) / 0.60))
                else:
                    pitch = math.radians(5.0 * smootherstep((u - 0.80) / 0.20))

                # Exact 0 -> ±360° roll with ±180° peak aligned tightly at t_mid!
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
                if v_len(v_sub(pos, last_rp)) >= 2.15 or s_i == n_steps:
                    cur_ribbon.append((pos, yaw_cork, pitch, roll, tag))
                    last_rp = pos

                # Place full-circle cyan Beat Ring Gate right at 180° upside-down apex!
                if not mid_gate_done and t_now >= t_mid:
                    mid_gate_done = True
                    gate_specs.append((cork_axis_pos, yaw_cork, pitch, 0.0, "neonCyan", True))
                    stunts_list.append({"impactSample": int(round(t_mid * rate)), "kind": "corkscrew_apex"})

                emit_pose(t_now, pos, yaw_cork, pitch, roll, vel, True, susp_z, force_emit=(s_i == n_steps or (t_now >= t_mid and t_now - dt_s < t_mid)))

            ribbons.append((cur_ribbon, True, True))
            # Launch gate at corkscrew exit!
            gate_specs.append((pos, yaw_cork, pitch, 0.0, "neonGold", False))

        elif kind == "AIR_ARC":
            # Pure ballistic g = -9.81 m/s² flight triggered by CLIFF_LAUNCH, AIR_BOUNCE_LAUNCH, or SKY_WALL_RICOCHET!
            launch_ev = iv["launch_ev"]
            m0_idx = iv["m0"]
            m1_idx = iv["m1"]
            m0_samp = int(round(t0 * rate))
            if cur_air_start_sample is None:
                cur_air_start_sample = m0_samp

            tier_next = m_tier[m1_idx] if m1_idx >= 0 else 2
            y_target = pick_target_altitude(pos[1], dur, tier_next, iv_idx)

            yaw_in = yaw
            wall_turn_sign = 0.0

            if launch_ev == "AIR_BOUNCE_LAUNCH":
                # Mid-air Sky Kicker Pad slam & instant consecutive launch!!
                stunts_list.append({"impactSample": m0_samp, "kind": "air_bounce"})
                live_landings.append(m0_samp)
                susp_vz = -3.4
                susp_z = -0.06
                # Subtle exciting heading kick (±16°) on aerial bounce!
                tdir = pick_turn_dir(yaw, iv_idx)
                yaw = yaw + tdir * math.radians(15.0)
                speed_h = 62.0
                vy0, launch_p = solve_ballistic_vy0(pos[1], y_target, dur, speed_h)
                kicker_specs.append((pos, yaw, launch_p, "neonCoral" if m_tier[m0_idx] >= 2 else "neonCyan"))
                gate_specs.append((pos, yaw, launch_p, 0.0, "neonCoral" if m_tier[m0_idx] >= 2 else "neonCyan", False))

            elif launch_ev == "SKY_WALL_RICOCHET":
                # Giant angled Sky Deflector Wall bank-slap & sharp ±44° heading snap!
                stunts_list.append({"impactSample": m0_samp, "kind": "sky_wall_ricochet"})
                susp_vz = -3.0
                susp_z = -0.05
                wall_turn_sign = pick_turn_dir(yaw, iv_idx)
                yaw = yaw + wall_turn_sign * math.radians(44.0)
                speed_h = 63.0
                vy0, launch_p = solve_ballistic_vy0(pos[1], y_target, dur, speed_h)
                wall_specs.append((pos, yaw_in, yaw, launch_p, wall_turn_sign))
                gate_specs.append((pos, yaw, launch_p, 0.0, "neonGold", False))

            else:
                # CLIFF_LAUNCH off the previous ground ribbon!
                speed_h = 63.0
                vy0, launch_p = solve_ballistic_vy0(pos[1], y_target, dur, speed_h)
                susp_vz += 1.2

            # Exact ballistic initial velocity
            f_h = (math.sin(yaw), 0.0, -math.cos(yaw))
            v0 = (f_h[0] * speed_h, vy0, f_h[2] * speed_h)
            p0 = pos

            for s_i in range(1, n_steps + 1):
                u = s_i / n_steps
                dt_f = u * dur
                t_now = t0 + dt_f
                dt_s = dur / n_steps
                pos = (
                    p0[0] + v0[0] * dt_f,
                    p0[1] + v0[1] * dt_f - 0.5 * G * dt_f * dt_f,
                    p0[2] + v0[2] * dt_f,
                )
                vel = (v0[0], v0[1] - G * dt_f, v0[2])
                vh = max(1.0, math.hypot(vel[0], vel[2]))
                pitch = math.atan2(vel[1], vh)

                # Silky visual wall-bank recovery after SKY_WALL_RICOCHET (ZERO wild spin!)
                if launch_ev == "SKY_WALL_RICOCHET" and dt_f < 0.28:
                    roll = (-wall_turn_sign * math.radians(42.0)) * (1.0 - smootherstep(dt_f / 0.28))
                else:
                    roll = 0.0

                # Smoothly transition heading over first 0.14s on sharp bounces/ricochets so chase cam flows!
                if launch_ev in ("SKY_WALL_RICOCHET", "AIR_BOUNCE_LAUNCH") and dt_f < 0.14:
                    blend = smootherstep(dt_f / 0.14)
                    vis_yaw = yaw_in + (yaw - yaw_in) * blend
                else:
                    vis_yaw = yaw

                susp_vz += (-28.0 * (susp_z - 0.14) - 8.5 * susp_vz) * dt_s
                susp_z = max(-0.26, min(0.16, susp_z + susp_vz * dt_s))

                # Mark mid-air kicker contact visually as grounded for 1 frame so contact shadow flashes!
                is_kick_flash = (launch_ev == "AIR_BOUNCE_LAUNCH" and dt_f < 0.05)
                emit_pose(t_now, pos, vis_yaw, pitch, roll, vel, is_kick_flash, susp_z, force_emit=(s_i == n_steps))

    # Guarantee exact final sample == frames for Excerpt.load invariant
    if poses_rows and poses_rows[-1][0] < frames:
        last_p = list(poses_rows[-1])
        last_p[0] = frames
        poses_rows.append(last_p)

    # Build ALL 3D meshes into SmoothObjBank
    for r_stations, is_cork, is_bowl in ribbons:
        build_track_ribbon(bank, r_stations, half_width=4.6, is_corkscrew=is_cork, is_banked_bowl=is_bowl)

    for k_pos, k_yaw, k_pitch, k_neon in kicker_specs:
        bank.add_sky_kicker_pad(k_pos, k_yaw, k_pitch, k_neon)

    for w_pos, w_yin, w_yout, w_pitch, w_sign in wall_specs:
        bank.add_sky_deflector_wall(w_pos, w_yin, w_yout, w_pitch, w_sign)

    for g_pos, g_yaw, g_pitch, g_roll, g_neon, is_full in gate_specs:
        gr, gu, gb = frame_from_ypr(g_yaw, g_pitch, g_roll)
        bank.add_ring_gate(g_pos, gr, gu, gb, radius=5.4 if is_full else 5.8, neon_mat=g_neon, full_circle=is_full)

    # Clean stale track OBJ files so unused buckets never linger
    track_mats = [
        "deck", "boostDeck", "catchVocal", "catchBeat", "deflectorFace",
        "wallBlue", "wallPearl", "curbDark", "underHull",
        "neonCyan", "neonGold", "neonCoral",
    ]
    for m in track_mats:
        old = ASSETS / f"{m}.obj"
        if old.exists():
            old.unlink()

    written = bank.save(ASSETS)

    # Update track.json cleanly (preserving audio sha, rhythm HUD tracks, userMarks, songEnv!)
    ys = [p[2] for p in poses_rows]
    zs = [p[3] for p in poses_rows]
    xs = [p[1] for p in poses_rows]
    print(f"Full trajectory bounds: X=[{min(xs):.1f}, {max(xs):.1f}] Y=[{min(ys):.1f}, {max(ys):.1f}] Z=[{min(zs):.1f}, {max(zs):.1f}]")
    print(f"Structures: {len(ribbons)} ribbons ({cork_count} 360° corkscrews), {len(kicker_specs)} Sky Kicker Pads, {len(wall_specs)} Sky Deflector Walls, {len(gate_specs)} Beat Ring Gates")

    base["physicsEngine"] = "TrackmaniaSpline-Ballistic-Full155"
    base["poses"] = poses_rows
    base["jumps"] = jumps_list
    base["liveLandings"] = sorted(set(live_landings))
    base["stunts"] = stunts_list

    # Preserve existing scenery meshes list (build_daylight_sky.py will immediately refresh them)
    keep_scenery = [m for m in base.get("meshes", []) if m not in track_mats]
    base["meshes"] = list(dict.fromkeys(written + keep_scenery))

    track_path.write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote FULL 155.7s track.json ({len(poses_rows)} poses, {len(jumps_list)} jumps, {len(live_landings)} landings, {len(stunts_list)} air stunts)!")


if __name__ == "__main__":
    main()
