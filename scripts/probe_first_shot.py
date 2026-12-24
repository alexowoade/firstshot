#!/usr/bin/env python3
"""First Shot corrected GRID audit probe.

Streams the official hackathon GRID starter data from a sibling clone
(never inside this project) and prints aggregate counts only.

Corrections over the pasted blueprint checked 24 December 2026:
- Operator damage is detected only from the explicit field
  actor.stateDelta.game.damageDealtSources[].source.name, and
  Operator kills only from actor.stateDelta.game.weaponKills.
  Inventory is tracked separately as holder rounds and is never
  used to invent a contact.
- No pip install required: Python 3.14 compression.zstd, or the
  zstandard package, or the zstd command line tool, in that order.
- Bounded memory: histograms and per-game aggregates instead of
  keeping every gap, point and contact across the whole scan.
- Snapshot cadence (event-driven partial states) and supplement
  movement-sample interval (about 200 ms, or 1000 ms in VCT
  Americas 2025) are reported separately.
- Ability casts in the four seconds before contact are counted
  from a bounded recent-cast buffer.
- No raw schema dump. --schema-keys prints key paths and types
  only, with no values.

The feed has no weapon-fired event, so this probe counts first
Operator contacts (damage or kill), never missed shots.

Usage:
    python3 scripts/probe_first_shot.py --limit 20
    python3 scripts/probe_first_shot.py --series-ids 2843069,2972936
    python3 scripts/probe_first_shot.py --all --out reports/probe_report.json

Data directory: --data-dir or STL_DATA_DIR, default
../stl-hackathon-2026-grid-starter relative to the project root.
"""

from __future__ import annotations

import argparse
import collections
import csv
import datetime
import io
import json
import math
import os
import statistics
import subprocess
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from classify import classify_next_move  # noqa: E402

VALORANT_API_MAPS_URL = "https://valorant-api.com/v1/maps"
DT_BUCKETS = [0.1, 0.2, 0.3, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0, 10.0, 15.0]


