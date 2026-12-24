"""Classify what an Operator player does after first contact.

Positions are VALORANT game units (centimetres), as GRID records them.
The classifier reports movement only. It does not invent intent:
fallback versus rotate needs map-zone geometry and is labelled later,
once zones for the chosen map are calibrated.
"""

import math

STAY_RADIUS_CM = 250        # stayed on the angle / re-peek candidate
SHORT_MOVE_CM = 1500        # moved, but still near the site (fallback candidate)
FIRST_MOVE_CM = 150         # first real step away from the contact spot
WINDOW_SECONDS = 8.0


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def classify_next_move(contact_pos, samples, death_after_seconds=None,
                       window_seconds=WINDOW_SECONDS,
                       round_end_after_seconds=None):
    """samples: iterable of (seconds_after_contact, x, y), time-ordered.

    Returns a dict with the movement class and the evidence behind it.
    Classes: stayed, moved_short, moved_far, death, unknown.

    A sample at t=0 is the contact position itself, not evidence of
    staying: at least one post-contact sample (t > 0) is required
    before any movement class is claimed. Observation also stops at
    round end, so post-round movement never leaks into the window.
    """
    limit = window_seconds
    if round_end_after_seconds is not None:
        limit = min(limit, round_end_after_seconds)
    if death_after_seconds is not None:
        limit = min(limit, death_after_seconds)
    inside = [(t, x, y) for (t, x, y) in samples if 0 < t <= limit]
    if death_after_seconds is not None and death_after_seconds <= limit:
        before_death = [(t, x, y) for (t, x, y) in inside
                        if t <= death_after_seconds]
        max_disp = max((_dist(contact_pos, (x, y)) for _, x, y in before_death),
                       default=0.0)
        if max_disp < SHORT_MOVE_CM:
            return {"class": "death", "max_displacement_cm": round(max_disp),
                    "samples": len(before_death),
                    "death_after_seconds": death_after_seconds}
    if not inside:
        return {"class": "unknown", "max_displacement_cm": None, "samples": 0}
    max_disp = max(_dist(contact_pos, (x, y)) for _, x, y in inside)
    first_move = next((t for t, x, y in inside
                       if _dist(contact_pos, (x, y)) >= FIRST_MOVE_CM), None)
    if max_disp <= STAY_RADIUS_CM:
        cls = "stayed"
    elif max_disp <= SHORT_MOVE_CM:
        cls = "moved_short"
    else:
        cls = "moved_far"
    return {"class": cls, "max_displacement_cm": round(max_disp),
            "samples": len(inside), "first_move_after_seconds": first_move}


# Coach layer, adopted 24 December 2026 after Haven extraction.
# Escape names are exact kebab-case supplement strings observed in
# the 131-series Haven extraction. "dismiss" never appeared and
# "shrouded step" with a space is not a data value.
ESCAPE_ABILITIES = {"tailwind", "rendezvous", "gatecrash",
                    "shrouded-step", "updraft", "high-gear",
                    "light-speed", "refract"}
SITE_SECTORS = {"A", "B", "C"}
# Thresholds checked 24 Dec 2026 against haven_calibration.json
# (412 contacts): max_disp_4s median 490cm, max_disp_6s median
# 763cm, death_dt median 2.75s, disp_at_death p75 876cm,
# second_dt median 5.52s, first_move median 2.01s.
DIE_WINDOW_S = 4.5
DIE_DISPLACE_CM = 1200
REPEEK_RADIUS_CM = 450
REPEEK_HOLD_WINDOW_S = 4.0
MIN_HOLD_OBS_S = 2.0
FALLBACK_WINDOW_S = 6.0
FALLBACK_MIN_CM = 450
ESCAPE_WINDOW_S = 3.0  # escape_dt p75 2.45s, p90 3.05s (n=67)
ROTATE_WINDOW_S = 10.0
ROTATE_CROSS_SECTOR_CM = 2200
ROTATE_MID_TO_SITE_CM = 1800


def _is_rotate(start_sector, end_sector, disp_cm):
    if not start_sector or not end_sector or start_sector == end_sector:
        return False
    if start_sector in SITE_SECTORS and end_sector in SITE_SECTORS:
        return True
    if {start_sector, end_sector} & {"Mid"} and \
            (start_sector in SITE_SECTORS or end_sector in SITE_SECTORS):
        return disp_cm >= ROTATE_MID_TO_SITE_CM
    return disp_cm >= ROTATE_CROSS_SECTOR_CM


