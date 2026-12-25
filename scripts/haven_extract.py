#!/usr/bin/env python3
"""Haven-targeted First Shot extraction. Aggregate counts only.

Selects every VCT series containing a valid Haven game (the corpus
ceiling is small), an evenly spaced Game Changers Haven set, and
every Cloud9 / Cloud9 GC Haven series. Streams each feed with the
corrected probe, keeps Haven games only, and aggregates first
Operator contacts with lethal, side, agent, economy and utility
context. Ability names come from the supplement join on
grid_event_id. No raw events or positions are written.

Usage:
    STL_DATA_DIR=../stl-hackathon-2026-grid-starter \
        python3 scripts/haven_extract.py --gc-limit 80
"""

import argparse
import collections
import csv
import json
import os
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from probe_first_shot import (classify_circuit, evenly_spaced,  # noqa: E402
                              process_series, stream_jsonl_zst)
from classify import classify_next_move  # noqa: E402


def map_series_ids(data_root, map_name="haven"):
    """Series ids containing a valid game on map_name."""
    games = list(csv.DictReader(
        open(data_root / "meta" / "games.csv", encoding="utf-8")))
    return {g["series_id"] for g in games
            if g["title"] == "val" and g["session_valid"] == "True"
            and g["map"].lower() == map_name.lower()}


def haven_series_ids(data_root):
    return map_series_ids(data_root, "haven")


def select_rows(data_root, gc_limit, map_name="haven"):
    """All VCT series with a valid game on the map, an evenly
    spaced Game Changers set, and every Cloud9 series on the map.
    Same recipe for Haven (131 series) and Ascent (113 series)."""
    rows = list(csv.DictReader(
        open(data_root / "val" / "series.csv", encoding="utf-8")))
    haven = map_series_ids(data_root, map_name)
    by_circuit = collections.defaultdict(list)
    cloud9 = []
    for row in sorted(rows, key=lambda r: r["scheduled_start"]):
        if row["series_id"] not in haven:
            continue
        by_circuit[classify_circuit(row["event"])].append(row)
        if "Cloud9" in row["teams"]:
            cloud9.append(row)
    selected = {r["series_id"]: r for r in by_circuit["VCT"]}
    for row in evenly_spaced(by_circuit["Game Changers"], gc_limit):
        selected[row["series_id"]] = row
    for row in cloud9:
        selected[row["series_id"]] = row
    return (sorted(selected.values(), key=lambda r: r["scheduled_start"]),
            {k: len(v) for k, v in by_circuit.items()})


