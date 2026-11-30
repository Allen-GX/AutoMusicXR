"""Parametric Trackmania-style modular road islands and MuJoCo shooting solvers."""

from __future__ import annotations

from dataclasses import dataclass, field
from math import atan2, cos, copysign, degrees, hypot, pi, radians, sin, sqrt
import numpy as np

from physics import (
    COM_CLEARANCE,
    DT,
    GRAVITY,
    WHEEL_OFFSETS,
    WHEEL_RADIUS,
    CarCheckpoint,
    ColliderBox,
    SampledState,
    frame_from_angles,
    run_sim,
    wrap_pi,
)


def smoothstep(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u * u * (3.0 - 2.0 * u)


def bump_bell(u: float) -> float:
    """Smooth 0 -> 1 -> 0 C1 window on [0, 1]."""
    if u <= 0.0 or u >= 1.0:
        return 0.0
    if u < 0.25:
        return smoothstep(u / 0.25)
    if u > 0.75:
        return smoothstep((1.0 - u) / 0.25)
    return 1.0


@dataclass
class DeflectorPlate:
    center: np.ndarray
    rotation: np.ndarray
    half_size: np.ndarray


@dataclass
class RoadIsland:
    index: int
    style: str  # "booster" | "wallride" | "chicane" | "rhythm" | "corkscrew" | "funnel" | "finish"
    origin: np.ndarray          # (3,) surface point at s = 0
    entry_yaw: float
    entry_pitch: float
    length: float
    turn_angle: float = 0.0     # total yaw change (rad)
    cruise_pitch: float = 0.0   # mid-section pitch (rad)
    exit_pitch: float = 0.16    # launch lip pitch (rad)
    max_bank: float = 0.0       # peak roll angle (rad)
    half_width: float = 3.2     # road half-width (m)
    twist_lip: float = 0.0      # differential pitch across width at exit for barrel roll (rad)
    vocal_accent: bool = False
    section_kind: str = "verse"
    rear_ext: float = 2.0       # visible/catch overhang before s = 0 (m)
    deflector: DeflectorPlate | None = None
    _spine_s: np.ndarray = field(init=False, repr=False)
    _spine_pos: np.ndarray = field(init=False, repr=False)
    _spine_yaw: np.ndarray = field(init=False, repr=False)
    _spine_pitch: np.ndarray = field(init=False, repr=False)
    _spine_roll: np.ndarray = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._build_spine()

    def _profile_at(self, s: float) -> tuple[float, float, float]:
        """Return (yaw, pitch, roll) at arc length s in [-rear_ext, length]."""
        L = max(4.0, self.length)
        if s <= 0.0:
            return self.entry_yaw, self.entry_pitch, 0.0

        u = min(1.0, s / L)
        # Pitch transitions: smooth blend to exit_pitch, constant over the launch lip for zero pitch kick!
        if self.style == "rhythm":
            w_lip = smoothstep(min(1.0, u / 0.65))
            pitch = self.entry_pitch * (1.0 - w_lip) + self.exit_pitch * w_lip
        else:
            if u < 0.24:
                w = smoothstep(u / 0.24)
                pitch = self.entry_pitch * (1.0 - w) + self.cruise_pitch * w
            elif u < 0.42:
                pitch = self.cruise_pitch
            elif u < 0.72:
                w = smoothstep((u - 0.42) / 0.30)
                pitch = self.cruise_pitch * (1.0 - w) + self.exit_pitch * w
            else:
                pitch = self.exit_pitch

        # Yaw & Roll profiles per archetype (unbanks by u=0.72 so suspension settles flat before launch lip!)
        if self.style == "chicane":
            if 0.10 < u < 0.74:
                v = (u - 0.10) / 0.64
                # Punchy Trackmania/GTA5 S-weave with dramatic visible body roll!
                amp = self.turn_angle * 0.42
                yaw = self.entry_yaw + amp * sin(pi * v) * sin(pi * v)
                dyaw_dv = amp * pi * sin(2.0 * pi * v)
                roll = -float(np.clip(dyaw_dv / max(1e-4, pi * abs(amp)), -1.0, 1.0)) * min(radians(18.0), abs(self.max_bank))
            else:
                yaw = self.entry_yaw
                roll = 0.0
        elif abs(self.turn_angle) > 1e-4:
            a0, a1 = 0.08, 0.72
            if u <= a0:
                yaw_frac = 0.0
                bell = 0.0
            elif u >= a1:
                yaw_frac = 1.0
                bell = 0.0
            else:
                v = (u - a0) / (a1 - a0)
                if v < 0.22:
                    k_env = smoothstep(v / 0.22)
                    yaw_frac = (0.5 * v * k_env) / 0.78
                elif v <= 0.78:
                    k_env = 1.0
                    yaw_frac = (0.11 + (v - 0.22)) / 0.78
                else:
                    rem = (1.0 - v) / 0.22
                    k_env = smoothstep(rem)
                    yaw_frac = 1.0 - (0.5 * (1.0 - v) * k_env) / 0.78
                bell = k_env
            yaw = self.entry_yaw + self.turn_angle * yaw_frac
            roll = -copysign(1.0, self.turn_angle) * abs(self.max_bank) * bell
        else:
            yaw = self.entry_yaw
            roll = 0.0

        # Smooth Trackmania corkscrew twist on the launch lip: imparts pure longitudinal roll rate!
        if abs(self.twist_lip) > 1e-5 and u > 0.62:
            ut = (u - 0.62) / 0.38
            roll += self.twist_lip * (ut * ut)

        return yaw, pitch, roll

    def _build_spine(self) -> None:
        ds = 0.25
        n_back = max(2, int(round(self.rear_ext / ds)))
        n_fwd = max(8, int(round(self.length / ds)))
        s_back = np.linspace(-self.rear_ext, 0.0, n_back, endpoint=False)
        s_fwd = np.linspace(0.0, self.length, n_fwd + 1)
        s_all = np.concatenate([s_back, s_fwd])

        yaws = np.zeros_like(s_all)
        pitches = np.zeros_like(s_all)
        rolls = np.zeros_like(s_all)
        for i, s in enumerate(s_all):
            yaws[i], pitches[i], rolls[i] = self._profile_at(float(s))

        pos = np.zeros((len(s_all), 3), dtype=np.float64)
        idx0 = n_back  # s == 0.0
        pos[idx0] = self.origin

        # Integrate forward from s = 0
        for i in range(idx0, len(s_all) - 1):
            step = s_all[i + 1] - s_all[i]
            ym = 0.5 * (yaws[i] + yaws[i + 1])
            pm = 0.5 * (pitches[i] + pitches[i + 1])
            tang = np.array([cos(pm) * sin(ym), sin(pm), -cos(pm) * cos(ym)])
            pos[i + 1] = pos[i] + step * tang

        # Integrate backward from s = 0
        for i in range(idx0, 0, -1):
            step = s_all[i] - s_all[i - 1]
            ym = 0.5 * (yaws[i] + yaws[i - 1])
            pm = 0.5 * (pitches[i] + pitches[i - 1])
            tang = np.array([cos(pm) * sin(ym), sin(pm), -cos(pm) * cos(ym)])
            pos[i - 1] = pos[i] - step * tang

        self._spine_s = s_all
        self._spine_pos = pos
        self._spine_yaw = yaws
        self._spine_pitch = pitches
        self._spine_roll = rolls

    def sample_frame(self, s: float) -> tuple[np.ndarray, np.ndarray, float, float, float]:
        s_clamped = float(np.clip(s, self._spine_s[0], self._spine_s[-1]))
        idx = int(np.searchsorted(self._spine_s, s_clamped, side="right")) - 1
        idx = max(0, min(len(self._spine_s) - 2, idx))
        s0, s1 = self._spine_s[idx], self._spine_s[idx + 1]
        t = 0.0 if s1 <= s0 else (s_clamped - s0) / (s1 - s0)
        p = self._spine_pos[idx] * (1.0 - t) + self._spine_pos[idx + 1] * t
        yaw = self._spine_yaw[idx] + wrap_pi(self._spine_yaw[idx + 1] - self._spine_yaw[idx]) * t
        pitch = self._spine_pitch[idx] * (1.0 - t) + self._spine_pitch[idx + 1] * t
        roll = self._spine_roll[idx] * (1.0 - t) + self._spine_roll[idx + 1] * t
        return p, frame_from_angles(yaw, pitch, roll), yaw, pitch, roll

    def width_at(self, s: float) -> float:
        """Trackmania Stadium wide proportions (~4.5x car width) with flared catch zone."""
        if self.style == "funnel":
            u = max(0.0, min(1.0, s / max(1.0, self.length * 0.65)))
            return 6.2 * (1.0 - smoothstep(u)) + self.half_width * smoothstep(u)
        catch_len = min(10.0, self.length * 0.30)
        if s < catch_len:
            u = max(0.0, s / max(0.5, catch_len))
            return (self.half_width + 1.25) * (1.0 - smoothstep(u)) + self.half_width * smoothstep(u)
        return self.half_width

    def twist_offset_at(self, s: float, q: float) -> float:
        """Vertical surface offset at (s, q) for asymmetric corkscrew launch lip."""
        if abs(self.twist_lip) < 1e-5:
            return 0.0
        lip_start = self.length * 0.68
        if s <= lip_start:
            return 0.0
        ds = s - lip_start
        lip_span = max(2.0, self.length - lip_start)
        # Smooth quadratic ramp so slope reaches twist_lip at s = length on one side, -0.35*twist_lip on the other
        # q > 0 (right) vs q < 0 (left)
        q_norm = np.clip(q / max(1.0, self.half_width), -1.0, 1.0)
        asym = 0.5 * (q_norm + 0.30)  # asymmetric lift across width
        return asym * self.twist_lip * (ds * ds) / (2.0 * lip_span)

    def colliders(self) -> list[ColliderBox]:
        boxes: list[ColliderBox] = []
        slab_thick = 0.24
        step_target = 2.0 if self.style in ("wallride", "chicane", "corkscrew") else 2.6
        total_span = self.length + self.rear_ext
        n_seg = max(3, int(np.ceil(total_span / step_target)))
        s_grid = np.linspace(-self.rear_ext, self.length, n_seg + 1)

        catch_end = min(8.5, self.length * 0.28)
        boost_start = self.length * (0.28 if self.style in ("booster", "corkscrew", "rhythm") else 0.62)
        boost_end = self.length * 0.88

        for k in range(n_seg):
            s0, s1 = float(s_grid[k]), float(s_grid[k + 1])
            sm = 0.5 * (s0 + s1)
            half_len = 0.5 * (s1 - s0) + 0.05  # tiny overlap prevents seam snags
            pm, rot, yaw, pitch, roll = self.sample_frame(sm)
            hw = self.width_at(sm)

            if sm < catch_end:
                kind = "catch"
            elif boost_start <= sm <= boost_end and self.style != "finish":
                kind = "boost"
            else:
                kind = "deck"

            center = pm - rot[:, 1] * slab_thick
            boxes.append(
                ColliderBox(
                    f"isl{self.index}_d{k}",
                    center,
                    rot,
                    np.array([hw, slab_thick, half_len]),
                    0.46 if kind == "catch" else 0.56,
                    kind,
                )
            )

            # Vertical frictionless Trackmania Stadium guardrails (contacts flank capsule horizontally -> ZERO tire ramp-launch!)
            wall_cutoff = 0.56 if self.style == "corkscrew" else 0.90
            if sm < self.length * wall_cutoff:
                for side in (-1.0, 1.0):
                    rail_h = 1.35 if (self.style == "wallride" and side * self.turn_angle < 0.0) else 0.85
                    c_rail = pm + rot[:, 0] * (side * (hw + 0.16)) + rot[:, 1] * (rail_h * 0.5)
                    boxes.append(
                        ColliderBox(
                            f"isl{self.index}_rail{k}_{int(side)}",
                            c_rail,
                            rot,
                            np.array([0.16, rail_h * 0.5, half_len]),
                            0.02,
                            "wall",
                        )
                    )

        if self.deflector is not None:
            boxes.append(
                ColliderBox(
                    f"isl{self.index}_clip",
                    self.deflector.center,
                    self.deflector.rotation,
                    self.deflector.half_size,
                    0.02,
                    "clip",
                )
            )
        return boxes


def compute_catch_placement(cp: CarCheckpoint, pitch_cushion: float = 0.015) -> tuple[np.ndarray, float, float]:
    """Compute exact surface origin, yaw, and pitch so lowest incoming tire meets s=0 at t=0."""
    vel = cp.qvel[:3]
    vh = max(2.0, float(hypot(vel[0], vel[2])))
    yaw = atan2(float(vel[0]), float(-vel[2]))
    flight_slope = atan2(float(vel[1]), vh)
    pitch = float(np.clip(flight_slope + pitch_cushion, radians(-32.0), radians(24.0)))
    basis = frame_from_angles(yaw, pitch, 0.0)
    normal = basis[:, 1]
    forward = -basis[:, 2]

    # Reconstruct car world rotation from cp.qpos[3:7] (w, x, y, z)
    qw, qx, qy, qz = cp.qpos[3:7]
    rot = np.array(
        [
            [1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw), 2 * (qx * qz + qy * qw)],
            [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qx * qw)],
            [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw), 1 - 2 * (qx * qx + qy * qy)],
        ],
        dtype=np.float64,
    )
    com = cp.qpos[:3]
    susp = cp.qpos[7::2]  # spring0..3 positions (interleaved with axle0..3 in qpos[7..14])

    lowest_n = 1e9
    lead_f = -1e9
    for i, (wx, wy, wz) in enumerate(WHEEL_OFFSETS):
        w_local = np.array([wx, wy + susp[i], wz], dtype=np.float64)
        rel = rot @ w_local
        lowest_n = min(lowest_n, float(rel @ normal) - WHEEL_RADIUS)
        lead_f = max(lead_f, float(rel @ forward))

    # Place s=0 slightly under the front wheels so contact begins right at t=0
    origin = com + normal * (lowest_n - 0.008) + forward * (lead_f - 0.35)
    return origin, yaw, pitch