def stream_jsonl_zst(path: Path):
    try:
        from compression import zstd as stdlib_zstd
        with stdlib_zstd.open(path, "rt", encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    yield json.loads(line)
        return
    except ImportError:
        pass
    try:
        import zstandard
        raw = open(path, "rb")
        stream = zstandard.ZstdDecompressor().stream_reader(raw, closefd=True)
        with io.TextIOWrapper(stream, encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    yield json.loads(line)
        return
    except ImportError:
        pass
    proc = subprocess.Popen(["zstd", "-dc", str(path)],
                            stdout=subprocess.PIPE, text=True, encoding="utf-8")
    assert proc.stdout is not None
    for line in proc.stdout:
        if line.strip():
            yield json.loads(line)
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"zstd failed ({proc.returncode}) on {path.name}")


def parse_ts(value):
    if not value:
        return None
    return datetime.datetime.fromisoformat(
        value.replace("Z", "+00:00")).timestamp()


def classify_circuit(event_name: str) -> str:
    low = (event_name or "").lower()
    if "game changers" in low:
        return "Game Changers"
    if "vct" in low or "masters" in low or "champions" in low:
        return "VCT"
    return "Other"


class Histogram:
    """Bounded-memory distribution summary."""

    def __init__(self, buckets=DT_BUCKETS):
        self.buckets = buckets
        self.counts = [0] * (len(buckets) + 1)
        self.n = 0

    def add(self, value):
        self.n += 1
        for i, edge in enumerate(self.buckets):
            if value <= edge:
                self.counts[i] += 1
                return
        self.counts[-1] += 1

    def median_approx(self):
        if not self.n:
            return None
        target = self.n / 2
        seen = 0
        for i, count in enumerate(self.counts):
            seen += count
            if seen >= target:
                return self.buckets[i] if i < len(self.buckets) else self.buckets[-1]
        return self.buckets[-1]

    def summary(self):
        return {"n": self.n, "median_approx": self.median_approx(),
                "buckets": self.buckets, "counts": self.counts}


def load_map_refs(cache_path: Path, offline: bool):
    raw = None
    if cache_path.exists():
        raw = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            raw = raw.get("data", [])
    elif not offline:
        try:
            req = urllib.request.Request(
                VALORANT_API_MAPS_URL, headers={"User-Agent": "FirstShot-Probe/1.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = json.loads(resp.read().decode("utf-8")).get("data", [])
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(raw), encoding="utf-8")
        except Exception as exc:
            print(f"WARN: valorant-api.com fetch failed ({exc}); "
                  "calibration limited to GRID bounds.", file=sys.stderr)
            return {}
    refs = {}
    for entry in raw or []:
        name = (entry.get("displayName") or "").strip().lower()
        if not name or not entry.get("callouts"):
            continue
        sites = [(c["location"]["x"], c["location"]["y"])
                 for c in entry["callouts"]
                 if c.get("regionName") == "Site" and c.get("location")]
        refs[name] = {
            "xMultiplier": entry.get("xMultiplier"),
            "yMultiplier": entry.get("yMultiplier"),
            "xScalarToAdd": entry.get("xScalarToAdd"),
            "yScalarToAdd": entry.get("yScalarToAdd"),
            "sites": sites,
        }
    return refs


def project_uv(x, y, ref):
    """Swapped Riot minimap convention, verified on real plants."""
    return (y * ref["xMultiplier"] + ref["xScalarToAdd"],
            x * ref["yMultiplier"] + ref["yScalarToAdd"])


class GameAgg:
    def __init__(self, game_id):
        self.game_id = game_id
        self.map_name = "unknown"
        self.bounds = None
        self.rounds = set()
        self.holder_rounds = set()
        self.contacts = {}          # (round, player) -> record dict
        self.ability_ids = set()
        self.plants = []            # bounded: about 40 per game
        self.freeze_points = 0
        self.freeze_in_bounds = 0
        self.snapshot_dt = Histogram()
        self.last_snapshot_t = None
        self.last_pos = {}          # player -> (t, x, y)
        self.recent_casts = collections.deque()  # (t, round), last 4 s
        self.current_round = None


def operator_contact_kind(event):
    """Explicit weapon evidence only. Returns 'damage', 'kill' or None."""
    delta_game = (((event.get("actor") or {}).get("stateDelta") or {})
                  .get("game")) or {}
    if event["type"] == "player-damaged-player":
        for source in delta_game.get("damageDealtSources") or []:
            if (source.get("source") or {}).get("name") == "operator":
                return "damage"
    if event["type"] == "player-killed-player":
        if "operator" in (delta_game.get("weaponKills") or {}):
            return "kill"
    return None


def current_game(event):
    games = (event.get("seriesState") or {}).get("games") or []
    if not games:
        return None
    ticking = [g for g in games if (g.get("clock") or {}).get("ticking")]
    pool = ticking or games
    return max(pool, key=lambda g: g.get("sequenceNumber") or 0)


def process_series(row, data_root: Path):
    """Returns (valid GameAgg list, supplement stats, rolled_back count)."""
    feed_path = data_root / row["file"]
    games = {}
    map_by_game = {}
    rolled_back = set()
    player_names = {}
    player_teams = {}
    player_team_ids = {}
    player_context = {}  # pid -> side/agent/economy, last known

    for envelope in stream_jsonl_zst(feed_path):
        t = parse_ts(envelope.get("occurredAt"))
        for event in envelope.get("events", []):
            etype = event.get("type", "")
            if "!" in etype and "started-game" in etype:
                target = event.get("target") or {}
                gid = target.get("id") or (target.get("state") or {}).get("id")
                if gid:
                    rolled_back.add(str(gid))
                continue
            for any_game in (event.get("seriesState") or {}).get("games") or []:
                name = (any_game.get("map") or {}).get("name")
                if name:
                    map_by_game[any_game.get("id")] = name.lower()
            game = current_game(event)
            if not game or t is None:
                continue
            gid = str(game.get("id"))
            agg = games.setdefault(gid, GameAgg(gid))
            agg.map_name = map_by_game.get(game.get("id"), agg.map_name)
            bounds = (game.get("map") or {}).get("bounds")
            if bounds and agg.bounds is None:
                agg.bounds = bounds
            # Ability events carry no segments in partial state, so
            # collect their IDs before the round check and reuse the
            # last known round for them.
            if etype == "player-used-ability" and event.get("id"):
                agg.ability_ids.add(str(event["id"]))
            segments = [s for s in game.get("segments") or []
                        if s.get("type") == "round"]
            if segments:
                agg.current_round = max(
                    s.get("sequenceNumber") or 0 for s in segments)
            rnd = agg.current_round
            if rnd is None:
                continue
            agg.rounds.add(rnd)
            clock_left = (game.get("clock") or {}).get("currentSeconds")

            players = [p for team in game.get("teams", [])
                       for p in team.get("players", []) or []]
            for team in game.get("teams", []):
                for p in team.get("players", []) or []:
                    if p.get("name"):
                        player_names[p["id"]] = p["name"]
                    if team.get("name"):
                        player_teams[p["id"]] = team["name"]
                    player_team_ids[p["id"]] = team.get("id")
                    # Partial state drops some fields; keep last known.
                    ctx = player_context.setdefault(p["id"], {})
                    character = p.get("character") or {}
                    updates = {
                        "side": team.get("side"),
                        "agent": (character.get("name")
                                  if isinstance(character, dict) else None),
                        "money": p.get("money"),
                        "loadout_value": p.get("loadoutValue"),
                        "armor": p.get("currentArmor"),
                    }
                    for field, value in updates.items():
                        if value is not None:
                            ctx[field] = value

            # One position snapshot per envelope timestamp per game.
            if agg.last_snapshot_t != t:
                if agg.last_snapshot_t is not None:
                    dt = t - agg.last_snapshot_t
                    if 0 < dt <= 15:
                        agg.snapshot_dt.add(dt)
                agg.last_snapshot_t = t
                for p in players:
                    pos = p.get("position")
                    if not pos:
                        continue
                    agg.last_pos[p["id"]] = (t, pos["x"], pos["y"])
                    rec = agg.contacts.get((rnd, p["id"]))
                    if (rec and t > rec["t0"] and t - rec["t0"] <= 10
                            and (rec["round_end_dt"] is None
                                 or t - rec["t0"] <= rec["round_end_dt"])
                            and (rec["death_dt"] is None
                                 or t - rec["t0"] <= rec["death_dt"])):
                        if len(rec["samples"]) < 80:
                            rec["samples"].append(
                                (t - rec["t0"], pos["x"], pos["y"]))
                    if etype == "round-ended-freezetime":
                        agg.freeze_points += 1
                        if agg.bounds and (
                                agg.bounds["min"]["x"] <= pos["x"] <= agg.bounds["max"]["x"]
                                and agg.bounds["min"]["y"] <= pos["y"] <= agg.bounds["max"]["y"]):
                            agg.freeze_in_bounds += 1

            if etype == "round-ended-freezetime":
                for p in players:
                    items = (p.get("inventory") or {}).get("items") or []
                    if any((i.get("name") or "").lower() == "operator"
                           for i in items if isinstance(i, dict)):
                        agg.holder_rounds.add((rnd, p["id"]))

            actor = event.get("actor") or {}
            actor_id = actor.get("id")
            target_id = (event.get("target") or {}).get("id")

            if etype == "player-used-ability":
                if event.get("id"):
                    agg.ability_ids.add(str(event["id"]))
                cast = (t, rnd, actor_id, player_team_ids.get(actor_id),
                        str(event.get("id") or ""))
                agg.recent_casts.append(cast)
                while agg.recent_casts and agg.recent_casts[0][0] < t - 4:
                    agg.recent_casts.popleft()
                for (r, _pid), rec in agg.contacts.items():
                    if r == rnd and 0 < t - rec["t0"] <= 4:
                        rec["casts_after"] += 1
                        rec["casts_after_detail"].append(
                            (t - rec["t0"], actor_id,
                             player_team_ids.get(actor_id), cast[4]))

            if etype == "player-completed-plantBomb" and actor_id in agg.last_pos:
                _pt, px, py = agg.last_pos[actor_id]
                agg.plants.append((px, py))

            if etype in ("game-ended-round", "team-won-round"):
                for (r, _pid), rec in agg.contacts.items():
                    if r == rnd and rec["round_end_dt"] is None:
                        rec["round_end_dt"] = t - rec["t0"]

            if etype in ("player-killed-player", "player-teamkilled-player",
                         "player-selfkilled-player") and target_id:
                rec = agg.contacts.get((rnd, target_id))
                if rec and rec["death_dt"] is None and t >= rec["t0"]:
                    rec["death_dt"] = t - rec["t0"]

            kind = operator_contact_kind(event)
            if kind and actor_id:
                key = (rnd, actor_id)
                if key not in agg.contacts:
                    pos = ((actor.get("state") or {}).get("game") or {}).get("position") or {}
                    if "x" not in pos and actor_id in agg.last_pos:
                        _pt, pos = agg.last_pos[actor_id][0], {
                            "x": agg.last_pos[actor_id][1],
                            "y": agg.last_pos[actor_id][2]}
                    ctx = player_context.get(actor_id, {})
                    agg.contacts[key] = {
                        "t0": t, "kind": kind, "round": rnd,
                        "player": player_names.get(actor_id, actor_id),
                        "team": player_teams.get(actor_id, "unknown"),
                        "team_id": player_team_ids.get(actor_id),
                        "side": ctx.get("side"), "agent": ctx.get("agent"),
                        "money": ctx.get("money"),
                        "loadout_value": ctx.get("loadout_value"),
                        "armor": ctx.get("armor"),
                        # Lethal first contact: the paired Operator kill
                        # event fires at or just after the damage event.
                        "lethal": kind == "kill",
                        "clock_left": clock_left,
                        "pos": (pos.get("x"), pos.get("y")),
                        "samples": [], "death_dt": None, "second_dt": None,
                        "second_pos": None, "player_id": actor_id,
                        "round_end_dt": None,
                        "casts_before": sum(
                            1 for ct, cr, *_ in agg.recent_casts
                            if cr == rnd and t - 4 <= ct <= t),
                        "casts_before_detail": [
                            (ct - t, pid, tid, eid)
                            for ct, cr, pid, tid, eid in agg.recent_casts
                            if cr == rnd and t - 4 <= ct <= t],
                        "casts_after": 0,
                        "casts_after_detail": [],
                    }
                else:
                    rec = agg.contacts[key]
                    if kind == "kill" and t - rec["t0"] <= 0.5:
                        rec["lethal"] = True
                    elif rec["second_dt"] is None and t > rec["t0"] + 0.15:
                        rec["second_dt"] = t - rec["t0"]
                        spos = ((actor.get("state") or {}).get("game")
                                or {}).get("position") or {}
                        if "x" in spos:
                            rec["second_pos"] = (spos["x"], spos["y"])
                        elif actor_id in agg.last_pos:
                            rec["second_pos"] = (agg.last_pos[actor_id][1],
                                                 agg.last_pos[actor_id][2])

    valid = [agg for gid, agg in games.items() if gid not in rolled_back]

    supp = {"rows": 0, "matched": 0, "in_grid_false": 0,
            "quality": collections.Counter(),
            "frame_interval_ms": Histogram(
                [100, 150, 250, 350, 500, 750, 900, 1100, 1500])}
    supp_rel = (row.get("ability_supplement") or "").strip()
    if supp_rel and (data_root / supp_rel).exists():
        ability_ids = set()
        for agg in valid:
            ability_ids.update(agg.ability_ids)
        for srow in stream_jsonl_zst(data_root / supp_rel):
            supp["rows"] += 1
            supp["quality"][srow.get("quality", "?")] += 1
            if srow.get("in_grid") is False:
                supp["in_grid_false"] += 1
            if str(srow.get("grid_event_id") or "") in ability_ids:
                supp["matched"] += 1
            before = srow.get("frame_before") or {}
            after = srow.get("frame_after") or {}
            if before.get("offset_ms") is not None and after.get("offset_ms") is not None:
                supp["frame_interval_ms"].add(
                    after["offset_ms"] - before["offset_ms"])
    return valid, supp, len(rolled_back)


def evenly_spaced(rows, count):
    if count >= len(rows):
        return list(rows)
    step = len(rows) / count
    return [rows[int(i * step)] for i in range(count)]


def main():
    parser = argparse.ArgumentParser(description="First Shot corrected GRID probe")
    parser.add_argument("--data-dir", type=Path, default=Path(
        os.environ.get("STL_DATA_DIR", "../stl-hackathon-2026-grid-starter")))
    parser.add_argument("--limit", type=int, default=20,
                        help="balanced VCT + Game Changers sample size")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--series-ids", default="",
                        help="comma-separated series IDs to scan instead")
    parser.add_argument("--offline-maps", action="store_true")
    parser.add_argument("--map-cache", type=Path,
                        default=Path("reports/valorant_maps_cache.json"))
    parser.add_argument("--out", type=Path, default=Path("reports/probe_report.json"))
    args = parser.parse_args()

    data_root = args.data_dir.resolve()
    series_csv = data_root / "val" / "series.csv"
    if not series_csv.exists():
        print(f"ERROR: {series_csv} not found. Clone the starter repo "
              "next to this project or pass --data-dir.", file=sys.stderr)
        return 1
    with open(series_csv, newline="", encoding="utf-8") as fh:
        all_rows = list(csv.DictReader(fh))
    circuit_counts = collections.Counter(
        classify_circuit(r.get("event", "")) for r in all_rows)
    licence = next((n for n in ("LICENSE.md", "LICENSE")
                    if (data_root / n).exists()), None)
    map_refs = load_map_refs(args.map_cache, args.offline_maps)

    if args.series_ids:
        wanted = {s.strip() for s in args.series_ids.split(",") if s.strip()}
        scan_rows = [r for r in all_rows if r["series_id"] in wanted]
    elif args.all:
        scan_rows = all_rows
    else:
        by_circuit = collections.defaultdict(list)
        for r in sorted(all_rows, key=lambda r: r.get("scheduled_start", "")):
            by_circuit[classify_circuit(r.get("event", ""))].append(r)
        half = max(1, args.limit // 2)
        scan_rows = (evenly_spaced(by_circuit["VCT"], half)
                     + evenly_spaced(by_circuit["Game Changers"],
                                     args.limit - half))

    map_stats = collections.defaultdict(lambda: {
        "games": 0, "rounds": 0, "holder_rounds": 0, "contacts": 0,
        "contacts_vct": 0, "contacts_gc": 0, "kinds": collections.Counter(),
        "classes": collections.Counter(), "players": collections.Counter(),
        "plants": 0, "plants_uv_ok": 0, "plant_site_dist_m": [],
        "freeze_points": 0, "freeze_in_bounds": 0,
        "casts_before": 0, "casts_after": 0, "lethal": 0,
    })
    snapshot_dt = collections.defaultdict(Histogram)
    supp_totals = {"rows": 0, "matched": 0, "in_grid_false": 0,
                   "quality": collections.Counter(),
                   "frame_interval_ms": Histogram(
                       [100, 150, 250, 350, 500, 750, 900, 1100, 1500])}
    observability = collections.Counter()
    scanned = missing = rolled_back_total = 0
    sample_counts_10s = []

    for row in scan_rows:
        if not (data_root / row["file"]).exists():
            missing += 1
            continue
        circuit = classify_circuit(row.get("event", ""))
        try:
            valid_games, supp, rolled = process_series(row, data_root)
        except Exception as exc:
            print(f"WARN: series {row['series_id']} failed: {exc}",
                  file=sys.stderr)
            continue
        scanned += 1
        rolled_back_total += rolled
        supp_totals["rows"] += supp["rows"]
        supp_totals["matched"] += supp["matched"]
        supp_totals["in_grid_false"] += supp["in_grid_false"]
        supp_totals["quality"].update(supp["quality"])
        for i, c in enumerate(supp["frame_interval_ms"].counts):
            supp_totals["frame_interval_ms"].counts[i] += c
        supp_totals["frame_interval_ms"].n += supp["frame_interval_ms"].n

        for agg in valid_games:
            ms = map_stats[agg.map_name]
            ms["games"] += 1
            ms["rounds"] += len(agg.rounds)
            ms["holder_rounds"] += len(agg.holder_rounds)
            ms["freeze_points"] += agg.freeze_points
            ms["freeze_in_bounds"] += agg.freeze_in_bounds
            group = ("VCT Americas 2025" if "VCT Americas" in row.get("event", "")
                     and "2025" in row.get("event", "") else circuit)
            hist = snapshot_dt[group]
            for i, c in enumerate(agg.snapshot_dt.counts):
                hist.counts[i] += c
            hist.n += agg.snapshot_dt.n
            ref = map_refs.get(agg.map_name)
            for x, y in agg.plants:
                ms["plants"] += 1
                if ref and ref["sites"]:
                    u, v = project_uv(x, y, ref)
                    if 0 <= u <= 1 and 0 <= v <= 1:
                        ms["plants_uv_ok"] += 1
                    ms["plant_site_dist_m"].append(
                        min(math.hypot(x - sx, y - sy)
                            for sx, sy in ref["sites"]) / 100.0)
            for rec in agg.contacts.values():
                ms["contacts"] += 1
                ms["contacts_vct" if circuit == "VCT" else "contacts_gc"] += 1
                ms["kinds"][rec["kind"]] += 1
                ms["lethal"] += 1 if rec.get("lethal") else 0
                ms["players"][f"{rec['player']} ({rec['team']})"] += 1
                ms["casts_before"] += rec["casts_before"]
                ms["casts_after"] += rec["casts_after"]
                result = classify_next_move(
                    rec["pos"], rec["samples"],
                    death_after_seconds=rec["death_dt"],
                    round_end_after_seconds=rec["round_end_dt"])
                ms["classes"][result["class"]] += 1
                observability["contacts"] += 1
                if rec["pos"][0] is not None:
                    observability["pos_at_t0"] += 1
                if any(s[0] <= 4 for s in rec["samples"]):
                    observability["post_pos_4s"] += 1
                if rec["samples"]:
                    observability["post_pos_10s"] += 1
                if (rec["samples"] or (rec["death_dt"] is not None
                                        and rec["death_dt"] <= 10)
                        or (rec["second_dt"] is not None
                            and rec["second_dt"] <= 10)):
                    observability["verifiable_10s"] += 1
                if rec["round_end_dt"] is not None and rec["round_end_dt"] <= 1.5:
                    observability["immediate_round_end"] += 1
                sample_counts_10s.append(len(rec["samples"]))

    ranked = []
    for name, ms in map_stats.items():
        if name == "unknown":
            continue
        dists = sorted(ms.pop("plant_site_dist_m"))
        ranked.append({
            "map": name, "games": ms["games"], "rounds": ms["rounds"],
            "holder_rounds": ms["holder_rounds"], "contacts": ms["contacts"],
            "contacts_vct": ms["contacts_vct"], "contacts_gc": ms["contacts_gc"],
            "kinds": dict(ms["kinds"]), "lethal": ms["lethal"],
            "classes": dict(ms["classes"]),
            "players_ge_8": sum(1 for c in ms["players"].values() if c >= 8),
            "top_players": ms["players"].most_common(6),
            "plants": ms["plants"], "plants_uv_ok": ms["plants_uv_ok"],
            "median_plant_site_dist_m": (
                round(statistics.median(dists), 1) if dists else None),
            "freeze_in_bounds_pct": (
                round(100 * ms["freeze_in_bounds"] / ms["freeze_points"], 1)
                if ms["freeze_points"] else None),
            "avg_casts_before_4s": (
                round(ms["casts_before"] / ms["contacts"], 2)
                if ms["contacts"] else None),
            "avg_casts_after_4s": (
                round(ms["casts_after"] / ms["contacts"], 2)
                if ms["contacts"] else None),
        })
    ranked.sort(key=lambda r: (r["contacts_vct"] > 0 and r["contacts_gc"] > 0,
                               r["players_ge_8"], r["contacts"]), reverse=True)

    report = {
        "generated_at_utc": datetime.datetime.now(
            datetime.timezone.utc).isoformat(),
        "licence_file": licence,
        "series_in_csv": len(all_rows),
        "circuit_counts": dict(circuit_counts),
        "series_requested": len(scan_rows),
        "series_scanned": scanned,
        "series_missing_files": missing,
        "rolled_back_games_dropped": rolled_back_total,
        "supplement": {
            "rows": supp_totals["rows"], "matched": supp_totals["matched"],
            "in_grid_false": supp_totals["in_grid_false"],
            "quality": dict(supp_totals["quality"]),
            "frame_interval_ms": supp_totals["frame_interval_ms"].summary(),
        },
        "snapshot_dt_seconds": {k: v.summary()
                                for k, v in snapshot_dt.items()},
        "observability": dict(observability),
        "median_samples_10s": (statistics.median(sample_counts_10s)
                               if sample_counts_10s else None),
        "ranked_maps": ranked,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"Scanned {scanned}/{len(scan_rows)} series "
          f"({missing} files not downloaded, {rolled_back_total} rolled-back "
          f"games dropped). Licence file: {licence}")
    print(f"Circuits in CSV: {dict(circuit_counts)}")
    if supp_totals["rows"]:
        print(f"Supplement: {supp_totals['rows']} rows, "
              f"{supp_totals['matched']} matched to GRID ability events, "
              f"{supp_totals['in_grid_false']} in_grid=false, "
              f"quality {dict(supp_totals['quality'])}")
        print(f"Supplement frame interval median approx: "
              f"{supp_totals['frame_interval_ms'].median_approx()} ms")
    for group, hist in sorted(snapshot_dt.items()):
        print(f"Snapshot gap {group}: median approx "
              f"{hist.median_approx()} s (n={hist.n})")
    print(f"Observability: {dict(observability)}; median samples in 10 s: "
          f"{report['median_samples_10s']}")
    print(f"\n{'Map':<10} {'Games':>5} {'Rounds':>6} {'Holder':>6} "
          f"{'Contact':>7} {'VCT':>4} {'GC':>4} {'P>=8':>4}  Classes")
    for r in ranked:
        print(f"{r['map']:<10} {r['games']:>5} {r['rounds']:>6} "
              f"{r['holder_rounds']:>6} {r['contacts']:>7} "
              f"{r['contacts_vct']:>4} {r['contacts_gc']:>4} "
              f"{r['players_ge_8']:>4}  {r['classes']}")
    if ranked:
        best = ranked[0]
        print(f"\nRecommended Map #1 by this scan: {best['map']} "
              f"({best['contacts']} contacts, VCT {best['contacts_vct']}, "
              f"GC {best['contacts_gc']}, top players {best['top_players']})")
    print(f"Aggregate report: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
