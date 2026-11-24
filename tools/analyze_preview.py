"""Extract a local 48 kHz preview and find low-frequency transient candidates."""

import argparse
import hashlib
import json
import subprocess
import wave
from pathlib import Path

import numpy as np

RATE = 48_000
START_S = 17.8
DURATION_S = 26


def analyze(source: Path, output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    # Seeking after opening the decoder keeps the sample offset on the decoded timeline.
    pcm = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(source), "-ss", str(START_S),
        "-t", str(DURATION_S), "-map", "0:a:0", "-ac", "2", "-ar", str(RATE),
        "-c:a", "pcm_s16le", "-f", "s16le", "-"
    ])
    stereo = np.frombuffer(pcm, dtype="<i2").reshape(-1, 2)
    if len(stereo) != RATE * DURATION_S:
        raise ValueError("Expected a complete 26-second excerpt")

    # A 5 ms hop preserves transient timing. Onset timestamps use window centers.
    mono = stereo.mean(axis=1) / 32768.0
    hop, size = 240, 4096
    padded = np.pad(mono, size // 2)
    windows = np.lib.stride_tricks.sliding_window_view(padded, size)[::hop]
    spectrum = np.abs(np.fft.rfft(windows * np.hanning(size), axis=1))
    bass = np.log1p(spectrum[:, 4:14]).mean(axis=1)
    flux = np.maximum(np.diff(bass, prepend=bass[0]), 0)
    centered = flux - flux.mean()
    correlation = np.correlate(centered, centered, "full")[len(centered) - 1:]
    period = int(np.argmax(correlation[85:108])) + 85
    peaks = np.where((flux[1:-1] > flux[:-2]) & (flux[1:-1] >= flux[2:])
                     & (flux[1:-1] > np.quantile(flux, 0.82)))[0] + 1

    with wave.open(str(output / "song.wav"), "wb") as audio:
        audio.setparams((2, 2, RATE, len(stereo), "NONE", "not compressed"))
        audio.writeframes(pcm)
    result = {
        "schemaMajor": 1,
        "sampleRate": RATE,
        "frameCount": len(stereo),
        "sourceStartSeconds": START_S,
        "pcmSha256": hashlib.sha256(pcm).hexdigest(),
        "estimatedBpm": round(60 * RATE / (period * hop), 2),
        "onsets": [{"sample": int(p * hop), "strength": round(float(flux[p]), 6)}
                   for p in peaks if p * hop < len(stereo)],
    }
    (output / "music-map.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"{len(stereo)} PCM frames; {result['estimatedBpm']} BPM; {len(result['onsets'])} candidates")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, default=Path("local-media/preview"))
    args = parser.parse_args()
    analyze(args.source, args.out)