def solve_standard_island(
    index: int,
    style: str,
    cp_start: CarCheckpoint,
    ground_dur: float,
    cruise_speed: float,
    turn_deg: float,
    cruise_pitch_deg: float,
    exit_pitch_deg: float,
    max_bank_deg: float,
    vocal_accent: bool = False,
    section_kind: str = "verse",
    prev_boxes: list[ColliderBox] | None = None,
) -> tuple[RoadIsland, CarCheckpoint, list[SampledState], dict]:
    """Tune island length in MuJoCo so last_wheel_off hits ground_dur within +-4 ms."""
    if index == 0:
        origin = np.array([0.0, 0.0, 0.0], dtype=np.float64)
        yaw, pitch = 0.0, 0.0
    else:
        origin, yaw, pitch = compute_catch_placement(cp_start)

    vin = max(35.0, float(np.linalg.norm(cp_start.qvel[:3])))
    est_speed = 0.55 * vin + 0.45 * cruise_speed
    nom_len = max(7.0, ground_dur * est_speed - 1.35)
    length = nom_len
    hw = 4.25 if style == "rhythm" else (4.65 if style != "wallride" else 5.10)

    # Smooth Trackmania launch kickers capped at realistic ~2.8G concave load (prevents nose-up flips on short pads!)
    entry_deg = degrees(pitch)
    max_crest_drop = degrees((0.48 * GRAVITY * (0.28 * length)) / max(850.0, est_speed * est_speed))
    max_concave_up = min(14.5, max(4.5, degrees((2.8 * GRAVITY * (0.56 * length)) / max(850.0, est_speed * est_speed))))
    exit_pitch_deg = float(np.clip(exit_pitch_deg, max(-6.0, entry_deg - max_crest_drop * 1.4), min(16.5, entry_deg + max_concave_up)))
    cruise_pitch_deg = float(
        np.clip(
            cruise_pitch_deg,
            max(-9.0, entry_deg - max_crest_drop),
            min(entry_deg + max_concave_up * 0.72, max(entry_deg - max_crest_drop + 0.5, exit_pitch_deg)),
        )
    )
    exit_pitch_deg = float(np.clip(exit_pitch_deg, cruise_pitch_deg - max_crest_drop * 0.5, min(16.5, cruise_pitch_deg + max_concave_up)))

    arc_len = 0.64 * length
    max_lat_g = 0.50 if style == "wallride" else (0.52 if style == "chicane" else 0.55)
    phys_cap_deg = degrees((max_lat_g * GRAVITY * arc_len) / max(850.0, est_speed * est_speed))
    if style == "chicane":
        bounded_turn_deg = copysign(min(abs(turn_deg), max(6.0, phys_cap_deg)), turn_deg) if turn_deg != 0 else 0.0
        amp_rad = abs(radians(bounded_turn_deg)) * 0.34
        peak_curv = (pi * amp_rad) / max(12.0, 0.64 * length)
        max_bank_deg = min(12.0, degrees(atan2(est_speed * est_speed * peak_curv, GRAVITY)) * 0.85)
    else:
        bounded_turn_deg = copysign(min(abs(turn_deg), phys_cap_deg), turn_deg) if turn_deg != 0 else 0.0
        if abs(bounded_turn_deg) > 1.0 and arc_len > 4.0:
            curv = (1.28 * abs(radians(bounded_turn_deg))) / arc_len
            ideal_bank_deg = degrees(atan2(est_speed * est_speed * curv, GRAVITY))
            max_bank_deg = min(19.0 if style == "wallride" else 15.0, ideal_bank_deg * 0.80)
        else:
            max_bank_deg = 0.0

    best_island = None
    for attempt in range(4):
        island = RoadIsland(
            index=index,
            style=style,
            origin=origin,
            entry_yaw=yaw,
            entry_pitch=pitch,
            length=length,
            turn_angle=radians(bounded_turn_deg),
            cruise_pitch=radians(cruise_pitch_deg),
            exit_pitch=radians(exit_pitch_deg),
            max_bank=radians(max_bank_deg),
            half_width=hw,
            vocal_accent=vocal_accent,
            section_kind=section_kind,
            rear_ext=8.0 if index == 0 else (1.35 if style == "rhythm" else 2.0),
        )
        best_island = island
        if style == "finish":
            cp_end, samples, info = run_sim(
                (prev_boxes or []) + island.colliders(),
                cp_start,
                ground_dur,
                cruise_speed=cruise_speed * 0.72,
                air_stabilize=155.0,
            )
            return island, cp_end, samples, info

        sim_boxes = (prev_boxes or []) + island.colliders()
        stab = 190.0 if style == "funnel" else 110.0
        _, samples, info = run_sim(
            sim_boxes,
            cp_start,
            ground_dur + 0.14,
            cruise_speed=cruise_speed,
            air_stabilize=stab,
        )
        last_w = info["lastWheel"]
        if last_w is None:
            break
        err = last_w - ground_dur
        if abs(err) <= 0.005:
            break
        v_end = max(35.0, float(np.linalg.norm(samples[-1].vel)))
        length = float(np.clip(length - err * v_end * 0.85, nom_len * 0.65, nom_len * 1.35))

    assert best_island is not None
    cp_off, samples_off, info_off = run_sim(
        (prev_boxes or []) + best_island.colliders(),
        cp_start,
        ground_dur,
        cruise_speed=cruise_speed,
        air_stabilize=190.0 if style == "funnel" else 110.0,
    )
    return best_island, cp_off, samples_off, info_off


