#!/usr/bin/env python3
"""Pre-registered sensitivity check: 350 / 450 / 600 cm. NOT YET RUN.

No results are recorded until this runs on the licensed GRID data.

Method, fixed on 24 December 2026 before any result was seen:
1. Read each Haven first contact once, same series as the pack.
2. Classify it at 350, 450 and 600 cm, three ways: re-peek/hold
   radius and reposition minimum together, then each one alone.
3. Stop unless 450 cm reproduces the shipped pack's outcome counts.
4. Report outcome counts, 80% intervals from resampling whole series
   (1,000 draws, fixed seed), labels changed against 450 cm, and how
   many players with 5+ known rounds change top outcome.
5. "robust" = same top outcome at all three joint values and at
   least 80% of labels unchanged. Otherwise publish it as a limit.
   Thresholds are not retuned on this result.
Output is aggregate counts only, with no player names or positions.

Usage:
    STL_DATA_DIR=../stl-hackathon-2026-grid-starter \
      python3 scripts/sensitivity_haven.py
"""

import argparse
import collections
import json
import os
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import classify  # noqa: E402
from haven_extract import select_rows  # noqa: E402
from haven_zones import HavenZoneMap  # noqa: E402
from probe_first_shot import (classify_circuit, process_series,  # noqa: E402
                              stream_jsonl_zst)

OUTCOMES = ("die", "re-peek", "hold", "fall_back", "rotate", "unknown")
THRESHOLDS_CM = (350, 450, 600)
SHIPPED_CM = 450
KNOBS = {"joint": ("REPEEK_RADIUS_CM", "FALLBACK_MIN_CM"),
         "repeek_radius_only": ("REPEEK_RADIUS_CM",),
         "reposition_min_only": ("FALLBACK_MIN_CM",)}
SEED = 20261224
DRAWS = 1000


def series_contacts(task):
    """Haven contacts of one series, as classifier inputs in memory."""
    row, data_root = task
    names = {}
    supp = (row.get("ability_supplement") or "").strip()
    if supp and (data_root / supp).exists():
        for srow in stream_jsonl_zst(data_root / supp):
            if srow.get("grid_event_id") and srow.get("ability"):
                names[str(srow["grid_event_id"])] = srow["ability"]
    out = []
    for game in process_series(row, data_root)[0]:
        if game.map_name != "haven":
            continue
        for rec in game.contacts.values():
            # Same rule as the pack: the player's first escape cast.
            escape = next(((dt, names[eid])
                           for dt, pid, _team, eid in rec["casts_after_detail"]
                           if pid == rec.get("player_id")
                           and names.get(eid) in classify.ESCAPE_ABILITIES),
                          (None, None))
            out.append({
                "series_id": row["series_id"],
                "player_id": rec.get("player_id") or rec["player"],
                "circuit": classify_circuit(row["event"]),
                "pos": rec["pos"], "samples": rec["samples"],
                "timing": {
                    "death_after_seconds": rec["death_dt"],
                    "second_contact_after_seconds": rec["second_dt"],
                    "second_contact_pos": rec.get("second_pos"),
                    "escape_ability_after_seconds": escape[0],
                    "escape_ability_name": escape[1],
                    "round_end_after_seconds": rec["round_end_dt"]}})
    return out


def collect_contacts(rows, data_root, workers):
    """Series are independent, so scan them in parallel, in order."""
    with ProcessPoolExecutor(max_workers=workers) as pool:
        tasks = [(row, data_root) for row in rows]
        return [c for part in pool.map(series_contacts, tasks) for c in part]


def label_contacts(contacts, resolve, knobs=(), value=SHIPPED_CM):
    """Outcome per contact with the named thresholds set to value."""
    saved = {k: getattr(classify, k) for k in knobs}
    try:
        for k in knobs:
            setattr(classify, k, value)
        return [classify.classify_coach_outcome(
            c["pos"], c["samples"], resolve, **c["timing"])["outcome"]
            for c in contacts]
    finally:
        for k, v in saved.items():
            setattr(classify, k, v)


def top_outcome(labels):
    ranked = collections.Counter(
        x for x in labels if x != "unknown").most_common(2)
    if not ranked:
        return None
    if len(ranked) == 2 and ranked[0][1] == ranked[1][1]:
        return "split"
    return ranked[0][0]


