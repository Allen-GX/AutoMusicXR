"""
Precision Rhythm & Lyric Character Alignment + Accompaniment Cue Track Generator
for《与天齐》(池澜, DJ冷冰冰) in AutoMusicXR.

Generates:
1. local-media/rhythm-demo/rhythm-map.json       (exact drums + per-character Chinese lyrics + v1.0 comparison)
2. local-media/rhythm-demo/01_原曲+鼓点+歌词字_全卡点示意.mp3  (and .wav)
3. local-media/rhythm-demo/02_原曲+纯鼓点卡点.mp3
4. local-media/rhythm-demo/03_原曲+纯歌词字卡点.mp3
5. local-media/rhythm-demo/04_纯人声+歌词字卡点_精确听检.mp3
6. Separate stems for the interactive web player (stems/*.mp3)
"""

from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path
import numpy as np
import torch

ROOT = Path(r"C:\claude-ai-project\AutoMusicXR")
PREV = ROOT / "local-media" / "preview"
WHISPER_V2 = Path(r"C:\Users\Admin\.gemini\antigravity\brain\9eab14b4-6c43-4b2a-8794-94992c47837e\scratch\whisper_vocals_v2.json")
OUT_DIR = ROOT / "local-media" / "rhythm-demo"
SR = 48_000


# ============================================================================
# 1. VERIFIED GROUND-TRUTH CHINESE LYRICS MAPPED TO WHISPER V2 SEGMENTS
# ============================================================================
# Each entry maps whisper segment id -> exact sung Chinese text (punctuation stripped for char alignment,
# while keeping display lines clean).
VERIFIED_SEGMENTS: list[tuple[int, str]] = [
    (1, "我本该命途齐天，唯有破开了天，我困在命运指尖"),
    (2, "借我千锤百炼，教这日月且随我换新天"),
    (3, "凭这傲骨逆转流年"),
    (4, "凭什么诸佛龙象，权贵或是微尘"),
    (5, "都休想拨弄乾坤，勿听勿信勿论"),
    (6, "哪管他圣贤乱臣，豪杰或是游魂"),
    (7, "叹世俗是浊是清对错难论"),
    (8, "此番狂歌当哭成魔亦成仙"),
    (9, "睥睨那万古长夜无边"),
    (10, "纵然这三界浩劫不过是转眼间"),
    (11, "誓要杀出清白画卷"),
    (12, "谁判我永堕深渊，佛魔皆斩断"),
    (13, "偏要踏上云巅，敢去下黄泉"),
    (14, "我独饮风雪万千"),
    (15, "轮回有何怨，历经业火"),
    (16, "熬炼，凭这傲骨"),
    (17, "且随我逆转流年，肩挑万里"),
    (18, "风尘，万古谁与我同尊"),
    (19, "狂风骤雨任倾盆"),
    (20, "我不敬佛也不敬神"),
    (21, "我偏要斩断这因和缘"),
    (22, "就算是烈火燃灰"),
    (23, "随我倾覆这凌霄大殿"),
    (24, "且看我无坚不摧"),
    (25, "此番狂歌当哭成魔亦成仙"),
    (26, "睥睨那万古长夜无边"),
    (27, "纵然这三界浩劫不过是转眼间"),
    (28, "誓要杀出清白画卷"),
    (29, "谁判我永堕深渊"),
    (30, "佛魔皆斩断"),
    (31, "偏要踏上云巅"),
    (32, "敢去下黄泉"),
    (33, "独饮风雪万千"),
    (34, "轮回有何怨"),
    (35, "历经业火熬炼"),
    (36, "凭这傲骨"),
    (37, "且随我逆转流年"),
    (38, "谁判我永堕深渊"),
    (39, "佛魔皆斩断"),
    (40, "偏要踏上云巅"),
    (41, "敢去下黄泉"),
    (42, "我独饮风雪万千"),
    (43, "轮回有何怨"),
    (44, "历经业火熬炼"),
    (45, "凭这傲骨"),
    (46, "且随我逆转流年"),
]

# Readable musical section markers for《与天齐》
SECTIONS = [
    {"id": "intro", "name": "前奏 · 国风慢起 (125 BPM)", "start": 0.0, "end": 18.1, "bpm": 125.0},
    {"id": "dj_in", "name": "DJ 切拍进鼓 (127.5 BPM)", "start": 18.1, "end": 25.0, "bpm": 127.52},
    {"id": "verse1", "name": "主歌1 · 凭什么诸佛龙象", "start": 25.0, "end": 40.3, "bpm": 127.52},
    {"id": "pre1", "name": "过渡1 · 此番狂歌当哭", "start": 40.3, "end": 57.2, "bpm": 127.52},
    {"id": "chorus1", "name": "副歌高潮1 · 谁判我永堕深渊", "start": 57.2, "end": 72.27, "bpm": 127.52},
    {"id": "rap", "name": "说唱段 · 切拍提速 (128 BPM)", "start": 72.27, "end": 87.45, "bpm": 128.0},
    {"id": "pre2", "name": "过渡2 · 此番狂歌当哭", "start": 87.45, "end": 104.05, "bpm": 128.0},
    {"id": "chorus2", "name": "副歌高潮2 · Drop 重鼓", "start": 104.05, "end": 121.96, "bpm": 128.0},
    {"id": "rave", "name": "纯电音 Rave Drop (无歌词纯鼓点)", "start": 121.96, "end": 136.02, "bpm": 128.0},
    {"id": "chorus3", "name": "尾声副歌 · 逆转流年", "start": 136.02, "end": 155.745, "bpm": 128.0},
]


