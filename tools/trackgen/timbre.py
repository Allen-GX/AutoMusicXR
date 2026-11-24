"""Classify percussive attacks in the accompaniment after vocal separation."""

import subprocess
import numpy as np


def percussion_map(folder, rate):
    def decode(file):
        data = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(folder / file),
                "-ar",
                "16000",
                "-ac",
                "1",
                "-f",
                "f32le",
                "-",
            ]
        )
        return np.frombuffer(data, "<f4")

    mix, voice = decode("song.wav"), decode("vocals.wav")
    length = min(len(mix), len(voice))
    signal = np.pad(mix[:length] - voice[:length], 512)
    frames = np.lib.stride_tricks.sliding_window_view(signal, 1024)[::160]
    bands = []
    for i in range(0, len(frames), 512):
        fft = np.abs(np.fft.rfft(frames[i : i + 512] * np.hanning(1024)))
        bands.append(
            np.stack(
                [fft[:, lo:hi].sum(1) for lo, hi in ((3, 11), (35, 200), (320, 495))], 1
            )
        )
    energy = np.log1p(np.concatenate(bands))
    flux = np.maximum(0, energy - np.roll(energy, 2, axis=0))
    flux[:2] = 0
    flux /= np.maximum(0.01, np.quantile(flux, 0.93, axis=0))
    return flux


def color_at(flux, sample, rate):
    center = round(sample / rate * 100)
    strength = flux[max(0, center - 3) : center + 4].max(axis=0)
    return ("bass", "backbeat", "treble")[int(np.argmax(strength))]
