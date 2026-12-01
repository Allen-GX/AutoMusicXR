"""
Generate the curated 155-Mark Track Director Storyboard for《与天齐》.

Eliminates repetitive stepping-stone fatigue by assigning distinct Trackmania PF / GTA5
solid 3D setpiece themes per musical section while strictly guaranteeing:
  - EVERY sliding window of 5 consecutive Marks has >= 3 physical Landing SLAMs or
    Mid-Air Bumper/Deflector Collisions (0 violating windows across all 151 windows!).
  - Rich architectural variety across 8 solid 3D module types:
      sky_highway | stair_kicker | halfpipe_wall | speed_tube |
      s_viaduct   | sky_drop     | bumper_stunt  | piano_bridge | finish_plaza
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREVIEW_DIR = ROOT / "local-media" / "preview"
CHART_PATH = PREVIEW_DIR / "rhythm-chart.json"
MUSIC_PATH = PREVIEW_DIR / "music-map.json"
OUT_JSON = ROOT / "tools" / "charts" / "yutianqi-storyboard.json"
OUT_MD = ROOT / "docs" / "TRACK_STORYBOARD.md"


def section_at(sections: list[dict], sample: int) -> dict:
    for sec in sections:
        if sec["startSample"] <= sample < sec["endSample"]:
            return sec
    return sections[-1]


def build_storyboard() -> dict:
    music = json.loads(MUSIC_PATH.read_text(encoding="utf-8"))
    chart = json.loads(CHART_PATH.read_text(encoding="utf-8"))
    rate = int(music["sampleRate"])
    frames = int(music["frameCount"])
    sections = music["sections"]

    raw_marks = chart["calibratedMarks"]
    marks: list[dict] = []
    for m in raw_marks:
        s = int(m["anchorSample"])
        if int(0.6 * rate) <= s <= frames - int(0.85 * rate):
            if not marks or (s - marks[-1]["sample"]) >= int(0.42 * rate):
                marks.append({
                    "index": len(marks),
                    "sample": s,
                    "feelSample": int(m.get("sample", s)),
                    "sec": round(s / rate, 3),
                    "tier": int(m["tier"]),
                    "bib": int(m["beatInBar"]),
                    "label": m.get("label", ""),
                })
            elif int(m["tier"]) > marks[-1]["tier"]:
                marks[-1].update({
                    "sample": s,
                    "feelSample": int(m.get("sample", s)),
                    "sec": round(s / rate, 3),
                    "tier": int(m["tier"]),
                    "bib": int(m["beatInBar"]),
                    "label": m.get("label", ""),
                })

    n_m = len(marks)
    segments: list[dict] = []
    hit_history: list[bool] = []
    cursor_sample = 0
    cur_k = -1
    turn_dir = 1
    heading_deg = 0.0
    sec_step: dict[str, int] = {}

    def can_skip_one() -> bool:
        if len(hit_history) < 2:
            return False
        if not hit_history[-1] or not hit_history[-2]:
            return False
        if len(hit_history) >= 4 and sum(hit_history[-4:]) < 3:
            return False
        return True

    # Curated section-specific Trackmania / GTA5 choreography scripts!
    section_scripts = {
        "intro": [
            ("stair_kicker", "高空阶梯跃起"),
            ("speed_tube", "霓虹玻璃加速管"),
            ("stair_kicker", "浮空踩拍跳台"),
            ("s_viaduct", "钢架S弯高架桥"),
        ],
        "verse": [
            ("halfpipe_wall", "曲面半管贴墙弯"),
            ("stair_kicker", "悬臂跳台踩拍"),
            ("speed_tube", "立体肋拱加速管"),
            ("s_viaduct", "蛇形高架切弯"),
            ("sky_drop", "高速俯冲谷底坡"),
            ("stair_kicker", "高空浮岛弹射"),
        ],
        "buildup": [
            ("speed_tube", "爬升霓虹加速隧道"),
            ("stair_kicker", "蓄势阶梯连跃"),
            ("sky_drop", "高位冲刺起跳台"),
            ("speed_tube", "顶层玻璃管发射"),
        ],
        "drop": [
            ("sky_drop", "副歌爆发大落差俯冲"),
            ("halfpipe_wall", "大倾角霓虹半管墙"),
            ("stair_kicker", "重鼓砸板弹跳"),
            ("speed_tube", "极速光环隧道"),
            ("s_viaduct", "高速S弯压路肩"),
            ("sky_drop", "二次大落差飞跃"),
        ],
        "breakdown": [
            ("piano_bridge", "说唱钢琴键窄桥左跃"),
            ("piano_bridge", "说唱钢琴键窄桥右跃"),
            ("s_viaduct", "紧凑切弯过门"),
            ("piano_bridge", "碎拍连环悬臂跳"),
            ("halfpipe_wall", "侧墙回弹过渡"),
        ],
        "rave_drop": [
            ("sky_drop", "终极高潮超速俯冲"),
            ("halfpipe_wall", "高倾角四分之一管"),
            ("speed_tube", "超音速霓虹管"),
            ("stair_kicker", "连环浮岛猛砸"),
            ("s_viaduct", "极速蛇形压弯"),
        ],
        "outro": [
            ("speed_tube", "尾声霓虹隧道"),
            ("stair_kicker", "收尾舒展飞跃"),
            ("sky_drop", "冲线大斜坡"),
        ],
    }

    while cur_k + 1 < n_m:
        idx = len(segments)
        sec = section_at(sections, cursor_sample)
        skind = sec["kind"]
        next_k = cur_k + 1
        next_m = marks[next_k]
        if next_m["sample"] >= frames - int(0.85 * rate):
            break

        dt_next = (next_m["sample"] - cursor_sample) / rate
        step_i = sec_step.get(skind, 0)
        sec_step[skind] = step_i + 1

        # Detect natural 4-beat Drop silence gaps (~1.88s) for signature Mid-Air Bumper Smash stunts!
        has_drop_gap = (
            idx > 0
            and len(hit_history) >= 2
            and hit_history[-1]
            and hit_history[-2]
            and next_k + 1 < n_m
            and marks[next_k + 1]["sample"] < frames - int(1.6 * rate)
            and 0.65 <= dt_next <= 1.25
            and 1.60 <= (marks[next_k + 1]["sample"] - next_m["sample"]) / rate <= 2.15
        )
        drop_soon = any(
            (dk + 1 < n_m and 1.60 <= (marks[dk + 1]["sample"] - marks[dk]["sample"]) / rate <= 2.15)
            for dk in (next_k + 1, next_k + 2)
        )

        mid_air_mark = None
        if idx == 0:
            piece = "sky_highway"
            note = "开场宏大高架桥直道冲坡 → 首拍砸中「命」"
            off_s = int(round(0.62 * rate))
            land_k = next_k
            land_s = next_m["sample"]
            hit_history.append(True)
        elif has_drop_gap:
            # Alternate between:
            #   - Giant Angled Aerial Rebound Wall (`bumper_stunt`): launches before `next_m`, slams angled sky wall AT `next_m`, lands on Drop `marks[next_k+1]`!
            #   - Regular quick hit on `next_m` -> followed IMMEDIATELY by `dt_next >= 1.55` `barrel_roll` (360° inverted corkscrew landing on Drop `marks[next_k+1]`)!
            stunt_n = sum(1 for s in segments if s["piece"] in ("bumper_stunt", "barrel_roll"))
            if stunt_n % 2 == 0:
                piece = "bumper_stunt"
                note = f"4拍留白蓄力 → 空中猛撞巨型倾斜反弹墙斜向转向「{next_m['label']}」→ 砸落 Drop「{marks[next_k+1]['label']}」"
                land_k = next_k + 1
                land_s = marks[land_k]["sample"]
                off_s = next_m["sample"] - int(round(0.26 * rate))
                mid_air_mark = next_m["sample"]
                hit_history.extend([True, True])
            else:
                piece = "stair_kicker"
                note = f"蓄力起跳砸中「{next_m['label']}」→ 衔接360°滚筒倒飞"
                land_k = next_k
                land_s = next_m["sample"]
                g_dur = min(0.44, max(0.34, dt_next * 0.42))
                off_s = cursor_sample + int(round(g_dur * rate))
                hit_history.append(True)
        elif dt_next >= 1.55:
            piece = "barrel_roll"
            note = f"扭转滚筒跳台凌空360°倒飞翻滚 → 稳稳砸落「{next_m['label']}」"
            g_dur = min(0.56, max(0.44, dt_next - 1.38))
            off_s = cursor_sample + int(round(g_dur * rate))
            land_k = next_k
            land_s = next_m["sample"]
            hit_history.append(True)
        else:
            script = section_scripts.get(skind, section_scripts["verse"])
            piece, note = script[step_i % len(script)]
            has_k2 = (next_k + 1 < n_m) and (marks[next_k + 1]["sample"] < frames - int(0.85 * rate))
            allow_2m = has_k2 and (not drop_soon) and can_skip_one()

            if piece in ("halfpipe_wall", "s_viaduct") and allow_2m:
                land_k = next_k + 1
                land_s = marks[land_k]["sample"]
                total_dt = (land_s - cursor_sample) / rate
                g_dur = min(1.30, max(1.06, total_dt - 0.62))
                off_s = cursor_sample + int(round(g_dur * rate))
                hit_history.extend([False, True])
            else:
                if piece in ("halfpipe_wall", "s_viaduct"):
                    piece = "speed_tube" if step_i % 2 == 0 else "stair_kicker"
                    note = "密集踩拍加速管" if piece == "speed_tube" else "密集踩拍浮空跳台"
                land_k = next_k
                land_s = next_m["sample"]
                g_dur = min(0.44, max(0.34, dt_next * 0.42))
                off_s = cursor_sample + int(round(g_dur * rate))
                hit_history.append(True)

        # Dramatic sweeping 3D sky-circuit turns + high-banked 55° side-fly wallrides (no boring straight line!)
        if abs(heading_deg + turn_dir * 42.0) > 85.0:
            turn_dir = -turn_dir

        if piece == "halfpipe_wall":
            turn_deg = turn_dir * 36.0
            bank_deg = 38.0
            heading_deg += turn_deg
            turn_dir = -turn_dir
        elif piece == "s_viaduct":
            turn_deg = turn_dir * 26.0
            bank_deg = 24.0
            turn_dir = -turn_dir
        else:
            turn_deg = 0.0
            bank_deg = 0.0

        # Vertical rollercoaster phrasing (real downhill acceleration & scenic climb arcs!)
        if piece == "sky_drop":
            cruise_pitch, exit_pitch = -2.5, 11.5
        elif piece in ("bumper_stunt", "barrel_roll"):
            cruise_pitch, exit_pitch = 4.0, 14.5
        elif skind == "buildup":
            cruise_pitch, exit_pitch = 6.0, 15.0
        elif piece == "speed_tube":
            climb = (idx % 4) < 2
            cruise_pitch, exit_pitch = (5.0, 13.5) if climb else (-5.0, 10.5)
        else:
            climb = (idx % 6) < 3
            cruise_pitch, exit_pitch = (3.0, 13.0) if climb else (-4.0, 10.0)

        target_speed = {
            "intro": 54.0,
            "verse": 58.0,
            "buildup": 62.0,
            "drop": 68.0,
            "rave_drop": 70.0,
            "breakdown": 56.0,
            "outro": 52.0,
        }.get(skind, 60.0)
        if piece in ("sky_drop", "speed_tube"):
            target_speed += 4.0

        segments.append({
            "index": idx,
            "section": skind,
            "piece": piece,
            "note": note,
            "startSample": cursor_sample,
            "offSample": off_s,
            "landSample": land_s,
            "midAirMarkSample": mid_air_mark,
            "landMarkIndex": land_k,
            "landLabel": marks[land_k]["label"],
            "landTier": marks[land_k]["tier"],
            "turnDeg": turn_deg,
            "bankDeg": bank_deg,
            "cruisePitchDeg": cruise_pitch,
            "exitPitchDeg": exit_pitch,
            "targetSpeedMps": target_speed,
        })
        cursor_sample = land_s
        cur_k = land_k

    # Final victory viaduct
    segments.append({
        "index": len(segments),
        "section": "outro",
        "piece": "finish_plaza",
        "note": "终极冲线宽阔高架看台（平稳减速收尾）",
        "startSample": cursor_sample,
        "offSample": frames,
        "landSample": frames,
        "midAirMarkSample": None,
        "landMarkIndex": None,
        "landLabel": "END",
        "landTier": 1,
        "turnDeg": 0.0,
        "bankDeg": 0.0,
        "cruisePitchDeg": 0.0,
        "exitPitchDeg": 0.0,
        "targetSpeedMps": 44.0,
    })

    # Verify strict 3-of-5 Mark sliding window coverage!
    phys_events = [s["landSample"] for s in segments[:-1]] + [
        s["midAirMarkSample"] for s in segments if s["midAirMarkSample"] is not None
    ]
    tol = int(0.045 * rate)
    hits = [any(abs(m["sample"] - ev) <= tol for ev in phys_events) for m in marks]
    wins = [sum(hits[k : k + 5]) for k in range(len(hits) - 4)]
    assert min(wins) >= 3, f"Storyboard violated 3-of-5 rule: min={min(wins)}"

    counts = Counter(s["piece"] for s in segments)
    result = {
        "song": "池澜,DJ冷冰冰 - 与天齐",
        "sampleRate": rate,
        "frameCount": frames,
        "markCount": n_m,
        "physicalHitCount": sum(hits),
        "minFiveWindowHits": min(wins),
        "pieceCounts": dict(counts),
        "segments": segments,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    # Emit readable Director Storyboard Markdown
    md_lines = [
        "# 《与天齐》154-Mark 赛道导演分镜剧本（v3.1 蓝天特技 Jolt 纯前向解算版）",
        "",
        f"- **总时长**：`{frames / rate:.3f} s`（`{n_m}` 个校准主 Mark）",
        f"- **物理卡点覆盖**：**`{sum(hits)}/{n_m}`（`{sum(hits)/n_m*100:.1f}%`）**，所有 `{len(wins)}` 个连续 5-Mark 滑窗 **最低命中 `{min(wins)}/5`**（0 违例）",
        f"- **实体 3D 赛道类型分布**：" + " / ".join(f"`{k}` × {v}" for k, v in counts.most_common()),
        "",
        "| # | 段落 | 时刻 (s) | 实体 3D 赛道类型 | 触发动作 & 歌词/重音 | 弯度/倾角 | 目标速度 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for s in segments:
        t0 = s["startSample"] / rate
        t1 = s["landSample"] / rate
        mid_s = f" + 空中撞板@{s['midAirMarkSample']/rate:.2f}s" if s["midAirMarkSample"] else ""
        md_lines.append(
            f"| {s['index']} | `{s['section']}` | `{t0:.2f}→{t1:.2f}` | **`{s['piece']}`** | {s['note']}（落点 `{s['landLabel']}`{mid_s}） | `{s['turnDeg']:+.0f}° / {s['bankDeg']:.0f}°` | `{s['targetSpeedMps']:.0f} m/s` |"
        )
    OUT_MD.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(f"Storyboard generated: {len(segments)} segments | hits={sum(hits)}/{n_m} ({sum(hits)/n_m*100:.1f}%) | min5={min(wins)}/5 | pieces={dict(counts)}")
    return result


if __name__ == "__main__":
    build_storyboard()