def load_audio() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    with wave.open(str(PREV / "song.wav"), "rb") as w:
        assert w.getframerate() == SR
        raw = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").reshape(-1, 2)
    mix_stereo = raw.astype(np.float32) / 32768.0

    with wave.open(str(PREV / "vocals.wav"), "rb") as w:
        vsr = w.getframerate()
        vraw = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").reshape(-1, w.getnchannels())
    v_stereo_44 = vraw.astype(np.float32) / 32768.0
    # Resample vocals stereo cleanly to 48kHz matching exact length of mix_stereo
    n_target = len(mix_stereo)
    idx = np.linspace(0, len(v_stereo_44) - 1, n_target, dtype=np.float32)
    i0 = np.floor(idx).astype(np.int64)
    frac = (idx - i0)[:, None]
    i1 = np.minimum(i0 + 1, len(v_stereo_44) - 1)
    voc_stereo = v_stereo_44[i0] * (1.0 - frac) + v_stereo_44[i1] * frac
    inst_mono = (mix_stereo - voc_stereo).mean(axis=1)
    return mix_stereo, voc_stereo, inst_mono


def fast_onset(spec: np.ndarray, lo: int, hi: int, pre_ms: int, post_ms: int) -> tuple[np.ndarray, np.ndarray]:
    e = np.sqrt((spec[lo:hi] ** 2).mean(axis=0))
    le = np.log1p(20.0 * e)
    cs = np.concatenate([[0.0], np.cumsum(le)])
    n = len(le)
    t = np.arange(n)
    a0, a1 = np.clip(t - pre_ms, 0, n), np.clip(t - 1, 0, n)
    b0, b1 = t, np.clip(t + post_ms, 0, n)
    pre_m = (cs[a1] - cs[a0]) / np.maximum(1, a1 - a0)
    post_m = (cs[b1] - cs[b0]) / np.maximum(1, b1 - b0)
    d = np.maximum(0.0, post_m - pre_m) * np.sqrt(np.clip(e / (np.quantile(e, 0.90) + 1e-6), 0.0, 2.0))
    return d / (np.quantile(d, 0.995) + 1e-6), e / (np.quantile(e, 0.99) + 1e-6)


