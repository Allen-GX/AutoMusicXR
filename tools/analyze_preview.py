"""Decode a complete local 48 kHz song and extract beat grid, bar downbeats, and EDM sections."""

import argparse
import hashlib
import json
import subprocess
import wave
from pathlib import Path

import numpy as np
import torch

RATE = 48_000
HOP = 240  # 5.0 ms per frame (200 Hz envelope rate)
N_FFT = 2048


def decode_or_load_wav(source: Path, wav_out: Path) -> bytes:
    if source.resolve() == wav_out.resolve() and wav_out.exists():
        with wave.open(str(wav_out), "rb") as w:
            if w.getframerate() == RATE and w.getnchannels() == 2 and w.getsampwidth() == 2:
                return w.readframes(w.getnframes())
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
    with wave.open(str(wav_out), "wb") as audio:
        audio.setparams((2, 2, RATE, len(pcm) // 4, "NONE", "not compressed"))
        audio.writeframes(pcm)
    return pcm


def load_optional_vocals(output: Path, target_len: int) -> np.ndarray | None:
    voc_path = output / "vocals.wav"
    if not voc_path.exists():
        return None
    with wave.open(str(voc_path), "rb") as w:
        vsr = w.getframerate()
        raw = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").reshape(-1, w.getnchannels())
    mono = raw.mean(axis=1).astype(np.float32) / 32768.0
    if vsr != RATE:
        idx = np.linspace(0, len(mono) - 1, target_len, dtype=np.float32)
        i0 = np.floor(idx).astype(np.int64)
        frac = idx - i0
        i1 = np.minimum(i0 + 1, len(mono) - 1)
        mono = mono[i0] * (1.0 - frac) + mono[i1] * frac
    return mono[:target_len]


def median_filter_2d(spec: torch.Tensor, kernel: int, dim: int) -> torch.Tensor:
    pad = kernel // 2
    if dim == 1:  # time median -> harmonic
        padded = torch.nn.functional.pad(spec.unsqueeze(0), (pad, pad, 0, 0), mode="replicate").squeeze(0)
        return padded.unfold(1, kernel, 1).median(dim=-1).values
    padded = torch.nn.functional.pad(spec.unsqueeze(0), (0, 0, pad, pad), mode="replicate").squeeze(0)
    return padded.unfold(0, kernel, 1).median(dim=-1).values


def track_beats_dp(onset_env: np.ndarray, fps: float) -> tuple[float, np.ndarray]:
    # Autocorrelation tempo estimation in [112, 148] BPM with parabolic sub-lag refinement
    centered = onset_env - np.mean(onset_env)
    lags = np.arange(int(round(fps * 60 / 148)), int(round(fps * 60 / 112)) + 1)
    ac = np.array([float(np.dot(centered[L:], centered[:-L])) for L in lags])
    best_idx = int(np.argmax(ac))
    best_lag = float(lags[best_idx])
    if 0 < best_idx < len(ac) - 1:
        y0, y1, y2 = ac[best_idx - 1], ac[best_idx], ac[best_idx + 1]
        denom = y0 - 2 * y1 + y2
        if abs(denom) > 1e-9:
            best_lag += 0.5 * (y0 - y2) / denom
    bpm = 60.0 * fps / best_lag
    # Check integer-BPM lock common in studio DJ tracks (e.g. 128.00 BPM)
    if abs(bpm - round(bpm)) < 0.45:
        cand_lag = 60.0 * fps / round(bpm)
        bpm = float(round(bpm))
        period = cand_lag
    else:
        period = best_lag

    # Ellis (2007) dynamic programming beat tracker
    n = len(onset_env)
    local_score = np.convolve(onset_env, np.exp(-0.5 * (np.arange(-4, 5) / 1.8) ** 2), mode="same")
    local_score /= max(1e-6, float(np.quantile(local_score, 0.95)))

    min_p = max(10, int(round(period * 0.80)))
    max_p = int(round(period * 1.22))
    search = np.arange(min_p, max_p + 1)
    log_pen = -220.0 * (np.log(search / period) ** 2)

    cumscore = np.zeros(n, dtype=np.float64)
    backlink = np.full(n, -1, dtype=np.int32)
    for t in range(n):
        if t < min_p:
            cumscore[t] = local_score[t]
            continue
        hi = t - min_p
        lo = max(0, t - max_p)
        prev = cumscore[lo : hi + 1][::-1]  # corresponds to lags min_p .. min(max_p, t)
        scores = prev + log_pen[: len(prev)]
        best = int(np.argmax(scores))
        lag = min_p + best
        cumscore[t] = local_score[t] + scores[best]
        backlink[t] = t - lag

    tail_start = max(0, n - int(round(period * 2.2)))
    cur = tail_start + int(np.argmax(cumscore[tail_start:]))
    beats = []
    while cur >= 0:
        beats.append(cur)
        cur = int(backlink[cur])
    beats.reverse()
    beats = np.array(beats, dtype=np.int64)

    # Snap each DP beat to local sharp transient peak within +-3 hops (15 ms) if strong
    snapped = []
    for b in beats:
        lo, hi = max(0, int(b) - 3), min(n - 1, int(b) + 3)
        peak = lo + int(np.argmax(onset_env[lo : hi + 1]))
        if onset_env[peak] > onset_env[b] * 1.18 and onset_env[peak] > np.quantile(onset_env, 0.65):
            snapped.append(peak)
        else:
            snapped.append(int(b))
    return round(bpm, 2), np.array(snapped, dtype=np.int64)


def detect_bar_phase(beats: np.ndarray, kick_flux: np.ndarray, snare_flux: np.ndarray, sub_rms: np.ndarray, harm_flux: np.ndarray) -> tuple[int, int]:
    # Determine which beat index modulo 4 is beat 1 (downbeat), and 4-bar phrase offset
    phase_scores = np.zeros(4, dtype=np.float64)
    for p in range(4):
        b1 = beats[p::4]
        b2 = beats[(p + 1) % 4 :: 4]
        b3 = beats[(p + 2) % 4 :: 4]
        b4 = beats[(p + 3) % 4 :: 4]
        # Downbeats have strong kick + harmonic chord change + step-up in sub-bass
        sub_jump = np.array([
            max(0.0, float(sub_rms[min(len(sub_rms) - 1, b + 8)] - sub_rms[max(0, b - 12)]))
            for b in b1
        ]).mean()
        kick_score = kick_flux[b1].mean() + 0.5 * kick_flux[b3].mean()
        backbeat_score = 0.45 * (snare_flux[b2].mean() + snare_flux[b4].mean())
        harm_score = 0.65 * harm_flux[b1].mean()
        phase_scores[p] = kick_score + backbeat_score + harm_score + 1.4 * sub_jump
    beat_phase = int(np.argmax(phase_scores))

    # Also find 4-bar (16-beat) phrase alignment modulo 4 bars
    downbeats = beats[beat_phase::4]
    phrase_scores = np.zeros(4, dtype=np.float64)
    for q in range(4):
        db = downbeats[q::4]
        jumps = [
            abs(float(sub_rms[min(len(sub_rms) - 1, d + 40)].mean() if False else sub_rms[min(len(sub_rms) - 1, d + 20)] - sub_rms[max(0, d - 20)]))
            + float(harm_flux[d])
            for d in db
        ]
        phrase_scores[q] = float(np.mean(jumps)) if jumps else 0.0
    phrase_bar_phase = int(np.argmax(phrase_scores))
    return beat_phase, phrase_bar_phase


def segment_sections(
    beats: np.ndarray,
    beat_phase: int,
    sub_rms: np.ndarray,
    perc_flux: np.ndarray,
    hat_rms: np.ndarray,
    vocal_rms: np.ndarray | None,
    frame_count: int,
) -> list[dict]:
    downbeats = beats[beat_phase::4]
    if len(downbeats) < 4:
        return [{"kind": "drop", "startSample": 0, "endSample": frame_count, "energy": 1.0}]

    bar_bounds = [0] + [int(d * HOP) for d in downbeats[1:]] + [frame_count]
    n_bars = len(bar_bounds) - 1
    bar_sub = np.zeros(n_bars)
    bar_hat = np.zeros(n_bars)
    bar_perc = np.zeros(n_bars)
    bar_voc = np.zeros(n_bars)

    for i in range(n_bars):
        a = max(0, bar_bounds[i] // HOP)
        b = max(a + 1, min(len(sub_rms), bar_bounds[i + 1] // HOP))
        bar_sub[i] = float(sub_rms[a:b].mean())
        bar_hat[i] = float(hat_rms[a:b].mean())
        bar_perc[i] = float((perc_flux[a:b] > np.quantile(perc_flux, 0.78)).mean())
        if vocal_rms is not None:
            bar_voc[i] = float(vocal_rms[a:b].mean())

    sub_hi = max(1e-5, float(np.quantile(bar_sub, 0.85)))
    hat_hi = max(1e-5, float(np.quantile(bar_hat, 0.85)))
    voc_hi = max(1e-5, float(np.quantile(bar_voc, 0.80))) if vocal_rms is not None else 1.0

    sub_n = np.clip(bar_sub / sub_hi, 0.0, 1.35)
    hat_n = np.clip(bar_hat / hat_hi, 0.0, 1.35)
    voc_n = np.clip(bar_voc / voc_hi, 0.0, 1.35) if vocal_rms is not None else np.zeros(n_bars)

    labels = []
    for i in range(n_bars):
        t_sec = bar_bounds[i] / RATE
        next_sub = float(sub_n[i + 1 : min(n_bars, i + 4)].max()) if i + 1 < n_bars else 0.0
        if t_sec < 13.0 and sub_n[i] < 0.55:
            labels.append("intro")
        elif t_sec > (frame_count / RATE - 8.5) and sub_n[i] < 0.60:
            labels.append("outro")
        elif sub_n[i] >= 0.86 and hat_n[i] >= 0.62:
            if vocal_rms is not None and voc_n[i] < 0.22:
                labels.append("rave_drop")
            else:
                labels.append("drop")
        elif sub_n[i] < 0.62 and hat_n[i] >= 0.58 and next_sub >= 0.82:
            labels.append("buildup")
        elif i + 2 < n_bars and next_sub >= 0.88 and hat_n[i] >= 0.68 and sub_n[i] < 0.82:
            labels.append("buildup")
        elif sub_n[i] < 0.52 and t_sec > 20.0:
            labels.append("breakdown")
        else:
            labels.append("verse")

    # Smooth isolated single-bar flips (except genuine 1-2 bar EDM bass-cut buildups!)
    for i in range(1, n_bars - 1):
        if labels[i] != labels[i - 1] and labels[i - 1] == labels[i + 1] and labels[i] != "buildup":
            labels[i] = labels[i - 1]

    sections = []
    start_bar = 0
    for i in range(1, n_bars + 1):
        if i == n_bars or labels[i] != labels[start_bar]:
            energy = float(0.55 * sub_n[start_bar:i].mean() + 0.45 * hat_n[start_bar:i].mean())
            sections.append(
                {
                    "kind": labels[start_bar],
                    "startSample": int(bar_bounds[start_bar]),
                    "endSample": int(bar_bounds[i]),
                    "startSec": round(bar_bounds[start_bar] / RATE, 3),
                    "endSec": round(bar_bounds[i] / RATE, 3),
                    "bars": int(i - start_bar),
                    "energy": round(energy, 3),
                }
            )
            start_bar = i
    return sections


def analyze(source: Path, output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    wav_path = output / "song.wav"
    pcm = decode_or_load_wav(source, wav_path)
    stereo = np.frombuffer(pcm, dtype="<i2").reshape(-1, 2)
    frame_count = len(stereo)
    if frame_count < RATE * 2:
        raise ValueError("Track must contain at least two seconds of music")

    mix_mono = stereo.mean(axis=1).astype(np.float32) / 32768.0
    vocal_mono = load_optional_vocals(output, frame_count)
    inst_mono = mix_mono - vocal_mono if vocal_mono is not None else mix_mono

    window = torch.hann_window(N_FFT)
    inst_t = torch.from_numpy(inst_mono)
    spec = torch.stft(inst_t, N_FFT, HOP, window=window, center=True, return_complex=True).abs()

    # Harmonic-Percussive separation on instrumental stem
    harm = median_filter_2d(spec, 17, dim=1)
    perc = median_filter_2d(spec, 17, dim=0)
    p_mask = (perc**2) / (harm**2 + perc**2 + 1e-8)
    perc_spec = (spec * p_mask).numpy()
    harm_spec = (spec * (1.0 - p_mask)).numpy()
    raw_spec = spec.numpy()

    # Bin resolution = 48000 / 2048 = 23.4375 Hz
    # Sub/Kick: bins 1..6 (23..140 Hz)
    # Snare/Body: bins 8..110 (187..2578 Hz)
    # Hi-hat/Air: bins 210..600 (4921..14062 Hz)
    sub_rms = np.sqrt((raw_spec[1:6] ** 2).mean(axis=0))
    hat_rms = np.sqrt((perc_spec[210:600] ** 2).mean(axis=0))

    def band_flux(mat: np.ndarray, lo: int, hi: int) -> np.ndarray:
        mag = np.log1p(8.0 * mat[lo:hi])
        diff = np.maximum(0.0, mag[:, 1:] - mag[:, :-1]).mean(axis=0)
        flux = np.concatenate([[0.0], diff])
        q = float(np.quantile(flux, 0.96))
        return flux / max(1e-5, q)

    kick_flux = band_flux(perc_spec, 1, 7)
    snare_flux = band_flux(perc_spec, 8, 120)
    hat_flux = band_flux(perc_spec, 210, 600)
    harm_flux = band_flux(harm_spec, 3, 95)

    vocal_rms = None
    if vocal_mono is not None:
        voc_spec = torch.stft(
            torch.from_numpy(vocal_mono), N_FFT, HOP, window=window, center=True, return_complex=True
        ).abs().numpy()
        vocal_rms = np.sqrt((voc_spec[9:160] ** 2).mean(axis=0))

    combined_flux = 0.58 * kick_flux + 0.32 * snare_flux + 0.10 * hat_flux
    bpm, beat_hops = track_beats_dp(combined_flux, RATE / HOP)
    beat_phase, phrase_bar_phase = detect_bar_phase(beat_hops, kick_flux, snare_flux, sub_rms, harm_flux)
    sections = segment_sections(beat_hops, beat_phase, sub_rms, combined_flux, hat_rms, vocal_rms, frame_count)

    # Extract clean percussive onset peaks for fine accents
    peaks = (
        np.where(
            (combined_flux[1:-1] > combined_flux[:-2])
            & (combined_flux[1:-1] >= combined_flux[2:])
            & (combined_flux[1:-1] > np.quantile(combined_flux, 0.80))
        )[0]
        + 1
    )

    beat_grid = []
    for idx, h in enumerate(beat_hops):
        sample = int(min(frame_count - 1, h * HOP))
        rel = idx - beat_phase
        bar_idx = rel // 4
        beat_in_bar = (rel % 4) + 1
        lo, hi = max(0, int(h) - 2), min(len(kick_flux), int(h) + 3)
        k_s = float(kick_flux[lo:hi].max())
        s_s = float(snare_flux[lo:hi].max())
        h_s = float(hat_flux[lo:hi].max())
        band = ("kick", "snare", "hat")[int(np.argmax([k_s, s_s * 0.95, h_s * 0.75]))]
        beat_grid.append(
            {
                "sample": sample,
                "bar": int(bar_idx),
                "beatInBar": int(beat_in_bar),
                "isPhraseStart": bool(beat_in_bar == 1 and ((bar_idx - phrase_bar_phase) % 4 == 0)),
                "strength": round(float(max(k_s, s_s)), 4),
                "band": band,
            }
        )

    result = {
        "schemaMajor": 1,
        "sampleRate": RATE,
        "frameCount": frame_count,
        "sourceStartSeconds": 0.0,
        "pcmSha256": hashlib.sha256(pcm).hexdigest(),
        "estimatedBpm": bpm,
        "beatPhase": beat_phase,
        "phraseBarPhase": phrase_bar_phase,
        "sections": sections,
        "beatGrid": beat_grid,
        "onsets": [
            {"sample": int(p * HOP), "strength": round(float(combined_flux[p]), 5)}
            for p in peaks
            if p * HOP < frame_count
        ],
    }
    (output / "music-map.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    sec_summary = ", ".join(f"{s['kind']}({s['startSec']:.0f}-{s['endSec']:.0f}s)" for s in sections)
    print(
        f"{frame_count} PCM frames; {bpm} BPM; {len(beat_grid)} beats; "
        f"{len(sections)} sections: {sec_summary}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, nargs="?", default=Path("local-media/preview/song.wav"))
    parser.add_argument("--out", type=Path, default=Path("local-media/preview"))
    args = parser.parse_args()
    analyze(args.source, args.out)
