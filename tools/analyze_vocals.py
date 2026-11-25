"""Extract vocal phrases and syllable accent roles from UVR Voc_FT vocal stem."""

import argparse
import hashlib
import json
import subprocess
import wave
from pathlib import Path

import numpy as np
import torch

MODEL_SHA = "534b2070fcc7df514b13ef660dc8cbb328679c2374d04354a5c42bb14ecce111"
RATE = 44100


def vocal_stem(mix: np.ndarray, model: Path) -> np.ndarray:
    import onnxruntime as ort

    if hashlib.sha256(model.read_bytes()).hexdigest() != MODEL_SHA:
        raise ValueError("Expected UVR-MDX-NET-Voc_FT.onnx")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    session = ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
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
        parts = torch.from_numpy(estimate).reshape(2, 2, dim_f, count).permute(0, 2, 3, 1)
        restored = torch.zeros_like(spec)
        restored[:, :dim_f] = torch.view_as_complex(parts.contiguous())
        voice = torch.istft(restored, n_fft, hop, window=window, length=length)
        result.append(voice[:, margin:-margin].numpy() * 1.021)
    return np.concatenate(result, axis=1)[:, : mix.shape[1]]


def extract_phrases_and_syllables(stem: np.ndarray, mix: np.ndarray, target_rate: int) -> tuple[list[dict], list[dict]]:
    hop, size = 220, 1024  # ~4.99 ms per hop at 44.1 kHz
    fps = RATE / hop
    window = torch.hann_window(size)

    def analyze_bands(channels: np.ndarray) -> np.ndarray:
        mono = torch.from_numpy(channels.mean(axis=0).astype(np.float32))
        spec = torch.stft(mono, size, hop, window=window, center=True, return_complex=True).abs().numpy()
        # Bins at 43.07 Hz/bin:
        # Fundamental/chest: 5..16 (215..689 Hz)
        # Formant core: 16..55 (689..2368 Hz)
        # Presence/clarity: 55..110 (2368..4737 Hz)
        # Consonant/sibilant: 110..190 (4737..8183 Hz)
        return np.stack(
            [spec[a:b].sum(axis=0) for a, b in ((5, 16), (16, 55), (55, 110), (110, 190))],
            axis=1,
        )

    sung = analyze_bands(stem)
    full = analyze_bands(mix)
    inst = np.maximum(0.0, full - sung)
    core_voice = sung[:, 0] + 1.25 * sung[:, 1] + 0.6 * sung[:, 2]
    core_inst = inst[:, 0] + 1.25 * inst[:, 1] + 0.6 * inst[:, 2]
    ratio = np.clip(core_voice / (1e-5 + core_voice + 0.75 * core_inst), 0.0, 1.0)

    # Smooth vocal presence envelope for phrase detection
    smooth_voice = np.convolve(core_voice, np.ones(12) / 12.0, mode="same")
    voice_floor = max(0.85, float(np.quantile(smooth_voice, 0.82)) * 0.09)
    active = (smooth_voice > voice_floor) & (np.convolve(ratio, np.ones(9) / 9.0, mode="same") > 0.24)

    # Close brief consonant micro-gaps (< 0.16s = 32 hops) and require phrase >= 0.28s
    phrases_raw = []
    in_p, p_start = False, 0
    for i, a in enumerate(active):
        if a and not in_p:
            in_p, p_start = True, i
        elif not a and in_p:
            in_p = False
            if phrases_raw and p_start - phrases_raw[-1][1] < int(0.16 * fps):
                phrases_raw[-1] = (phrases_raw[-1][0], i)
            else:
                phrases_raw.append((p_start, i))
    if in_p:
        phrases_raw.append((p_start, len(active) - 1))
    phrases_raw = [(a, b) for a, b in phrases_raw if (b - a) >= int(0.28 * fps)]

    # Multi-band log spectral flux weighted towards consonant-to-vowel onset
    level = np.log1p(3.0 * sung)
    diff = np.maximum(0.0, level - np.roll(level, 3, axis=0))
    diff[:3] = 0.0
    attack = diff @ np.array([0.24, 0.38, 0.26, 0.12])
    strong = float(np.quantile(attack[active] if active.any() else attack, 0.72))

    phrases = []
    syllables = []
    min_spacing = int(round(0.16 * fps))  # 160 ms minimum syllable spacing

    raw_groups = []
    for pa, pb in phrases_raw:
        p_indices = []
        for i in range(max(5, pa - 3), min(len(attack) - 14, pb + 2)):
            if attack[i] < max(0.15, strong * 0.56):
                continue
            if attack[i] < np.max(attack[i - 4 : i + 5]):
                continue
            sustained_ratio = float(np.median(ratio[i : i + 14]))
            sustained_energy = float(np.mean(core_voice[i : i + 14]))
            if sustained_ratio < 0.28 or sustained_energy < voice_floor:
                continue
            score = float(attack[i]) * (0.5 + 0.5 * sustained_ratio)
            if p_indices and i - p_indices[-1][0] < min_spacing:
                if score <= p_indices[-1][1]:
                    continue
                p_indices.pop()
            p_indices.append((i, score, sustained_ratio))
        # Also split into distinct lyric lines when inter-onset rest >= 0.68s (~1.5 beats)
        sub_group = []
        for item in p_indices:
            if sub_group and (item[0] - sub_group[-1][0]) / fps >= 0.68:
                raw_groups.append(sub_group)
                sub_group = [item]
            else:
                sub_group.append(item)
        if sub_group:
            raw_groups.append(sub_group)

    for pid, p_indices in enumerate(raw_groups):
        pa_idx, pb_idx = p_indices[0][0], p_indices[-1][0] + int(0.18 * fps)
        phrases.append(
            {
                "id": pid,
                "startSample": round(pa_idx * hop * target_rate / RATE),
                "endSample": round(pb_idx * hop * target_rate / RATE),
                "count": len(p_indices),
            }
        )
        peak_k = int(np.argmax([s for _, s, _ in p_indices]))
        for k, (idx, score, v_ratio) in enumerate(p_indices):
            prev_dt = (idx - p_indices[k - 1][0]) / fps if k > 0 else 9.0
            next_dt = (p_indices[k + 1][0] - idx) / fps if k + 1 < len(p_indices) else 9.0
            if k == 0:
                role = "phrase_head"
            elif k == peak_k or k == len(p_indices) - 1:
                role = "phrase_peak"
            elif min(prev_dt, next_dt) < 0.215:
                role = "rapid"
            else:
                role = "lyric"
            syllables.append(
                {
                    "sample": round(idx * hop * target_rate / RATE),
                    "strength": round(float(attack[idx]), 4),
                    "vocalRatio": round(v_ratio, 4),
                    "phraseId": pid,
                    "role": role,
                }
            )
    return phrases, syllables


