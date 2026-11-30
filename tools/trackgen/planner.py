"""
Trackmania Press-Forward (PF) & GTA5 Music-Sync Stunt Choreography Planner.

Key rhythmic principles:
- High airtime (~60-68% in the air!): short floating kicker pads (~0.32-0.42s contact = 18-26m) so the car
  SKIPS across open sky, SLAMMING onto isolated floating pads on EVERY Beat 1 AND Beat 3 Mark!
- Dramatic creative setpieces interleaved on phrase boundaries:
  * Floating Xylophone Staircase Skippers ("rhythm"): slam Beat 1 -> bounce skyward -> slam Beat 3 -> bounce skyward!
  * Steep Sky-Drop Boosters ("booster"): steep 18-22 deg launches soaring over skyscrapers into steep downhill dives!
  * High-Banked Quarter-Pipe Wallrides ("wallride"): 50 deg neon half-pipe curves sweeping 48 deg into open sky!
  * Punchy S-Weave Chicanes ("chicane"): crisp lateral body-roll drift into launch!
  * Mid-Air Cyber-Deflector Corner Strikes ("corner_strike") & Barrel-Roll Corkscrews ("corkscrew") on every
    4-beat Drop silence (58.17s, 105.09s, 121.97s) and climax phrase!
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SegmentPlan:
    index: int
    start_sample: int
    off_sample: int
    land_sample: int
    depart_source: str
    arrive_source: str
    arrive_role: str
    section_kind: str
    desired_style: str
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
    a_idx = 0
    turn_dir = 1.0
    heading_accum = 0.0
    must_funnel = False
    phrase_step = 0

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

        # Check if a major 4-beat (~1.88s) Drop silence gap or Tier-3 DROP is right ahead!
        upcoming_drop_stunt = None
        for k in range(max(0, a_idx), min(n_a - 1, a_idx + 3)):
            off_a = clean_anchors[k]
            land_a = clean_anchors[k + 1]
            # We can launch either at off_a itself, or right after cursor if cursor IS off_a!
            gap_dur = (land_a["sample"] - off_a["sample"]) / rate
            to_off = (off_a["sample"] - cursor_sample) / rate
            if gap_dur >= 1.50 and 0.30 <= to_off <= 1.95:
                upcoming_drop_stunt = (off_a["sample"], land_a, k + 1, gap_dur)
                break
            # Also check if cursor itself sits right at the start of a 4-beat gap!
            if k == a_idx and (off_a["sample"] - cursor_sample) / rate >= 1.50:
                # Launch 0.36s after cursor so we fly ~1.52s straight into off_a!
                off_s_calc = cursor_sample + int(0.36 * rate)
                if (off_a["sample"] - off_s_calc) / rate >= 1.38:
                    upcoming_drop_stunt = (off_s_calc, off_a, k, (off_a["sample"] - off_s_calc) / rate)
                    break

        if must_funnel:
            # Post-stunt funnel catch (~1.50-1.68s grounded so spinning car settles 100% straight!),
            # then launch across a crisp gap to the next Beat 1/3!
            k_land = next_anchor_after(cursor_sample, 2.20)
            if k_land is None:
                break
            land_a = clean_anchors[k_land]
            total_dt = (land_a["sample"] - cursor_sample) / rate
            # Ground ~1.52-1.68s for clean tire settle, fly remaining ~0.58-0.95s to land on the beat!
            g_dur = min(1.68, max(1.48, total_dt - 0.62))
            off_s = cursor_sample + int(round(g_dur * rate))
            land_s = land_a["sample"]
            k_next_idx = k_land + 1
            style = "funnel"
            must_funnel = False
        elif upcoming_drop_stunt is not None:
            off_s, land_a, next_k, air_dur = upcoming_drop_stunt
            land_s = land_a["sample"]
            k_next_idx = next_k + 1
            style = "corner_strike" if air_dur >= 1.48 else "corkscrew"
        else:
            # TRACKMANIA PF / GTA5 AUTO-STUNT RHYTHM ENGINE!
            # Default mode: SHORT FLOATING STEPPING-STONE PADS ("rhythm" / "booster")!
            # Car touches pad on Beat 1 (or Beat 3) for ONLY ~0.34s (20m!) -> launches steeply off lip ->
            # flies ~0.60s across empty sky -> SLAMS onto next isolated floating pad on the VERY NEXT BEAT!
            if idx == 0:
                # Opening launchpad: drive smoothly to ~0.62s -> fly -> SLAM onto Beat 1 "命" (1.19s)!
                k_land = 0  # 1.187s 重·命!
                land_a = clean_anchors[k_land]
                off_s = int(round(0.56 * rate))
                land_s = land_a["sample"]
                k_next_idx = 1
                style = "booster"
            else:
                # Decide setpiece style by musical section & phrase rhythm!
                if skind == "intro":
                    # Intro: floating pads hitting EVERY Beat 1 & Beat 3 (命 -> 齐 -> 重 -> 破 -> 了 -> 重 -> 命 -> 指...)
                    pat = ("rhythm", "booster", "rhythm", "chicane")[phrase_step % 4]
                elif skind == "buildup":
                    # Ascending staircase of short floating neon kickers!
                    pat = ("rhythm", "rhythm", "booster", "rhythm")[phrase_step % 4]
                elif skind in ("drop", "rave_drop"):
                    # High-octane Trackmania showcase: Skippers -> Skippers -> Wallride -> CornerStrike -> Skippers -> Chicane!
                    pat = ("rhythm", "rhythm", "booster", "wallride", "rhythm", "rhythm", "corner_strike", "chicane")[phrase_step % 8]
                elif skind == "breakdown":  # Rap: machine-gun xylophone stepping-stones hitting EVERY rap beat!
                    pat = ("rhythm", "rhythm", "rhythm", "chicane", "rhythm", "wallride")[phrase_step % 6]
                else:  # Verse / Pre-chorus
                    pat = ("rhythm", "rhythm", "wallride", "rhythm", "booster", "chicane", "rhythm", "corner_strike")[phrase_step % 8]
                phrase_step += 1

                if pat == "wallride":
                    # Sweeping banked neon wallride (~1.42s curved bowl) + soaring sky launch (~0.85s)
                    k_land = next_anchor_after(cursor_sample, 2.20)
                    if k_land is None:
                        break
                    land_a = clean_anchors[k_land]
                    total_dt = (land_a["sample"] - cursor_sample) / rate
                    g_dur = min(1.55, max(1.22, total_dt * 0.62))
                    off_s = cursor_sample + int(round(g_dur * rate))
                    land_s = land_a["sample"]
                    k_next_idx = k_land + 1
                    style = "wallride"
                elif pat == "chicane":
                    # Punchy S-weave (~1.25s) + soaring jump (~0.85s)
                    k_land = next_anchor_after(cursor_sample, 2.00)
                    if k_land is None:
                        break
                    land_a = clean_anchors[k_land]
                    total_dt = (land_a["sample"] - cursor_sample) / rate
                    g_dur = min(1.32, max(1.08, total_dt * 0.56))
                    off_s = cursor_sample + int(round(g_dur * rate))
                    land_s = land_a["sample"]
                    k_next_idx = k_land + 1
                    style = "chicane"
                elif pat == "corner_strike":
                    # Crisp 0.85s launchpad -> 1.85s aerial deflector double-spin -> SLAM on Beat 1!
                    k_land = next_anchor_after(cursor_sample, 2.55)
                    if k_land is None:
                        break
                    land_a = clean_anchors[k_land]
                    total_dt = (land_a["sample"] - cursor_sample) / rate
                    g_dur = min(1.05, max(0.80, total_dt - 1.82))
                    off_s = cursor_sample + int(round(g_dur * rate))
                    land_s = land_a["sample"]
                    k_next_idx = k_land + 1
                    style = "corner_strike"
                elif pat == "booster":
                    # Compact 0.55s crimson booster kicker -> huge soaring sky-drop onto Beat 1!
                    k_next1 = next_anchor_after(cursor_sample, 0.80)
                    if k_next1 is None:
                        break
                    dt1 = (clean_anchors[k_next1]["sample"] - cursor_sample) / rate
                    if dt1 >= 1.35:
                        k_land = k_next1
                    else:
                        k_land = next_anchor_after(cursor_sample, 1.60) or k_next1
                    land_a = clean_anchors[k_land]
                    total_dt = (land_a["sample"] - cursor_sample) / rate
                    g_dur = min(0.66, max(0.48, total_dt * 0.34))
                    off_s = cursor_sample + int(round(g_dur * rate))
                    land_s = land_a["sample"]
                    k_next_idx = k_land + 1
                    style = "booster"
                else:  # "rhythm": GTA5 / Trackmania Floating Xylophone Pad Skipper!
                    # Hits EVERY SINGLE Beat 1 AND Beat 3 Mark (~0.94s cycle: 0.42s floating pad + 0.52s open-sky flight!)
                    k_land = next_anchor_after(cursor_sample, 0.76)
                    if k_land is None:
                        break
                    land_a = clean_anchors[k_land]
                    total_dt = (land_a["sample"] - cursor_sample) / rate
                    g_dur = min(0.48, max(0.40, total_dt * 0.45))
                    off_s = cursor_sample + int(round(g_dur * rate))
                    land_s = land_a["sample"]
                    k_next_idx = k_land + 1
                    style = "rhythm"

        if land_s >= frames - int(0.85 * rate):
            break

        actual_air = (land_s - off_s) / rate
        if actual_air < 0.42:
            break
        if style == "corner_strike" and actual_air < 1.38:
            style = "booster"
        if style == "corkscrew" and actual_air < 1.15:
            style = "booster"
        if style in ("corner_strike", "corkscrew"):
            must_funnel = True

        speed_map = {
            "intro": 52.0,
            "verse": 58.0,
            "buildup": 61.0,
            "drop": 64.0,
            "rave_drop": 66.0,
            "breakdown": 59.0,
            "outro": 54.0,
        }
        cruise_speed = speed_map.get(skind, 59.0)

        if abs(heading_accum + turn_dir * 45.0) > 68.0:
            turn_dir = -turn_dir

        if style == "wallride":
            turn_deg = turn_dir * (10.0 if skind in ("drop", "rave_drop") else 8.5)
            bank_deg = 24.0
            heading_accum += turn_deg
            turn_dir = -turn_dir if idx % 2 == 0 else turn_dir
        elif style == "chicane":
            turn_deg = turn_dir * 22.0
            bank_deg = 16.0
            turn_dir = -turn_dir
        elif style == "rhythm":
            # Subtle zig-zag angle across floating skipping pads so every beat has kinetic directional snap!
            turn_deg = turn_dir * 6.5
            bank_deg = 12.0
            heading_accum += turn_deg
            if idx % 2 == 1:
                turn_dir = -turn_dir
        else:
            turn_deg = 0.0
            bank_deg = 0.0

        # Dramatic vertical rollercoaster phrasing (steep climbs in buildup, exhilarating sky-drops in chorus/rave!)
        if skind == "buildup":
            cruise_pitch, exit_pitch = 10.0, 20.5
        elif skind in ("drop", "rave_drop") and idx % 4 == 0:
            cruise_pitch, exit_pitch = -12.0, 12.5
        elif style == "rhythm":
            # Crisp upbeat kicker lip so car visibly arcs UP over the sky gap on every single beat!
            climb_wave = (idx % 6) < 3
            cruise_pitch = 4.0 if climb_wave else -4.0
            exit_pitch = 16.5 if climb_wave else 11.5
        else:
            wave_climb = (idx % 6) < 3
            cruise_pitch = 7.5 if wave_climb else -8.0
            exit_pitch = 19.5 if (actual_air > 1.25 and wave_climb) else (14.5 if wave_climb else 11.0)

        spin_turns = 2 if (style == "corner_strike" and actual_air >= 1.55) else 1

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
                depart_source="kicker",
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
        a_idx = k_next_idx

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
            cruise_speed=46.0,
            turn_deg=0.0,
            cruise_pitch_deg=0.0,
            exit_pitch_deg=0.0,
            max_bank_deg=0.0,
        )
    )
    return plans
