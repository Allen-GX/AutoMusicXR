"""
Music-driven choreography planner driven directly by calibrated Beat-1 <-> Beat-3 main pulse marks.

Core law (docs/RHYTHM_CHOREOGRAPHY_RULES.md):
- Every takeoff and every landing locks strictly to calibrated Beat 1 / Beat 3 musical anchors (~0.94s half-time pulse).
- Beat 1 (重 / 王炸 重+黄字) is prioritized as the heavy landing slam.
- Beat 3 (哒 / 次重字) is prioritized as launch / curve apex / stepping-stone rhythm hit.
- Large 4-beat bass-cut / silence gaps (~1.88s before major DROP explosions) become epic aerial corner-strike /
  corkscrew stunts landing on the EXACT millisecond of the DROP!
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SegmentPlan:
    index: int
    start_sample: int
    off_sample: int
    land_sample: int
    depart_source: str      # "mark_b3" | "mark_b1" | "drop_prep" | "beat" | "end"
    arrive_source: str      # "drop" | "mark_combo" | "mark_b1" | "mark_b3" | "vocal" | "beat" | "end"
    arrive_role: str        # "drop_hit" | "combo_hit" | "downbeat" | "beat3" | "end"
    section_kind: str       # "intro" | "verse" | "buildup" | "drop" | "rave_drop" | "breakdown" | "outro"
    desired_style: str      # "booster" | "wallride" | "chicane" | "rhythm" | "corkscrew" | "corner_strike" | "funnel" | "finish"
    cruise_speed: float
    turn_deg: float
    cruise_pitch_deg: float
    exit_pitch_deg: float
    max_bank_deg: float
    target_spin_turns: int = 1


def section_at(sections: list[dict], sample: int) -> dict:
    for sec in sections:
        if sec["startSample"] <= sample < sec["endSample"]:
            return sec
    return sections[-1]


def build_choreography(music: dict, vocal: dict, chart: dict | None = None) -> list[SegmentPlan]:
    rate = int(music["sampleRate"])
    frames = int(music["frameCount"])
    sections = music["sections"]

    # Build ordered list of Beat-1 / Beat-3 main pulse anchors from calibrated user marks!
    # Fallback to music beatGrid (Beat 1 & Beat 3 only!) if chart is unavailable.
    anchors: list[dict] = []
    if chart and chart.get("calibratedMarks"):
        for m in chart["calibratedMarks"]:
            s = int(m["anchorSample"])
            if int(0.6 * rate) <= s <= frames - int(0.8 * rate):
                anchors.append({
                    "sample": s,
                    "tier": int(m["tier"]),
                    "bib": int(m["beatInBar"]),
                    "label": m.get("label", ""),
                })
    else:
        for b in music["beatGrid"]:
            if b["beatInBar"] in (1, 3):
                s = int(b["sample"])
                if int(0.6 * rate) <= s <= frames - int(0.8 * rate):
                    anchors.append({
                        "sample": s,
                        "tier": 2 if b["beatInBar"] == 1 else 1,
                        "bib": int(b["beatInBar"]),
                        "label": "重" if b["beatInBar"] == 1 else "哒",
                    })

    # Ensure strictly increasing with >= 0.42s separation
    clean_anchors: list[dict] = []
    for a in anchors:
        if not clean_anchors or (a["sample"] - clean_anchors[-1]["sample"]) >= int(0.42 * rate):
            clean_anchors.append(a)
        elif a["tier"] > clean_anchors[-1]["tier"]:
            clean_anchors[-1] = a

    n_a = len(clean_anchors)
    if n_a < 4:
        raise ValueError("Not enough musical anchors to build choreography")

    plans: list[SegmentPlan] = []
    cursor_sample = 0
    a_idx = 0  # index into clean_anchors for next event (> cursor_sample)
    turn_dir = 1.0
    heading_accum = 0.0
    must_funnel = False
    groove_cycle = 0

    def next_anchor_after(sample: int, min_dt: float) -> int | None:
        lo = sample + int(min_dt * rate)
        for k in range(n_a):
            if clean_anchors[k]["sample"] >= lo:
                return k
        return None

    while True:
        idx = len(plans)
        sec = section_at(sections, cursor_sample)
        skind = sec["kind"]

        # Find upcoming DROP explosion (tier == 3) or 4-beat big silence gap (>= 1.50s)
        # so we launch cleanly BEFORE the gap and SLAM RIGHT ONTO THE DROP!
        upcoming_big_gap = None
        for k in range(max(0, a_idx), min(n_a - 1, a_idx + 4)):
            off_a = clean_anchors[k]
            land_a = clean_anchors[k + 1]
            g_to_off = (off_a["sample"] - cursor_sample) / rate
            gap_dur = (land_a["sample"] - off_a["sample"]) / rate
            if 0.65 <= g_to_off <= 2.35 and (gap_dur >= 1.50 or (land_a["tier"] == 3 and gap_dur >= 1.25)):
                upcoming_big_gap = (k, k + 1, gap_dur, land_a["tier"])
                break

        if must_funnel:
            # Post-stunt wide recovery funnel: ~4 beats (~1.88s) grounded so spinning tires settle dead straight!
            k_off = next_anchor_after(cursor_sample, 1.45)
            if k_off is None:
                k_off = next_anchor_after(cursor_sample, 0.85)
            if k_off is None:
                break
            k_land = next_anchor_after(clean_anchors[k_off]["sample"], 0.78)
            if k_land is None:
                break
            style = "funnel"
            must_funnel = False
        elif upcoming_big_gap is not None:
            k_off, k_land, gap_dur, land_tier = upcoming_big_gap
            # Big 4-beat (~1.88s) aerial stunt slamming right onto the DROP / Finale!
            style = "corner_strike" if gap_dur >= 1.48 else "corkscrew"
        else:
            # Choose musical rhythm pattern locked STRICTLY to Beat 1 / Beat 3 anchors!
            if skind == "intro":
                if idx == 0:
                    k_off = next_anchor_after(cursor_sample, 1.05)
                else:
                    k_off = next_anchor_after(cursor_sample, 0.80)
                style = "booster" if idx % 2 == 0 else "chicane"
            elif skind == "buildup":
                k_off = next_anchor_after(cursor_sample, 0.78)
                style = "rhythm"
            elif skind in ("drop", "rave_drop"):
                pat = ("corner_strike", "rhythm", "wallride", "booster", "corner_strike", "chicane", "rhythm")[groove_cycle % 7]
                groove_cycle += 1
                if pat in ("wallride", "chicane"):
                    k_off = next_anchor_after(cursor_sample, 1.55)
                    style = pat
                elif pat == "corner_strike":
                    k_off = next_anchor_after(cursor_sample, 0.85)
                    style = "corner_strike"
                else:
                    k_off = next_anchor_after(cursor_sample, 0.78)
                    style = pat
            elif skind == "breakdown":
                pat = ("rhythm", "chicane", "corner_strike", "wallride")[groove_cycle % 4]
                groove_cycle += 1
                if pat in ("wallride", "chicane"):
                    k_off = next_anchor_after(cursor_sample, 1.55)
                else:
                    k_off = next_anchor_after(cursor_sample, 0.82)
                style = pat
            else:  # verse / pre-chorus
                pat = ("booster", "wallride", "rhythm", "corner_strike", "chicane", "booster")[groove_cycle % 6]
                groove_cycle += 1
                if pat in ("wallride", "chicane"):
                    k_off = next_anchor_after(cursor_sample, 1.55)
                else:
                    k_off = next_anchor_after(cursor_sample, 0.82)
                style = pat

            if k_off is None:
                break
            off_s = clean_anchors[k_off]["sample"]

            # Choose landing anchor strictly on a Beat 1 / Beat 3 mark!
            if style == "corner_strike":
                k_land = next_anchor_after(off_s, 1.52)  # ~4 beats (~1.88s) for clean double-spin!
            elif style == "corkscrew":
                k_land = next_anchor_after(off_s, 1.35)  # ~3-4 beats
            else:
                # Standard 2-beat flight (~0.94s): launches on Beat 3 -> slams down on Beat 1 (重/王炸)!
                k_land = next_anchor_after(off_s, 0.75)

            if k_land is None:
                break

        off_a = clean_anchors[k_off]
        land_a = clean_anchors[k_land]
        off_s = off_a["sample"]
        land_s = land_a["sample"]
        if land_s >= frames - int(0.65 * rate):
            break

        actual_air = (land_s - off_s) / rate
        # Safety clamps for stunt physics durations
        if style == "corner_strike" and actual_air < 1.35:
            style = "booster"
        if style == "corkscrew" and actual_air < 1.15:
            style = "booster"
        if style in ("corner_strike", "corkscrew"):
            must_funnel = True

        speed_map = {
            "intro": 54.0,
            "verse": 59.0,
            "buildup": 62.0,
            "drop": 65.0,
            "rave_drop": 67.0,
            "breakdown": 60.0,
            "outro": 56.0,
        }
        cruise_speed = speed_map.get(skind, 61.0)

        if abs(heading_accum + turn_dir * 38.0) > 58.0:
            turn_dir = -turn_dir

        if style == "wallride":
            turn_deg = turn_dir * (42.0 if skind in ("drop", "rave_drop") else 32.0)
            bank_deg = 52.0 if skind in ("drop", "rave_drop") else 42.0
            heading_accum += turn_deg
            turn_dir = -turn_dir if idx % 2 == 0 else turn_dir
        elif style == "chicane":
            turn_deg = turn_dir * 25.0
            bank_deg = 32.0
            turn_dir = -turn_dir
        elif style == "rhythm":
            turn_deg = turn_dir * 7.5
            bank_deg = 15.0
            heading_accum += turn_deg
            if idx % 2 == 1:
                turn_dir = -turn_dir
        else:
            turn_deg = 0.0
            bank_deg = 0.0

        if skind == "buildup":
            cruise_pitch, exit_pitch = 8.0, 15.5
        elif skind in ("drop", "rave_drop") and idx % 3 == 0:
            cruise_pitch, exit_pitch = -10.5, 8.5
        elif skind == "breakdown":
            cruise_pitch, exit_pitch = -3.5, 10.5
        else:
            wave_climb = (idx % 8) < 4
            cruise_pitch = 5.5 if wave_climb else -6.0
            exit_pitch = (14.0 if actual_air > 1.1 else 10.5) if wave_climb else (9.5 if actual_air > 0.9 else 6.5)

        spin_turns = 2 if (style == "corner_strike" and actual_air >= 1.55) else 1

        dep_src = "mark_b1" if off_a["bib"] == 1 else "mark_b3"
        if land_a["tier"] == 3:
            arr_src, arr_role = "drop", "drop_hit"
        elif land_a["tier"] == 2:
            arr_src, arr_role = "vocal", "combo_hit"
        elif land_a["bib"] == 1:
            arr_src, arr_role = "mark_b1", "downbeat"
        else:
            arr_src, arr_role = "mark_b3", "beat3"

        plans.append(
            SegmentPlan(
                index=idx,
                start_sample=cursor_sample,
                off_sample=off_s,
                land_sample=land_s,
                depart_source=dep_src,
                arrive_source=arr_src,
                arrive_role=arr_role,
                section_kind=skind,
                desired_style=style,
                cruise_speed=cruise_speed,
                turn_deg=turn_deg,
                cruise_pitch_deg=cruise_pitch,
                exit_pitch_deg=exit_pitch,
                max_bank_deg=bank_deg,
                target_spin_turns=spin_turns,
            )
        )
        cursor_sample = land_s
        a_idx = k_land + 1

    # Final coasting finish island to frameCount
    plans.append(
        SegmentPlan(
            index=len(plans),
            start_sample=cursor_sample,
            off_sample=frames,
            land_sample=frames,
            depart_source="end",
            arrive_source="end",
            arrive_role="end",
            section_kind="outro",
            desired_style="finish",
            cruise_speed=48.0,
            turn_deg=0.0,
            cruise_pitch_deg=0.0,
            exit_pitch_deg=0.0,
            max_bank_deg=0.0,
        )
    )
    return plans
