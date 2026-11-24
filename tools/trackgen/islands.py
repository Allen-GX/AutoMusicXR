"""Short rigid road pieces and ballistic transfers between independent islands."""

from dataclasses import dataclass
from math import atan, cos, radians, sin, tan, copysign
import numpy as np

from scenery import edge

SPEED, G, DRAG = 51.0, 9.81, 0.025
BOOST_LENGTH = 2.0


def anchor(lo, hi, target, beats, vocals, rate):
    options = []
    for event in vocals:
        f = event["sample"]
        if lo <= f <= hi:
            quality = min(1, event["strength"]) * event["vocalRatio"]
            options.append(
                (abs(f - target) / rate - 0.085 - 0.10 * quality, f, "vocal")
            )
    options.extend((abs(f - target) / rate, f, "beat") for f in beats if lo <= f <= hi)
    if not options:
        return int(np.clip(target, lo, hi)), "timing"
    _, frame, kind = min(options)
    return int(frame), kind


def schedule(beats, vocals, rate, frames, colors):
    from timbre import color_at

    cycles = []
    start = 0
    while frames - start > 1.75 * rate:
        i = len(cycles)
        target = (0.49, 0.73, 0.54, 0.83, 0.46, 0.65, 0.55, 0.79)[i % 8]
        # Every eighth island has room for several short same-radius turning slabs.
        long_corner = (
            color_at(colors, start, rate) == "backbeat"
            and i % 3 == 2
            and frames - start > 3.9 * rate
        )
        lo, hi = (1.64, 1.85) if long_corner else (0.44, 0.94)
        if long_corner:
            target = 1.74
        off, departure = anchor(
            start + int(lo * rate),
            start + int(hi * rate),
            start + target * rate,
            beats,
            vocals,
            rate,
        )
        big_jump = (
            color_at(colors, off, rate) == "bass"
            and frames - off > 2.5 * rate
            and i % 3 != 1
        )
        low_air, high_air = (1.24, 1.87) if big_jump else (0.43, 0.99)
        limit = min(off + int(high_air * rate), frames - int(0.40 * rate))
        on, arrival = anchor(
            off + int(low_air * rate),
            limit,
            off + (1.58 if big_jump else (0.90, 0.56, 0.83, 0.67, 0.93)[i % 5]) * rate,
            beats,
            vocals,
            rate,
        )
        cycles.append((start, off, on, departure, arrival))
        start = on
    return cycles


@dataclass
class Piece:
    kind: str
    start: float
    length: float
    angle: float = 0.0


