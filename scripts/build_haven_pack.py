#!/usr/bin/env python3
"""Build the licence-safe public coach pack for one map.

Haven by default; --map Ascent builds the Ascent pack with the
same engine, thresholds and honesty rules (aggregate only,
n<3 suppressed, unknown explicit). Agent profiles (by_agent,
>=10 contacts) are built for both maps.

Single engine: reuses probe_first_shot.process_series and
haven_extract.select_rows. No duplicated streaming or contact
detection. Public output is aggregate counts, forecasts, callout
transitions and median timings only. Individual round replays go
only to an optional gitignored derived/ path.

Usage:
    STL_DATA_DIR=../stl-hackathon-2026-grid-starter \
      python3 scripts/build_haven_pack.py \
        --map-cache reports/valorant_maps_cache.json
    STL_DATA_DIR=../stl-hackathon-2026-grid-starter \
      python3 scripts/build_haven_pack.py --map Ascent \
        --map-cache reports/valorant_maps_cache.json
"""

import argparse
import collections
import math
import json
import os
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from classify import ESCAPE_ABILITIES, classify_coach_outcome  # noqa: E402
from forecast import build_punish_cue, forecast_distribution  # noqa: E402
from haven_extract import select_rows  # noqa: E402
from haven_zones import MapZoneMap  # noqa: E402
from probe_first_shot import (classify_circuit, process_series,  # noqa: E402
                              stream_jsonl_zst)

OUTCOMES = ("die", "re-peek", "hold", "fall_back", "rotate", "unknown")
ZONES = None  # set in main; profile() projects aim stubs through it


def armor_band(armor):
    if armor is None:
        return "Unknown"
    if armor == 0:
        return "Glass"
    return "Light" if armor <= 25 else "Full"


def anchor_replays(records, callout_uv, max_anchors=4):
    by_start = collections.defaultdict(list)
    for r in records:
        if r.get("start_callout"):
            by_start[r["start_callout"]].append(r)
    ranked = sorted(by_start.items(), key=lambda kv: -len(kv[1]))
    out = []
    min_n = 2 if any(len(v) >= 2 for _, v in ranked) else 1
    for anchor, recs in [kv for kv in ranked
                         if len(kv[1]) >= min_n
                         and kv[0] in callout_uv][:max_anchors]:
        known = [r for r in recs if r["outcome"] != "unknown"]
        groups = collections.defaultdict(list)
        for r in known:
            groups[(r["outcome"], r.get("next_callout") or anchor)].append(r)
        branches = []
        for (outcome, nxt), grp in sorted(
                groups.items(), key=lambda kv: -len(kv[1]))[:6]:
            def med(key, cap=8.0):
                vals = [r[key] for r in grp if r.get(key) is not None]
                return min(cap, round(round(
                    statistics.median(vals) / 0.2) * 0.2, 2)) if vals else None
            end = med("settle_s") if len(grp) >= 3 else None
            fm = med("first_move_after_seconds") if len(grp) >= 3 else None
            if fm is not None and end is not None: fm = min(fm, end)
            esc = collections.defaultdict(list)
            for r in grp:
                if r.get("escape_ability_name"):
                    esc[r["escape_ability_name"]].append(
                        r["escape_ability_dt"])
            branches.append({
                "outcome": outcome, "next_callout": nxt,
                "same_zone": nxt == anchor, "count": len(grp),
                "of_known": len(known), "of_total": len(recs),
                "end_u": callout_uv.get(nxt, callout_uv[anchor])[0],
                "end_v": callout_uv.get(nxt, callout_uv[anchor])[1],
                "median_first_move_s": fm, "median_end_s": end,
                "median_death_s": med("death_after_seconds") if len(grp)>=3 else None,
                "median_second_contact_s": med(
                    "second_contact_after_seconds") if len(grp)>=3 else None,
                "escape_casts": [
                    {"ability": a, "count": len(v),
                     "median_dt_s": round(round(
                         statistics.median(v) / 0.2) * 0.2, 2)}
                    for a, v in sorted(esc.items(),
                                       key=lambda kv: -len(kv[1]))[:3] if len(v)>=3]})
        casts = [c for r in recs for c in r.get("utility_casts", [])]
        # reuse profile aim aggregation on anchor casts via buckets
        beats = []
        buckets = collections.defaultdict(list)
        for c in casts:
            buckets[(c["callout"], c["ability"], c["side"],
                     c["when"])].append(c)
        for (callout, ability, side, when), grp in buckets.items():
            if len(grp) < 3: continue
            dts = [c["dt"] for c in grp if c.get("dt") is not None]
            mx = sum(c["dx"] for c in grp) / len(grp)
            my = sum(c["dy"] for c in grp) / len(grp)
            resultant = math.hypot(mx, my)
            heights = [c["height_vs_anchor_m"] for c in grp
                       if c["height_vs_anchor_m"] is not None]
            beat = {"callout": callout, "ability": ability,
                    "R": round(resultant, 3),
                    "height_above_standing_m": round(
                        statistics.median(heights) - 1.0, 2)
                    if heights else None,
                          "side": side, "when": when, "n": len(grp),
                          "median_dt_s": round(round(
                              statistics.median(dts) / 0.2) * 0.2, 2)
                          if dts else None,
                          "u": round(statistics.median(
                              c["u"] for c in grp), 4),
                          "v": round(statistics.median(
                              c["v"] for c in grp), 4)}
            if len(grp) >= 3 and resultant >= 0.5 and ZONES:
                cx = statistics.median(c["x"] for c in grp)
                cy = statistics.median(c["y"] for c in grp)
                beat["u2"], beat["v2"] = [round(v, 4) for v in
                    ZONES.project_uv(cx + 500 * mx / resultant,
                                     cy + 500 * my / resultant)]
            beats.append(beat)
        beats.sort(key=lambda b: (b["median_dt_s"] or 0, -b["n"]))
        out.append({"anchor_callout": anchor,
                    "u": callout_uv[anchor][0],
                    "v": callout_uv[anchor][1],
                    "contacts": len(recs),
                    "lethal": sum(1 for r in recs if r.get("lethal")),
                    "known_rounds": len(known),
                    "unknown_rounds": len(recs) - len(known),
                    "branches": branches,
                    "utility_beats": beats[:10]})
    return out