# ============================================================================
# 2. MULTI-TEMPO REAL DRUM HIT DETECTOR
# ============================================================================
def extract_drums(inst_mono: np.ndarray, duration: float) -> tuple[list[dict], list[dict]]:
    HOP = 48  # 1.0 ms -> 1000 fps
    N_FFT = 512  # 10.7 ms -> razor-sharp transient timing
    fps = SR / HOP
    win = torch.hann_window(N_FFT)
    spec = torch.stft(torch.from_numpy(inst_mono), N_FFT, HOP, window=win, center=True, return_complex=True).abs().numpy()

    # Sub/Kick punch (47..187 Hz), Kick beater / Snare body+crack (750..4500 Hz), Hat (6500..15000 Hz)
    kf, ke = fast_onset(spec, 1, 3, pre_ms=20, post_ms=6)
    sf, se = fast_onset(spec, 8, 48, pre_ms=14, post_ms=4)
    hf, he = fast_onset(spec, 70, 160, pre_ms=10, post_ms=3)
    # Spectral flatness in mid-high band (distinguishes crisp snare/clap noise from melodic synth notes!)
    band_s = spec[10:55] + 1e-8
    geo = np.exp(np.mean(np.log(band_s), axis=0))
    ari = np.mean(band_s, axis=0)
    flatness = geo / ari  # ~0.15 for tonal synth, ~0.40-0.75 for crisp snare/clap!

    # Three verified exact tempo zones (downbeat t0 = Bar 1 Beat 1 of each zone):
    # Zone 1: Intro 125.00 BPM, Bar 1 Beat 1 = 1.188s
    # Zone 2: Main1 127.52 BPM, Bar 1 Beat 1 = 18.637s (starts pickup beat 4 at 18.167s)
    # Zone 3: Main2 128.00 BPM, Bar 1 Beat 1 = 73.213s (starts beat 3 at 72.275s)
    zones = [
        {"name": "zone1", "bpm": 125.00, "downbeat0": 1.188, "t_start": 0.90, "t_end": 17.85},
        {"name": "zone2", "bpm": 127.52, "downbeat0": 18.637, "t_start": 17.95, "t_end": 72.05},
        {"name": "zone3", "bpm": 128.00, "downbeat0": 73.213, "t_start": 72.10, "t_end": duration - 0.15},
    ]

    # True structural drop explosions (each immediately follows a bass-cut break or snare buildup!)
    # 18.637: Intro -> DJ beat enters
    # 58.170: Chorus 1 ("永" after 56.4-57.8s bass-cut!) — NOT 60.042 ("佛")!
    # 105.088: Chorus 2 ("永" after 103.4-104.8s bass-cut!)
    # 121.963: Rave Drop (after 121.0-121.8s snare buildup!)
    drop_times = [18.637, 58.170, 105.088, 121.963]

    beats_grid: list[dict] = []
    drum_hits: list[dict] = []
    bar_counter = 0

    for z in zones:
        per = 60.0 / z["bpm"]
        k0 = int(np.ceil((z["t_start"] - z["downbeat0"]) / per))
        k1 = int(np.floor((z["t_end"] - z["downbeat0"]) / per))
        for k in range(k0, k1 + 1):
            t_grid = z["downbeat0"] + k * per
            if t_grid < 0.2 or t_grid > duration - 0.15:
                continue
            beat_in_bar = (k % 4) + 1
            if beat_in_bar == 1:
                bar_counter += 1

            ic = int(round(t_grid * fps))
            # Measure transient strength in tight +-18ms window around exact grid beat
            lo_w, hi_w = max(0, ic - 18), min(len(kf) - 1, ic + 18)
            lo_k, hi_k = max(0, ic - 15), min(len(kf) - 1, ic + 28)  # sub punch can peak +5..18ms after beater
            k_rel = int(np.argmax(kf[lo_k:hi_k + 1]))
            k_peak = float(kf[lo_k + k_rel])
            k_sub = float(ke[ic : min(len(ke), ic + 55)].mean())

            s_rel = int(np.argmax(sf[lo_w:hi_w + 1]))
            s_peak = float(sf[lo_w + s_rel])
            s_idx = lo_w + s_rel
            s_flat = float(flatness[max(0, s_idx - 3) : min(len(flatness), s_idx + 6)].max())

            h_peak = float(hf[lo_w:hi_w + 1].max())

            # Snap timestamp to exact acoustic attack (prefer sharp beater/snare transient within +-15ms)
            comb_w = 0.55 * kf[lo_w:hi_w + 1] + 0.45 * sf[lo_w:hi_w + 1]
            snap_offset_ms = int(np.argmax(comb_w)) - (ic - lo_w)
            # Keep snap tight (+-14ms) so grid groove stays rock-solid
            snap_offset_ms = int(np.clip(snap_offset_ms, -14, 14))
            t_exact = round(t_grid + snap_offset_ms / 1000.0, 4)

            beats_grid.append({
                "t": t_exact,
                "tGrid": round(t_grid, 4),
                "bpm": z["bpm"],
                "bar": bar_counter,
                "beatInBar": beat_in_bar,
                "kickVal": round(k_peak, 3),
                "snareVal": round(s_peak, 3),
                "subE": round(k_sub, 3),
            })

            is_drop = any(abs(t_exact - dt) < 0.08 for dt in drop_times)

            # Decide real audible drum events on this beat!
            # Intro (0-18s) is sparse guofeng drum + percussion; Main (18s+) is full DJ groove
            in_intro = t_exact < 17.9
            # Notice: in breaks (like 16.2-18.0s, 56.8-57.8s, 103.5-104.8s), both k_peak and s_peak drop low!
            if in_intro:
                has_kick = (k_peak > 0.28 and k_sub > 0.13) or (beat_in_bar == 1 and (k_peak > 0.18 or s_peak > 0.35))
                has_snare = (s_peak > 0.42 and s_flat > 0.28) and not has_kick
            else:
                # Beat 1 & 3 are primary anchors; Beat 2 & 4 have kicks in 4-on-floor drops and claps/snares in groove
                if beat_in_bar == 1:
                    has_kick = (k_peak > 0.26 and k_sub > 0.16) or is_drop
                    has_snare = (s_peak > 0.56 and s_flat > 0.34 and not has_kick)
                elif beat_in_bar == 3:
                    # Half-time snare/clap lives strongly on Beat 3 in verse/rap, plus kick in 4-on-floor drops!
                    has_snare = (s_peak > 0.32 and s_flat > 0.26)
                    has_kick = (k_peak > 0.38 and k_sub > 0.24) and not (has_snare and k_peak < 0.55)
                else:  # Beat 2 & 4
                    has_snare = (s_peak > 0.42 and s_flat > 0.30)
                    has_kick = (k_peak > 0.36 and k_sub > 0.22)

            if has_kick:
                kind = "drop" if is_drop else ("kick_heavy" if beat_in_bar == 1 else "kick")
                drum_hits.append({
                    "t": t_exact,
                    "kind": kind,
                    "bar": bar_counter,
                    "beatInBar": beat_in_bar,
                    "strength": round(min(1.5, max(k_peak, 0.9 if is_drop else 0.0)), 3),
                })
            if has_snare:
                # If simultaneous with kick, keep both OR mark snare slightly crisply
                drum_hits.append({
                    "t": t_exact,
                    "kind": "snare",
                    "bar": bar_counter,
                    "beatInBar": beat_in_bar,
                    "strength": round(min(1.5, s_peak), 3),
                })

            # Also check for genuine strong 8th-note / syncopated drum fills (+0.5 beat)
            # Keep clean & musical: trigger on real buildup rolls (54-60s, 118.5-122s) or sharp standout fills,
            # NOT on regular offbeat hi-hats!
            t_half = t_grid + 0.5 * per
            if t_half < z["t_end"] and t_half > 18.0:
                ih = int(round(t_half * fps))
                lo_h, hi_h = max(0, ih - 14), min(len(sf) - 1, ih + 14)
                sh_rel = int(np.argmax(sf[lo_h:hi_h + 1]))
                sh_peak = float(sf[lo_h + sh_rel])
                sh_idx = lo_h + sh_rel
                sh_flat = float(flatness[max(0, sh_idx - 3) : min(len(flatness), sh_idx + 6)].max())
                kh_peak = float(kf[lo_h:hi_h + 1].max())
                in_buildup = (54.0 <= t_half <= 60.0) or (118.5 <= t_half <= 122.0)
                fill_thr = 0.52 if in_buildup else 0.78
                flat_thr = 0.34 if in_buildup else 0.44
                if sh_peak > fill_thr and sh_flat > flat_thr:
                    t_h_exact = round(t_half + np.clip(sh_rel - (ih - lo_h), -12, 12) / 1000.0, 4)
                    drum_hits.append({
                        "t": t_h_exact,
                        "kind": "snare_fill",
                        "bar": bar_counter,
                        "beatInBar": beat_in_bar + 0.5,
                        "strength": round(min(1.3, sh_peak), 3),
                    })
                elif kh_peak > 0.84 and sh_peak > 0.42:
                    k_rel_h = int(np.argmax(kf[lo_h:hi_h + 1]))
                    t_h_exact = round(t_half + np.clip(k_rel_h - (ih - lo_h), -12, 12) / 1000.0, 4)
                    drum_hits.append({
                        "t": t_h_exact,
                        "kind": "kick",
                        "bar": bar_counter,
                        "beatInBar": beat_in_bar + 0.5,
                        "strength": round(min(1.2, kh_peak), 3),
                    })

    drum_hits.sort(key=lambda x: (x["t"], 0 if "kick" in x["kind"] or x["kind"] == "drop" else 1))
    return beats_grid, drum_hits


