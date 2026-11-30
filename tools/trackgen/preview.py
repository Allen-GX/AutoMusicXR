"""Compile a complete song into continuous 480 Hz MuJoCo rigid-body stunts and PBR Trackmania meshes."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from math import atan2, degrees, hypot
from pathlib import Path
import shutil
import time
import wave
import numpy as np

from art import generate_art
from physics import (
    COM_CLEARANCE,
    ColliderBox,
    SampledState,
    make_initial_checkpoint,
    mat_to_quat_wxyz,
    run_sim,
    wrap_pi,
)
from pieces import (
    RoadIsland,
    solve_corkscrew_stunt,
    solve_corner_strike_stunt,
    solve_standard_island,
)
from planner import build_choreography
from scenery import (
    MeshBank,
    build_island_mesh,
    build_repeating_below_city_tile,
    build_sky_rings_and_environment,
)


def compile_preview(author: Path, output: Path) -> None:
    t_start = time.perf_counter()
    music = json.loads((author / "music-map.json").read_text(encoding="utf-8"))
    vocal = json.loads((author / "vocal-map.json").read_text(encoding="utf-8"))
    chart_path = author / "rhythm-chart.json"
    chart = json.loads(chart_path.read_text(encoding="utf-8")) if chart_path.exists() else None
    rate = int(music["sampleRate"])
    frames = int(music["frameCount"])

    with wave.open(str(author / "song.wav"), "rb") as audio:
        assert audio.getnframes() == frames and audio.getframerate() == rate
        if hashlib.sha256(audio.readframes(frames)).hexdigest() != music["pcmSha256"]:
            raise ValueError("song.wav PCM digest does not match music-map.json")
    if vocal["pcmSha256"] != music["pcmSha256"]:
        raise ValueError("vocal-map.json belongs to a different audio master")
    if chart is not None and chart["pcmSha256"] != music["pcmSha256"]:
        raise ValueError("rhythm-chart.json belongs to a different audio master")

    plans = build_choreography(music, vocal, chart)
    cp = make_initial_checkpoint(np.zeros(3), yaw=0.0, pitch=0.0, speed=54.0)

    poses: list[list[float | int]] = []
    jumps: list[tuple[int, int]] = []
    islands_meta: list[dict] = []
    anchors: list[dict] = []
    solved_islands: list[RoadIsland] = []
    flight_midpoints: list[tuple[np.ndarray, np.ndarray, str]] = []
    stunt_highlights: list[dict] = []

    prev_heading = 0.0

    def append_states(base_sample: int, end_limit: int, states: list[SampledState]) -> None:
        nonlocal prev_heading
        for st in states:
            sample = min(end_limit, base_sample + int(round(st.t * rate)))
            pos_ground = st.com - st.rot @ np.array([0.0, COM_CLEARANCE, 0.0])
            # Convert MuJoCo (w, x, y, z) to PICO Spatial SDK Quat (x, y, z, w)
            qw, qx, qy, qz = st.quat_wxyz
            vh = float(hypot(st.vel[0], st.vel[2]))
            raw_h = atan2(float(st.vel[0]), float(-st.vel[2])) if vh > 2.5 else prev_heading
            smooth_h = prev_heading + wrap_pi(raw_h - prev_heading)
            prev_heading = smooth_h

            row = [
                int(sample),
                round(float(pos_ground[0]), 4),
                round(float(pos_ground[1]), 4),
                round(float(pos_ground[2]), 4),
                round(float(qx), 6),
                round(float(qy), 6),
                round(float(qz), 6),
                round(float(qw), 6),
                round(float(smooth_h), 5),
                round(float(st.susp[0]), 4),
                round(float(st.susp[1]), 4),
                round(float(st.susp[2]), 4),
                round(float(st.susp[3]), 4),
                1 if st.grounded else 0,
            ]
            if poses and poses[-1][0] == sample:
                poses[-1] = row
            elif not poses or sample > poses[-1][0]:
                poses.append(row)

    prev_vocal = False
    prev_stunt = False
    for i, plan in enumerate(plans):
        g_dur = (plan.off_sample - plan.start_sample) / rate
        f_dur = (plan.land_sample - plan.off_sample) / rate
        style = "funnel" if (prev_stunt and plan.desired_style != "finish") else plan.desired_style
        stunt_info: dict = {}
        solved = None

        # Sculpt dramatic Trackmania / GTA5 rollercoaster vertical profile inside [-35, +80] m!
        cur_y = float(cp.qpos[1])
        v_est = max(45.0, float(np.linalg.norm(cp.qvel[:3])))
        level_lip = degrees(np.arcsin(np.clip(9.81 * max(0.4, f_dur) / (2.0 * v_est), -0.42, 0.42)))
        if plan.section_kind == "buildup":
            target_y = 52.0
        elif plan.section_kind in ("drop", "rave_drop"):
            target_y = -24.0 if (i % 6 < 3) else 42.0
        else:
            target_y = 36.0 if ((i // 5) % 2 == 0) else -18.0
        alt_err = target_y - cur_y
        max_lip = min(16.0, level_lip + 7.5)
        e_pitch = float(np.clip(level_lip + alt_err * 0.14 + (2.0 if style == "rhythm" else 0.0), -4.5, max_lip))
        c_pitch = e_pitch - 2.5
        if style == "funnel":
            c_pitch = 0.0
            e_pitch = max(5.5, level_lip)

        next_g_dur = (plans[i + 1].off_sample - plans[i + 1].start_sample) / rate if i + 1 < len(plans) else 0.0
        next_is_finish = (i + 1 < len(plans) and plans[i + 1].desired_style == "finish")
        can_stunt = next_g_dur >= 0.72 and not next_is_finish

        if style == "corkscrew" and f_dur >= 1.0 and can_stunt:
            roll_dir = 1.0 if (i % 2 == 0) else -1.0
            solved = solve_corkscrew_stunt(
                i,
                cp,
                g_dur,
                f_dur,
                plan.cruise_speed,
                roll_dir,
                max(10.5, e_pitch),
                vocal_accent=prev_vocal,
                section_kind=plan.section_kind,
            )
            if solved is not None:
                stunt_info = {"stunt": "corkscrew", "barrelTurns": solved[3]["barrelTurns"]}

        elif style == "corner_strike" and f_dur >= 1.15 and can_stunt:
            turn_candidates = [plan.target_spin_turns, 1] if plan.target_spin_turns > 1 else [1]
            clip_delay = (
                (plan.mid_air_mark_sample - plan.off_sample) / rate
                if plan.mid_air_mark_sample is not None
                else 0.22
            )
            for turns_try in turn_candidates:
                cand = solve_corner_strike_stunt(
                    i,
                    cp,
                    g_dur,
                    f_dur,
                    plan.cruise_speed,
                    max(10.5, e_pitch),
                    target_turns=turns_try,
                    vocal_accent=prev_vocal,
                    section_kind=plan.section_kind,
                    clip_delay_sec=clip_delay,
                )
                if cand is None:
                    continue
                # Verify the ACTUAL next-island funnel catch stays 100% upright & aligned!
                ok_funnel = True
                if i + 1 < len(plans):
                    s_isl, s_cp_off, _, _ = cand
                    s_air_boxes = (
                        [ColliderBox(f"isl{i}_clip_chk", s_isl.deflector.center, s_isl.deflector.rotation, s_isl.deflector.half_size, 0.02, "clip")]
                        if s_isl.deflector is not None
                        else []
                    )
                    s_cp_land, _, _ = run_sim(s_air_boxes, s_cp_off, f_dur, cruise_speed=plan.cruise_speed, record_stride=16)
                    nxt = plans[i + 1]
                    nxt_f = (nxt.land_sample - nxt.off_sample) / rate
                    nxt_lv = degrees(np.arcsin(np.clip(9.81 * max(0.4, nxt_f) / (2.0 * max(45.0, float(np.linalg.norm(s_cp_land.qvel[:3])))), -0.35, 0.35)))
                    _, nxt_cp_off, nxt_g, _ = solve_standard_island(
                        i + 1,
                        "funnel",
                        s_cp_land,
                        next_g_dur,
                        nxt.cruise_speed,
                        0.0,
                        0.0,
                        max(4.5, nxt_lv),
                        0.0,
                        vocal_accent=True,
                        section_kind=nxt.section_kind,
                    )
                    nxt_end = nxt_g[-1]
                    nxt_v = nxt_end.vel
                    nxt_vh = float(hypot(nxt_v[0], nxt_v[2]))
                    nxt_fwd = -nxt_end.rot[:, 2]
                    nxt_align = float((nxt_fwd[0] * nxt_v[0] + nxt_fwd[2] * nxt_v[2]) / max(1e-4, nxt_vh))
                    nxt_min_up = min(float(s.rot[1, 1]) for s in nxt_g)
                    nxt_late = [s for s in nxt_g if s.t >= 0.55]
                    nxt_late_align = min(
                        (float((-s.rot[0, 2] * s.vel[0] - s.rot[2, 2] * s.vel[2]) / max(1.0, hypot(s.vel[0], s.vel[2]))) for s in nxt_late),
                        default=nxt_align,
                    )
                    nxt_air_ok = True
                    if nxt_f > 0.0:
                        _, nxt_air, _ = run_sim([], nxt_cp_off, nxt_f, cruise_speed=nxt.cruise_speed, record_stride=16)
                        nxt_air_end = nxt_air[-1]
                        av = nxt_air_end.vel
                        a_al = float((-nxt_air_end.rot[0, 2] * av[0] - nxt_air_end.rot[2, 2] * av[2]) / max(1.0, hypot(av[0], av[2])))
                        if min(float(s.rot[1, 1]) for s in nxt_air) < 0.76 or float(nxt_air_end.rot[1, 1]) < 0.86 or a_al < 0.82:
                            nxt_air_ok = False
                    if nxt_min_up < 0.74 or float(nxt_end.rot[1, 1]) < 0.88 or nxt_align < 0.82 or nxt_late_align < 0.58 or nxt_vh < 38.0 or not nxt_air_ok:
                        ok_funnel = False
                if ok_funnel:
                    solved = cand
                    stunt_info = {
                        "stunt": "corner_strike",
                        "spinTurns": cand[3]["spinTurns"],
                        "impactSample": plan.off_sample + int(round(cand[3]["clipOffsetSec"] * rate)),
                    }
                    break

        # End-to-end stunt lookahead for non-corner_strike stunts (e.g. corkscrew)
        if solved is not None and style != "corner_strike" and i + 1 < len(plans):
            s_isl, s_cp_off, _, _ = solved
            s_air_boxes = (
                [ColliderBox(f"isl{i}_clip_chk", s_isl.deflector.center, s_isl.deflector.rotation, s_isl.deflector.half_size, 0.02, "clip")]
                if s_isl.deflector is not None
                else []
            )
            s_cp_land, _, _ = run_sim(s_air_boxes, s_cp_off, f_dur, cruise_speed=plan.cruise_speed, record_stride=16)
            nxt = plans[i + 1]
            nxt_f = (nxt.land_sample - nxt.off_sample) / rate
            nxt_lv = degrees(np.arcsin(np.clip(9.81 * max(0.4, nxt_f) / (2.0 * max(45.0, float(np.linalg.norm(s_cp_land.qvel[:3])))), -0.35, 0.35)))
            _, nxt_cp_off, nxt_g, _ = solve_standard_island(
                i + 1,
                "funnel",
                s_cp_land,
                next_g_dur,
                nxt.cruise_speed,
                0.0,
                0.0,
                max(4.5, nxt_lv),
                0.0,
                vocal_accent=True,
                section_kind=nxt.section_kind,
            )
            nxt_end = nxt_g[-1]
            nxt_v = nxt_end.vel
            nxt_vh = float(hypot(nxt_v[0], nxt_v[2]))
            nxt_fwd = -nxt_end.rot[:, 2]
            nxt_align = float((nxt_fwd[0] * nxt_v[0] + nxt_fwd[2] * nxt_v[2]) / max(1e-4, nxt_vh))
            nxt_min_up = min(float(s.rot[1, 1]) for s in nxt_g)
            nxt_late = [s for s in nxt_g if s.t >= 0.55]
            nxt_late_align = min(
                (float((-s.rot[0, 2] * s.vel[0] - s.rot[2, 2] * s.vel[2]) / max(1.0, hypot(s.vel[0], s.vel[2]))) for s in nxt_late),
                default=nxt_align,
            )
            nxt_air_ok = True
            if nxt_f > 0.0:
                _, nxt_air, _ = run_sim([], nxt_cp_off, nxt_f, cruise_speed=nxt.cruise_speed, record_stride=16)
                nxt_air_end = nxt_air[-1]
                av = nxt_air_end.vel
                a_al = float((-nxt_air_end.rot[0, 2] * av[0] - nxt_air_end.rot[2, 2] * av[2]) / max(1.0, hypot(av[0], av[2])))
                if min(float(s.rot[1, 1]) for s in nxt_air) < 0.76 or float(nxt_air_end.rot[1, 1]) < 0.86 or a_al < 0.82:
                    nxt_air_ok = False
            if nxt_min_up < 0.74 or float(nxt_end.rot[1, 1]) < 0.88 or nxt_align < 0.82 or nxt_late_align < 0.58 or nxt_vh < 38.0 or not nxt_air_ok:
                solved = None
                stunt_info = {}

        if solved is None:
            actual_style = "booster" if style in ("corkscrew", "corner_strike") else style
            isl, cp_off, g_states, info_g = solve_standard_island(
                i,
                actual_style,
                cp,
                g_dur,
                plan.cruise_speed,
                plan.turn_deg,
                c_pitch,
                e_pitch,
                plan.max_bank_deg,
                vocal_accent=prev_vocal,
                section_kind=plan.section_kind,
            )
            # Verify BOTH uprightness AND tight forward alignment (zero lingering yaw spin into free flight!)
            def states_healthy(st_list: list[SampledState], check_air: bool = False, island_style: str = "booster") -> bool:
                if not st_list:
                    return False
                end = st_list[-1]
                if float(end.rot[1, 1]) < 0.82 or float(np.linalg.norm(end.vel)) < 38.0:
                    return False
                ev = end.vel
                vh = float(hypot(ev[0], ev[2]))
                if vh > 4.0:
                    car_fwd = -end.rot[:, 2]
                    align_req = 0.88 if check_air else 0.92
                    if float((car_fwd[0] * ev[0] + car_fwd[2] * ev[2]) / vh) < align_req:
                        return False
                if not check_air and abs(float(end.angvel[1])) > 0.55:
                    return False
                if not check_air:
                    t_skip = 0.55 if island_style == "funnel" else 0.0
                    for s in st_list:
                        if s.t < t_skip or not s.grounded:
                            continue
                        svh = float(hypot(s.vel[0], s.vel[2]))
                        if svh > 4.0:
                            sfwd = -s.rot[:, 2]
                            if float((sfwd[0] * s.vel[0] + sfwd[2] * s.vel[2]) / svh) < 0.62:
                                return False
                min_up = min(float(s.rot[1, 1]) for s in st_list)
                # Banked wallrides intentionally lean up to ~40 deg (cos 45 = 0.707, cos 52 = 0.61)
                up_floor = 0.60 if (not check_air and island_style == "wallride") else (0.74 if check_air else 0.74)
                if min_up < up_floor:
                    return False
                return True

            def check_candidate(cand_cp_off: CarCheckpoint, cand_g: list[SampledState], cand_style: str) -> bool:
                if not states_healthy(cand_g, check_air=False, island_style=cand_style):
                    return False
                if f_dur > 0.0:
                    _, p_air, _ = run_sim([], cand_cp_off, f_dur, cruise_speed=plan.cruise_speed, record_stride=16)
                    if not states_healthy(p_air, check_air=True, island_style=cand_style):
                        return False
                return True

            if not check_candidate(cp_off, g_states, actual_style):
                isl, cp_off, g_states, info_g = solve_standard_island(
                    i,
                    actual_style,
                    cp,
                    g_dur,
                    plan.cruise_speed,
                    plan.turn_deg * 0.48,
                    c_pitch * 0.65,
                    max(4.0, e_pitch * 0.82),
                    min(28.0 if actual_style == "wallride" else 14.0, plan.max_bank_deg * 0.65),
                    vocal_accent=prev_vocal,
                    section_kind=plan.section_kind,
                )
                if not check_candidate(cp_off, g_states, actual_style):
                    safe_turn = float(np.clip(plan.turn_deg * 0.30, -14.0, 14.0)) if actual_style in ("wallride", "chicane") else 0.0
                    safe_bank = 20.0 if actual_style == "wallride" else (6.0 if actual_style == "chicane" else 0.0)
                    isl, cp_off, g_states, info_g = solve_standard_island(
                        i,
                        actual_style,
                        cp,
                        g_dur,
                        plan.cruise_speed,
                        safe_turn,
                        0.0,
                        max(4.5, level_lip),
                        safe_bank,
                        vocal_accent=prev_vocal,
                        section_kind=plan.section_kind,
                    )
                    if not check_candidate(cp_off, g_states, actual_style):
                        fallback_style = "finish" if actual_style == "finish" else "funnel"
                        isl, cp_off, g_states, info_g = solve_standard_island(
                            i,
                            fallback_style,
                            cp,
                            g_dur,
                            max(58.0, plan.cruise_speed),
                            0.0,
                            0.0,
                            min(4.0, max(0.0, level_lip * 0.55)),
                            0.0,
                            vocal_accent=prev_vocal,
                            section_kind=plan.section_kind,
                        )
        else:
            isl, cp_off, g_states, info_g = solved

        solved_islands.append(isl)
        append_states(plan.start_sample, plan.off_sample, g_states)

        first_catch_ms = (
            round(float(info_g["firstCatch"]) * 1000.0, 2)
            if info_g.get("firstCatch") is not None
            else 0.0
        )
        last_wheel_err_ms = (
            round((float(info_g["lastWheel"]) - g_dur) * 1000.0, 2)
            if info_g.get("lastWheel") is not None
            else 0.0
        )

        isl_record = {
            "index": i,
            "start": plan.start_sample,
            "end": plan.off_sample,
            "style": isl.style,
            "section": plan.section_kind,
            "lengthM": round(isl.length, 2),
            "turnDeg": round(degrees(isl.turn_angle), 2),
            "bankDeg": round(degrees(isl.max_bank), 1),
            "vocalCatch": prev_vocal,
            "firstCatchMs": first_catch_ms,
            "takeoffErrMs": last_wheel_err_ms,
            "exitSpeedMps": round(float(np.linalg.norm(g_states[-1].vel)), 2),
            "solver": "MuJoCo-480Hz",
        }
        isl_record.update(stunt_info)
        islands_meta.append(isl_record)
        prev_stunt = bool(stunt_info)
        if stunt_info:
            stunt_highlights.append({"island": i, "offSample": plan.off_sample, "landSample": plan.land_sample, **stunt_info})

        if f_dur > 0.0:
            clip_boxes = [b for b in isl.colliders() if b.kind == "clip"]
            cp_land, air_states, air_info = run_sim(
                clip_boxes,
                cp_off,
                f_dur,
                cruise_speed=plan.cruise_speed,
                record_stride=4,
            )
            append_states(plan.off_sample, plan.land_sample, air_states)
            mid_st = air_states[len(air_states) // 2]
            flight_midpoints.append((mid_st.com.copy(), mid_st.vel.copy(), plan.section_kind))

            jumps.append((plan.off_sample, plan.land_sample))
            anchors.append({"sample": plan.off_sample, "source": plan.depart_source, "kind": "takeoff"})
            anchors.append(
                {
                    "sample": plan.land_sample,
                    "source": plan.arrive_source,
                    "role": plan.arrive_role,
                    "kind": "landing",
                }
            )
            cp = cp_land
            prev_vocal = plan.arrive_source == "vocal"

    # Ensure exact terminal pose at frameCount
    if poses[-1][0] < frames:
        last_copy = list(poses[-1])
        last_copy[0] = frames
        poses.append(last_copy)

    # Build PBR 3D meshes + SDF-cleared Cloud-Sea Metropolis!
    mesh = MeshBank()
    for isl in solved_islands:
        build_island_mesh(mesh, isl)

    traj_xyz = np.array([row[1:4] for row in poses], dtype=np.float64)
    build_sky_rings_and_environment(mesh, solved_islands, traj_xyz, flight_midpoints)
    below_city_base_y = float(traj_xyz[:, 1].min()) - 92.0
    build_repeating_below_city_tile(mesh, below_city_base_y)

    # Purge ALL old/legacy .obj and .jpg files so zero stale v0.3 towers can ever clip!
    output.mkdir(parents=True, exist_ok=True)
    for old_file in list(output.glob("*.obj")) + list(output.glob("*.jpg")):
        old_file.unlink(missing_ok=True)

    written_meshes = sorted(mesh.save(output))
    generate_art(output)

    beat_samples = [int(b["sample"]) for b in music["beatGrid"]]
    track = {
        "schemaMajor": 3,
        "sampleRate": rate,
        "frameCount": frames,
        "pcmSha256": music["pcmSha256"],
        "estimatedBpm": music["estimatedBpm"],
        "cityTileSpan": 230.0,
        "meshes": written_meshes,
        "poses": poses,
        "jumps": jumps,
        "beats": beat_samples,
        "sections": music["sections"],
        "islands": islands_meta,
        "stunts": stunt_highlights,
        "anchors": anchors,
    }
    if chart is not None:
        track["envFps"] = chart["envFps"]
        track["songEnv"] = chart["songEnv"]
        track["rhythmDrums"] = chart["rhythmDrums"]
        track["rhythmChars"] = chart["rhythmChars"]
        track["rhythmLines"] = chart["rhythmLines"]
        track["userMarks"] = chart["userMarks"]
    (output / "track.json").write_text(json.dumps(track, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    shutil.copyfile(author / "song.wav", output / "song.wav")

    style_counts = dict(Counter(m["style"] for m in islands_meta))
    elapsed = time.perf_counter() - t_start
    print(
        f"Compiled {frames/rate:.2f}s in {elapsed:.1f}s | {len(islands_meta)} MuJoCo islands {style_counts} | "
        f"{len(jumps)} flights | {len(stunt_highlights)} aerial stunts | "
        f"y=[{traj_xyz[:,1].min():.1f}, {traj_xyz[:,1].max():.1f}]m"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--author", type=Path, default=Path("local-media/preview"))
    parser.add_argument("--out", type=Path, default=Path("app/src/main/assets/preview"))
    args = parser.parse_args()
    compile_preview(args.author, args.out)
