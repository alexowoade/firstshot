#!/usr/bin/env python3
"""Haven coach-threshold calibration. Aggregate percentiles only.

Reuses the validated probe engine and the same 131-series Haven
selection as haven_extract.py. Writes displacement, timing and
escape-cast distributions so coach thresholds are chosen from
observed numbers, not proposed constants. No raw positions written.
"""

import collections
import json
import math
import os
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from haven_extract import select_rows  # noqa: E402
from probe_first_shot import process_series, stream_jsonl_zst  # noqa: E402

ESCAPE_CANDIDATES = {"tailwind", "rendezvous", "gatecrash",
                     "shrouded-step", "updraft", "high-gear",
                     "light-speed", "refract"}


def pct(values):
    if not values:
        return {"n": 0}
    s = sorted(values)
    def q(p):
        return round(s[min(len(s) - 1, int(p * len(s)))], 2)
    return {"n": len(s), "p10": q(0.10), "p25": q(0.25),
            "median": round(statistics.median(s), 2),
            "p75": q(0.75), "p90": q(0.90)}


def main():
    data_root = Path(os.environ.get(
        "STL_DATA_DIR", "../stl-hackathon-2026-grid-starter")).resolve()
    rows, _corpus = select_rows(data_root, 80)
    series = {k: [] for k in (
        "max_disp_2s", "max_disp_4s", "max_disp_6s", "max_disp_10s",
        "first_move_s", "death_dt", "disp_at_death", "second_dt",
        "second_disp", "sample_span_s", "escape_dt", "round_end_dt")}
    escape_names = collections.Counter()
    contacts = 0
    for index, row in enumerate(rows, 1):
        if index % 20 == 0:
            print(f"...{index}/{len(rows)} series", file=sys.stderr)
        valid, _supp, _rolled = process_series(row, data_root)
        haven = [a for a in valid if a.map_name == "haven"]
        # Supplement ability names for escape-cast derivation.
        ability_by_id = {}
        supp_rel = (row.get("ability_supplement") or "").strip()
        if supp_rel and (data_root / supp_rel).exists():
            wanted = set()
            for agg in haven:
                for rec in agg.contacts.values():
                    for _dt, _pid, _tid, eid in rec["casts_after_detail"]:
                        wanted.add(eid)
            for srow in stream_jsonl_zst(data_root / supp_rel):
                eid = str(srow.get("grid_event_id") or "")
                if eid in wanted:
                    ability_by_id[eid] = srow.get("ability")
        for agg in haven:
            for rec in agg.contacts.values():
                contacts += 1
                pos, samples = rec["pos"], rec["samples"]
                if pos[0] is None:
                    continue
                def disp(x, y):
                    return math.hypot(x - pos[0], y - pos[1])
                for window, key in ((2, "max_disp_2s"), (4, "max_disp_4s"),
                                    (6, "max_disp_6s"), (10, "max_disp_10s")):
                    inside = [disp(x, y) for t, x, y in samples if t <= window]
                    if inside:
                        series[key].append(max(inside))
                fm = next((t for t, x, y in samples if disp(x, y) >= 150),
                          None)
                if fm is not None:
                    series["first_move_s"].append(fm)
                if samples:
                    series["sample_span_s"].append(samples[-1][0])
                if rec["death_dt"] is not None and rec["death_dt"] <= 10:
                    series["death_dt"].append(rec["death_dt"])
                    before = [disp(x, y) for t, x, y in samples
                              if t <= rec["death_dt"]]
                    series["disp_at_death"].append(
                        max(before) if before else 0.0)
                if rec["second_dt"] is not None and rec["second_dt"] <= 10:
                    series["second_dt"].append(rec["second_dt"])
                    if rec.get("second_pos"):
                        series["second_disp"].append(
                            disp(*rec["second_pos"]))
                if rec["round_end_dt"] is not None:
                    series["round_end_dt"].append(rec["round_end_dt"])
                for dt, pid, _tid, eid in rec["casts_after_detail"]:
                    name = ability_by_id.get(eid)
                    if pid == rec.get("player_id") and name in ESCAPE_CANDIDATES:
                        escape_names[name] += 1
                        series["escape_dt"].append(dt)
                        break
    report = {"contacts": contacts,
              "distributions": {k: pct(v) for k, v in series.items()},
              "escape_casts_by_contact_player": dict(escape_names)}
    out = Path("reports/haven_calibration.json")
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