def classify_coach_outcome(contact_pos, samples, zone_resolver, *,
                           death_after_seconds=None,
                           second_contact_after_seconds=None,
                           second_contact_pos=None,
                           escape_ability_after_seconds=None,
                           escape_ability_name=None,
                           round_end_after_seconds=None,
                           first_contact_lethal=False):
    """Coach labels: die, re-peek, fall_back, rotate, unknown.

    Order matters: death before exiting the angle, then second
    contact near the angle, then sector rotate, then same-sector
    fallback, then held angle. Round end clips observation; a
    round ending early only forces unknown when no clear movement
    evidence exists before it.
    """
    base = {"first_contact_lethal": bool(first_contact_lethal),
            "start_callout": None, "start_sector": None,
            "next_callout": None, "next_sector": None,
            "max_displacement_cm": None, "samples": 0,
            "first_move_after_seconds": None, "reason": None}
    if not contact_pos or contact_pos[0] is None:
        return {**base, "outcome": "unknown", "reason": "missing_contact_pos"}
    start = zone_resolver(contact_pos[0], contact_pos[1]) or {}
    base["start_callout"] = start.get("callout")
    base["start_sector"] = start.get("sector")
    eff_end = round_end_after_seconds \
        if round_end_after_seconds is not None else float("inf")
    obs_limit = min(ROTATE_WINDOW_S, eff_end)
    if death_after_seconds is not None:
        obs_limit = min(obs_limit, death_after_seconds)
    post = sorted((s for s in samples
                   if 0 < s[0] <= obs_limit and s[1] is not None),
                  key=lambda s: s[0])
    base["samples"] = len(post)
    has_escape = escape_ability_after_seconds is not None and \
        0 <= escape_ability_after_seconds <= min(ESCAPE_WINDOW_S, eff_end) \
        and (escape_ability_name in ESCAPE_ABILITIES
             or escape_ability_name is None)

    if death_after_seconds is not None and \
            0 <= death_after_seconds <= min(DIE_WINDOW_S, eff_end):
        before = [s for s in post if s[0] <= death_after_seconds]
        max_disp = max((_dist(contact_pos, (x, y)) for _, x, y in before),
                       default=0.0)
        rotated = False
        if before:
            zone = zone_resolver(before[-1][1], before[-1][2]) or {}
            rotated = _is_rotate(base["start_sector"],
                                 zone.get("sector"), max_disp)
        if max_disp < DIE_DISPLACE_CM and not rotated:
            return {**base, "outcome": "die",
                    "reason": "killed_before_exiting_angle",
                    "max_displacement_cm": round(max_disp),
                    "death_after_seconds": round(death_after_seconds, 3),
                    "next_callout": base["start_callout"],
                    "next_sector": base["start_sector"]}

    # second_dt median 5.52s, p75 8.18s (n=43): 8s window.
    if second_contact_after_seconds is not None and \
            0.15 <= second_contact_after_seconds <= min(8.0, eff_end):
        pos2 = second_contact_pos
        if not pos2 or pos2[0] is None:
            near = [s for s in post
                    if s[0] <= second_contact_after_seconds + 0.5]
            pos2 = (near[-1][1], near[-1][2]) if near else None
        if pos2:
            d2 = _dist(contact_pos, pos2)
            zone2 = zone_resolver(pos2[0], pos2[1]) or {}
            if d2 <= REPEEK_RADIUS_CM or (
                    zone2.get("callout")
                    and zone2["callout"] == base["start_callout"]):
                return {**base, "outcome": "re-peek",
                        "reason": "second_contact_near_angle",
                        "max_displacement_cm": round(d2),
                        "second_contact_after_seconds":
                            round(second_contact_after_seconds, 3),
                        "next_callout": zone2.get("callout")
                        or base["start_callout"],
                        "next_sector": zone2.get("sector")
                        or base["start_sector"]}

    if not post:
        if has_escape:
            return {**base, "outcome": "fall_back",
                    "reason": f"escape_ability:{escape_ability_name}",
                    "escape_ability_after_seconds":
                        round(escape_ability_after_seconds, 3)}
        return {**base, "outcome": "unknown",
                "reason": "round_ended" if eff_end <= 1.5
                else "no_post_samples"}

    first_move = next((t for t, x, y in post
                       if _dist(contact_pos, (x, y)) >= FIRST_MOVE_CM), None)
    base["first_move_after_seconds"] = \
        round(first_move, 3) if first_move is not None else None

    best = None
    for t, x, y in post:
        d = _dist(contact_pos, (x, y))
        zone = zone_resolver(x, y) or {}
        if _is_rotate(base["start_sector"], zone.get("sector"), d):
            if best is None or d >= best[0]:
                best = (d, t, zone)
    if best is not None:
        end_zone = zone_resolver(post[-1][1], post[-1][2]) or best[2]
        return {**base, "outcome": "rotate",
                "reason": f"sector_change:{base['start_sector']}"
                          f"->{best[2].get('sector')}",
                "max_displacement_cm": round(max(
                    _dist(contact_pos, (x, y)) for _, x, y in post)),
                "next_callout": end_zone.get("callout"),
                "next_sector": end_zone.get("sector")}

    in_6s = [s for s in post if s[0] <= FALLBACK_WINDOW_S]
    if in_6s:
        max_fb = max(_dist(contact_pos, (x, y)) for _, x, y in in_6s)
        if max_fb >= FALLBACK_MIN_CM or has_escape:
            settle = max(in_6s, key=lambda s: _dist(contact_pos,
                                                    (s[1], s[2])))
            zone = zone_resolver(settle[1], settle[2]) or {}
            return {**base, "outcome": "fall_back",
                    "reason": f"escape_ability:{escape_ability_name}"
                    if has_escape and max_fb < FALLBACK_MIN_CM
                    else "same_sector_reposition",
                    "max_displacement_cm": round(max_fb),
                    "next_callout": zone.get("callout"),
                    "next_sector": zone.get("sector")}

    in_4s = [s for s in post if s[0] <= REPEEK_HOLD_WINDOW_S]
    if in_4s and post[-1][0] >= MIN_HOLD_OBS_S \
            and eff_end >= REPEEK_HOLD_WINDOW_S:
        max_hold = max(_dist(contact_pos, (x, y)) for _, x, y in in_4s)
        if max_hold <= REPEEK_RADIUS_CM:
            zone = zone_resolver(in_4s[-1][1], in_4s[-1][2]) or {}
            return {**base, "outcome": "hold",
                    "reason": "held_angle_4s",
                    "max_displacement_cm": round(max_hold),
                    "next_callout": zone.get("callout")
                    or base["start_callout"],
                    "next_sector": zone.get("sector")
                    or base["start_sector"]}

    return {**base, "outcome": "unknown",
            "reason": "insufficient_decision_window",
            "max_displacement_cm": round(max(
                _dist(contact_pos, (x, y)) for _, x, y in post))}