def main(folder: Path, model: Path, recompute_stem: bool = False) -> None:
    music = json.loads((folder / "music-map.json").read_text(encoding="utf-8"))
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
    voc_wav = folder / "vocals.wav"
    stem = None
    if voc_wav.exists() and not recompute_stem:
        with wave.open(str(voc_wav), "rb") as w:
            if w.getframerate() == RATE and abs(w.getnframes() - mix.shape[1]) <= 64:
                buf = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 2).T
                stem = buf.astype(np.float32) / 32768.0
                if stem.shape[1] < mix.shape[1]:
                    stem = np.pad(stem, ((0, 0), (0, mix.shape[1] - stem.shape[1])))
                else:
                    stem = stem[:, : mix.shape[1]]
    if stem is None:
        stem = vocal_stem(mix, model)
        with wave.open(str(voc_wav), "wb") as wav:
            wav.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
            wav.writeframes((np.clip(stem.T, -1, 1) * 32767).astype("<i2").tobytes())

    phrases, events = extract_phrases_and_syllables(stem, mix, music["sampleRate"])
    data = {
        "pcmSha256": music["pcmSha256"],
        "modelSha256": MODEL_SHA,
        "phrases": phrases,
        "syllables": events,
    }
    (folder / "vocal-map.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    roles = {r: sum(1 for e in events if e["role"] == r) for r in ("phrase_head", "phrase_peak", "rapid", "lyric")}
    print(f"{len(phrases)} vocal phrases, {len(events)} syllable candidates: {roles}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--author", type=Path, default=Path("local-media/preview"))
    parser.add_argument("--model", type=Path, default=Path("local-media/UVR-MDX-NET-Voc_FT.onnx"))
    parser.add_argument("--recompute-stem", action="store_true")
    args = parser.parse_args()
    main(args.author, args.model, args.recompute_stem)