class Island:
    def __init__(
        self,
        index,
        origin,
        incoming,
        ground_time,
        flight_time,
        palette,
        final=False,
        angle_override=None,
    ):
        self.x, self.y, self.z, self.heading = origin
        self.vin, incoming_y = incoming
        self.in_slope = incoming_y / self.vin
        self.pad_time = 2 * BOOST_LENGTH / (self.vin + SPEED)
        self.ramp = min(10.5, ground_time * self.vin * 0.36)
        self.palette = palette
        self.ramp_time = self.ramp / SPEED
        self.pad_start = ground_time - self.ramp_time - self.pad_time
        self.before_pad = self.pad_start * self.vin
        self.tongue = 2.8 + (index % 3) * 0.65
        self.scoop = 3.6 + (index % 2) * 0.9
        self.arc_start = self.tongue + self.scoop
        self.arc_length = self.before_pad - self.arc_start
        if self.arc_length <= 0:
            raise ValueError("Contact window cannot fit the prefab set")
        self.width = 3.45
        # Bound lateral acceleration. Turn angles come from a reusable discrete palette.
        cap = np.degrees(2.8 * G * self.arc_length / self.vin**2)
        wanted = (24, 18, 30, 12, 24, 30, 18, 24, 8)[index % 9]
        if ground_time > 1.6 and not final:
            wanted = 45
        angle = max(a for a in (0, 8, 12, 18, 24, 30, 36, 45) if a <= min(cap, wanted))
        if angle_override is not None:
            angle = angle_override
        elif palette[0] == "treble" and ground_time < 1.0:
            angle = min(angle, 8)
        sign = (1, 1, -1, -1, -1, 1, 1, -1, 1, -1, -1, 1)[index % 12]
        if abs(self.heading + sign * radians(angle)) > radians(60):
            sign = -sign
        self.angle = sign * radians(angle)
        self.curvature = self.angle / self.arc_length
        # Select the grade and lip first. The landing height is an output of flight.
        # A sustained climb gives way to a descending terrace at the top of the phrase.
        phase = index % 16
        climb = (phase < 8 and self.y < 28) or self.y < -18
        grade_target = tan(radians(7.5 if climb else -8.5))
        if final:
            grade_target = 0.0
        max_rise = max(0.24, 6 * G * self.scoop / self.vin**2)
        max_fall = 0.80 * G * self.scoop / self.vin**2
        self.grade = float(
            np.clip(grade_target, self.in_slope - max_fall, self.in_slope + max_rise)
        )
        self.flat_y = (
            self.y
            + self.in_slope * self.tongue
            + 0.5 * (self.in_slope + self.grade) * self.scoop
        )
        desired = (
            (16 if flight_time > 1.2 else 10)
            if climb
            else (-7 if self.grade < -0.04 else 5)
        )
        if palette[1] == "vocal" and climb:
            desired += 2
        self.fillet = self.ramp * 0.64
        self.exit_grade = float(
            np.clip(
                tan(radians(desired if not final else 0)),
                self.grade - 0.65 * G * self.fillet / SPEED**2,
                self.grade + max(0.22, 6 * G * self.fillet / SPEED**2),
            )
        )
        if not final and abs(self.exit_grade) < tan(radians(4)):
            self.exit_grade = copysign(tan(radians(4)), self.exit_grade)
        self.end = self.before_pad + BOOST_LENGTH + self.ramp
        self.pieces = [
            Piece("catch", 0, self.tongue),
            Piece("compression", self.tongue, self.scoop),
        ]
        n = max(1, int(np.ceil(self.arc_length / (24 if angle else 12))))
        for k in range(n):
            self.pieces.append(
                Piece(
                    "bend" if angle else "straight",
                    self.arc_start + k * self.arc_length / n,
                    self.arc_length / n,
                    self.angle / n,
                )
            )
        self.pieces.extend(
            (
                Piece("boost", self.before_pad, BOOST_LENGTH),
                Piece(
                    "finish" if final else "lip",
                    self.before_pad + BOOST_LENGTH,
                    self.ramp,
                ),
            )
        )

    def pose(self, s):
        # One circular arc between straight tangents. Cross sections stay level.
        u = min(self.arc_length, max(0.0, s - self.arc_start))
        heading = self.heading + self.curvature * u
        entry = min(s, self.arc_start)
        x = self.x + entry * sin(self.heading)
        z = self.z - entry * cos(self.heading)
        if self.curvature:
            x += (cos(self.heading) - cos(heading)) / self.curvature
            z += (sin(self.heading) - sin(heading)) / self.curvature
        else:
            x += u * sin(self.heading)
            z -= u * cos(self.heading)
        tail = max(0.0, s - self.before_pad)
        x += tail * sin(heading)
        z -= tail * cos(heading)
        if s < self.tongue:
            slope = self.in_slope
            y = self.y + s * slope
        elif s < self.arc_start:
            d = s - self.tongue
            slope = self.in_slope + (self.grade - self.in_slope) * d / self.scoop
            y = (
                self.y
                + self.tongue * self.in_slope
                + self.in_slope * d
                + 0.5 * (self.grade - self.in_slope) * d * d / self.scoop
            )
        else:
            d = max(0.0, tail - BOOST_LENGTH)
            blend = min(d, self.fillet)
            delta = self.exit_grade - self.grade
            slope = self.grade + delta * blend / self.fillet
            y = (
                self.flat_y
                + self.grade * (s - self.arc_start)
                + delta * (0.5 * blend * blend / self.fillet + max(0, d - self.fillet))
            )
        return (x, y, z, heading, atan(slope), 0.0)

    def wall(self, s, q):
        """Height and transverse derivatives of the actual outer shoulder."""
        if not self.angle:
            return 0.0, 0.0, 0.0
        outside = -copysign(1.0, self.angle)
        width = max(0.0, outside * q - 0.52)
        entry = min(1.0, max(0.0, (s - self.tongue) / self.scoop))
        release = min(
            1.0,
            max(
                0.0,
                (self.end - self.ramp * 0.46 - s) / (self.ramp * 0.54 + BOOST_LENGTH),
            ),
        )
        k = 1.85 * min(entry, release)
        if width <= 1.55:
            return 0.5 * k * width * width, k * width * outside, k if width else 0.0
        # Rounded shoulder folds onto a level upper ledge. Its mesh uses the same section.
        d = min(0.7, width - 1.55)
        height = k * (0.5 * 1.55**2 + 1.55 * d * (1.0 - d / 1.4))
        return (
            height,
            k * 1.55 * (1.0 - d / 0.7) * outside,
            (-k * 1.55 / 0.7 if d < 0.7 else 0.0),
        )