def solve_corkscrew_stunt(
    index: int,
    cp_start: CarCheckpoint,
    ground_dur: float,
    flight_dur: float,
    cruise_speed: float,
    roll_dir: float,
    exit_pitch_deg: float,
    vocal_accent: bool = False,
    section_kind: str = "drop",
    prev_boxes: list[ColliderBox] | None = None,
) -> tuple[RoadIsland, CarCheckpoint, list[SampledState], dict] | None:
    """Search split-lip twist angle so the car executes a clean 360-deg free-flight barrel roll."""
    origin, yaw, pitch = compute_catch_placement(cp_start) if index > 0 else (np.zeros(3), 0.0, 0.0)
    entry_deg = degrees(pitch)
    exit_pitch_deg = float(np.clip(exit_pitch_deg, 8.0, 15.5))
    c_deg = float(np.clip(2.0, entry_deg - 2.5, exit_pitch_deg - 1.0))
    vin = max(40.0, float(np.linalg.norm(cp_start.qvel[:3])))
    nom_len = max(16.0, ground_dur * (0.5 * vin + 0.5 * cruise_speed) - 1.3)
    length = nom_len
    # Calibrate length once with zero twist so takeoff aligns tightly with ground_dur
    cal_isl = RoadIsland(index, "booster", origin, yaw, pitch, length, cruise_pitch=radians(c_deg), exit_pitch=radians(exit_pitch_deg), half_width=3.6, rear_ext=10.0 if index == 0 else 2.4)
    _, cal_st, cal_info = run_sim((prev_boxes or []) + cal_isl.colliders(), cp_start, ground_dur + 0.14, cruise_speed=cruise_speed, record_stride=8, air_stabilize=120.0)
    if cal_info["lastWheel"] is not None:
        length = float(np.clip(length - (cal_info["lastWheel"] - ground_dur) * max(40.0, float(np.linalg.norm(cal_st[-1].vel))) * 0.85, nom_len * 0.75, nom_len * 1.25))

    best_candidate = None
    best_score = 1e9

    for mag in np.linspace(0.36, 1.28, 16):
        twist = roll_dir * float(mag)
        isl = RoadIsland(
            index=index,
            style="corkscrew",
            origin=origin,
            entry_yaw=yaw,
            entry_pitch=pitch,
            length=length,
            turn_angle=0.0,
            cruise_pitch=radians(c_deg),
            exit_pitch=radians(exit_pitch_deg),
            half_width=3.6,
            twist_lip=twist,
            vocal_accent=vocal_accent,
            section_kind=section_kind,
            rear_ext=10.0 if index == 0 else 2.4,
        )
        boxes = (prev_boxes or []) + isl.colliders()
        cp_land, states, info = run_sim(
            boxes,
            cp_start,
            ground_dur + flight_dur,
            cruise_speed=cruise_speed,
            record_stride=8,
            air_stabilize=0.0,
        )
        lw = info["lastWheel"]
        if lw is None or abs(lw - ground_dur) > 0.14:
            continue
        air_states = [s for s in states if s.t >= lw]
        if len(air_states) < 4:
            continue
        rolls = np.unwrap([atan2(float(s.rot[1, 0]), float(s.rot[1, 1])) for s in air_states])
        total_turns = abs(rolls[-1] - rolls[0]) / (2.0 * pi)
        end_rot = states[-1].rot
        end_vel = states[-1].vel
        up_dot = float(end_rot[1, 1])
        vel_yaw = atan2(float(end_vel[0]), float(-end_vel[2]))
        car_yaw = atan2(float(-end_rot[0, 2]), float(end_rot[2, 2]))
        yaw_err = abs(wrap_pi(car_yaw - vel_yaw))

        if 0.84 <= total_turns <= 1.16 and up_dot > 0.86 and yaw_err < 0.25:
            c_orig, c_yaw, c_pitch = compute_catch_placement(cp_land, pitch_cushion=0.02)
            catcher = RoadIsland(index + 1, "funnel", c_orig, c_yaw, c_pitch, 42.0, exit_pitch=radians(6.0), half_width=4.95)
            _, c_states, c_info = run_sim(catcher.colliders(), cp_land, 0.75, cruise_speed=cruise_speed, record_stride=10, air_stabilize=195.0)
            c_min_up = min(float(s.rot[1, 1]) for s in c_states)
            if c_info["firstCatch"] is None or c_info["firstCatch"] > 0.045 or float(c_states[-1].rot[1, 1]) < 0.94 or c_min_up < 0.82:
                continue
            score = abs(total_turns - 0.98) * 3.0 + (1.0 - up_dot) * 2.0 + yaw_err
            if score < best_score:
                best_score = score
                best_candidate = (isl, total_turns)

    if best_candidate is None:
        return None

    isl, turns = best_candidate
    cp_off, samples_ground, info_g = run_sim(
        (prev_boxes or []) + isl.colliders(),
        cp_start,
        ground_dur,
        cruise_speed=cruise_speed,
        air_stabilize=0.0,
    )
    info_g["barrelTurns"] = round(float(turns), 3)
    return isl, cp_off, samples_ground, info_g