def economy_band(loadout_value):
    if loadout_value is None:
        return "unknown"
    if loadout_value < 4700:
        return "loadout<4700"
    if loadout_value <= 6500:
        return "loadout4700-6500"
    return "loadout>6500"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir",
                        default=os.environ.get(
                            "STL_DATA_DIR",
                            "../stl-hackathon-2026-grid-starter"))
    parser.add_argument("--gc-limit", type=int, default=80)
    parser.add_argument("--out", default="reports/haven_aggregates.json")
    parser.add_argument("--list-series", action="store_true",
                        help="print selected series ids and exit")
    args = parser.parse_args()
    data_root = Path(args.data_dir)
    rows, corpus = select_rows(data_root, args.gc_limit)
    if args.list_series:
        print(",".join(r["series_id"] for r in rows))
        return

    agg = {
        "corpus_haven_series": corpus,
        "series_selected": len(rows), "series_scanned": 0,
        "series_missing_files": 0, "haven_games": 0, "rounds": 0,
        "holder_rounds": 0, "contacts": 0,
        "contacts_by_circuit": collections.Counter(),
        "lethal_by_circuit": collections.Counter(),
        "classes": collections.Counter(),
        "classes_by_lethal": {"lethal": collections.Counter(),
                              "non_lethal": collections.Counter()},
        "side": collections.Counter(), "agent": collections.Counter(),
        "economy_band": collections.Counter(),
        "armor": collections.Counter(),
        "players": collections.Counter(),
        "players_vct": collections.Counter(),
        "players_gc": collections.Counter(),
        "second_contact_6s": 0, "immediate_round_end": 0,
        "verifiable_10s": 0, "samples_10s": [],
        "casts_before_ally": 0, "casts_before_enemy": 0,
        "casts_after_ally": 0, "casts_after_enemy": 0,
        "ability_before": collections.Counter(),
        "ability_after": collections.Counter(),
    }

    player_labels = {}
    for index, row in enumerate(rows, 1):
        if index % 20 == 0:
            print(f"...{index}/{len(rows)} series", file=sys.stderr)
        if not (data_root / row["file"]).exists():
            agg["series_missing_files"] += 1
            continue
        circuit = classify_circuit(row["event"])
        valid_games, _supp, _rolled = process_series(row, data_root)
        agg["series_scanned"] += 1
        # Ability names for cast detail ids, from the supplement.
        ability_names = {}
        supp_rel = (row.get("ability_supplement") or "").strip()
        if supp_rel and (data_root / supp_rel).exists():
            for srow in stream_jsonl_zst(data_root / supp_rel):
                if srow.get("grid_event_id") and srow.get("ability"):
                    ability_names[str(srow["grid_event_id"])] = srow["ability"]
        for game in valid_games:
            if game.map_name != "haven":
                continue
            agg["haven_games"] += 1
            agg["rounds"] += len(game.rounds)
            agg["holder_rounds"] += len(game.holder_rounds)
            for rec in game.contacts.values():
                agg["contacts"] += 1
                agg["contacts_by_circuit"][circuit] += 1
                lethal = bool(rec.get("lethal"))
                if lethal:
                    agg["lethal_by_circuit"][circuit] += 1
                result = classify_next_move(
                    rec["pos"], rec["samples"],
                    death_after_seconds=rec["death_dt"],
                    round_end_after_seconds=rec["round_end_dt"])
                agg["classes"][result["class"]] += 1
                agg["classes_by_lethal"][
                    "lethal" if lethal else "non_lethal"][result["class"]] += 1
                agg["side"][rec.get("side") or "unknown"] += 1
                agg["agent"][rec.get("agent") or "unknown"] += 1
                agg["economy_band"][economy_band(rec.get("loadout_value"))] += 1
                armor = rec.get("armor")
                agg["armor"]["unknown" if armor is None else
                             "0" if armor == 0 else
                             "light" if armor <= 25 else "heavy"] += 1
                label = f"{rec['player']} ({rec['team']})"
                pid = rec.get("player_id") or label
                player_labels[pid] = label
                agg["players"][pid] += 1
                agg["players_vct" if circuit == "VCT"
                    else "players_gc"][pid] += 1
                if rec["second_dt"] is not None and rec["second_dt"] <= 6:
                    agg["second_contact_6s"] += 1
                if rec["round_end_dt"] is not None and rec["round_end_dt"] <= 1.5:
                    agg["immediate_round_end"] += 1
                if (rec["samples"]
                        or (rec["death_dt"] is not None and rec["death_dt"] <= 10)
                        or (rec["second_dt"] is not None
                            and rec["second_dt"] <= 10)):
                    agg["verifiable_10s"] += 1
                agg["samples_10s"].append(len(rec["samples"]))
                for detail, when in ((rec["casts_before_detail"], "before"),
                                     (rec["casts_after_detail"], "after")):
                    for _dt, _pid, team_id, event_id in detail:
                        ally = team_id == rec.get("team_id")
                        agg[f"casts_{when}_{'ally' if ally else 'enemy'}"] += 1
                        name = ability_names.get(event_id)
                        if name:
                            agg[f"ability_{when}"][
                                f"{name} ({'ally' if ally else 'enemy'})"] += 1

    samples = agg.pop("samples_10s")
    for key in ("players", "players_vct", "players_gc"):
        agg[key] = collections.Counter(
            {player_labels.get(pid, pid): count
             for pid, count in agg[key].items()})
    report = {}
    for key, value in agg.items():
        if isinstance(value, collections.Counter):
            report[key] = dict(value.most_common())
        elif isinstance(value, dict):
            report[key] = {
                k: dict(v.most_common()) if isinstance(v, collections.Counter)
                else v for k, v in value.items()}
        else:
            report[key] = value
    report["median_samples_10s"] = statistics.median(samples) if samples else None
    report["players_ge_8"] = sum(1 for c in agg["players"].values() if c >= 8)
    report["top_players"] = agg["players"].most_common(10)
    report["top_players_vct"] = agg["players_vct"].most_common(10)
    report["top_players_gc"] = agg["players_gc"].most_common(10)
    report["ability_before_top"] = agg["ability_before"].most_common(12)
    report["ability_after_top"] = agg["ability_after"].most_common(12)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"Haven extraction: {agg['series_scanned']}/{len(rows)} series, "
          f"{agg['haven_games']} Haven games, {agg['contacts']} contacts "
          f"{dict(agg['contacts_by_circuit'])}, "
          f"lethal {dict(agg['lethal_by_circuit'])}")
    print(f"Classes {dict(agg['classes'])}; side {dict(agg['side'])}; "
          f"verifiable {agg['verifiable_10s']}/{agg['contacts']}")
    print(f"Top players {report['top_players'][:5]}")
    print(f"Aggregate report: {args.out}")


if __name__ == "__main__":
    main()