# ============================================================================
# 3. PRECISION CHARACTER-LEVEL LYRIC ALIGNMENT (WHISPER + UVR ACOUSTIC ONSET)
# ============================================================================
def align_lyrics(voc_stereo: np.ndarray, beats_grid: list[dict]) -> tuple[list[dict], list[dict]]:
    voc_mono = voc_stereo.mean(axis=1)
    # 2ms hop (500 fps) STFT on clean UVR vocal stem
    HOP = 96  # 2.0 ms at 48 kHz
    N_FFT = 1024  # 21.3 ms -> 46.875 Hz/bin
    fps = SR / HOP  # 500.0 Hz
    win = torch.hann_window(N_FFT)
    vspec = torch.stft(torch.from_numpy(voc_mono), N_FFT, HOP, window=win, center=True, return_complex=True).abs().numpy()

    # Vocal bands:
    # Chest/fundamental: 187..656 Hz (bins 4..14)
    # Formant core (vowel clarity): 656..2531 Hz (bins 14..54)
    # Consonant / articulation / sibilant: 2531..7500 Hz (bins 54..160)
    e_chest = np.sqrt((vspec[4:14] ** 2).mean(axis=0))
    e_vowel = np.sqrt((vspec[14:54] ** 2).mean(axis=0))
    e_cons = np.sqrt((vspec[54:160] ** 2).mean(axis=0))
    voc_rms = 0.35 * e_chest + 0.45 * e_vowel + 0.20 * e_cons
    voc_rms_n = voc_rms / (np.quantile(voc_rms, 0.98) + 1e-6)

    # Multi-band spectral novelty (catches BOTH consonant attacks AND vowel-to-vowel legato changes!)
    log_s = np.log1p(12.0 * vspec[4:150])
    # Positive spectral flux over 12ms (6 frames)
    pos_diff = np.maximum(0.0, log_s[:, 6:] - log_s[:, :-6])
    flux_vowel = pos_diff[:50].mean(axis=0)
    flux_cons = pos_diff[50:].mean(axis=0)
    flux_vowel = np.concatenate([np.zeros(6), flux_vowel])
    flux_cons = np.concatenate([np.zeros(6), flux_cons])

    # Amplitude rise (10ms)
    le = np.log1p(16.0 * voc_rms)
    amp_rise = np.maximum(0.0, le - np.roll(le, 6))
    amp_rise[:6] = 0.0

    # Combined syllable onset curve (at 500 fps = 2ms resolution!)
    syl_onset = (
        0.42 * (flux_vowel / (np.quantile(flux_vowel, 0.99) + 1e-6))
        + 0.28 * (flux_cons / (np.quantile(flux_cons, 0.99) + 1e-6))
        + 0.30 * (amp_rise / (np.quantile(amp_rise, 0.99) + 1e-6))
    )
    # Smooth slightly with 6ms triangular kernel to avoid double-peaks inside one consonant
    syl_smooth = np.convolve(syl_onset, np.array([0.2, 0.6, 0.2]), mode="same")

    # Load Whisper V2 word timestamps
    wv = json.loads(WHISPER_V2.read_text(encoding="utf-8"))
    seg_by_id = {s["id"]: s for s in wv["segments"]}

    # Helper: unpack Whisper words into per-character hint intervals
    def whisper_char_hints(seg: dict) -> list[tuple[float, float]]:
        hints = []
        for w in seg["words"]:
            chars = [c for c in w["word"].strip() if "\u4e00" <= c <= "\u9fff"]
            if not chars:
                continue
            dt = (w["end"] - w["start"]) / len(chars)
            for j in range(len(chars)):
                hints.append((w["start"] + j * dt, w["start"] + (j + 1) * dt))
        return hints

    beat_times = np.array([b["t"] for b in beats_grid])
    lines_out: list[dict] = []
    chars_out: list[dict] = []

    for seg_id, clean_text in VERIFIED_SEGMENTS:
        seg = seg_by_id[seg_id]
        raw_hints = whisper_char_hints(seg)
        # Clean Chinese characters (no punctuation)
        sub_phrases = [p for p in clean_text.split("，") if p]
        clean_chars = [c for c in clean_text if "\u4e00" <= c <= "\u9fff"]
        n_c = len(clean_chars)
        if n_c == 0:
            continue

        # Map each clean_char to its Whisper [hint_start, hint_end]
        if len(raw_hints) == n_c:
            char_hints = raw_hints
        else:
            # Interpolate linearly in index space if count differs by 1-2 chars (only intro #01/#02/#03)
            char_hints = []
            for i in range(n_c):
                pos = i * (len(raw_hints) - 1) / max(1, n_c - 1) if len(raw_hints) > 1 else 0.0
                lo_i = int(np.floor(pos))
                hi_i = min(len(raw_hints) - 1, lo_i + 1)
                f = pos - lo_i
                hs = raw_hints[lo_i][0] * (1 - f) + raw_hints[hi_i][0] * f
                he = raw_hints[lo_i][1] * (1 - f) + raw_hints[hi_i][1] * f
                char_hints.append((hs, he))

        # Special fix for Intro #01 where "我本该" starts at 0.68s (Whisper put 0.02s silence!)
        # And "我困在命运指尖" starts at ~8.35s (Whisper missed "我" and started at 8.53s)
        if seg_id == 1:
            # Verified Intro acoustic anchors (125 BPM downbeats at 1.188s, 5.028s, 8.868s):
            # L00: 我(0.68) 本(0.89) 该(1.05) | 命(1.19·重!) 途(1.65) 齐(2.11) 天(2.47)
            # L01: 唯(4.57) 有(4.77) | 破(5.03·重!) 开(5.49) 了(6.00) 天(6.21)
            # L02: 我(8.35) 困(8.56) 在(8.72) | 命(8.89·重!) 运(9.35) 指(9.78) 尖(10.23)
            char_hints = [
                (0.67, 0.86), (0.89, 1.03), (1.05, 1.16), (1.19, 1.58), (1.65, 2.06), (2.11, 2.44), (2.47, 3.05),
                (4.57, 4.75), (4.77, 4.98), (5.03, 5.44), (5.49, 5.94), (6.00, 6.18), (6.21, 6.80),
                (8.35, 8.53), (8.56, 8.69), (8.72, 8.85), (8.89, 9.31), (9.35, 9.74), (9.78, 10.18), (10.23, 10.78),
            ]
        elif seg_id == 2:
            # L03: 借(12.17) 我(12.36) 千(12.66·重!) 锤(12.87) 百(13.27) 炼(13.58)
            # L04: 教(13.95) 这(14.18) 日(14.36) 月(14.55·重!) 且(14.81) 随(14.96) 我(15.16) 换(15.41) 新(15.60) 天(16.02)
            char_hints = [
                (12.17, 12.33), (12.36, 12.60), (12.66, 12.84), (12.87, 13.22), (13.27, 13.54), (13.58, 13.90),
                (13.95, 14.14), (14.18, 14.33), (14.36, 14.51), (14.55, 14.78), (14.81, 14.94),
                (14.96, 15.13), (15.16, 15.38), (15.41, 15.58), (15.60, 15.96), (16.02, 16.46),
            ]

        # Track which characters start a sub-phrase (after comma or start of segment)
        phrase_starts = set()
        cursor_p = 0
        for sp in sub_phrases:
            phrase_starts.add(cursor_p)
            cursor_p += len(sp)

        # Viterbi / DP Acoustic Snapping on vocals.wav!
        # For Intro seg_id 1 & 2 (manually verified exact anchors), use tight +-28ms snap to preserve exact downbeat lock!
        tight_intro = seg_id in (1, 2)
        cand_lists: list[list[tuple[float, float]]] = []
        for idx_c, (hs, he) in enumerate(char_hints):
            is_pstart = idx_c in phrase_starts
            prev_end = char_hints[idx_c - 1][1] if idx_c > 0 else 0.0
            after_gap = is_pstart or (hs - prev_end > 0.22)
            if tight_intro:
                w_lo = hs - 0.025
                w_hi = hs + 0.025
            else:
                w_lo = hs - (0.05 if after_gap else 0.08)
                w_hi = min(he - 0.02 if he - hs > 0.10 else hs + 0.10, hs + (0.50 if after_gap else 0.11))
                if w_hi <= w_lo + 0.02:
                    w_hi = w_lo + 0.10
            f0 = max(2, int(round(w_lo * fps)))
            f1 = min(len(syl_smooth) - 10, int(round(w_hi * fps)))
            cands = []
            for f in range(f0, f1 + 1, 3):  # 6ms step
                t_c = f / fps
                post_rms = float(voc_rms_n[f : min(len(voc_rms_n), f + 25)].mean())
                if not tight_intro and post_rms < 0.055:
                    continue
                onset_sc = float(syl_smooth[max(0, f - 2) : f + 3].max())
                dist_s = abs(t_c - hs)
                prior = -14.0 * dist_s if tight_intro else (-2.2 * dist_s if not after_gap else -0.45 * dist_s)
                if after_gap and not tight_intro:
                    pre_rms = float(voc_rms_n[max(0, f - 20) : f].mean())
                    rise_bonus = 0.75 * max(0.0, post_rms - pre_rms)
                else:
                    rise_bonus = 0.0
                score = onset_sc + 0.35 * min(1.0, post_rms * 2.0) + prior + rise_bonus
                cands.append((t_c, score))
            if not cands:
                cands = [(hs, 0.0)]
            cand_lists.append(cands)

        # Dynamic Programming enforcing monotonic spacing >= 95ms and matching local Whisper rhythm
        dp = [[(-1e9, -1) for _ in cands] for cands in cand_lists]
        for j, (t0, sc0) in enumerate(cand_lists[0]):
            dp[0][j] = (sc0, -1)
        for i in range(1, n_c):
            expected_dt = max(0.11, char_hints[i][0] - char_hints[i - 1][0])
            for j, (tj, scj) in enumerate(cand_lists[i]):
                best_val, best_prev = -1e9, 0
                for p, (tp, _) in enumerate(cand_lists[i - 1]):
                    dt = tj - tp
                    if dt < 0.095:
                        continue
                    # Rhythm consistency penalty relative to expected_dt
                    rhythm_pen = -1.4 * abs(dt - expected_dt) if expected_dt < 0.65 else 0.0
                    val = dp[i - 1][p][0] + scj + rhythm_pen
                    if val > best_val:
                        best_val, best_prev = val, p
                if best_val < -1e8:
                    # Fallback if tight constraint had no feasible path
                    p_best = int(np.argmax([x[0] for x in dp[i - 1]]))
                    best_val = dp[i - 1][p_best][0] + scj - 5.0
                    best_prev = p_best
                dp[i][j] = (best_val, best_prev)

        # Backtrack
        chosen_t = [0.0] * n_c
        cur = int(np.argmax([x[0] for x in dp[-1]]))
        for i in range(n_c - 1, -1, -1):
            chosen_t[i] = cand_lists[i][cur][0]
            cur = dp[i][cur][1]

        # Build clean lines (split on Chinese comma) & per-character records
        c_offset = 0
        for sp in sub_phrases:
            m = len(sp)
            sp_ts = chosen_t[c_offset : c_offset + m]
            sp_chars = []
            # Find strongest onset in this sub-phrase
            sp_strengths = [
                float(syl_smooth[max(0, int(round(tc * fps)) - 2) : int(round(tc * fps)) + 3].max())
                for tc in sp_ts
            ]
            max_str_idx = int(np.argmax(sp_strengths))
            for k in range(m):
                tc = round(sp_ts[k], 4)
                st = round(sp_strengths[k], 3)
                # Check distance to nearest beat
                dist_beat_ms = float(np.min(np.abs(beat_times - tc)) * 1000.0) if len(beat_times) else 999.0
                on_beat = dist_beat_ms <= 55.0
                # Also check if aligned with a Bar Beat 1 downbeat ("重")
                near_b = beats_grid[int(np.argmin(np.abs(beat_times - tc)))] if len(beat_times) else None
                on_downbeat = bool(near_b is not None and near_b["beatInBar"] == 1 and dist_beat_ms <= 65.0)
                is_accent = (k == 0) or (k == max_str_idx) or on_downbeat or (on_beat and st >= 0.45)
                ch_obj = {
                    "t": tc,
                    "char": sp[k],
                    "lineIdx": len(lines_out),
                    "charIdx": k,
                    "strength": st,
                    "accent": bool(is_accent),
                    "onBeat": bool(on_beat),
                    "beatDistMs": round(dist_beat_ms, 1),
                }
                sp_chars.append(ch_obj)
                chars_out.append(ch_obj)
            # Estimate end of line from Whisper or next phrase
            line_end = round(max(sp_ts[-1] + 0.35, char_hints[c_offset + m - 1][1]), 3)
            lines_out.append({
                "index": len(lines_out),
                "start": round(sp_ts[0], 4),
                "end": line_end,
                "text": sp,
                "chars": sp_chars,
            })
            c_offset += m

    return lines_out, chars_out


