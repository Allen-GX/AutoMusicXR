"""Music-driven choreography planner mapping EDM sections, downbeats, and vocal phrases to stunts."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SegmentPlan:
    index: int
    start_sample: int
    off_sample: int
    land_sample: int
    depart_source: str      # "vocal" | "downbeat" | "beat"
    arrive_source: str      # "vocal" | "downbeat" | "beat" | "end"
    arrive_role: str        # "phrase_head" | "phrase_peak" | "drop_hit" | "beat" | "rapid" | "end"
    section_kind: str       # "intro" | "verse" | "buildup" | "drop" | "rave_drop" | "breakdown" | "outro"
    desired_style: str      # "booster" | "wallride" | "chicane" | "rhythm" | "corkscrew" | "corner_strike" | "finish"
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


def pick_anchor(
    lo: int,
    hi: int,
    preferred: int,
    beat_grid: list[dict],
    syllables: list[dict],
    rate: int,
    prefer_vocal: bool = True,
    prefer_downbeat: bool = False,
) -> tuple[int, str, str]:
    """Select the strongest musical anchor in [lo, hi] -> (sample, source, role)."""
    candidates: list[tuple[float, int, str, str]] = []

    if prefer_vocal:
        for v in syllables:
            s = v["sample"]
            if lo <= s <= hi:
                role = v.get("role", "lyric")
                role_bonus = {"phrase_head": 0.22, "phrase_peak": 0.20, "rapid": 0.10, "lyric": 0.08}.get(role, 0.08)
                qual = min(1.2, v["strength"]) * v["vocalRatio"]
                dist_pen = abs(s - preferred) / rate
                score = role_bonus + 0.14 * qual - dist_pen * 0.55
                candidates.append((score, s, "vocal", role))

    for b in beat_grid:
        s = b["sample"]
        if lo <= s <= hi:
            is_db = b["beatInBar"] == 1
            is_ph = b.get("isPhraseStart", False)
            bonus = 0.0
            if is_ph:
                bonus += 0.28 if prefer_downbeat else 0.14
            elif is_db:
                bonus += 0.20 if prefer_downbeat else 0.09
            elif b["beatInBar"] == 3:
                bonus += 0.04
            bonus += 0.06 * min(1.5, b.get("strength", 0.5))
            dist_pen = abs(s - preferred) / rate
            score = bonus - dist_pen * 0.60
            role = "drop_hit" if is_ph else ("downbeat" if is_db else "beat")
            src = "downbeat" if is_db else "beat"
            candidates.append((score, s, src, role))

    if not candidates:
        clamped = max(lo, min(hi, preferred))
        return int(clamped), "beat", "beat"

    best = max(candidates, key=lambda x: x[0])
    return int(best[1]), best[2], best[3]


def build_choreography(music: dict, vocal: dict) -> list[SegmentPlan]:
    rate = int(music["sampleRate"])
    frames = int(music["frameCount"])
    bpm = float(music["estimatedBpm"])
    beat_sec = 60.0 / bpm  # 0.46875s at 128 BPM
    sections = music["sections"]
    beat_grid = music["beatGrid"]
    syllables = vocal["syllables"]

    # Collect mandatory Drop / Section entry downbeats so the car ALWAYS slams down on big drops!
    drop_anchors: list[int] = []
    for sec in sections:
        if sec["kind"] in ("drop", "rave_drop") and 15.0 * rate < sec["startSample"] < frames - 8.0 * rate:
            drop_anchors.append(int(sec["startSample"]))

    plans: list[SegmentPlan] = []
    cursor = 0
    turn_dir = 1.0
    heading_accum = 0.0
    alt_phase = 0
    must_funnel = False

    while frames - cursor > int(2.6 * rate):
        idx = len(plans)
        sec = section_at(sections, cursor)
        skind = sec["kind"]
        prefer_voc = skind in ("verse", "drop", "breakdown")

        # Check if an upcoming major Drop downbeat is within 1.8..3.4 seconds!
        upcoming_drop = next(
            (d for d in drop_anchors if 1.65 * rate <= (d - cursor) <= 3.55 * rate),
            None,
        )

        if must_funnel:
            # Post-stunt wide recovery island (2.5 beats ground so spinning tires settle completely straight!)
            g_target = 2.5 * beat_sec
            f_target = 1.5 * beat_sec
            style = "funnel"
            must_funnel = False
        elif upcoming_drop is not None:
            # Launch into a dramatic climax jump that lands EXACTLY on the Drop downbeat!
            total_to_drop = (upcoming_drop - cursor) / rate
            f_target = min(1.88, max(1.15, total_to_drop * 0.56))
            g_target = max(0.52, total_to_drop - f_target)
            style = "corner_strike" if f_target >= 1.38 else "corkscrew"
        elif skind == "intro":
            g_target = 3.0 * beat_sec if idx == 0 else 3.5 * beat_sec
            f_target = 1.5 * beat_sec
            style = "booster" if idx % 2 == 0 else "chicane"
        elif skind == "buildup":
            # Rapid ascending stepping-stone booster staircase!
            g_target = 1.0 * beat_sec
            f_target = 1.0 * beat_sec
            style = "rhythm"
        elif skind in ("drop", "rave_drop"):
            # High-octane variety in Drops: Wallride -> Corkscrew -> Rhythm -> CornerStrike -> Chicane!
            pattern = ("wallride", "corner_strike", "rhythm", "corkscrew", "wallride", "corner_strike", "chicane")[alt_phase % 7]
            alt_phase += 1
            if pattern == "wallride":
                g_target, f_target, style = 3.5 * beat_sec, 1.5 * beat_sec, "wallride"
            elif pattern == "corkscrew":
                g_target, f_target, style = 2.0 * beat_sec, 2.8 * beat_sec, "corkscrew"
            elif pattern == "corner_strike":
                g_target, f_target, style = 2.0 * beat_sec, 3.5 * beat_sec, "corner_strike"
            elif pattern == "chicane":
                g_target, f_target, style = 3.5 * beat_sec, 1.5 * beat_sec, "chicane"
            else:
                g_target, f_target, style = 1.2 * beat_sec, 1.0 * beat_sec, "rhythm"
        elif skind == "breakdown":
            pattern = ("wallride", "booster", "chicane", "corner_strike")[idx % 4]
            if pattern == "corner_strike":
                g_target, f_target, style = 2.0 * beat_sec, 3.4 * beat_sec, "corner_strike"
            else:
                g_target = (3.5 if pattern in ("wallride", "chicane") else 1.5) * beat_sec
                f_target = (2.0 if pattern == "booster" else 1.5) * beat_sec
                style = pattern
        else:  # "verse"
            pattern = ("rhythm", "corner_strike", "wallride", "booster", "chicane", "corkscrew")[idx % 6]
            if pattern == "rhythm":
                g_target, f_target, style = 1.2 * beat_sec, 1.0 * beat_sec, "rhythm"
            elif pattern == "corner_strike":
                g_target, f_target, style = 2.0 * beat_sec, 3.4 * beat_sec, "corner_strike"
            elif pattern == "wallride":
                g_target, f_target, style = 3.5 * beat_sec, 1.5 * beat_sec, "wallride"
            elif pattern == "chicane":
                g_target, f_target, style = 3.5 * beat_sec, 1.5 * beat_sec, "chicane"
            elif pattern == "corkscrew":
                g_target, f_target, style = 2.0 * beat_sec, 2.8 * beat_sec, "corkscrew"
            else:
                g_target, f_target, style = 1.5 * beat_sec, 1.5 * beat_sec, "booster"

        # Near the very end of the song (~4.6..6.2s before end), schedule a signature Grand Finale Corner Strike!
        rem_sec = (frames - cursor) / rate
        if 4.6 <= rem_sec <= 6.6 and style != "funnel":
            g_target = 1.5 * beat_sec
            f_target = 3.8 * beat_sec
            style = "corner_strike"

        # Resolve exact takeoff sample `off`
        g_lo = max(0.38, g_target - 0.24)
        g_hi = min(1.85, g_target + 0.26)
        off, dep_src, _ = pick_anchor(
            cursor + int(g_lo * rate),
            min(frames - int(1.2 * rate), cursor + int(g_hi * rate)),
            cursor + int(g_target * rate),
            beat_grid,
            syllables,
            rate,
            prefer_vocal=prefer_voc and style == "rhythm",
            prefer_downbeat=False,
        )

        # Resolve exact landing sample `land`
        if upcoming_drop is not None and 0.85 * rate <= (upcoming_drop - off) <= 2.25 * rate:
            land, arr_src, arr_role = upcoming_drop, "downbeat", "drop_hit"
        else:
            f_lo = max(0.40, f_target - 0.25)
            f_hi = min(2.25, f_target + 0.32)
            if style == "corkscrew":
                f_lo = max(1.28, f_lo)
                f_hi = max(f_lo + 0.45, f_hi)
            elif style == "corner_strike":
                f_lo = max(1.48, f_lo)
                f_hi = max(f_lo + 0.50, f_hi)
            max_land = frames - int(0.85 * rate)
            if off + int(f_lo * rate) >= max_land:
                break
            land, arr_src, arr_role = pick_anchor(
                off + int(f_lo * rate),
                min(max_land, off + int(f_hi * rate)),
                off + int(f_target * rate),
                beat_grid,
                syllables,
                rate,
                prefer_vocal=prefer_voc,
                prefer_downbeat=(style in ("corner_strike", "corkscrew", "wallride")),
            )

        actual_air = (land - off) / rate
        if style == "corner_strike" and actual_air < 1.15:
            style = "booster"
        if style == "corkscrew" and actual_air < 1.00:
            style = "booster"

        # Choose speeds, turns, banking, and vertical rollercoaster grades per section!
        speed_map = {
            "intro": 54.0,
            "verse": 59.0,
            "buildup": 62.0,
            "drop": 66.0,
            "rave_drop": 70.0,
            "breakdown": 58.0,
            "outro": 56.0,
        }
        cruise_speed = speed_map.get(skind, 60.0)

        # Keep global heading weaving dynamically inside [-58, +58] deg
        if abs(heading_accum + turn_dir * 38.0) > 58.0:
            turn_dir = -turn_dir

        if style == "wallride":
            turn_deg = turn_dir * (44.0 if skind in ("drop", "rave_drop") else 34.0)
            bank_deg = 54.0 if skind in ("drop", "rave_drop") else 44.0
            heading_accum += turn_deg
            turn_dir = -turn_dir if idx % 2 == 0 else turn_dir
        elif style == "chicane":
            turn_deg = turn_dir * 26.0
            bank_deg = 34.0
            turn_dir = -turn_dir
        elif style == "rhythm":
            turn_deg = turn_dir * 8.0
            bank_deg = 16.0
            heading_accum += turn_deg
            if idx % 2 == 1:
                turn_dir = -turn_dir
        else:
            turn_deg = 0.0
            bank_deg = 0.0

        # Vertical rollercoaster phrasing: climb in buildup/early phrase, dive in drops!
        if skind == "buildup":
            cruise_pitch, exit_pitch = 8.0, 16.5
        elif skind in ("drop", "rave_drop") and idx % 3 == 0:
            cruise_pitch, exit_pitch = -11.0, 8.5  # Steep sky-dive into launch!
        elif skind == "breakdown":
            cruise_pitch, exit_pitch = -4.0, 10.5
        else:
            wave_climb = (idx % 8) < 4
            cruise_pitch = 5.5 if wave_climb else -6.5
            exit_pitch = (14.5 if actual_air > 1.1 else 11.0) if wave_climb else (9.5 if actual_air > 0.9 else 6.5)

        spin_turns = 2 if (style == "corner_strike" and actual_air >= 1.55) else 1

        plans.append(
            SegmentPlan(
                index=idx,
                start_sample=cursor,
                off_sample=off,
                land_sample=land,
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
        cursor = land

    # Final coasting finish island to frameCount
    plans.append(
        SegmentPlan(
            index=len(plans),
            start_sample=cursor,
            off_sample=frames,
            land_sample=frames,
            depart_source="end",
            arrive_source="end",
            arrive_role="end",
            section_kind="outro",
            desired_style="finish",
            cruise_speed=46.0,
            turn_deg=0.0,
            cruise_pitch_deg=0.0,
            exit_pitch_deg=0.0,
            max_bank_deg=0.0,
        )
    )
    return plans
