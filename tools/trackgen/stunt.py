"""Bake an offset impact, free rotation and physical catch with a free-joint car."""

from math import asin, atan2, cos, degrees, pi, sin
import mujoco as mj
import numpy as np

DT = 1 / 480
COM_HEIGHT = 0.55
SPEED_LIMIT = 51.0


def ry(angle):
    return np.array(
        [[cos(angle), 0, sin(angle)], [0, 1, 0], [-sin(angle), 0, cos(angle)]]
    )


def rx(angle):
    return np.array(
        [[1, 0, 0], [0, cos(angle), -sin(angle)], [0, sin(angle), cos(angle)]]
    )


def quat(matrix):
    result = np.empty(4)
    mj.mju_mat2Quat(result, matrix.ravel())
    return result


def xyz(values):
    return " ".join(f"{v:.8f}" for v in values)


def box(name, position, orientation, size, friction):
    return f'<geom name="{name}" type="box" pos="{xyz(position)}" quat="{xyz(quat(orientation))}" size="{xyz(size)}" priority="1" friction="{friction} .005 .001"/>'


def model(obstacles):
    wheels = "".join(
        f"""<body pos="{x} -.23 {z}">
        <joint name="spring{i}" type="slide" axis="0 1 0" limited="true" range="-.055 .085" stiffness="62000" damping="2700"/>
        <joint name="axle{i}" type="hinge" axis="1 0 0" damping=".12"/>
        <geom name="wheel{i}" type="cylinder" size=".32 .135" quat=".70710678 0 .70710678 0" mass="17"/>
        </body>"""
        for i, (x, z) in enumerate(
            ((-0.93, -1.14), (0.93, -1.14), (-0.93, 1.19), (0.93, 1.19))
        )
    )
    return mj.MjModel.from_xml_string(
        f"""<mujoco><compiler angle="radian"/>
        <option timestep="{DT}" gravity="0 -9.81 0" integrator="implicitfast" cone="elliptic"/>
        <default><geom condim="4" friction=".85 .005 .001" solref=".006 .85" solimp=".95 .99 .001"/></default>
        <worldbody>{''.join(obstacles)}<body name="car"><freejoint/>
        <inertial pos="0 0 0" mass="1020" diaginertia="1350 1500 470"/>
        <geom name="shell" type="box" size=".96 .23 1.76"/>{wheels}</body></worldbody></mujoco>"""
    )


def simulate(obstacles, speed, up, total, save=False):
    m = model([box(*b) for b in obstacles])
    d = mj.MjData(m)
    launch = rx(atan2(up, speed))
    d.qpos[:3] = launch @ np.array([0.0, COM_HEIGHT, 0.0])
    d.qpos[3:7] = quat(launch)
    axles = [m.joint(f"axle{i}").dofadr[0] for i in range(4)]
    d.qvel[axles] = -speed / 0.32
    d.qvel[:3] = [0, up, -speed]
    mj.mj_forward(m, d)
    times, states, hit, catch = [], [], [], []
    turns = 0.0
    for j in range(round(total / DT) + 1):
        if save and (j % 4 == 0 or j == round(total / DT)):
            times.append(j * DT)
            states.append(
                (d.xpos[1].copy(), d.xmat[1].reshape(3, 3).copy(), d.qvel[:3].copy())
            )
        wheel_contact = False
        for c in d.contact:
            names = [mj.mj_id2name(m, mj.mjtObj.mjOBJ_GEOM, k) for k in c.geom]
            if "clip" in names:
                hit.append((j * DT, names[-1]))
            if any(n.startswith("catch") for n in names) and any(
                n.startswith("wheel") for n in names
            ):
                wheel_contact = True
        if wheel_contact:
            catch.append(j * DT)
        for axle in axles[2:]:
            d.qfrc_applied[axle] = (
                -240 if wheel_contact and -d.qvel[axle] < SPEED_LIMIT / 0.32 else 0.0
            )
        turns += np.linalg.norm(d.qvel[3:6]) * DT / (2 * pi)
        if j < round(total / DT):
            mj.mj_step(m, d)
    return (
        d.xpos[1].copy(),
        d.xmat[1].reshape(3, 3).copy(),
        d.qvel[:6].copy(),
        turns,
        hit,
        catch,
        times,
        states,
    )


def impact_plate(speed, up, yaw, offset):
    delay = 0.21
    tilt = ry(yaw)
    center = np.array(
        [offset, COM_HEIGHT + up * delay - 4.905 * delay**2, -speed * delay]
    )
    return ("clip", center, tilt, np.array([0.76, 0.45, 0.16]), 0.26)


def catch_tiles(pos, rot, velocity):
    heading = atan2(velocity[0], -velocity[2])
    level = ry(-heading)
    slope = atan2(velocity[1], np.hypot(velocity[0], velocity[2])) + 0.055
    normal = (level @ rx(slope))[:, 1]
    # Bring the actual lowest tire to the upper plane at the selected music sample.
    wheels = np.array([[x, -0.23, z] for x in (-0.93, 0.93) for z in (-1.14, 1.19)])
    lowest = min((rot @ w) @ normal for w in wheels) - 0.32
    origin = pos + lowest * normal
    result = []
    cursor = origin + (level @ rx(slope))[:, 2] * 3.0
    for i in range(14):
        # Several short, cambered catching plates with a visible outer retaining rail.
        angle = heading + min(i, 6) * 0.010
        mat = ry(-angle) @ rx(slope * max(0.0, 1 - i / 9))
        forward = -mat[:, 2]
        center = cursor + forward * 5.0 - mat[:, 1] * 0.17
        result.append((f"catch{i}", center, mat, np.array([7.0, 0.17, 5.04]), 0.50))
        result.append(
            (
                f"rail{i}",
                center + mat[:, 0] * 6.92 + mat[:, 1] * 0.48,
                mat,
                np.array([0.11, 0.5, 5.04]),
                0.7,
            )
        )
        cursor = cursor + forward * 10
    return result