# ============================================================================
# 4. ZERO-LATENCY STUDIO CUE SYNTHESIZER (48 kHz)
# ============================================================================
def make_cues() -> dict[str, np.ndarray]:
    rng = np.random.default_rng(42)

    # 1) Drop / Heavy Downbeat Kick Cue: tight punchy low-mid wood-kick + crisp 3ms beater click (65ms)
    n_dk = int(0.068 * SR)
    t = np.arange(n_dk) / SR
    f_inst = 58.0 + 170.0 * np.exp(-t / 0.009)
    phase = 2.0 * np.pi * np.cumsum(f_inst) / SR
    body = np.sin(phase) * np.exp(-t / 0.022)
    click = np.sin(2.0 * np.pi * 2400.0 * t) * np.exp(-t / 0.0022) * 0.55
    drop_cue = (0.95 * body + click).astype(np.float32)

    # 2) Heavy Beat-1 Kick Cue (55ms)
    n_kh = int(0.058 * SR)
    t = np.arange(n_kh) / SR
    f_inst = 62.0 + 145.0 * np.exp(-t / 0.008)
    phase = 2.0 * np.pi * np.cumsum(f_inst) / SR
    kick_heavy_cue = (0.85 * np.sin(phase) * np.exp(-t / 0.018) + 0.42 * np.sin(2 * np.pi * 2100 * t) * np.exp(-t / 0.002)).astype(np.float32)

    # 3) Regular Kick Cue (45ms)
    n_k = int(0.048 * SR)
    t = np.arange(n_k) / SR
    f_inst = 68.0 + 125.0 * np.exp(-t / 0.007)
    phase = 2.0 * np.pi * np.cumsum(f_inst) / SR
    kick_cue = (0.68 * np.sin(phase) * np.exp(-t / 0.015) + 0.30 * np.sin(2 * np.pi * 1900 * t) * np.exp(-t / 0.0018)).astype(np.float32)

    # 4) Snare / Clap Cue: crisp rimshot + tight noise burst (32ms)
    n_s = int(0.036 * SR)
    t = np.arange(n_s) / SR
    noise = rng.standard_normal(n_s)
    # High-pass noise via simple difference filter (crisp clap crack!)
    hp_noise = np.diff(noise, prepend=0.0)
    hp_noise /= max(1e-6, np.max(np.abs(hp_noise)))
    wood = np.sin(2.0 * np.pi * 620.0 * t) * np.exp(-t / 0.0055)
    snare_cue = (0.58 * hp_noise * np.exp(-t / 0.009) + 0.48 * wood).astype(np.float32)

    # 5) Snare Fill Cue (lighter crisp tick, 24ms)
    n_sf = int(0.026 * SR)
    t = np.arange(n_sf) / SR
    noise2 = np.diff(rng.standard_normal(n_sf), prepend=0.0)
    noise2 /= max(1e-6, np.max(np.abs(noise2)))
    snare_fill_cue = (0.42 * noise2 * np.exp(-t / 0.0065) + 0.32 * np.sin(2 * np.pi * 780 * t) * np.exp(-t / 0.004)).astype(np.float32)

    # 6) Accented Lyric Character Cue: crystalline bright kalimba/bell ping (A6 = 1760 Hz, 48ms)
    n_la = int(0.052 * SR)
    t = np.arange(n_la) / SR
    env = (1.0 - np.exp(-t / 0.0008)) * np.exp(-t / 0.016)
    lyric_accent_cue = (
        0.52 * np.sin(2.0 * np.pi * 1760.0 * t) * env
        + 0.24 * np.sin(2.0 * np.pi * 3520.0 * t) * np.exp(-t / 0.008)
        + 0.14 * np.sin(2.0 * np.pi * 5280.0 * t) * np.exp(-t / 0.003)
    ).astype(np.float32)

    # 7) Regular Lyric Character Cue: crisp high marimba/chime tick (E6 = 1318.5 Hz, 36ms)
    n_lc = int(0.038 * SR)
    t = np.arange(n_lc) / SR
    env = (1.0 - np.exp(-t / 0.0008)) * np.exp(-t / 0.012)
    lyric_char_cue = (
        0.40 * np.sin(2.0 * np.pi * 1318.5 * t) * env
        + 0.18 * np.sin(2.0 * np.pi * 2637.0 * t) * np.exp(-t / 0.006)
    ).astype(np.float32)

    # 8) Legacy v1.0 Comparison Cue (for A/B comparison in the player!)
    # Drum: dull 400Hz beep; Vocal: 1000Hz beep
    n_old = int(0.035 * SR)
    t = np.arange(n_old) / SR
    old_beat_cue = (0.55 * np.sin(2 * np.pi * 440 * t) * np.exp(-t / 0.010)).astype(np.float32)
    old_voc_cue = (0.45 * np.sin(2 * np.pi * 1100 * t) * np.exp(-t / 0.009)).astype(np.float32)

    return {
        "drop": drop_cue,
        "kick_heavy": kick_heavy_cue,
        "kick": kick_cue,
        "snare": snare_cue,
        "snare_fill": snare_fill_cue,
        "lyric_accent": lyric_accent_cue,
        "lyric_char": lyric_char_cue,
        "old_beat": old_beat_cue,
        "old_voc": old_voc_cue,
    }