def solve_corner_strike_stunt(
    index: int,
    cp_start: CarCheckpoint,
    ground_dur: float,
    flight_dur: float,
    cruise_speed: float,
    exit_pitch_deg: float,
    target_turns: int = 1,
    vocal_accent: bool = True,
    section_kind: str = "drop",
    prev_boxes: list[ColliderBox] | None = None,
    clip_delay_sec: float = 0.22,
) -> tuple[RoadIsland, CarCheckpoint, list[SampledState], dict] | None:
    """Place an aerial corner-strike deflector plate and verify recoverable N-turn flat spin."""
    origin, yaw, pitch = compute_catch_placement(cp_start) if index > 0 else (np.zeros(3), 0.0, 0.0)
    entry_deg = degrees(pitch)
    exit_pitch_deg = float(np.clip(exit_pitch_deg, max(4.0, entry_deg + 2.0), min(13.5, entry_deg + 14.0)))
    c_deg = float(np.clip(2.0, min(entry_deg, exit_pitch_deg), max(entry_deg, exit_pitch_deg)))
    vin = max(42.0, float(np.linalg.norm(cp_start.qvel[:3])))
    length = max(13.0, ground_dur * (0.5 * vin + 0.5 * cruise_speed) - 1.3)

    base_isl = RoadIsland(
        index=index,
        style="booster",
        origin=origin,
        entry_yaw=yaw,
        entry_pitch=pitch,
        length=length,
        turn_angle=0.0,
        cruise_pitch=radians(c_deg),
        exit_pitch=radians(min(16.5, exit_pitch_deg)),
        half_width=4.65,
        vocal_accent=vocal_accent,
        section_kind=section_kind,
        rear_ext=2.4,
    )
    base_boxes = (prev_boxes or []) + base_isl.colliders()
    cp_off, samples_ground, info_g = run_sim(
        base_boxes, cp_start, ground_dur, cruise_speed=cruise_speed, air_stabilize=130.0
    )
    for sg in samples_ground:
        if sg.grounded:
            svh = float(hypot(sg.vel[0], sg.vel[2]))
            if svh > 4.0:
                sfwd = -sg.rot[:, 2]
                if float((sfwd[0] * sg.vel[0] + sfwd[2] * sg.vel[2]) / svh) < 0.72 or float(sg.rot[1, 1]) < 0.74:
                    return None

    # Probe free flight right at the target mid-air Mark timestamp (0.14..0.22s after takeoff)!
    probe_delay = float(np.clip(clip_delay_sec, 0.13, max(0.22, flight_dur - 0.55)))
    _, probe_states, _ = run_sim([], cp_off, probe_delay, cruise_speed=cruise_speed, record_stride=2)
    st_hit = probe_states[-1]
    car_pos = st_hit.com
    car_vel = st_hit.vel
    vh_hit = max(5.0, float(hypot(car_vel[0], car_vel[2])))
    vel_yaw = atan2(float(car_vel[0]), float(-car_vel[2]))
    vel_pitch = atan2(float(car_vel[1]), vh_hit)
    basis_hit = frame_from_angles(vel_yaw, vel_pitch, 0.0)
    right_vec = basis_hit[:, 0]
    up_vec = basis_hit[:, 1]

    best = None
    best_score = 1e9

    def plate_rot(dyaw: float) -> np.ndarray:
        c, s = cos(dyaw), sin(dyaw)
        ry = np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float64)
        return basis_hit @ ry

    def eval_plate(dyaw: float, lat: float) -> tuple[float, DeflectorPlate, float, float] | None:
        # Flight-plane-aligned Trackmania deflector slab at CG height -> up~0.99, 60 m/s pure flat spin!
        p_rot = plate_rot(dyaw)
        p_center = car_pos + right_vec * lat + up_vec * 0.06
        plate = DeflectorPlate(p_center, p_rot, np.array([1.15, 0.85, 0.16]))
        clip_box = ColliderBox(f"isl{index}_clip", plate.center, plate.rotation, plate.half_size, 0.02, "clip")

        cp_land, air_states, air_info = run_sim(
            [clip_box], cp_off, flight_dur, cruise_speed=cruise_speed, record_stride=8
        )
        if air_info["firstClip"] is None:
            return None
        end_st = air_states[-1]
        up_dot = float(end_st.rot[1, 1])
        fwd_spd = float(hypot(end_st.vel[0], end_st.vel[2]))
        if up_dot < 0.88 or fwd_spd < 44.0:
            return None

        yaws = np.unwrap([atan2(float(-s.rot[0, 2]), float(s.rot[2, 2])) for s in air_states])
        turns = abs(yaws[-1] - yaws[0]) / (2.0 * pi)
        # Prefer slight under-rotation (k - 0.34 .. k + 0.06) so residual yaw inertia carries the car
        # cleanly INTO 0 deg forward on touchdown!
        nearest_k = int(round(turns + 0.14))
        if nearest_k < 1 or nearest_k > 3:
            return None
        if not (nearest_k - 0.36 <= turns <= nearest_k + 0.08):
            return None

        f_orig, f_yaw, f_pitch = compute_catch_placement(cp_land, pitch_cushion=0.02)
        funnel = RoadIsland(
            index=index + 1,
            style="funnel",
            origin=f_orig,
            entry_yaw=f_yaw,
            entry_pitch=f_pitch,
            length=58.0,
            exit_pitch=radians(6.0),
            half_width=4.95,
        )
        _, f_states, f_info = run_sim(
            funnel.colliders(), cp_land, 0.95, cruise_speed=cruise_speed, record_stride=10, air_stabilize=195.0
        )
        if f_info["firstCatch"] is None or f_info["firstCatch"] > 0.048:
            return None
        rec_st = f_states[-1]
        rec_up = float(rec_st.rot[1, 1])
        rec_min_up = min(float(s.rot[1, 1]) for s in f_states)
        rec_vyaw = atan2(float(rec_st.vel[0]), float(-rec_st.vel[2]))
        rec_cyaw = atan2(float(-rec_st.rot[0, 2]), float(rec_st.rot[2, 2]))
        align_err = abs(wrap_pi(rec_cyaw - rec_vyaw))
        second_half = f_states[len(f_states) // 2 :]
        min_half_align = min(
            float((-s.rot[0, 2] * s.vel[0] - s.rot[2, 2] * s.vel[2]) / max(1.0, hypot(s.vel[0], s.vel[2])))
            for s in second_half
        )
        end_wy = abs(float(rec_st.angvel[1]))
        if rec_up > 0.92 and rec_min_up > 0.80 and align_err < 0.36 and min_half_align > 0.62 and end_wy < 1.15 and float(hypot(rec_st.vel[0], rec_st.vel[2])) > 42.0:
            score = align_err * 4.5 + (1.0 - rec_up) * 3.0 + 0.3 * end_wy - 0.06 * min(2.2, turns)
            return (score, plate, turns, air_info["firstClip"])
        return None

    # Stage 1: Coarse scan covering crisp grazing 360-deg (1.42..1.52 rad, lat 1.12..1.38) AND 720-deg (1.22..1.38 rad, lat 1.46..1.72)!
    yaw_grid = (1.46, -1.46, 1.40, -1.40, 1.32, -1.32, 1.22, -1.22, 1.50, -1.50)
    off_grid = (-1.66, 1.66, -1.50, 1.50, -1.32, 1.32, -1.20, 1.20, -1.12, 1.12)
    seeds: list[tuple[float, float]] = []

    for dyaw in yaw_grid:
        for lat in off_grid:
            p_rot = plate_rot(dyaw)
            p_center = car_pos + right_vec * lat + up_vec * 0.06
            plate = DeflectorPlate(p_center, p_rot, np.array([1.15, 0.85, 0.16]))
            clip_box = ColliderBox(f"isl{index}_clip", plate.center, plate.rotation, plate.half_size, 0.02, "clip")
            _, air_states, air_info = run_sim([clip_box], cp_off, flight_dur, cruise_speed=cruise_speed, record_stride=12)
            if air_info["firstClip"] is None:
                continue
            end_st = air_states[-1]
            if float(end_st.rot[1, 1]) > 0.86 and float(hypot(end_st.vel[0], end_st.vel[2])) > 44.0:
                yaws = np.unwrap([atan2(float(-s.rot[0, 2]), float(s.rot[2, 2])) for s in air_states])
                turns = abs(yaws[-1] - yaws[0]) / (2.0 * pi)
                if 0.65 <= turns <= 3.15:
                    seeds.append((dyaw, lat))

    # Stage 2: Fine millimeter sweep around pure-flat seeds to nail straight-out Funnel catch!
    for dyaw, lat0 in seeds[:8]:
        for dlat in np.linspace(-0.14, 0.14, 13):
            res = eval_plate(dyaw, lat0 + float(dlat))
            if res is not None and res[0] < best_score:
                best_score = res[0]
                best = (res[1], res[2], res[3])
        if best is not None and best_score < 0.35:
            break

    if best is None:
        return None

    plate, turns, clip_t = best
    base_isl.deflector = plate
    info_g["spinTurns"] = round(float(turns), 3)
    info_g["clipOffsetSec"] = round(float(clip_t), 4)
    return base_isl, cp_off, samples_ground, info_g