def choose(speed, up, flight, tail):
    choices = []
    for yaw in (
        0.95,
        1.18,
        0.65,
        0.35,
        -0.95,
        -1.18,
        -0.65,
        -0.35,
        1.28,
        -1.28,
        0.89,
        -0.89,
        1.08,
        -1.08,
        0.55,
        -0.55,
        0.82,
        -0.82,
    ):
        for offset in (
            -1.0,
            1.0,
            -0.6,
            0.6,
            -0.85,
            0.85,
            -1.4,
            1.4,
            1.15,
            -1.15,
            -0.92,
            0.92,
            -1.27,
            1.27,
        ):
            plate = impact_plate(speed, up, yaw, offset)
            pos, rot, vel, turns, hit, *_ = simulate([plate], speed, up, flight)
            forward = np.hypot(vel[0], vel[2])
            if hit and 2.7 < turns < 4.5 and rot[1, 1] > 0.65 and forward > 18:
                choices.append(
                    (
                        abs(turns - 3.4) + (1 - rot[1, 1]) * 2,
                        plate,
                        pos,
                        rot,
                        vel,
                        turns,
                    )
                )
    if not choices:
        raise ValueError("No offset impact produces a recoverable spin")
    for _, plate, pos, rot, vel, turns in sorted(choices, key=lambda x: x[0]):
        # Translate the receiver in space and re-run contact; never move or aim the car.
        predicted_time = flight
        for attempt in range(4):
            if attempt:
                pos, rot, vel, *_ = simulate([plate], speed, up, predicted_time)
            boxes = [plate, *catch_tiles(pos, rot, vel)]
            end = simulate(boxes, speed, up, flight + tail, True)
            _, endrot, _, _, hit, land, times, states = end
            if not land:
                break
            error = land[0] - flight
            if abs(error) < 0.018 or abs(error) > 0.12:
                break
            predicted_time -= error
        if (
            land
            and abs(land[0] - flight) < 0.025
            and endrot[1, 1] > 0.75
            and land[-1] > flight + tail - 0.12
        ):
            flight_bodies = [
                state[1] for t, state in zip(times, states) if hit[0][0] <= t < land[0]
            ]
            yaw = np.unwrap([-atan2(r[0, 2], r[2, 2]) for r in flight_bodies])
            if abs(yaw[-1] - yaw[0]) < 3 * 2 * pi:
                continue
            return (
                boxes,
                times,
                states,
                dict(
                    yawTurns=float(round(abs(yaw[-1] - yaw[0]) / (2 * pi), 3)),
                    firstImpact=hit[0][0],
                    firstWheel=land[0],
                    turnsBeforeLanding=float(round(turns, 3)),
                    endUp=float(round(endrot[1, 1], 3)),
                    struck=hit[0][1],
                ),
            )
    raise ValueError("Rigid body did not settle on its catch")


def bake_finale(mesh, release, speed, up, off, total, candidate, rate):
    flight = (candidate - off) / rate
    boxes, times, states, report = choose(speed, up, flight, (total - candidate) / rate)
    basis = ry(-release[3])
    pivot = np.array(release[:3])
    for name, center, rotation, size, _ in boxes:
        points = [
            pivot + basis @ (center + rotation @ (size * np.array([x, y, z])))
            for y in (-1, 1)
            for z in (-1, 1)
            for x in (-1, 1)
        ]
        for face, material in (
            ((4, 6, 7, 5), "catchDeck"),
            ((0, 1, 3, 2), "under"),
            ((0, 4, 5, 1), "coral"),
            ((2, 3, 7, 6), "cream"),
            ((0, 2, 6, 4), "under"),
            ((1, 5, 7, 3), "under"),
        ):
            paint = (
                ("coral" if name == "clip" else "cream")
                if name == "clip" or name.startswith("rail")
                else material
            )
            mesh.quad(paint, *(points[j] for j in face))
    poses = []
    previous_heading = release[3]
    for t, (com, rot, vel) in zip(times, states):
        r = basis @ rot
        pos = pivot + basis @ (com - rot @ np.array([0, COM_HEIGHT, 0]))
        v = basis @ vel
        heading = atan2(v[0], -v[2]) if np.hypot(v[0], v[2]) > 2 else previous_heading
        heading = previous_heading + (heading - previous_heading + pi) % (2 * pi) - pi
        previous_heading = heading
        pitch = asin(float(np.clip(-r[1, 2], -1, 1)))
        bank = atan2(r[1, 0], r[1, 1])
        body_heading = -atan2(r[0, 2], r[2, 2])
        sample = min(total, off + round(t * rate))
        poses.append((sample, (*pos, heading, pitch, bank, body_heading)))
    poses[-1] = (total, poses[-1][1])
    report.update(
        off=off,
        target=candidate,
        contact=off + round(report["firstWheel"] * rate),
        impact=off + round(report["firstImpact"] * rate),
        end=total,
    )
    return poses, report
