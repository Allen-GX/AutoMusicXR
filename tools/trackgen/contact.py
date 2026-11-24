"""Forward integration on a road surface in longitudinal/transverse coordinates (metres)."""

from math import atan, atan2, cos, exp, expm1, hypot, sin, sqrt, tan, degrees
from islands import Island, G, SPEED, DRAG


def rollout(island, duration, rate=240):
    s = q = lateral = 0.0
    rows = []
    peak_offset = peak_load = 0.0
    steps = max(1, round(duration * rate))
    dt = duration / steps
    for i in range(steps + 1):
        t = i * dt
        x, y, z, road_heading, pitch, _ = island.pose(s)
        k = island.curvature if island.arc_start < s < island.before_pad else 0.0
        speed = island.vin + (SPEED - island.vin) * min(
            1.0, max(0.0, (s - island.before_pad) / 2.0)
        )
        # W maintains longitudinal speed. Only the surface and the guard can turn the car.
        forward = sqrt(max(1.0, speed**2 - lateral**2))
        ds = forward / (1.0 - q * k)
        curve_accel = k * forward * ds
        height, slope, second = island.wall(s, q)
        # Normal reaction of z=h(q): N_y=g+h''*qdot^2+h'*qddot.
        # The rotating road frame contributes -curve_accel even on a frictionless flat deck.
        normal_y = max(
            0.0,
            (G + second * lateral * lateral - slope * curve_accel)
            / (1 + slope * slope),
        )
        reaction = -slope * normal_y
        if height > 0:
            reaction -= min(6.0, abs(slope) * 3.5) * lateral
        ddq = reaction - curve_accel
        world_heading = road_heading + atan2(lateral, forward)
        right = island.wall(s, q + 0.90)[0]
        left = island.wall(s, q - 0.90)[0]
        roll = atan2(right - left, 1.8)
        body_y = y + 0.5 * (right + left)
        up = tan(pitch) * ds
        if rows:
            up = (body_y - rows[-1][2]) / dt
        pose = (
            x + q * cos(road_heading),
            body_y,
            z + q * sin(road_heading),
            world_heading,
            atan2(up, speed),
            roll,
        )
        rows.append((t, *pose))
        peak_offset = max(peak_offset, abs(q))
        peak_load = max(peak_load, abs(reaction))
        if i == steps:
            break
        lateral += ddq * dt
        q += lateral * dt
        # Inelastic side contact with the lip of the guide, only where a wall exists.
        limit = island.width - 0.99
        if abs(q) > limit and island.wall(s, q)[0] > 0.1:
            q = max(-limit, min(limit, q))
            lateral = 0.0
        if abs(q) > island.width - 0.65:
            raise ValueError("Tire leaves its support before the lip")
        s += ds * dt
    return rows, s, (peak_offset, peak_load), speed, up


def fit_island(index, origin, incoming, duration, flight, palette, final):
    nominal = duration
    angle = None
    for _ in range(8):
        island = Island(index, origin, incoming, nominal, flight, palette, final, angle)
        angle = round(abs(degrees(island.angle)))
        rows, last, dynamics, speed, vertical = rollout(island, duration)
        residual = last - island.end
        if abs(residual) < 0.009:
            return island, rows, dynamics, speed, vertical
        nominal += residual / island.vin
    raise ValueError(
        f"Road length did not converge for island {index}, residual {residual:.3f} m"
    )


def ballistic(last, speed, up, t):
    x, y, z, heading, _, bank = last
    distance = -speed * expm1(-DRAG * t) / DRAG
    return (
        x + distance * sin(heading),
        y + up * t - 0.5 * G * t * t,
        z - distance * cos(heading),
        heading,
        last[4],
        bank,
    )
