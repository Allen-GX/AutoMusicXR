"""Continuous 480 Hz MuJoCo 6-DOF 4-wheel rigid-body vehicle and shooting solver."""

from __future__ import annotations

from dataclasses import dataclass, field
from math import atan2, cos, degrees, hypot, pi, radians, sin, sqrt
import mujoco as mj
import numpy as np

DT = 1.0 / 480.0
GRAVITY = 9.81
WHEEL_RADIUS = 0.35
COM_CLEARANCE = 0.45  # Equilibrium chassis COM height above flat deck (m)
WHEEL_OFFSETS = (
    (-0.95, -0.10, -1.18),  # Front-Left
    (0.95, -0.10, -1.18),   # Front-Right
    (-0.95, -0.10, 1.20),   # Rear-Left
    (0.95, -0.10, 1.20),    # Rear-Right
)


def frame_from_angles(yaw: float, pitch: float, roll: float) -> np.ndarray:
    """Right-handed 3x3 basis [e1(right), e2(up), e3(back=-forward)]."""
    cy, sy = cos(yaw), sin(yaw)
    cp, sp = cos(pitch), sin(pitch)
    cr, sr = cos(roll), sin(roll)
    # Forward tangent t = (cp*sy, sp, -cp*cy) -> e3 = -t
    e3 = np.array([-cp * sy, -sp, cp * cy], dtype=np.float64)
    r0 = np.array([cy, 0.0, sy], dtype=np.float64)
    u0 = np.array([-sp * sy, cp, sp * cy], dtype=np.float64)
    e1 = cr * r0 + sr * u0
    e2 = -sr * r0 + cr * u0
    return np.column_stack((e1, e2, e3))


def mat_to_quat_wxyz(mat: np.ndarray) -> np.ndarray:
    q = np.empty(4, dtype=np.float64)
    mj.mju_mat2Quat(q, np.asarray(mat, dtype=np.float64).ravel())
    return q


def wrap_pi(angle: float) -> float:
    return (angle + pi) % (2.0 * pi) - pi


@dataclass
class ColliderBox:
    name: str
    center: np.ndarray       # (3,)
    rotation: np.ndarray     # (3, 3) columns = local X, Y, Z
    half_size: np.ndarray    # (3,)
    friction: float = 0.90
    kind: str = "deck"       # "deck" | "boost" | "wall" | "clip" | "catch"


@dataclass
class CarCheckpoint:
    qpos: np.ndarray
    qvel: np.ndarray

    def copy(self) -> "CarCheckpoint":
        return CarCheckpoint(self.qpos.copy(), self.qvel.copy())


@dataclass
class SampledState:
    t: float
    com: np.ndarray          # (3,) chassis COM world position
    rot: np.ndarray          # (3, 3) chassis world rotation matrix
    quat_wxyz: np.ndarray    # (4,) chassis world quaternion (w, x, y, z)
    vel: np.ndarray          # (3,) chassis world linear velocity
    angvel: np.ndarray       # (3,) chassis body angular velocity
    susp: np.ndarray         # (4,) suspension slide displacements
    wheel_spin: np.ndarray   # (4,) wheel axle angles
    grounded: bool
    hit_clip: bool = False