def render_cue_track(n_samples: int, events: list[tuple[float, str, float]], cues: dict[str, np.ndarray], pan: float = 0.0) -> np.ndarray:
    """Render stereo cue track; pan in [-1, 1] (0 = center)."""
    mono = np.zeros(n_samples, dtype=np.float32)
    for t_sec, kind, gain in events:
        idx = int(round(t_sec * SR))
        c = cues[kind]
        if idx < 0 or idx >= n_samples:
            continue
        end = min(n_samples, idx + len(c))
        mono[idx:end] += c[: end - idx] * gain
    # Soft clip to prevent digital clipping
    mono = np.tanh(mono * 1.1) / 1.1
    l_gain = np.cos((pan + 1.0) * np.pi / 4.0)
    r_gain = np.sin((pan + 1.0) * np.pi / 4.0)
    return np.stack([mono * l_gain, mono * r_gain], axis=1).astype(np.float32)


def write_wav_and_encoded(stereo: np.ndarray, wav_path: Path, out_path: Path | None = None, keep_wav: bool = False) -> None:
    clipped = np.clip(stereo, -0.99, 0.99)
    pcm16 = (clipped * 32767.0).astype("<i2")
    with wave.open(str(wav_path), "wb") as w:
        w.setparams((2, 2, SR, len(pcm16), "NONE", "not compressed"))
        w.writeframes(pcm16.tobytes())
    if out_path is not None:
        if out_path.suffix.lower() == ".flac":
            subprocess.check_call(
                ["ffmpeg", "-v", "error", "-y", "-i", str(wav_path), "-c:a", "flac", "-compression_level", "5", str(out_path)]
            )
        else:
            subprocess.check_call(
                ["ffmpeg", "-v", "error", "-y", "-i", str(wav_path), "-b:a", "192k", str(out_path)]
            )
        if not keep_wav:
            wav_path.unlink(missing_ok=True)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stems_dir = OUT_DIR / "stems"
    stems_dir.mkdir(parents=True, exist_ok=True)

    print("1/5 Loading 48 kHz song + UVR vocal stem...", flush=True)
    mix_stereo, voc_stereo, inst_mono = load_audio()
    n_samples = len(mix_stereo)
    duration = n_samples / SR

    print("2/5 Extracting 3-tempo real drum hits (Kick / Snare / Drop)...", flush=True)
    beats_grid, drum_hits = extract_drums(inst_mono, duration)
    counts = {}
    for d in drum_hits:
        counts[d["kind"]] = counts.get(d["kind"], 0) + 1
    print(f"    Grid beats: {len(beats_grid)} | Real drum hits: {len(drum_hits)} {counts}", flush=True)

    print("3/5 Aligning exact Chinese lyric characters to UVR vocals.wav...", flush=True)
    lines_out, chars_out = align_lyrics(voc_stereo, beats_grid)
    on_beat_cnt = sum(1 for c in chars_out if c["onBeat"])
    accent_cnt = sum(1 for c in chars_out if c["accent"])
    print(f"    Aligned {len(lines_out)} lyric lines, {len(chars_out)} Chinese chars ({accent_cnt} accented, {on_beat_cnt} on-beat)", flush=True)

    # Print sample aligned lines for verification!
    print("\n=== SAMPLE ALIGNED LYRIC CHARACTERS ===")
    for li in [0, 1, 2, 5, 13, 18, 28, 37, 47]:
        if li < len(lines_out):
            ln = lines_out[li]
            s_str = " ".join(f"{c['char']}({c['t']:.2f}{'*' if c['accent'] else ''})" for c in ln["chars"])
            print(f"  L{li:02d} [{ln['start']:6.2f}-{ln['end']:6.2f}] {s_str}")

    # Load legacy v1.0 maps for A/B comparison
    old_mm = json.loads((PREV / "music-map.json").read_text(encoding="utf-8"))
    old_vm = json.loads((PREV / "vocal-map.json").read_text(encoding="utf-8"))
    old_beats = [round(b["sample"] / SR, 4) for b in old_mm["beatGrid"]]
    old_syls = [round(s["sample"] / SR, 4) for s in old_vm["syllables"]]

    # Measure error of old v1.0 beats vs our new exact beats_grid!
    new_bt = np.array([b["t"] for b in beats_grid])
    old_errs = [float(np.min(np.abs(new_bt - ob)) * 1000.0) for ob in old_beats]
    print(f"\n=== V1.0 BEAT ERROR VS NEW 3-TEMPO GRID ===")
    print(f"    Median error: {np.median(old_errs):.1f} ms | P90: {np.percentile(old_errs, 90):.1f} ms | Max: {np.max(old_errs):.1f} ms")

    print("\n4/5 Synthesizing zero-latency studio cue tracks & mixes...", flush=True)
    cues = make_cues()

    # Drum cue events
    drum_events = []
    for d in drum_hits:
        g = 0.85 if d["kind"] in ("drop", "kick_heavy") else (0.72 if d["kind"] == "snare" else 0.65)
        drum_events.append((d["t"], d["kind"], g))

    # Lyric char cue events
    lyric_events = []
    for c in chars_out:
        kind = "lyric_accent" if c["accent"] else "lyric_char"
        g = 0.82 if c["accent"] else 0.65
        lyric_events.append((c["t"], kind, g))

    # Legacy v1.0 cue events (for A/B comparison)
    old_drum_events = [(t, "old_beat", 0.55) for t in old_beats]
    old_voc_events = [(t, "old_voc", 0.55) for t in old_syls]

    drum_stem = render_cue_track(n_samples, drum_events, cues, pan=-0.10)
    lyric_stem = render_cue_track(n_samples, lyric_events, cues, pan=+0.12)
    old_stem = render_cue_track(n_samples, old_drum_events + old_voc_events, cues, pan=0.0)

    # Save standalone demo audio files (ready to play in Windows Media Player / VLC / etc.)
    full_mix = 0.62 * mix_stereo + 0.72 * drum_stem + 0.72 * lyric_stem
    drum_mix = 0.64 * mix_stereo + 0.82 * drum_stem
    lyric_mix = 0.60 * mix_stereo + 0.85 * lyric_stem
    vocal_audit_mix = 0.72 * voc_stereo + 0.80 * lyric_stem

    write_wav_and_encoded(full_mix, OUT_DIR / "01_原曲+鼓点+歌词字_全卡点示意.wav", OUT_DIR / "01_原曲+鼓点+歌词字_全卡点示意.mp3", keep_wav=True)
    write_wav_and_encoded(drum_mix, OUT_DIR / "tmp_drum.wav", OUT_DIR / "02_原曲+纯鼓点卡点.mp3", keep_wav=False)
    write_wav_and_encoded(lyric_mix, OUT_DIR / "tmp_lyric.wav", OUT_DIR / "03_原曲+纯歌词字卡点.mp3", keep_wav=False)
    write_wav_and_encoded(vocal_audit_mix, OUT_DIR / "tmp_vocaudit.wav", OUT_DIR / "04_纯人声+歌词字卡点_精确听检.mp3", keep_wav=False)

    # Save individual lossless FLAC stems (0.000 ms encoder delay -> sample-exact sync with visual timeline!)
    for old_mp3 in stems_dir.glob("*.mp3"):
        old_mp3.unlink(missing_ok=True)
    write_wav_and_encoded(mix_stereo, stems_dir / "tmp_song.wav", stems_dir / "song.flac", keep_wav=False)
    write_wav_and_encoded(voc_stereo, stems_dir / "tmp_voc.wav", stems_dir / "vocals.flac", keep_wav=False)
    write_wav_and_encoded(drum_stem, stems_dir / "tmp_dcue.wav", stems_dir / "drums_cue.flac", keep_wav=False)
    write_wav_and_encoded(lyric_stem, stems_dir / "tmp_lcue.wav", stems_dir / "lyrics_cue.flac", keep_wav=False)
    write_wav_and_encoded(old_stem, stems_dir / "tmp_ocue.wav", stems_dir / "v1_old_cue.flac", keep_wav=False)

    # Compute lightweight waveform envelope (20 peaks/sec) for visual timeline
    env_fps = 25
    env_step = SR // env_fps
    n_env = n_samples // env_step
    song_env = [round(float(np.max(np.abs(mix_stereo[i*env_step:(i+1)*env_step]))), 3) for i in range(n_env)]
    voc_env = [round(float(np.max(np.abs(voc_stereo[i*env_step:(i+1)*env_step]))), 3) for i in range(n_env)]

    print("5/5 Saving rhythm-map.json...", flush=True)
    payload = {
        "song": "池澜, DJ冷冰冰 - 与天齐",
        "duration": round(duration, 3),
        "sampleRate": SR,
        "tempoZones": [
            {"name": "前奏 (Intro)", "start": 0.0, "end": 18.0, "bpm": 125.00},
            {"name": "上半段 (主歌+副歌1)", "start": 18.0, "end": 72.2, "bpm": 127.52},
            {"name": "下半段 (说唱+副歌2+电音+尾声)", "start": 72.2, "end": round(duration, 3), "bpm": 128.00},
        ],
        "sections": SECTIONS,
        "stats": {
            "gridBeats": len(beats_grid),
            "drumHits": len(drum_hits),
            "drumBreakdown": counts,
            "lyricLines": len(lines_out),
            "lyricChars": len(chars_out),
            "accentChars": accent_cnt,
            "onBeatChars": on_beat_cnt,
            "v1BeatMedianErrMs": round(float(np.median(old_errs)), 1),
            "v1BeatP90ErrMs": round(float(np.percentile(old_errs, 90)), 1),
            "v1BeatMaxErrMs": round(float(np.max(old_errs)), 1),
        },
        "envFps": env_fps,
        "songEnv": song_env,
        "vocEnv": voc_env,
        "beats": beats_grid,
        "drums": drum_hits,
        "lines": lines_out,
        "chars": chars_out,
        "v1OldBeats": old_beats,
        "v1OldSyls": old_syls,
    }
    (OUT_DIR / "rhythm-map.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    print(f"ALL DONE! Output saved to {OUT_DIR}", flush=True)


if __name__ == "__main__":
    main()
