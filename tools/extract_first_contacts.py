#!/usr/bin/env python3
"""Extract Operator first contacts from one GRID series feed.

Prints aggregate counts only (licence-safe). A first contact is the
first Operator damage or kill by a player in a round. The feed has
no weapon-fired event, so a missed shot is invisible and is never
claimed.

Usage:
    python3 tools/extract_first_contacts.py "$STL_DATA_DIR/val/events_<id>_grid.jsonl.zst"
"""

import collections
import datetime
import json
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from classify import classify_next_move


def stream(path):
    proc = subprocess.Popen(["zstd", "-dc", path], stdout=subprocess.PIPE,
                            text=True, encoding="utf-8")
    for line in proc.stdout:
        yield json.loads(line)
    proc.wait()
    if proc.returncode != 0:
        raise SystemExit(f"zstd failed with exit code {proc.returncode}")


def current_game(event):
    games = (event.get("seriesState") or {}).get("games") or []
    ticking = [g for g in games if (g.get("clock") or {}).get("ticking")]
    pool = ticking or games
    if not pool:
        return None
    return max(pool, key=lambda g: g.get("sequenceNumber") or 0)


def round_number(game):
    segments = [s for s in game.get("segments") or [] if s.get("type") == "round"]
    if not segments:
        return None
    return max(s.get("sequenceNumber") or 0 for s in segments)


def players_of(game):
    return [p for team in game.get("teams", [])
            for p in team.get("players", []) or []]


def operator_contact(event):
    actor = event.get("actor") or {}
    delta_game = ((actor.get("stateDelta") or {}).get("game")) or {}
    if event["type"] == "player-damaged-player":
        for source in delta_game.get("damageDealtSources") or []:
            if (source.get("source") or {}).get("name") == "operator":
                return actor.get("id")
    if event["type"] == "player-killed-player":
        if "operator" in (delta_game.get("weaponKills") or {}):
            return actor.get("id")
    return None


def main(path):
    snapshots = collections.defaultdict(list)   # (round_key, player) -> [(t, x, y)]
    contacts = {}                               # (round_key, player) -> dict
    deaths = {}                                 # (round_key, player) -> t
    operator_holder_rounds = set()
    rounds_seen = set()
    map_by_game = {}
    ability_casts = collections.Counter()

    for envelope in stream(path):
        t = datetime.datetime.fromisoformat(
            envelope["occurredAt"].replace("Z", "+00:00")).timestamp()
        for event in envelope.get("events", []):
            game = current_game(event)
            if not game:
                continue
            rnd = round_number(game)
            if rnd is None:
                continue
            key = (game.get("id"), rnd)
            rounds_seen.add(key)
            for any_game in (event.get("seriesState") or {}).get("games") or []:
                name = (any_game.get("map") or {}).get("name")
                if name:
                    map_by_game[any_game.get("id")] = name
            game_map = map_by_game.get(game.get("id"), "?")
            clock = (game.get("clock") or {}).get("currentSeconds")
            for player in players_of(game):
                pos = player.get("position")
                if pos:
                    snapshots[(key, player["id"])].append((t, pos["x"], pos["y"]))
                items = (player.get("inventory") or {}).get("items") or []
                if event["type"] == "round-ended-freezetime" and any(
                        (i.get("name") or "").lower() == "operator"
                        for i in items if isinstance(i, dict)):
                    operator_holder_rounds.add((key, player["id"]))
            if event["type"] == "player-used-ability":
                ability_casts[key] += 1
            if event["type"] in ("player-killed-player", "player-teamkilled-player",
                                 "player-selfkilled-player"):
                target_id = (event.get("target") or {}).get("id")
                if target_id:
                    deaths.setdefault((key, target_id), t)
            shooter = operator_contact(event)
            if shooter and (key, shooter) not in contacts:
                actor_state = ((event.get("actor") or {}).get("state") or {})
                pos = (actor_state.get("game") or {}).get("position") or {}
                contacts[(key, shooter)] = {
                    "t": t, "map": game_map, "round": rnd,
                    "clock_seconds_left": clock,
                    "pos": (pos.get("x"), pos.get("y")),
                    "kind": "kill" if event["type"] == "player-killed-player"
                            else "damage",
                }

    classes = collections.Counter()
    by_map = collections.defaultdict(collections.Counter)
    kinds = collections.Counter()
    for (key, player), contact in contacts.items():
        kinds[contact["kind"]] += 1
        samples = [(t - contact["t"], x, y)
                   for t, x, y in snapshots.get((key, player), [])
                   if t >= contact["t"]]
        death = deaths.get((key, player))
        result = classify_next_move(
            contact["pos"], samples,
            death_after_seconds=(death - contact["t"]) if death else None)
        classes[result["class"]] += 1
        by_map[contact["map"]][result["class"]] += 1

    print(json.dumps({
        "file": path.rsplit("/", 1)[-1],
        "rounds_seen": len(rounds_seen),
        "operator_holder_rounds_at_freeze_end": len(operator_holder_rounds),
        "operator_first_contacts": len(contacts),
        "contact_kinds": dict(kinds),
        "next_move_classes": dict(classes),
        "by_map": {m: dict(c) for m, c in sorted(by_map.items())},
    }, indent=2))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