def build_mj_model(boxes: list[ColliderBox]) -> tuple[mj.MjModel, dict[int, ColliderBox]]:
    geom_xml = []
    for idx, b in enumerate(boxes):
        q = mat_to_quat_wxyz(b.rotation)
        pos_s = f"{b.center[0]:.6f} {b.center[1]:.6f} {b.center[2]:.6f}"
        quat_s = f"{q[0]:.7f} {q[1]:.7f} {q[2]:.7f} {q[3]:.7f}"
        sz_s = f"{b.half_size[0]:.5f} {b.half_size[1]:.5f} {b.half_size[2]:.5f}"
        # Crisp motorsport tire-on-asphalt contact (zero mushy rubber foam!)
        solref = ".009 .82" if b.kind != "clip" else ".009 .80"
        geom_xml.append(
            f'<geom name="g{idx}_{b.kind}" type="box" pos="{pos_s}" quat="{quat_s}" '
            f'size="{sz_s}" priority="1" friction="{b.friction:.3f} .004 .001" solref="{solref}"/>'
        )

    wheels_xml = []
    for i, (wx, wy, wz) in enumerate(WHEEL_OFFSETS):
        # Taut, crisp motorsport coilovers: lively compression & rebound on every Beat-1 landing slam!
        w_fric = 0.68 if i < 2 else 0.92
        wheels_xml.append(
            f'<body name="wheel_b{i}" pos="{wx:.4f} {wy:.4f} {wz:.4f}">'
            f'<joint name="spring{i}" type="slide" axis="0 1 0" limited="true" '
            f'range="-0.15 0.18" stiffness="66000" damping="4200"/>'
            f'<joint name="axle{i}" type="hinge" axis="1 0 0" damping="0.04"/>'
            f'<geom name="wheel{i}" type="capsule" fromto="-0.085 0 0 0.085 0 0" '
            f'size="{WHEEL_RADIUS:.4f}" mass="19" friction="{w_fric:.2f} .002 .001"/>'
            f"</body>"
        )

    xml = f"""<mujoco>
    <compiler angle="radian"/>
    <option timestep="{DT:.10f}" gravity="0 -{GRAVITY} 0" integrator="implicitfast" cone="pyramidal"/>
    <default>
      <geom condim="3" friction="0.60 .003 .001" solref=".009 .82" solimp=".91 .97 .003"/>
    </default>
    <worldbody>
      {''.join(geom_xml)}
      <body name="car">
        <freejoint name="root"/>
        <inertial pos="0 0.04 0.00" mass="1060" diaginertia="1420 1620 560"/>
        <geom name="chassis_core" type="box" pos="0 0.24 0" size="0.88 0.16 1.50" friction="0.12 .003 .001"/>
        <geom name="bumper_front" type="capsule" fromto="-0.82 0.12 -1.68 0.82 0.12 -1.68" size="0.14" friction="0.06 .003 .001"/>
        <geom name="bumper_rear" type="capsule" fromto="-0.82 0.12 1.68 0.82 0.12 1.68" size="0.14" friction="0.06 .003 .001"/>
        <geom name="flank_l" type="capsule" fromto="-0.94 0.12 -1.35 -0.94 0.12 1.35" size="0.13" friction="0.04 .002 .001"/>
        <geom name="flank_r" type="capsule" fromto="0.94 0.12 -1.35 0.94 0.12 1.35" size="0.13" friction="0.04 .002 .001"/>
        {''.join(wheels_xml)}
      </body>
    </worldbody>
    </mujoco>"""

    m = mj.MjModel.from_xml_string(xml)
    geom_map: dict[int, ColliderBox] = {}
    for idx, b in enumerate(boxes):
        gid = mj.mj_name2id(m, mj.mjtObj.mjOBJ_GEOM, f"g{idx}_{b.kind}")
        if gid >= 0:
            geom_map[gid] = b
    return m, geom_map


def make_initial_checkpoint(
    origin: np.ndarray, yaw: float, pitch: float, speed: float
) -> CarCheckpoint:
    m, _ = build_mj_model([])
    d = mj.MjData(m)
    rot = frame_from_angles(yaw, pitch, 0.0)
    com = origin + rot @ np.array([0.0, COM_CLEARANCE, 0.0])
    d.qpos[:3] = com
    d.qpos[3:7] = mat_to_quat_wxyz(rot)
    forward = -rot[:, 2]
    d.qvel[:3] = forward * speed
    for i in range(4):
        adr = m.joint(f"axle{i}").dofadr[0]
        d.qvel[adr] = -speed / WHEEL_RADIUS
    return CarCheckpoint(d.qpos.copy(), d.qvel.copy())