def tile_mesh(mesh, island, part):
    width = island.width + {"catch": 0.43, "boost": -0.16, "lip": -0.10}.get(
        part.kind, 0
    )

    def point(s):
        return (s, *island.pose(s))

    def surface(p, q, h=0):
        return edge(p, q, h + island.wall(p[0], q)[0])

    def quad(name, a, b, left, right, h):
        mesh.quad(
            name,
            surface(a, left, h),
            surface(a, right, h),
            surface(b, right, h),
            surface(b, left, h),
        )

    start, end = part.start, part.start + part.length
    grid = np.linspace(start, end, max(1, int(np.ceil(part.length / 1.7))) + 1)
    for i, (s, t) in enumerate(zip(grid, grid[1:])):
        a, b = point(s), point(t)
        paint = {
            "catch": "catchDeck" if island.vocal_catch else "deck",
            "boost": "boostDeck",
        }.get(part.kind, "deck")
        cross = sorted(
            set(
                [
                    -width,
                    width,
                    0.0,
                    *(
                        [-0.52, -1.3, -2.1, -2.8, 0.52, 1.3, 2.1, 2.8]
                        if island.angle
                        else []
                    ),
                ]
            )
        )
        for left, right in zip(cross, cross[1:]):
            quad(paint, a, b, left, right, 0)
            if paint == "deck":
                v, w = (s - start) / part.length, (t - start) / part.length
                l, r = (left + width) / (2 * width), (right + width) / (2 * width)
                mesh.deck_uv.append([(l, v), (r, v), (r, w), (l, w)])
        for sign in (-1, 1):
            e = sign * width
            left, right = sorted((e, e - sign * 0.19))
            quad(
                "cream" if part.kind == "catch" or i % 4 < 2 else "coral",
                a,
                b,
                left,
                right,
                0.016,
            )
            side = [
                surface(a, e, -0.28),
                surface(a, e),
                surface(b, e),
                surface(b, e, -0.28),
            ]
            mesh.quad("under", *(side if sign > 0 else reversed(side)))
        if part.kind == "bend" and i % 4 == 1:
            quad("mark", a, b, -0.055, 0.055, 0.018)
    # Subdivide end caps and seams along the surface, including the curved shoulder.
    # A single quad from the shoulder crest to the inner edge would cut across the channel.
    for left, right in zip(cross, cross[1:]):
        for s, reverse in ((start, False), (end, True)):
            p = point(s)
            face = [
                surface(p, left),
                surface(p, right),
                surface(p, right, -0.28),
                surface(p, left, -0.28),
            ]
            mesh.quad("under", *(face if reverse else reversed(face)))
        quad(
            "cream" if part.kind == "catch" else "under",
            point(start),
            point(start + 0.10),
            left,
            right,
            0.023,
        )
    if part.kind in ("lip", "boost", "finish"):
        for f in (0.29, 0.60):
            a, b, c = (
                point(start + part.length * f),
                point(start + part.length * f + 0.13),
                point(start + part.length * f + 0.46),
            )
            for sign in (-1, 1):
                mesh.quad(
                    "coral" if part.kind == "lip" else "cream",
                    surface(a, sign * 1.2, 0.024),
                    surface(b, sign * 1.2, 0.024),
                    surface(c, 0, 0.024),
                    surface(b, 0, 0.024),
                )

    if part.kind == "bend" and abs(island.angle) >= radians(18):
        outside = -1 if island.angle > 0 else 1
        p = point(start + part.length * 0.75)
        center = outside * (width + 0.07)

        def sign_quad(name, corners):
            face = [surface(p, center + x, h) for x, h in corners]
            mesh.quad(name, *face)
            mesh.quad(name, *reversed(face))

        sign_quad("under", [(-0.08, 0), (0.08, 0), (0.08, 1.26), (-0.08, 1.26)])
        sign_quad("coral", [(-0.70, 0.85), (0.70, 0.85), (0.70, 1.52), (-0.70, 1.52)])
        # Advance the white arrow towards the incoming car to avoid coplanar flicker.
        p = point(start + part.length * 0.75 - 0.018)
        sign = -outside
        for h in (-1, 1):
            sign_quad(
                "cream",
                [
                    (-0.30 * sign, 1.18 + 0.25 * h),
                    (-0.06 * sign, 1.18 + 0.25 * h),
                    (0.31 * sign, 1.18),
                    (0.07 * sign, 1.18),
                ],
            )
