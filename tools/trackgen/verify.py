"""Verify continuous full-song MuJoCo rigid-body physics, beat alignment, stunts, and zero clipping."""

from __future__ import annotations

import argparse
import json
from math import atan2, degrees, pi, radians
from pathlib import Path
import numpy as np

from physics import make_initial_checkpoint, run_sim
from pieces import solve_corkscrew_stunt, solve_corner_strike_stunt, solve_standard_island


def load_obj_vertices(path: Path) -> np.ndarray:
    if not path.exists():
        return np.zeros((0, 3), dtype=np.float64)
    verts = [
        [float(x) for x in line.split()[1:4]]
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith("v ")
    ]
    return np.array(verts, dtype=np.float64) if verts else np.zeros((0, 3), dtype=np.float64)


def verify(folder: Path, author: Path) -> None:
    track = json.loads((folder / "track.json").read_text(encoding="utf-8"))
    vocal = json.loads((author / "vocal-map.json").read_text(encoding="utf-8"))
    music = json.loads((author / "music-map.json").read_text(encoding="utf-8"))

    assert track["schemaMajor"] == 3
    assert track["pcmSha256"] == vocal["pcmSha256"] == music["pcmSha256"]
    rate = int(track["sampleRate"])
    frame_count = int(track["frameCount"])

    rows = np.array(track["poses"], dtype=np.float64)
    samples = rows[:, 0]
    xyz = rows[:, 1:4]
    quats = rows[:, 4:8]
    susp = rows[:, 9:13]

    # 1. Timeline & Quaternion integrity
    assert np.isfinite(rows).all()
    assert samples[0] == 0 and samples[-1] == frame_count
    assert np.all(np.diff(samples) > 0)
    q_norms = np.linalg.norm(quats, axis=1)
    assert np.max(np.abs(q_norms - 1.0)) < 1e-3, f"Unnormalized quaternion: {q_norms.max()}"

    # 2. 100% MuJoCo solver coverage + vertical relief + real 4-wheel suspension travel
    islands = track["islands"]
    jumps = track["jumps"]
    assert len(islands) == len(jumps) + 1
    assert all(isl["solver"] == "MuJoCo-480Hz" for isl in islands)
    y_span = float(np.ptp(xyz[:, 1]))
    susp_span = float(np.ptp(susp))
    assert y_span > 25.0, f"Insufficient vertical relief: {y_span:.1f}m"
    assert susp_span > 0.06, f"Suspension is frozen: {susp_span:.4f}m"

    # 2.5 Strict Full-Song Posture Invariants (ZERO grounded inversions, ZERO reversed driving, ZERO unintended air flips!)
    grounded_arr = rows[:, 13] > 0.5
    qx, qy, qz, qw = quats[:, 0], quats[:, 1], quats[:, 2], quats[:, 3]
    uy_all = 1.0 - 2.0 * (qx * qx + qz * qz)
    fx_all = -2.0 * (qx * qz + qw * qy)
    fz_all = -(1.0 - 2.0 * (qx * qx + qy * qy))

    dt_all = np.maximum(1e-5, np.diff(samples) / rate)
    vx_all = np.diff(xyz[:, 0]) / dt_all
    vz_all = np.diff(xyz[:, 2]) / dt_all
    vh_all = np.hypot(vx_all, vz_all)
    align_all = np.where(vh_all > 4.0, (fx_all[1:] * vx_all + fz_all[1:] * vz_all) / np.maximum(1e-4, vh_all), 1.0)

    # Exclude stunt flight windows (+0.55s post-stunt funnel snap-in) from upright/alignment checks
    in_stunt = np.zeros(len(samples), dtype=bool)
    for st in track["stunts"]:
        in_stunt |= (samples >= st["offSample"] - int(0.05 * rate)) & (samples <= st["landSample"] + int(0.55 * rate))

    grounded_inv = int(np.sum(grounded_arr & (~in_stunt) & (uy_all < 0.60)))
    grounded_rev = int(np.sum(grounded_arr[1:] & (~in_stunt[1:]) & (align_all < 0.50)))
    nonstunt_air_inv = int(np.sum((~grounded_arr) & (~in_stunt) & (uy_all < 0.55)))
    assert grounded_inv == 0, f"Car inverted while grounded ({grounded_inv} poses)!"
    assert grounded_rev == 0, f"Car drove backwards/sideways while grounded ({grounded_rev} poses)!"
    assert nonstunt_air_inv == 0, f"Car flipped during non-stunt flight ({nonstunt_air_inv} poses)!"

    # 3. Verify modular piece variety & aerial stunts (Wallride, Chicane, Rhythm, Corkscrew, CornerStrike)
    styles = {isl["style"] for isl in islands}
    for req in ("booster", "wallride", "chicane", "rhythm"):
        assert req in styles, f"Missing modular style {req}"
    stunts = track["stunts"]
    assert len(stunts) >= 3, f"Expected multiple aerial stunts across the song, got {len(stunts)}"

    # 3.5 HARD RHYTHM RULE: Every sliding window of 5 calibrated Marks MUST have >= 3 physical
    # track landings OR mid-air deflector collisions within +-45 ms!
    user_marks = track.get("userMarks", [])
    if len(user_marks) >= 5:
        mark_anchors = [int(m[3]) for m in user_marks if int(0.6 * rate) <= int(m[3]) <= frame_count - int(0.85 * rate)]
        phys_events = [int(j[1]) for j in jumps] + [
            int(s["impactSample"]) for s in stunts if "impactSample" in s
        ]
        tol_s = int(0.045 * rate)
        hit_flags = [any(abs(mk - ev) <= tol_s for ev in phys_events) for mk in mark_anchors]
        min_5win = 5
        bad_windows = []
        for k in range(len(hit_flags) - 4):
            w_hits = sum(hit_flags[k : k + 5])
            if w_hits < min_5win:
                min_5win = w_hits
            if w_hits < 3:
                bad_windows.append((k, w_hits, round(mark_anchors[k] / rate, 2)))
        assert not bad_windows, (
            f"3-of-5 Mark rule violated in {len(bad_windows)}/{len(hit_flags)-4} windows "
            f"(min={min_5win}/5, first={bad_windows[:5]})"
        )
        hit_total = sum(hit_flags)
        print(f"3-of-5 Mark Rule PASS: {hit_total}/{len(hit_flags)} ({hit_total/len(hit_flags)*100:.1f}%) Marks physically hit | min 5-window = {min_5win}/5")

    # 4. Verify physical tire contact timing & free-flight gravity on non-impact flights
    catch_errors_ms = [abs(isl["firstCatchMs"]) for isl in islands[1:-1]]
    p95_catch_ms = float(np.percentile(catch_errors_ms, 95))
    assert p95_catch_ms <= 28.0, f"Landing tire-contact P95 error too large: {p95_catch_ms:.1f} ms"

    impact_jumps = {(s["offSample"], s["landSample"]) for s in stunts if s["stunt"] == "corner_strike"}
    grav_fits = []
    for off, land in jumps:
        if (off, land) in impact_jumps:
            continue
        mask = (samples >= off + int(0.06 * rate)) & (samples <= land - int(0.06 * rate))
        if mask.sum() >= 8:
            t = (samples[mask] - off) / rate
            # Quadratic fit to vertical motion (includes -9.81 m/s^2 + subtle quadratic drag)
            g_est = -2.0 * float(np.polyfit(t, xyz[mask, 1], 2)[0])
            grav_fits.append(g_est)
    assert grav_fits and 8.5 <= float(np.median(grav_fits)) <= 11.2, f"Unphysical free-flight gravity: {np.median(grav_fits)}"

    # 5. Verify ZERO stale legacy OBJs & ZERO environment building clipping!
    for legacy in ("towerDark.obj", "towerGlass.obj", "towerCap.obj", "mullion.obj", "copper.obj"):
        assert not (folder / legacy).exists(), f"Stale legacy mesh still present: {legacy}"

    # Verify every exported OBJ has vertex normals (`vn `) for PBR shading
    for mesh_name in track["meshes"]:
        obj_text = (folder / f"{mesh_name}.obj").read_text(encoding="utf-8")
        assert "\nvn " in obj_text, f"Mesh {mesh_name}.obj is missing vertex normals for PBR!"

    # Check repeating below-city ceiling stays strictly below minimum track height
    city_roof_v = load_obj_vertices(folder / "cityRoof.obj")
    if len(city_roof_v) > 0:
        clearance_below = float(xyz[:, 1].min() - city_roof_v[:, 1].max())
        assert clearance_below > 25.0, f"Below-city tiles too close to track: {clearance_below:.1f}m"

    # Check flanking towers stay horizontally clear of the entire car trajectory
    for fac in ("glass", "pearl", "slate"):
        tv = load_obj_vertices(folder / f"{fac}.obj")
        if len(tv) > 0:
            # Sample tower vertices above min track height
            high_v = tv[tv[:, 1] > xyz[:, 1].min() - 5.0]
            if len(high_v) > 0:
                pts_track = xyz[::4, [0, 2]]
                for hv in high_v[::8]:
                    d_min = float(np.sqrt(np.min((pts_track[:, 0] - hv[0]) ** 2 + (pts_track[:, 1] - hv[2]) ** 2)))
                    assert d_min > 14.0, f"Skyscraper vertex clips track corridor (dist={d_min:.2f}m)!"

    # 6. Physical Counterfactual Controls (Removing Wallride / Corkscrew / CornerStrike geometry!)
    cp0 = make_initial_checkpoint(np.zeros(3), 0.0, 0.0, 58.0)
    # Control A: Banked + Guardrail Wallride vs flat wall-less deck
    isl_w, _, w_states, _ = solve_standard_island(1, "wallride", cp0, 1.55, 62.0, 32.0, 2.0, 9.0, 42.0)
    yaw_with_wall = abs(degrees(atan2(float(w_states[-1].vel[0]), float(-w_states[-1].vel[2]))))
    flat_boxes = [b for b in isl_w.colliders() if b.kind != "wall"]
    for b in flat_boxes:
        b.rotation = np.eye(3)  # unbanked flat surface without outer wall
    _, free_w_states, _ = run_sim(flat_boxes, cp0, 1.55, 62.0)
    yaw_without_wall = abs(degrees(atan2(float(free_w_states[-1].vel[0]), float(-free_w_states[-1].vel[2]))))
    assert yaw_with_wall > 6.5 and yaw_without_wall < 1.0, f"Wallride counterfactual failed: {yaw_with_wall:.2f} vs {yaw_without_wall:.2f}"

    # Control B: Actual compiled CornerStrike stunts vs removing their deflector plates!
    strike_stunts = [s for s in stunts if s["stunt"] == "corner_strike"]
    assert strike_stunts, "Expected at least one corner_strike stunt in track"
    hero = strike_stunts[0]
    assert hero["spinTurns"] >= 0.85
    off_idx = int(np.searchsorted(samples, hero["offSample"]))
    land_idx = int(np.searchsorted(samples, hero["landSample"]))
    dt_flight = (hero["landSample"] - hero["offSample"]) / rate
    # Re-simulate same initial free-flight velocity with NO deflector plate -> zero yaw spin!
    v_est = (xyz[min(off_idx + 2, land_idx)] - xyz[off_idx]) / max(1e-4, (samples[min(off_idx + 2, land_idx)] - samples[off_idx]) / rate)
    vh = float(np.hypot(v_est[0], v_est[2]))
    vyaw = atan2(float(v_est[0]), float(-v_est[2]))
    vpitch = atan2(float(v_est[1]), max(1.0, vh))
    cp_free = make_initial_checkpoint(xyz[off_idx], vyaw, vpitch, float(np.linalg.norm(v_est)))
    _, no_plate_air, _ = run_sim([], cp_free, dt_flight, 64.0, record_stride=6)
    free_yaws = np.unwrap([atan2(float(-s.rot[0, 2]), float(s.rot[2, 2])) for s in no_plate_air])
    free_spin = abs(free_yaws[-1] - free_yaws[0]) / (2.0 * pi)
    assert free_spin < 0.02

    print(
        f"VERIFIED OK: {len(islands)} MuJoCo islands | {len(jumps)} flights | "
        f"{len(stunts)} stunts | Landing P95={p95_catch_ms:.1f}ms | "
        f"Gravity median={np.median(grav_fits):.2f}m/s^2 | "
        f"Wallride counterfactual {yaw_with_wall:.1f} deg vs {yaw_without_wall:.2f} deg | "
        f"CornerStrike counterfactual {hero['spinTurns']:.2f} turns vs {free_spin:.4f} turns"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("app/src/main/assets/preview"))
    parser.add_argument("--author", type=Path, default=Path("local-media/preview"))
    args = parser.parse_args()
    verify(args.out, args.author)