def profile(records, callout_uv=None):
    """records: list of classified contact dicts. Aggregate only."""
    counts = collections.Counter(r["outcome"] for r in records)
    unknown = counts.pop("unknown", 0)
    forecast = forecast_distribution(dict(counts), unknown_count=unknown)
    transitions = collections.Counter(
        f"{r['start_callout']} -> {r['next_callout']}"
        for r in records if r["outcome"] != "unknown"
        and r["start_callout"] and r["next_callout"]
        and r["start_callout"] != r["next_callout"])
    holds = collections.Counter(
        r["start_callout"] for r in records
        if r["outcome"] != "unknown" and r["start_callout"]
        and r["start_callout"] == r["next_callout"])
    next_callouts = collections.Counter(
        r["next_callout"] for r in records
        if r["outcome"] != "unknown" and r["next_callout"])
    timing = {}
    for outcome in OUTCOMES:
        vals = [r["first_move_after_seconds"] for r in records
                if r["outcome"] == outcome
                and r["first_move_after_seconds"] is not None]
        if len(vals) >= 3:
            timing[outcome] = round(statistics.median(vals), 2)
    top = forecast["top"]
    target_counts = collections.Counter(r["next_callout"] for r in records if top and r["outcome"]==top["label"] and r["next_callout"])
    target, target_n = target_counts.most_common(1)[0] if target_counts else (None, None)
    # A destination needs two rounds; the die cue never names one.
    if target_n is None or target_n < 2 or top["label"] == "die":
        target = None
    cue = build_punish_cue(
        top["label"] if top else None, target,
        forecast["confidence_tier"],
        observed_median_s=timing.get(top["label"]) if top else None,
        count=target_n if target else (top["count"] if top else None),
        of_known=top["count"] if target else forecast["known_rounds"],
        split=forecast.get("split", False))
    utility = collections.Counter()
    for r in records:
        utility.update(r["utility"])
    aim_buckets = collections.defaultdict(list)
    for r in records:
        for cast in r.get("utility_casts", []):
            aim_buckets[(cast["callout"], cast["ability"],
                         cast["side"], cast["when"])].append(cast)
    aim_arrows, cast_markers = [], []
    for (callout, ability, side, when), casts in aim_buckets.items():
        n = len(casts)
        mx = sum(c["dx"] for c in casts) / n
        my = sum(c["dy"] for c in casts) / n
        resultant = math.hypot(mx, my)
        heights = [c["height_vs_anchor_m"] for c in casts
                   if c["height_vs_anchor_m"] is not None]
        dts = [c["dt"] for c in casts if c.get("dt") is not None]
        entry = {"callout": callout, "ability": ability, "side": side,
                 "median_dt_s": round(round(
                     statistics.median(dts) / 0.2) * 0.2, 2)
                 if dts else None,
                 "when": when, "n": n, "R": round(resultant, 3),
                 "median_height_vs_anchor_m":
                     round(statistics.median(heights), 2) if heights else None,
                 # Player capsule origin sits ~1.0 m above floor
                 # anchors; adjusted height is the multi-level signal.
                 "height_above_standing_m":
                     round(statistics.median(heights) - 1.0, 2)
                     if heights else None,
                 "u": round(statistics.median(c["u"] for c in casts), 4),
                 "v": round(statistics.median(c["v"] for c in casts), 4)}
        if n >= 3 and resultant >= 0.5:
            # Project two world points through swapped UV; 5 m stub.
            cx = statistics.median(c["x"] for c in casts)
            cy = statistics.median(c["y"] for c in casts)
            ux, uy = mx / resultant, my / resultant
            entry["u2"], entry["v2"] = [round(v, 4) for v in
                ZONES.project_uv(cx + 500 * ux, cy + 500 * uy)]
            aim_arrows.append(entry)
        elif n >= 3:
            cast_markers.append(entry)
    return {
        "contacts": len(records),
        "lethal": sum(1 for r in records if r["lethal"]),
        "outcomes": {o: counts.get(o, 0) for o in OUTCOMES if o != "unknown"},
        "unknown": unknown,
        "forecast": forecast,
        "punish_cue": cue,
        "top_transitions": transitions.most_common(6),
        "same_zone_holds": holds.most_common(6),
        "top_next_callouts": next_callouts.most_common(6),
        "median_first_move_s": timing,
        "utility_top": utility.most_common(10),
        "circuit": (next(iter({r["circuit"] for r in records
                               if r.get("circuit")}))
                    if len({r["circuit"] for r in records
                            if r.get("circuit")}) == 1 else None),
        "anchor_replays": anchor_replays(records, callout_uv or {}),
        "aim_arrows": sorted(aim_arrows, key=lambda e: -e["n"])[:12],
        "cast_markers": sorted(cast_markers, key=lambda e: -e["n"])[:12],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", default=os.environ.get(
        "STL_DATA_DIR", "../stl-hackathon-2026-grid-starter"))
    parser.add_argument("--map", default="Haven",
                        choices=("Haven", "Ascent"))
    parser.add_argument("--gc-limit", type=int, default=80)
    parser.add_argument("--map-cache",
                        default="reports/valorant_maps_cache.json")
    parser.add_argument("--out", default=None,
                        help="default web/public/<map>_pack.json")
    parser.add_argument("--local-replay-out", default=None,
                        help="gitignored derived/ path only")
    args = parser.parse_args()
    if args.local_replay_out and "derived/" not in args.local_replay_out:
        print("ERROR: local replays must go under derived/ (gitignored).",
              file=sys.stderr)
        return 1
    data_root = Path(args.data_dir)
    zones = MapZoneMap.from_cache(args.map_cache, args.map)
    global ZONES
    ZONES = zones
    rows, corpus = select_rows(data_root, args.gc_limit,
                               map_name=args.map.lower())
    callout_uv = {c["callout"]: (c["u"], c["v"])
                  for c in zones.public_callout_table()}

    records = []
    games_scanned = rounds = holder_rounds = 0
    local_replays = []
    player_labels = {}
    for index, row in enumerate(rows, 1):
        if index % 20 == 0:
            print(f"...{index}/{len(rows)} series", file=sys.stderr)
        circuit = classify_circuit(row["event"])
        valid, _supp, _rolled = process_series(row, data_root)
        ability_names = {}
        cast_detail = {}
        supp_rel = (row.get("ability_supplement") or "").strip()
        if supp_rel and (data_root / supp_rel).exists():
            for srow in stream_jsonl_zst(data_root / supp_rel):
                if srow.get("grid_event_id") and srow.get("ability"):
                    eid = str(srow["grid_event_id"])
                    ability_names[eid] = srow["ability"]
                    interp = srow.get("interpolated") or {}
                    pos = interp.get("position") or {}
                    view = interp.get("view") or {}
                    if isinstance(pos.get("x"), (int, float)) and \
                            isinstance(view.get("x"), (int, float)):
                        cast_detail[eid] = (pos, view)
        for game in valid:
            if game.map_name != args.map.lower():
                continue
            games_scanned += 1
            rounds += len(game.rounds)
            holder_rounds += len(game.holder_rounds)
            for rec in game.contacts.values():
                escape_dt = escape_name = None
                utility = []
                utility_casts = []
                for detail, when in (
                        (rec["casts_before_detail"], "before"),
                        (rec["casts_after_detail"], "after")):
                    for dt, pid, team_id, event_id in detail:
                        name = ability_names.get(event_id)
                        if not name:
                            continue
                        ally = team_id == rec.get("team_id")
                        utility.append(
                            f"{name} ({'ally' if ally else 'enemy'}, {when})")
                        if event_id in cast_detail:
                            pos, view = cast_detail[event_id]
                            zone = zones.resolve(pos["x"], pos["y"])
                            anchor = next(
                                (a for a in zones.callouts
                                 if a["callout"] == zone["callout"]), None)
                            norm = math.hypot(view["x"], view["y"]) or 1.0
                            u, v = zones.project_uv(pos["x"], pos["y"])
                            utility_casts.append({
                                "callout": zone["callout"],
                                "ability": name,
                                "side": "ally" if ally else "enemy",
                                "when": when, "dt": float(dt),
                                "x": pos["x"], "y": pos["y"],
                                "dx": view["x"] / norm,
                                "dy": view["y"] / norm,
                                "u": u, "v": v,
                                "height_vs_anchor_m": round(
                                    (pos["z"] - anchor["z"]) / 100.0, 2)
                                if anchor and anchor.get("z") is not None
                                and isinstance(pos.get("z"), (int, float))
                                else None})
                        if when == "after" and pid == rec.get("player_id") \
                                and name in ESCAPE_ABILITIES \
                                and escape_dt is None:
                            escape_dt, escape_name = dt, name
                result = classify_coach_outcome(
                    rec["pos"], rec["samples"], zones.resolve,
                    death_after_seconds=rec["death_dt"],
                    second_contact_after_seconds=rec["second_dt"],
                    second_contact_pos=rec.get("second_pos"),
                    escape_ability_after_seconds=escape_dt,
                    escape_ability_name=escape_name,
                    round_end_after_seconds=rec["round_end_dt"],
                    first_contact_lethal=bool(rec.get("lethal")))
                pid = rec.get("player_id") or rec["player"]
                player_labels[pid] = f"{rec['player']} ({rec['team']})"
                cap = min(10.0,
                          rec["round_end_dt"]
                          if rec["round_end_dt"] is not None else 10.0,
                          rec["death_dt"]
                          if rec["death_dt"] is not None else 10.0)
                valid_samples = [x for x in rec["samples"]
                                 if 0 < x[0] <= cap]
                settle_s = None
                if result["outcome"] == "fall_back":
                    pool = [x for x in valid_samples if x[0] <= 6.0]
                    if pool and rec["pos"][0] is not None:
                        px, py = rec["pos"]
                        settle_s = max(pool, key=lambda x:
                            math.hypot(x[1]-px, x[2]-py))[0]
                    elif escape_dt is not None:
                        settle_s = escape_dt
                elif result["outcome"] == "rotate" and valid_samples:
                    settle_s = valid_samples[-1][0]
                elif result["outcome"] in ("re-peek", "hold"):
                    settle_s = result.get(
                        "second_contact_after_seconds") or (
                        min(4.0, valid_samples[-1][0])
                        if valid_samples else None)
                elif result["outcome"] == "die":
                    settle_s = result.get("death_after_seconds")
                records.append({
                    "player_id": pid, "circuit": circuit,
                    "settle_s": settle_s,
                    "escape_ability_name": escape_name,
                    "escape_ability_dt": escape_dt,
                    "side": rec.get("side") or "unknown",
                    "agent": rec.get("agent") or "unknown",
                    "armor_band": armor_band(rec.get("armor")),
                    "lethal": bool(rec.get("lethal")),
                    "utility": utility,
                    "utility_casts": utility_casts, **result})
                if args.local_replay_out:
                    local_replays.append({
                        "player": player_labels[pid], "circuit": circuit,
                        "outcome": result["outcome"],
                        "start_callout": result["start_callout"],
                        "next_callout": result["next_callout"],
                        "samples_uv": [
                            [round(t, 2),
                             round(zones.project_uv(x, y)[0], 4),
                             round(zones.project_uv(x, y)[1], 4)]
                            for t, x, y in valid_samples]})
    for r in records:
        r["player"] = player_labels[r["player_id"]]

    def grouped(key, minimum=1):
        groups = collections.defaultdict(list)
        for r in records:
            groups[r[key]].append(r)
        return {name: profile(rs, callout_uv) for name, rs in
                sorted(groups.items(), key=lambda kv: -len(kv[1]))
                if len(rs) >= minimum}

    pack = {
        "schema": f"firstshot-{args.map.lower()}-pack/1",
        "map": args.map,
        "event_definition": "first Operator contact (damage or kill); "
                            "no weapon-fired event exists in GRID feed",
        "corpus_series": corpus,
        f"corpus_{args.map.lower()}_series": corpus,
        "series_scanned": len(rows),
        "games_scanned": games_scanned,
        "rounds": rounds,
        "holder_rounds": holder_rounds,
        "contacts": len(records),
        "contacts_by_circuit": dict(collections.Counter(
            r["circuit"] for r in records)),
        "lethal_by_circuit": dict(collections.Counter(
            r["circuit"] for r in records if r["lethal"])),
        "agent_counts": dict(collections.Counter(
            r["agent"] for r in records).most_common()),
        "callouts": zones.public_callout_table(),
        "baseline": profile(records, callout_uv),
        "by_circuit": grouped("circuit"),
        "by_side": grouped("side"),
        "by_armor": grouped("armor_band"),
        "by_agent": grouped("agent", minimum=10),
        "players": grouped("player", minimum=5),
        "player_meta": {
            player_labels[pid]: {
                "circuit": collections.Counter(
                    r["circuit"] for r in records
                    if r["player_id"] == pid).most_common(1)[0][0],
                "agent": collections.Counter(
                    r["agent"] for r in records
                    if r["player_id"] == pid).most_common(1)[0][0]}
            for pid in player_labels
            if sum(1 for r in records if r["player_id"] == pid) >= 5},
        "honest_limits": [
            "Aggregate counts only; no raw GRID data in this pack.",
            "Nearest-callout zones are approximations, not polygons.",
            "Unknown outcomes stay explicit in every denominator.",
            f"{args.map} VCT evidence is thinner than Game Changers "
            f"({corpus.get('VCT', 0)} VCT {args.map} series in corpus "
            f"vs {corpus.get('Game Changers', 0)} GC); selection is "
            "all VCT plus an evenly spaced GC set and Cloud9 series.",
            "Missed Operator shots are invisible: no weapon-fired event.",
            "About 6 position samples per 10s; branches are aggregate medians, timings suppressed under n=3.",
            "Player samples are small; split outcomes decline confident advice.",
            "Agent profiles group many players and both circuits; "
            "they show agent tendency, not one opponent.",
        ] + (["Outcome thresholds were calibrated on Haven contacts "
              "and applied unchanged to Ascent; Ascent sensitivity "
              "has not been run."] if args.map == "Ascent" else []),
    }
    out = Path(args.out or
               f"web/public/{args.map.lower()}_pack.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(pack, indent=2), encoding="utf-8")
    if args.local_replay_out:
        Path(args.local_replay_out).parent.mkdir(
            parents=True, exist_ok=True)
        Path(args.local_replay_out).write_text(
            json.dumps(local_replays), encoding="utf-8")
    base = pack["baseline"]
    print(f"{args.map} pack: {len(records)} contacts, outcomes "
          f"{base['outcomes']}, unknown {base['unknown']}, "
          f"players>=5 {len(pack['players'])}")
    print(f"Aggregate pack: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
