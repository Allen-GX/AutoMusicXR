"""Decode a complete local 48 kHz song and find low-frequency transient candidates."""

import argparse
import hashlib
import json
import subprocess
import wave
from pathlib import Path

import numpy as np

RATE = 48_000


def analyze(source: Path, output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    pcm = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(source),
            "-map",
            "0:a:0",
            "-ac",
            "2",
            "-ar",
            str(RATE),
            "-c:a",
            "pcm_s16le",
            "-f",
            "s16le",
            "-",
        ]
    )
    stereo = np.frombuffer(pcm, dtype="<i2").reshape(-1, 2)
    if len(stereo) < RATE * 2:
        raise ValueError("Track must contain at least two seconds of music")

    # A 5 ms hop preserves transient timing. Onset timestamps use window centers.
    mono = stereo.mean(axis=1) / 32768.0
    hop, size = 240, 4096
    padded = np.pad(mono, size // 2)
    windows = np.lib.stride_tricks.sliding_window_view(padded, size)[::hop]
    taper = np.hanning(size)
    bass = np.concatenate(
        [
            np.log1p(
                np.abs(np.fft.rfft(windows[i : i + 256] * taper, axis=1))[:, 4:14]
            ).mean(axis=1)
            for i in range(0, len(windows), 256)
        ]
    )
    flux = np.maximum(np.diff(bass, prepend=bass[0]), 0)
    centered = flux - flux.mean()
    periods = range(76, 124)
    period = max(periods, key=lambda lag: np.dot(centered[lag:], centered[:-lag]))
    peaks = (
        np.where(
            (flux[1:-1] > flux[:-2])
            & (flux[1:-1] >= flux[2:])
            & (flux[1:-1] > np.quantile(flux, 0.82))
        )[0]
        + 1
    )

    with wave.open(str(output / "song.wav"), "wb") as audio:
        audio.setparams((2, 2, RATE, len(stereo), "NONE", "not compressed"))
        audio.writeframes(pcm)
    result = {
        "schemaMajor": 1,
        "sampleRate": RATE,
        "frameCount": len(stereo),
        "sourceStartSeconds": 0.0,
        "pcmSha256": hashlib.sha256(pcm).hexdigest(),
        "estimatedBpm": round(60 * RATE / (period * hop), 2),
        "onsets": [
            {"sample": int(p * hop), "strength": round(float(flux[p]), 6)}
            for p in peaks
            if p * hop < len(stereo)
        ],
    }
    (output / "music-map.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8"
    )
    print(
        f"{len(stereo)} PCM frames; {result['estimatedBpm']} BPM; {len(result['onsets'])} candidates"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, default=Path("local-media/preview"))
    args = parser.parse_args()
    analyze(args.source, args.out)
