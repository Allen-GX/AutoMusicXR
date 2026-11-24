"""Compile a complete song into discrete stunt islands in right-handed world coordinates."""

import argparse
import hashlib
import json
import math
import shutil
import wave
from pathlib import Path
import numpy as np

from scenery import MeshBank, landmarks
from islands import Piece, schedule, tile_mesh, SPEED, DRAG, G
from contact import fit_island, ballistic
from timbre import percussion_map, color_at
from stunt import bake_finale
from art import generate_art


def rhythm(music):
    rate = music["sampleRate"]
    period = rate * 60 / music["estimatedBpm"]
    peaks = np.array([p["sample"] for p in music["onsets"]])
    weights = np.array([p["strength"] for p in music["onsets"]])
    times = [0]
    # Phase lock each beat locally. Missing transients keep the previous tempo.
    while times[-1] + period < music["frameCount"] - period / 2:
        expected = times[-1] + period
        mask = abs(peaks - expected) < period * 0.19
        beat = expected
        if mask.any():
            offsets = abs(peaks[mask] - expected) / period
            idx = np.argmax(weights[mask] * np.exp(-6 * offsets))
            beat = peaks[mask][idx]
        times.append(int(beat))
    times.append(music["frameCount"])
    return times


def compile_preview(author, output):
    music = json.loads((author / "music-map.json").read_text())
    rate, frames = music["sampleRate"], music["frameCount"]
    with wave.open(str(author / "song.wav")) as audio:
        assert audio.getnframes() == frames and audio.getframerate() == rate
        if hashlib.sha256(audio.readframes(frames)).hexdigest() != music["pcmSha256"]:
            raise ValueError("Audio and music map differ")
    beats = rhythm(music)
    vocal = json.loads((author / "vocal-map.json").read_text())
    if vocal["pcmSha256"] != music["pcmSha256"]:
        raise ValueError("Vocal map belongs to a different master")
    colors = percussion_map(author, rate)
    cycles = schedule(beats, vocal["syllables"], rate, frames, colors)
    final_start = cycles[-1][2] if cycles else 0
    origin = (0.0, 0.0, 0.0, 0.0)
    incoming = (SPEED, 0.0)
    geometry = MeshBank()
    poses, jumps, islands, anchors = [], [], [], []

    def record(frame, values):
        row = [int(frame), *(round(float(v), 6) for v in values)]
        if poses and poses[-1][0] == frame:
            poses[-1] = row
        else:
            poses.append(row)

    finale = None
    settle_pitch = 0.0
    previous_source = "beat"
    for i, (start, off, on, depart, arrive) in enumerate(
        [*cycles, (final_start, frames, frames, "end", "end")]
    ):
        d = (on - off) / rate
        entry_color = color_at(colors, start, rate)
        exit_color = "vocal" if depart == "vocal" else color_at(colors, off, rate)
        palette = (entry_color, exit_color)
        island, ground, dynamics, release_speed, release_up = fit_island(
            i, origin, incoming, (off - start) / rate, d, palette, off == on
        )
        release = ground[-1][1:]
        island.vocal_catch = previous_source == "vocal"
        if not i:
            tile_mesh(geometry, island, Piece("straight", -10.0, 10.0))
        previous_source = arrive
        pieces = []
        for part in island.pieces:
            # Last rear tire leaves the lip; the front tire meets the far platform first.
            trim_front = 1.14 if i and part.kind == "catch" else 0.0
            trim_back = 1.19 if d and part.kind == "lip" else 0.0
            if part.kind == "finish":
                trim_back = -1.3
            visible = Piece(
                part.kind,
                part.start + trim_front,
                part.length - trim_front - trim_back,
                part.angle,
            )
            tile_mesh(geometry, island, visible)
            pieces.append(
                dict(
                    kind=part.kind,
                    lengthM=round(visible.length, 4),
                    angleDeg=round(math.degrees(part.angle), 3),
                )
            )
        islands.append(
            dict(
                start=start,
                end=off,
                pieces=pieces,
                entryTimbre=entry_color,
                exitCue=exit_color,
                vocalCatch=island.vocal_catch,
                launchPitchDeg=round(math.degrees(release[4]), 3),
                lipGradeDeg=round(math.degrees(math.atan(island.exit_grade)), 3),
                lateralTravelM=round(dynamics[0], 4),
                maxLateralReaction=round(dynamics[1], 3),
                turnDeg=round(math.degrees(island.angle), 2),
            )
        )
        for row in ground[::2]:
            vals = list(row[1:])
            vals[4] += settle_pitch * (1 + 22 * row[0]) * math.exp(-22 * row[0])
            record(start + round(row[0] * rate), vals)
        record(off, release)
        if d and 4.6 < (frames - off) / rate < 5.5:
            candidates = sorted(
                (
                    v["sample"]
                    for v in vocal["syllables"]
                    if 1.8 < (v["sample"] - off) / rate < 2.45
                ),
                key=lambda sample: abs((sample - off) / rate - 2.1),
            )
            for candidate in candidates:
                try:
                    stunt_rows, finale = bake_finale(
                        geometry,
                        release,
                        release_speed,
                        release_up,
                        off,
                        frames,
                        candidate,
                        rate,
                    )
                    break
                except ValueError:
                    continue
            if finale:
                for sample, values in stunt_rows:
                    record(sample, values)
                jumps.append((off, finale["contact"]))
                anchors.extend(
                    (
                        dict(sample=off, source=depart, kind="takeoff"),
                        dict(
                            sample=candidate,
                            source="vocal",
                            kind="landing",
                            physicalSample=finale["contact"],
                        ),
                    )
                )
                islands.append(
                    dict(
                        start=finale["contact"],
                        end=frames,
                        pieces=[dict(kind="rigidCatch")],
                        turnDeg=0,
                        solver="MuJoCo",
                    )
                )
                break
        if d:
            jumps.append((off, on))
            anchors.extend(
                (
                    dict(sample=off, source=depart, kind="takeoff"),
                    dict(sample=on, source=arrive, kind="landing"),
                )
            )
            for f in [*range(off + rate // 120, on, rate // 120), on]:
                record(
                    f, ballistic(release, release_speed, release_up, (f - off) / rate)
                )
            origin = ballistic(release, release_speed, release_up, d)[:4]
            settle_pitch = release[4] - math.atan2(
                release_up - G * d, release_speed * math.exp(-DRAG * d)
            )
            incoming = (release_speed * math.exp(-DRAG * d), release_up - G * d)
    if not finale:
        raise ValueError("No verified finale on this song")
    # Tile geometry is instanced around the camera in the world X/Z grid.
    city_tile(geometry)
    output.mkdir(parents=True, exist_ok=True)
    for legacy in ("road.obj", "road-left.obj", "road-right.obj"):
        (output / legacy).unlink(missing_ok=True)
    geometry.save(output)
    generate_art(output)
    track = {key: music[key] for key in ("sampleRate", "frameCount", "pcmSha256")}
    track.update(
        schemaMajor=2,
        poses=poses,
        jumps=jumps,
        beats=beats,
        islands=islands,
        finale=finale,
        anchors=anchors,
    )
    (output / "track.json").write_text(json.dumps(track, separators=(",", ":")))
    shutil.copyfile(author / "song.wav", output / "song.wav")
    print(
        f"{frames/rate:.3f}s, {len(islands)} islands, {len(jumps)} flights, "
        f"{sum(a['source']=='vocal' for a in anchors)} vocal anchors"
    )


def city_tile(mesh):
    import random

    rng = random.Random(142)
    for row in range(5):
        for col in range(5):
            bx, bz = col * 43 + 8 + rng.uniform(-5, 5), row * 43 + 8 + rng.uniform(
                -5, 5
            )
            w, d = rng.uniform(14, 25), rng.uniform(12, 26)
            h = rng.uniform(33, 72)
            y = -88
            front = rng.choice(("glass", "pearl", "slate"))
            mesh.block(bx, y, bz, w, h, d, front, "shade", "roof")
            mesh.block(bx, y + h, bz, w * 0.68, 2.3, d * 0.63, "pearl", "shade", "roof")
            for floor in range(6, int(h), 4):
                mesh.block(
                    bx, y + floor, bz, w + 0.25, 0.68, d + 0.25, "band", "band", "roof"
                )
            for side in (-0.32, 0.32):
                mesh.block(
                    bx + side * w, y, bz + d / 2, 0.4, h, 0.4, "pearl", "shade", "roof"
                )
            if h > 63:
                mesh.block(bx, y + h + 2, bz, 0.7, 7, 0.7, "pearl", "shade", "roof")
    mesh.block(106, -90, 106, 215, 1, 215, "ground", "ground", "ground")
    for i in range(5):
        mesh.block(i * 43 - 12, -88.9, 106, 4, 0.05, 215, "street", "street", "street")
        mesh.block(106, -88.9, i * 43 - 12, 215, 0.05, 4, "street", "street", "street")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--author", type=Path, default=Path("local-media/preview"))
    parser.add_argument("--out", type=Path, default=Path("app/src/main/assets/preview"))
    args = parser.parse_args()
    compile_preview(args.author, args.out)
