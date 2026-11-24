"""Extract sung syllable attack candidates from the UVR Voc_FT vocal stem, locally."""

import argparse
import hashlib
import json
import subprocess
import wave
from pathlib import Path

import numpy as np
import onnxruntime as ort
import torch

MODEL_SHA = "534b2070fcc7df514b13ef660dc8cbb328679c2374d04354a5c42bb14ecce111"
RATE = 44100


def vocal_stem(mix, model):
    if hashlib.sha256(model.read_bytes()).hexdigest() != MODEL_SHA:
        raise ValueError("Expected UVR-MDX-NET-Voc_FT.onnx")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    session = ort.InferenceSession(
        str(model), options, providers=["CPUExecutionProvider"]
    )
    torch.set_num_threads(2)
    n_fft, hop, dim_f, count = 7680, 1024, 3072, 256
    length = hop * (count - 1)
    margin = 16 * hop
    stride = length - 2 * margin
    padded = np.pad(mix, ((0, 0), (margin, length)))
    window = torch.hann_window(n_fft)
    result = []
    for start in range(0, mix.shape[1], stride):
        block = torch.from_numpy(padded[:, start : start + length].copy())
        spec = torch.stft(block, n_fft, hop, window=window, return_complex=True)
        packed = (
            torch.view_as_real(spec[:, :dim_f])
            .permute(0, 3, 1, 2)
            .reshape(1, 4, dim_f, count)
        )
        inputs = packed.contiguous().numpy()
        inputs[:, :, :3] = 0
        estimate = session.run(None, {session.get_inputs()[0].name: inputs})[0]
        parts = (
            torch.from_numpy(estimate).reshape(2, 2, dim_f, count).permute(0, 2, 3, 1)
        )
        restored = torch.zeros_like(spec)
        restored[:, :dim_f] = torch.view_as_complex(parts.contiguous())
        voice = torch.istft(restored, n_fft, hop, window=window, length=length)
        result.append(voice[:, margin:-margin].numpy() * 1.021)
    return np.concatenate(result, axis=1)[:, : mix.shape[1]]


def syllables(stem, mix, target_rate):
    hop, size = 220, 1024
    window = np.hanning(size)

    def bands(channels):
        signal = np.pad(channels.mean(axis=0), size // 2)
        frames = np.lib.stride_tricks.sliding_window_view(signal, size)[::hop]
        result = []
        for start in range(0, len(frames), 512):
            spectrum = np.abs(np.fft.rfft(frames[start : start + 512] * window))
            result.append(
                np.stack(
                    [
                        spectrum[:, a:b].sum(1)
                        for a, b in ((4, 12), (12, 45), (45, 100), (100, 175))
                    ],
                    axis=1,
                )
            )
        return np.concatenate(result)

    sung = bands(stem)
    backing = bands(mix)
    ratio = np.clip(sung[:, :2].sum(1) / (1e-5 + backing[:, :2].sum(1)), 0, 1)
    level = np.log1p(sung)
    attack = np.maximum(level - np.roll(level, 3, axis=0), 0) @ [0.3, 0.35, 0.25, 0.1]
    attack[:3] = 0
    strong = np.quantile(attack, 0.85)
    voice_floor = max(0.8, np.quantile(sung[:, :2].sum(1), 0.8) * 0.07)
    indices = []
    for i in range(5, len(attack) - 13):
        # Require sustained vocal-band energy AFTER the consonant, and a local attack.
        if attack[i] < max(0.12, strong * 0.65) or attack[i] < max(
            attack[i - 4 : i + 5]
        ):
            continue
        if (
            np.median(ratio[i : i + 12]) < 0.22
            or np.mean(sung[i : i + 12, :2].sum(1)) < voice_floor
        ):
            continue
        if indices and i - indices[-1] < 20:
            if attack[i] * ratio[i] <= attack[indices[-1]] * ratio[indices[-1]]:
                continue
            indices.pop()
        indices.append(i)
    return [
        {
            "sample": round(i * hop * target_rate / RATE),
            "strength": round(float(attack[i]), 4),
            "vocalRatio": round(float(np.mean(ratio[i : i + 12])), 4),
        }
        for i in indices
    ]


def main(folder, model):
    music = json.loads((folder / "music-map.json").read_text())
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(folder / "song.wav"),
            "-f",
            "f32le",
            "-ar",
            str(RATE),
            "-ac",
            "2",
            "-",
        ]
    )
    mix = np.frombuffer(raw, "<f4").reshape(-1, 2).T
    stem = vocal_stem(mix, model)
    with wave.open(str(folder / "vocals.wav"), "wb") as wav:
        wav.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
        wav.writeframes((np.clip(stem.T, -1, 1) * 32767).astype("<i2").tobytes())
    events = syllables(stem, mix, music["sampleRate"])
    data = {
        "pcmSha256": music["pcmSha256"],
        "modelSha256": MODEL_SHA,
        "syllables": events,
    }
    (folder / "vocal-map.json").write_text(json.dumps(data, indent=2))
    print(f"{len(events)} vocal attack candidates", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--author", type=Path, default=Path("local-media/preview"))
    parser.add_argument(
        "--model", type=Path, default=Path("local-media/UVR-MDX-NET-Voc_FT.onnx")
    )
    args = parser.parse_args()
    main(args.author, args.model)