def share_intervals(contacts, labels, draws=DRAWS, seed=SEED):
    """80% interval of each outcome's share, resampling whole series."""
    by_series = collections.defaultdict(collections.Counter)
    for c, label in zip(contacts, labels):
        by_series[c["series_id"]][label] += 1
    groups = list(by_series.values())
    rng = random.Random(seed)
    shares = {o: [] for o in OUTCOMES}
    for _ in range(draws):
        total = collections.Counter()
        for g in rng.choices(groups, k=len(groups)):
            total.update(g)
        n = sum(total.values())
        for o in OUTCOMES:
            shares[o].append(total[o] / n)
    return {o: [round(sorted(v)[int(q * (draws - 1))], 3) for q in (.1, .9)]
            for o, v in shares.items()}


def player_tops(contacts, labels):
    by_player = collections.defaultdict(list)
    for c, label in zip(contacts, labels):
        by_player[c["player_id"]].append(label)
    return {p: top_outcome(v) for p, v in by_player.items()
            if sum(x != "unknown" for x in v) >= 5}


def analyse(contacts, resolve):
    shipped = label_contacts(contacts, resolve)
    shipped_tops = player_tops(contacts, shipped)
    table = {}
    for name, knobs in KNOBS.items():
        for cm in THRESHOLDS_CM:
            labels = label_contacts(contacts, resolve, knobs, cm)
            counts = collections.Counter(labels)
            tops = player_tops(contacts, labels)
            table[f"{name}_{cm}"] = {
                "counts": {o: counts[o] for o in OUTCOMES},
                "share_80pct": share_intervals(contacts, labels),
                "top_outcome": top_outcome(labels),
                "labels_changed": sum(a != b for a, b in zip(shipped, labels)),
                "players_compared": len(shipped_tops),
                "players_top_changed": sum(
                    tops.get(p) != t for p, t in shipped_tops.items())}
    joint = [table[f"joint_{cm}"] for cm in THRESHOLDS_CM]
    robust = len({j["top_outcome"] for j in joint}) == 1 and all(
        j["labels_changed"] <= 0.2 * len(contacts) for j in joint)
    return {"contacts": len(contacts), "seed": SEED, "draws": DRAWS,
            "verdict": "robust" if robust else "threshold-sensitive",
            "table": table}


def load(args):
    """(rows, zones), or None with a message when inputs are missing."""
    if not (args.data_dir / "val" / "series.csv").exists():
        print(f"ERROR: no GRID data at {args.data_dir}. Nothing was run "
              "and no results were written.", file=sys.stderr)
        return None
    if not args.map_cache.exists():
        print(f"ERROR: {args.map_cache} missing. Run "
              "scripts/probe_first_shot.py first.", file=sys.stderr)
        return None
    rows, _corpus = select_rows(args.data_dir, args.gc_limit)
    missing = [r for r in rows if not (args.data_dir / r["file"]).exists()]
    if missing:
        print(f"ERROR: {len(missing)} of {len(rows)} selected series files "
              "are missing. No results were written.", file=sys.stderr)
        return None
    return rows, HavenZoneMap.from_cache(args.map_cache)


def matches_pack(contacts, resolve, pack_path):
    """The shipped thresholds must reproduce the public pack."""
    base = json.loads(pack_path.read_text(encoding="utf-8"))["baseline"]
    expected = {**base["outcomes"], "unknown": base["unknown"]}
    counts = collections.Counter(label_contacts(contacts, resolve))
    if {o: counts[o] for o in OUTCOMES} == expected:
        return True
    print(f"ERROR: counts {dict(counts)} do not match the pack {expected}. "
          "No results were written.", file=sys.stderr)
    return False


def parser(description, out):
    p = argparse.ArgumentParser(description=description)
    p.add_argument("--data-dir", type=Path, default=Path(os.environ.get(
        "STL_DATA_DIR", "../stl-hackathon-2026-grid-starter")))
    p.add_argument("--gc-limit", type=int, default=80)
    p.add_argument("--map-cache", type=Path,
                   default=Path("reports/valorant_maps_cache.json"))
    p.add_argument("--pack", type=Path,
                   default=Path("web/public/haven_pack.json"))
    p.add_argument("--workers", type=int,
                   default=max(1, min(4, (os.cpu_count() or 2) // 2)))
    p.add_argument("--out", type=Path, default=Path(out))
    return p


def main(argv=None):
    args = parser("Haven threshold sensitivity",
                  "reports/sensitivity_haven.json").parse_args(argv)
    loaded = load(args)
    if loaded is None:
        return 1
    rows, zones = loaded
    contacts = collect_contacts(rows, args.data_dir, args.workers)
    if not matches_pack(contacts, zones.resolve, args.pack):
        return 2
    args.out.write_text(json.dumps(analyse(contacts, zones.resolve),
                                   indent=2), encoding="utf-8")
    print(f"Sensitivity report: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
