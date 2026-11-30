"""
Calibrate user manual marks (removing random tap jitter while preserving natural -32 ms anticipation lead),
sync updated 3-tempo music-map.json & verified vocal-map.json, and emit rhythm-chart.json for AutoMusicXR.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import wave
from pathlib import Path
import numpy as np

ROOT = Path(r"C:\claude-ai-project\AutoMusicXR")
PREV = ROOT / "local-media" / "preview"
DEMO = ROOT / "local-media" / "rhythm-demo"
CHARTS_DIR = ROOT / "tools" / "charts"
SR = 48_000

ANTICIPATION_SEC = 0.032  # Preserved natural human anticipation lead (-32 ms)


def main() -> None:
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    rm = json.loads((DEMO / "rhythm-map.json").read_text(encoding="utf-8"))
    raw_marks_path = DEMO / "user-marks.json"
    if not raw_marks_path.exists():
        raw_marks_path = CHARTS_DIR / "yutianqi-user-marks.json"
    else:
        # Archive clean version-controlled copy in tools/charts/
        shutil.copyfile(raw_marks_path, CHARTS_DIR / "yutianqi-user-marks.json")

    um = json.loads(raw_marks_path.read_text(encoding="utf-8"))
    raw_marks = um["marks"]

    # Read song.wav PCM digest & frameCount to guarantee exact SHA-256 contract
    with wave.open(str(PREV / "song.wav"), "rb") as w:
        assert w.getframerate() == SR
        frame_count = w.getnframes()
        pcm = w.readframes(frame_count)
    pcm_sha = hashlib.sha256(pcm).hexdigest()

    beats = rm["beats"]
    drums = rm["drums"]
    chars = rm["chars"]
    lines = rm["lines"]
    sections = rm["sections"]

    # Primary Beat 1 & Beat 3 grid anchors
    b13 = [b for b in beats if b["beatInBar"] in (1, 3)]
    b13_t = np.array([b["t"] for b in b13])
    beat_all_t = np.array([b["t"] for b in beats])

    # Estimate raw user median offset vs beat grid to compensate during target matching
    deltas = []
    for m in raw_marks:
        t = m["t"]
        d = t - beat_all_t[int(np.argmin(np.abs(beat_all_t - t)))]
        if abs(d) <= 0.18:
            deltas.append(d)
    est_raw_offset = float(np.median(deltas)) if deltas else -0.035

    # Calibrate each user mark: snap to exact musical target (eliminating jitter), then re-apply -32ms feel lead!
    calibrated = []
    for m in raw_marks:
        t_raw = float(m["t"])
        t_comp = t_raw - est_raw_offset  # centered on musical truth

        # Check nearest Beat 1/3
        bi = int(np.argmin(np.abs(b13_t - t_comp)))
        b_near = b13[bi]
        b_dist = abs(t_comp - b_near["t"])

        # Check nearest accented lyric character
        near_c = sorted([c for c in chars if abs(c["t"] - t_comp) <= 0.13], key=lambda c: abs(c["t"] - t_comp))
        acc_c = next((c for c in near_c if c["accent"]), None)
        best_c = acc_c or (near_c[0] if near_c else None)

        if b_dist <= 0.115:
            t_anchor = float(b_near["t"])
            t_feel = max(0.0, t_anchor - ANTICIPATION_SEC)
            bib = int(b_near["beatInBar"])
            bar = int(b_near["bar"])
            snap_mode = "beat13"
        elif best_c is not None:
            # Genuine syncopated lyric pickup (e.g., 谁 57.41s, 佛 60.24s/138.67s, 敢 142.47s, 轮 114.31s)
            t_anchor = float(best_c["t"])
            t_feel = max(0.0, t_anchor - 0.025)
            bib = 0
            bar = int(b_near["bar"])
            snap_mode = "syncopated_char"
        else:
            t_anchor = t_comp
            t_feel = max(0.0, t_anchor - ANTICIPATION_SEC)
            bib = int(b_near["beatInBar"]) if b_dist <= 0.2 else 0
            bar = int(b_near["bar"])
            snap_mode = "free"

        # Classify tier & compact label using musical anchor
        near_d = [d for d in drums if abs(d["t"] - t_anchor) <= 0.085]
        d_kinds = {d["kind"] for d in near_d}
        has_drop = "drop" in d_kinds
        has_heavy = "kick_heavy" in d_kinds or has_drop
        has_snare = "snare" in d_kinds or "snare_fill" in d_kinds

        near_c_a = sorted([c for c in chars if abs(c["t"] - t_anchor) <= 0.095], key=lambda c: abs(c["t"] - t_anchor))
        acc_c_a = next((c for c in near_c_a if c["accent"]), None)
        any_c_a = acc_c_a or (near_c_a[0] if near_c_a else None)

        if has_drop:
            tier = 3
            lbl = "爆" + (f"·{any_c_a['char']}" if any_c_a else "")
        elif has_heavy and acc_c_a is not None:
            tier = 2
            lbl = f"重·{acc_c_a['char']}"
        elif has_heavy:
            tier = 2 if bib == 1 else 1
            lbl = "重" + (f"·{any_c_a['char']}" if any_c_a else "")
        elif has_snare and acc_c_a is not None:
            tier = 1
            lbl = f"哒·{acc_c_a['char']}"
        elif has_snare:
            tier = 1
            lbl = "哒"
        elif any_c_a is not None:
            tier = 1
            lbl = any_c_a["char"]
        else:
            tier = 1
            lbl = "拍"

        calibrated.append({
            "t": round(t_feel, 4),
            "sample": int(round(t_feel * SR)),
            "anchorT": round(t_anchor, 4),
            "anchorSample": int(round(t_anchor * SR)),
            "rawT": round(t_raw, 4),
            "tier": tier,
            "bar": bar,
            "beatInBar": bib,
            "label": lbl,
            "snapMode": snap_mode,
        })

    # Ensure all 4 DROP explosions are present at tier=3 (e.g. 18.637s DJ intro drop)
    for d in drums:
        if d["kind"] == "drop":
            if not any(abs(m["anchorT"] - d["t"]) <= 0.12 for m in calibrated):
                calibrated.append({
                    "t": round(d["t"] - ANTICIPATION_SEC, 4),
                    "sample": int(round((d["t"] - ANTICIPATION_SEC) * SR)),
                    "anchorT": round(d["t"], 4),
                    "anchorSample": int(round(d["t"] * SR)),
                    "rawT": round(d["t"] - ANTICIPATION_SEC, 4),
                    "tier": 3,
                    "bar": int(d["bar"]),
                    "beatInBar": 1,
                    "label": "爆",
                    "snapMode": "drop_anchor",
                })

    # Sort & deduplicate within 180ms (keep higher tier)
    calibrated.sort(key=lambda x: x["anchorT"])
    deduped = []
    for m in calibrated:
        if deduped and (m["anchorT"] - deduped[-1]["anchorT"]) < 0.18:
            if m["tier"] > deduped[-1]["tier"]:
                deduped[-1] = m
        else:
            deduped.append(m)

    # Map section kinds compatible with planner/scenery
    sec_kind_map = {
        "intro": "intro",
        "dj_in": "buildup",
        "verse1": "verse",
        "pre1": "verse",
        "chorus1": "drop",
        "rap": "breakdown",
        "pre2": "verse",
        "chorus2": "drop",
        "rave": "rave_drop",
        "chorus3": "drop",
    }
    energy_map = {
        "intro": 0.25, "dj_in": 0.65, "verse1": 0.62, "pre1": 0.72,
        "chorus1": 0.94, "rap": 0.76, "pre2": 0.78, "chorus2": 1.04,
        "rave": 1.15, "chorus3": 0.96,
    }
    mm_sections = []
    for s in sections:
        st_s = int(round(s["start"] * SR))
        en_s = min(frame_count, int(round(s["end"] * SR)))
        mm_sections.append({
            "kind": sec_kind_map.get(s["id"], "verse"),
            "id": s["id"],
            "name": s["name"],
            "bpm": s["bpm"],
            "startSample": st_s,
            "endSample": en_s,
            "startSec": round(s["start"], 3),
            "endSec": round(s["end"], 3),
            "bars": max(1, int(round((s["end"] - s["start"]) / (4 * 60.0 / s["bpm"])))),
            "energy": energy_map.get(s["id"], 0.7),
        })

    # Build upgraded 3-tempo music-map.json (keeps full backward compatibility with verify.py!)
    beat_grid = []
    for b in beats:
        s_idx = min(frame_count - 1, int(round(b["t"] * SR)))
        band = "kick" if b["kickVal"] >= b["snareVal"] else "snare"
        beat_grid.append({
            "sample": s_idx,
            "bar": int(b["bar"]),
            "beatInBar": int(b["beatInBar"]),
            "bpm": b["bpm"],
            "isPhraseStart": bool(b["beatInBar"] == 1 and (b["bar"] % 4 == 1)),
            "strength": round(float(max(b["kickVal"], b["snareVal"])), 4),
            "band": band,
        })

    new_music_map = {
        "schemaMajor": 2,
        "sampleRate": SR,
        "frameCount": frame_count,
        "sourceStartSeconds": 0.0,
        "pcmSha256": pcm_sha,
        "estimatedBpm": 128.0,
        "tempoZones": rm["tempoZones"],
        "beatPhase": 0,
        "phraseBarPhase": 1,
        "sections": mm_sections,
        "beatGrid": beat_grid,
    }
    (PREV / "music-map.json").write_text(json.dumps(new_music_map, ensure_ascii=False, indent=2), encoding="utf-8")

    # Build upgraded verified vocal-map.json
    vm_phrases = []
    vm_syllables = []
    for ln in lines:
        vm_phrases.append({
            "id": ln["index"],
            "startSample": int(round(ln["start"] * SR)),
            "endSample": int(round(ln["end"] * SR)),
            "count": len(ln["chars"]),
            "text": ln["text"],
        })
        for idx_c, c in enumerate(ln["chars"]):
            role = "phrase_head" if idx_c == 0 else ("phrase_peak" if c["accent"] else "lyric")
            vm_syllables.append({
                "sample": int(round(c["t"] * SR)),
                "char": c["char"],
                "strength": c["strength"],
                "vocalRatio": 0.85,
                "phraseId": ln["index"],
                "role": role,
                "accent": bool(c["accent"]),
            })
    old_vm = json.loads((PREV / "vocal-map.json").read_text(encoding="utf-8"))
    new_vocal_map = {
        "pcmSha256": pcm_sha,
        "modelSha256": old_vm.get("modelSha256", ""),
        "phrases": vm_phrases,
        "syllables": vm_syllables,
    }
    (PREV / "vocal-map.json").write_text(json.dumps(new_vocal_map, ensure_ascii=False, indent=2), encoding="utf-8")

    # Compact rhythm-chart.json for embedding directly into track.json & RaceScene/RhythmHud!
    # kindCode: 0=kick, 1=kick_heavy(重), 2=drop(爆), 3=snare(哒), 4=snare_fill
    kind_code = {"kick": 0, "kick_heavy": 1, "drop": 2, "snare": 3, "snare_fill": 4}
    rhythm_drums = [[int(round(d["t"] * SR)), kind_code[d["kind"]]] for d in drums]
    rhythm_chars = [[int(round(c["t"] * SR)), c["char"], 1 if c["accent"] else 0] for c in chars]
    rhythm_lines = []
    char_cursor = 0
    for ln in lines:
        rhythm_lines.append([
            int(round(ln["start"] * SR)),
            int(round(ln["end"] * SR)),
            ln["text"],
            char_cursor,
            len(ln["chars"]),
        ])
        char_cursor += len(ln["chars"])

    user_marks_compact = [[m["sample"], m["tier"], m["label"], m["anchorSample"], m["beatInBar"]] for m in deduped]
    song_env_int = [min(100, max(0, int(round(v * 100)))) for v in rm["songEnv"]]

    chart = {
        "pcmSha256": pcm_sha,
        "sampleRate": SR,
        "frameCount": frame_count,
        "anticipationMs": int(round(-ANTICIPATION_SEC * 1000)),
        "envFps": rm["envFps"],
        "songEnv": song_env_int,
        "rhythmDrums": rhythm_drums,
        "rhythmChars": rhythm_chars,
        "rhythmLines": rhythm_lines,
        "userMarks": user_marks_compact,
        "calibratedMarks": deduped,
    }
    (PREV / "rhythm-chart.json").write_text(json.dumps(chart, ensure_ascii=False), encoding="utf-8")

    # Summary stats
    jitters = [abs((m["rawT"] - est_raw_offset) - m["anchorT"]) * 1000.0 for m in deduped]
    t_counts = {t: sum(1 for m in deduped if m["tier"] == t) for t in (1, 2, 3)}
    print(f"Calibrated {len(deduped)} marks (raw est offset={est_raw_offset*1000:+.1f}ms -> preserved lead={-ANTICIPATION_SEC*1000:.0f}ms)")
    print(f"  Tiers: {t_counts} | Removed hand jitter median={np.median(jitters):.1f}ms, P90={np.percentile(jitters,90):.1f}ms")
    print(f"  Embedded: {len(rhythm_drums)} drums, {len(rhythm_chars)} chars, {len(rhythm_lines)} lines, {len(song_env_int)} env frames")
    print("  First 10 calibrated marks:")
    for m in deduped[:10]:
        print(f"    raw={m['rawT']:6.3f}s -> feel={m['t']:6.3f}s (anchor={m['anchorT']:6.3f}s) T{m['tier']} B{m['bar']:02d}.{m['beatInBar']} {m['label']}")


if __name__ == "__main__":
    main()
