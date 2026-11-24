"""Compile the first preview's road mesh and motion from a local music map."""

import argparse
import hashlib
import json
import math
import shutil
import wave
from pathlib import Path

from jump import Jump

# Authoring windows, in seconds from the excerpt start. The music map supplies exact samples.
PHRASE_WINDOWS = ((2.24, 3.67), (9.34, 10.74), (17.79, 19.21))
SPEED = 17.0
ROAD_HALF_WIDTH = 1.32


def select_pair(onsets: list, rate: int, takeoff: float, landing: float) -> tuple[int, int]:
    first = [p for p in onsets if abs(p["sample"] / rate - takeoff) <= 0.12]
    second = [p for p in onsets if abs(p["sample"] / rate - landing) <= 0.12]
    pairs = [(a, b) for a in first for b in second
             if 1.25 * rate <= b["sample"] - a["sample"] <= 1.65 * rate]
    if not pairs:
        raise ValueError(f"No feasible transient pair near {takeoff:.2f}s and {landing:.2f}s")
    a, b = max(pairs, key=lambda pair: pair[0]["strength"] + 1.3 * pair[1]["strength"])
    return a["sample"], b["sample"]


def cubic(u: float, a: float, b: float, da: float, db: float) -> tuple[float, float]:
    """Return Hermite height and slope with respect to normalized distance."""
    c = 3 * (b - a) - 2 * da - db
    d = 2 * (a - b) + da + db
    return a + u * (da + u * (c + u * d)), da + u * (2 * c + 3 * u * d)


def emit_obj(path: Path, strips: list, offsets: tuple[float, float], lift: float) -> None:
    with path.open("w", encoding="ascii") as out:
        vertex = 1
        for strip in strips:
            for distance, height, bank in strip:
                for offset in offsets:
                    out.write(f"v {offset:.4f} {height + offset * math.tan(bank) + lift:.5f} {-distance:.5f}\n")
            for i in range(len(strip) - 1):
                a = vertex + 2 * i
                out.write(f"f {a} {a + 1} {a + 3}\nf {a} {a + 3} {a + 2}\n")
            vertex += 2 * len(strip)


def compile_preview(author: Path, output: Path) -> None:
    music = json.loads((author / "music-map.json").read_text(encoding="utf-8"))
    rate, frames = music["sampleRate"], music["frameCount"]
    with wave.open(str(author / "song.wav"), "rb") as audio:
        pcm = audio.readframes(audio.getnframes())
        if (audio.getframerate(), audio.getnframes(), audio.getnchannels(), audio.getsampwidth()) != (
            rate, frames, 2, 2
        ) or hashlib.sha256(pcm).hexdigest() != music["pcmSha256"]:
            raise ValueError("The music map and WAV refer to different audio")
    output.mkdir(parents=True, exist_ok=True)
    jumps = [Jump(rate, *select_pair(music["onsets"], rate, *window), 0.0, SPEED)
             for window in PHRASE_WINDOWS]
    anchors = {p for jump in jumps for p in (jump.takeoff_sample, jump.landing_sample)}
    timeline = sorted(set(range(0, frames, rate // 120)) | {frames} | anchors)
    origins = []
    lost = 0.0
    for jump in jumps:
        start = jump.takeoff_sample / rate * SPEED - lost
        end = jump.state_at(jump.landing_sample)
        origins.append((start, start + end["forward_m"]))
        lost += jump.duration_s * SPEED - end["forward_m"]
        lost += (SPEED - end["forward_mps"]) * 0.4

    poses, strips, strip = [], [], [(-12.0, 0.0, 0.0)]
    for sample in timeline:
        elapsed = sample / rate
        distance, y, pitch, bank = elapsed * SPEED, 0.0, 0.0, 0.0
        airborne = False
        for jump, (start, end) in zip(jumps, origins):
            launch_angle = math.atan2(jump.launch_vertical_mps, SPEED)
            impact = jump.state_at(jump.landing_sample)
            land_angle = math.atan2(impact["vertical_mps"] + 0.65, impact["forward_mps"])
            if jump.takeoff_sample <= sample <= jump.landing_sample:
                state = jump.state_at(sample)
                distance, y = start + state["forward_m"], 1.12 + state["height_m"]
                u = (sample - jump.takeoff_sample) / (jump.landing_sample - jump.takeoff_sample)
                pitch = launch_angle + (land_angle - launch_angle) * u * u * (3 - 2 * u)
                airborne = 0 < u < 1
                break
            if sample < jump.takeoff_sample:
                lead = start - distance
                if lead < 9.0:
                    y, dy = cubic(1 - lead / 9.0, 0.0, 1.12, 0.0, math.tan(launch_angle) * 9.0)
                    pitch = math.atan(dy / 9.0)
                break
            since_land = (sample - jump.landing_sample) / rate
            distance -= jump.duration_s * SPEED - impact["forward_m"]
            speed_delta = SPEED - impact["forward_mps"]
            if since_land < 0.8:
                u = since_land / 0.8
                distance -= speed_delta * 0.8 * (u - u**3 + 0.5 * u**4)
            else:
                distance -= speed_delta * 0.4
            recovery = distance - end
            if recovery < 9.0:
                y, dy = cubic(max(0.0, recovery / 9.0), 1.12, 0.0, math.tan(land_angle) * 9.0, 0.0)
                pitch = math.atan(dy / 9.0)
                break
        if not airborne and y == 0.0:
            for center in (6.1, 14.4, 23.1):
                t = (elapsed - center) / 0.9
                if abs(t) < 1:
                    bank = 0.23 * (1 - t * t)**2 * (-1 if center == 14.4 else 1)
                    break
        poses.append([sample, round(distance, 5), round(y, 5), round(pitch, 5), round(bank, 5)])
        if airborne:
            if strip:
                strips.append(strip)
                strip = []
        elif not strip or distance - strip[-1][0] >= 0.40 or sample in anchors:
            strip.append((distance, y, bank))
    strips.append(strip)

    emit_obj(output / "road.obj", strips, (-ROAD_HALF_WIDTH, ROAD_HALF_WIDTH), 0.0)
    emit_obj(output / "road-left.obj", strips, (-ROAD_HALF_WIDTH, -ROAD_HALF_WIDTH + 0.085), 0.018)
    emit_obj(output / "road-right.obj", strips, (ROAD_HALF_WIDTH - 0.085, ROAD_HALF_WIDTH), 0.018)
    shutil.copyfile(author / "song.wav", output / "song.wav")
    track = {key: music[key] for key in ("schemaMajor", "sampleRate", "frameCount", "pcmSha256")}
    track["poses"] = poses
    track["jumps"] = [[j.takeoff_sample, j.landing_sample] for j in jumps]
    (output / "track.json").write_text(json.dumps(track, separators=(",", ":")), encoding="utf-8")
    print("Takeoff / landing (source seconds):",
          [[round(music["sourceStartSeconds"] + n / rate, 3) for n in pair] for pair in track["jumps"]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--author", type=Path, default=Path("local-media/preview"))
    parser.add_argument("--out", type=Path, default=Path("app/src/main/assets/preview"))
    args = parser.parse_args()
    compile_preview(args.author, args.out)