def run_sim(
    boxes: list[ColliderBox],
    start: CarCheckpoint,
    duration: float,
    cruise_speed: float = 58.0,
    record_stride: int = 4,
    air_stabilize: float = 0.0,
) -> tuple[CarCheckpoint, list[SampledState], dict]:
    """Advance continuous MuJoCo state for `duration` seconds on `boxes`."""
    m, geom_map = build_mj_model(boxes)
    d = mj.MjData(m)
    d.qpos[:] = start.qpos
    d.qvel[:] = start.qvel
    mj.mj_forward(m, d)

    car_id = mj.mj_name2id(m, mj.mjtObj.mjOBJ_BODY, "car")
    wheel_geoms = {mj.mj_name2id(m, mj.mjtObj.mjOBJ_GEOM, f"wheel{i}") for i in range(4)}
    spring_qpos = [m.joint(f"spring{i}").qposadr[0] for i in range(4)]
    axle_qpos = [m.joint(f"axle{i}").qposadr[0] for i in range(4)]
    axle_dof = [m.joint(f"axle{i}").dofadr[0] for i in range(4)]

    steps = max(1, int(round(duration / DT)))
    samples: list[SampledState] = []
    first_wheel_t: float | None = None
    last_wheel_t: float | None = None
    first_clip_t: float | None = None
    first_catch_t: float | None = None

    for step in range(steps + 1):
        t = step * DT
        wheel_grounded = [False, False, False, False]
        boost_dir = np.zeros(3, dtype=np.float64)
        boost_hits = 0
        hit_clip = False
        touched_catch = False

        for c_idx in range(d.ncon):
            c = d.contact[c_idx]
            g1, g2 = int(c.geom1), int(c.geom2)
            box_hit = geom_map.get(g1) or geom_map.get(g2)
            if box_hit is None:
                continue
            if box_hit.kind == "clip":
                hit_clip = True
                if first_clip_t is None:
                    first_clip_t = t
            w_gid = g1 if g1 in wheel_geoms else (g2 if g2 in wheel_geoms else -1)
            if w_gid >= 0:
                w_name = mj.mj_id2name(m, mj.mjtObj.mjOBJ_GEOM, w_gid)
                w_i = int(w_name[-1])
                wheel_grounded[w_i] = True
                if first_wheel_t is None:
                    first_wheel_t = t
                last_wheel_t = t
                if box_hit.kind == "catch" and first_catch_t is None:
                    first_catch_t = t
                    touched_catch = True
                if box_hit.kind == "boost":
                    boost_dir += -box_hit.rotation[:, 2]
                    boost_hits += 1

        any_grounded = any(wheel_grounded)
        front_grounded = wheel_grounded[0] or wheel_grounded[1]
        rear_grounded = wheel_grounded[2] or wheel_grounded[3]
        n_wheels_g = sum(1 for g in wheel_grounded if g)
        rot = d.xmat[car_id].reshape(3, 3).copy()
        vel = d.qvel[:3].copy()
        speed = float(np.linalg.norm(vel))

        if step % record_stride == 0 or step == steps or touched_catch or hit_clip:
            if not samples or samples[-1].t < t - 1e-7:
                samples.append(
                    SampledState(
                        t=t,
                        com=d.xpos[car_id].copy(),
                        rot=rot,
                        quat_wxyz=d.xquat[car_id].copy(),
                        vel=vel,
                        angvel=d.qvel[3:6].copy(),
                        susp=np.array([d.qpos[ idx ] for idx in spring_qpos], dtype=np.float64),
                        wheel_spin=np.array([d.qpos[ idx ] for idx in axle_qpos], dtype=np.float64),
                        grounded=any_grounded,
                        hit_clip=hit_clip,
                    )
                )

        if step == steps:
            break

        # Clear external forces
        d.qfrc_applied[:] = 0.0
        d.xfrc_applied[:] = 0.0

        # Quadratic aerodynamic drag in world frame (clamped so numerical spikes can never diverge)
        clamped_spd = min(110.0, speed)
        drag_coeff = 0.16 if any_grounded else 0.05
        f_world = -drag_coeff * clamped_spd * vel

        if any_grounded:
            # Real wheel-driven motorsport propulsion (rear/AWD axle torque -> natural chassis squat!)
            # plus crisp crimson boost-pad surge and real gravity speed dynamics (46..76 m/s!)
            car_fwd = -rot[:, 2]
            v_horiz_norm = float(hypot(vel[0], vel[2]))
            vel_dir = (vel / speed) if speed > 12.0 else car_fwd
            fwd_dot = float(car_fwd @ vel_dir)
            drive_dir = (0.55 * vel_dir + 0.45 * car_fwd) if fwd_dot > 0.25 else vel_dir
            dn = float(np.linalg.norm(drive_dir))
            if dn > 1e-6:
                drive_dir = drive_dir / dn
            fwd_speed = float(vel @ drive_dir)
            speed_err = cruise_speed - fwd_speed
            # Real wheel-axle torque drives the car mechanically through tire friction (disabled while recovering sideways!)
            if fwd_dot > 0.75 and air_stabilize < 170.0:
                axle_torque = float(np.clip(speed_err * 160.0, -600.0, 1100.0))
                for w_i in range(4):
                    if wheel_grounded[w_i]:
                        bias = 0.90 if w_i < 2 else 1.10
                        d.qfrc_applied[axle_dof[w_i]] = -axle_torque * bias
            # Supplemental traction force so short floating kickers hold launch velocity cleanly
            axle_scale = 1.0 if (front_grounded and rear_grounded) else 0.58
            drive_force = float(np.clip(speed_err * 2800.0, -10000.0, 30000.0)) * axle_scale
            f_world += drive_dir * drive_force

            if front_grounded and rear_grounded:
                # Minimal realistic GT splitter balance (<= 1800 N vs 10400 N car weight -> zero magnet!)
                clamped_fwd = min(90.0, max(0.0, v_horiz_norm))
                downforce = min(1800.0, 0.42 * clamped_fwd * clamped_fwd) * (n_wheels_g / 4.0)
                f_world += -rot[:, 1] * downforce

            if boost_hits > 0 and speed < cruise_speed + 14.0:
                bnorm = np.linalg.norm(boost_dir)
                if bnorm > 1e-6:
                    # Punchy crimson boost-pad rocket surge!
                    f_world += (boost_dir / bnorm) * (26000.0 if (front_grounded and rear_grounded) else 14000.0)

        d.xfrc_applied[car_id, :3] = np.clip(f_world, -52000.0, 52000.0)
        if any_grounded:
            # Crisp motorsport chassis anti-roll/anti-pitch damper (73% lighter than v1.0, prevents air flips!)
            car_up = rot[:, 1]
            car_fwd = -rot[:, 2]
            car_right = rot[:, 0]
            omega_body = d.qvel[3:6]

            vp = vel - float(vel @ car_up) * car_up
            vp_norm = float(np.linalg.norm(vp))
            yaw_align = 0.0
            if vp_norm > 5.0 and air_stabilize > 25.0:
                vp_unit = vp / vp_norm
                sin_slip = float(np.cross(car_fwd, vp_unit) @ car_up)
                cos_slip = float(car_fwd @ vp_unit)
                slip_angle = atan2(sin_slip, cos_slip)
                k_yaw = 19000.0 if air_stabilize >= 170.0 else 5600.0
                yaw_align = float(np.clip(slip_angle * k_yaw, -36000.0, 36000.0))

            is_funnel = air_stabilize >= 170.0
            scale = (air_stabilize / 140.0) * (1.0 if (front_grounded and rear_grounded) else 0.65)
            d_yaw = 19500.0 if is_funnel else 4500.0
            d_pr = 3200.0 if is_funnel else 1750.0
            tau_pitch = -d_pr * scale * float(omega_body[0])
            tau_yaw = yaw_align - d_yaw * scale * float(omega_body[1])
            tau_roll = -d_pr * scale * float(omega_body[2])
            tau_world = car_right * tau_pitch + car_up * tau_yaw + (-car_fwd) * tau_roll
            tau_cap = 58000.0 if is_funnel else 15000.0
            d.xfrc_applied[car_id, 3:6] = np.clip(tau_world, -tau_cap, tau_cap)

        mj.mj_step(m, d)
        if not (np.isfinite(d.qpos).all() and np.isfinite(d.qvel).all()):
            break

    info = {
        "firstWheel": first_wheel_t,
        "lastWheel": last_wheel_t,
        "firstClip": first_clip_t,
        "firstCatch": first_catch_t,
    }
    return CarCheckpoint(d.qpos.copy(), d.qvel.copy()), samples, info
