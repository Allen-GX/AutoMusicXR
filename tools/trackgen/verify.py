"""Check the full compiled show plus the physical counterexample for the corner strike."""

import argparse
import json
from pathlib import Path
import numpy as np

from stunt import simulate


def verify(folder, author):
    track = json.loads((folder / "track.json").read_text())
    vocal = json.loads((author / "vocal-map.json").read_text())
    assert vocal["pcmSha256"] == track["pcmSha256"]
    syllables = {v["sample"] for v in vocal["syllables"]}
    rate = track["sampleRate"]
    rows = np.array([p[:7] for p in track["poses"]])
    frames = rows[:, 0]
    assert np.isfinite(rows).all() and np.all(np.diff(frames) > 0)
    assert frames[0] == 0 and frames[-1] == track["frameCount"]
    assert np.ptp(rows[:, 2]) > 20 and rows[:, 2].min() > -95
    islands, jumps = track["islands"], track["jumps"]
    assert len(islands) == len(jumps) + 1
    assert islands[0]["start"] == 0 and islands[-1]["end"] == frames[-1]
    assert max(i["lateralTravelM"] for i in islands[:-1]) > 0.5
    for island in islands[:-1]:
        pieces = island["pieces"]
        assert all(0 < p["lengthM"] <= 24 for p in pieces)
        assert [p["lengthM"] for p in pieces if p["kind"] == "boost"] == [2.0]
        assert abs(sum(p["angleDeg"] for p in pieces) - island["turnDeg"]) < 0.01
        assert abs(island["launchPitchDeg"] - island["lipGradeDeg"]) < 0.1
        assert abs(island["lipGradeDeg"]) >= 3.99
    for i, (off, on) in enumerate(jumps):
        assert islands[i]["end"] == off < on == islands[i + 1]["start"]
        if i == len(jumps) - 1:
            continue
        air = (frames >= off) & (frames <= on)
        t = (frames[air] - off) / rate
        assert np.ptp(rows[air, 4]) < 1e-4
        assert abs(2 * np.polyfit(t, rows[air, 2], 2)[0] + 9.81) < 0.001
    for event in track["anchors"]:
        if event["source"] == "vocal":
            assert event["sample"] in syllables
    hero = track["finale"]
    assert hero["yawTurns"] >= 3 and hero["endUp"] > 0.75
    assert abs(hero["contact"] - hero["target"]) / rate <= 0.025
    assert hero["off"] < hero["impact"] < hero["contact"] < frames[-1]
    # Remove the authored corner plate and use identical launch velocity, gravity and tires.
    launch = rows[frames == hero["off"]][0]
    _, _, _, _, hits, _, _, states = simulate(
        [], 51, 51 * np.tan(launch[5]), (hero["contact"] - hero["off"]) / rate, True
    )
    spin = np.ptp(np.unwrap([np.arctan2(-r[0, 2], r[2, 2]) for _, r, _ in states])) / (
        2 * np.pi
    )
    assert not hits and spin < 0.01
    from contact import rollout
    from islands import Island

    curve = Island(
        2, (0.0, 0.0, 0.0, 0.0), (51.0, 0.0), 1.75, 0.85, ("backbeat", "bass")
    )
    guided = rollout(curve, 1.75)[0][-1][4]
    curve.wall = lambda s, q: (0.0, 0.0, 0.0)
    curve.width = 200  # The unconstrained control can escape the road.
    free = rollout(curve, 1.75)[0][-1][4]
    assert abs(np.degrees(guided)) > 30 and abs(np.degrees(free)) < 0.2
    print(
        f"{len(jumps)} flights, {hero['yawTurns']} yaw turns after collision; "
        f"free control {spin:.5f} turns, tire contact {(hero['contact']-hero['target'])/rate*1000:.1f} ms"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("app/src/main/assets/preview"))
    parser.add_argument("--author", type=Path, default=Path("local-media/preview"))
    args = parser.parse_args()
    verify(args.out, args.author)
