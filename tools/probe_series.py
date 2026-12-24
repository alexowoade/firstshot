#!/usr/bin/env python3
"""Data-gate probe for one GRID series feed (.jsonl.zst).

Prints schema and aggregate counts only. It never writes raw events
to disk, so its output is licence-safe to keep and share.

Usage:
    python3 tools/probe_series.py "$STL_DATA_DIR/val/events_<id>_grid.jsonl.zst"

Questions it answers:
1. Is there a weapon-fired event, or only damage/kill contact?
2. Do damage/kill events name the weapon?
3. Can Operator holders be found from inventory?
4. How often do player positions arrive, per player?
5. Are round clock, map bounds and ability casts present?
"""

import collections
import json
import subprocess
import sys


def stream(path):
    proc = subprocess.Popen(["zstd", "-dc", path], stdout=subprocess.PIPE,
                            text=True, encoding="utf-8")
    for line in proc.stdout:
        yield json.loads(line)
    proc.wait()
    if proc.returncode != 0:
        raise SystemExit(f"zstd failed with exit code {proc.returncode}")


def weaponish_keys(obj, prefix="", found=None, depth=0):
    if found is None:
        found = set()
    if depth > 6:
        return found
    if isinstance(obj, dict):
        for key, value in obj.items():
            low = key.lower()
            if any(w in low for w in ("weapon", "item", "damage", "inventory")):
                found.add(prefix + key)
            weaponish_keys(value, prefix + key + ".", found, depth + 1)
    elif isinstance(obj, list):
        for value in obj[:3]:
            weaponish_keys(value, prefix, found, depth + 1)
    return found


def main(path):
    types = collections.Counter()
    envelopes = 0
    full_states = 0
    maps = set()
    inventory_names = collections.Counter()
    damage_keys, kill_keys = set(), set()
    damage_weapon_values = collections.Counter()
    position_times = collections.defaultdict(list)
    clock_seen = False
    bounds_seen = False

    for envelope in stream(path):
        envelopes += 1
        occurred = envelope.get("occurredAt")
        for event in envelope.get("events", []):
            etype = event.get("type", "?")
            types[etype] += 1
            if event.get("includesFullState"):
                full_states += 1
                state = event.get("seriesState") or {}
                for game in state.get("games", []):
                    game_map = game.get("map") or {}
                    if game_map.get("name"):
                        maps.add(game_map["name"])
                    if game_map.get("bounds"):
                        bounds_seen = True
                    if game.get("clock") is not None:
                        clock_seen = True
                    for team in game.get("teams", []):
                        for player in team.get("players", []):
                            for item in player.get("inventory", []) or []:
                                name = item.get("name") if isinstance(item, dict) else str(item)
                                if name:
                                    inventory_names[name] += 1
            actor = event.get("actor") or {}
            actor_state = actor.get("state") or {}
            if actor.get("type") == "player" and actor_state.get("position"):
                position_times[actor.get("id")].append(occurred)
            if etype == "player-damaged-player":
                damage_keys |= weaponish_keys(event)
                for key in ("weapon", "item", "damageType"):
                    value = event.get(key) or actor_state.get(key)
                    if value:
                        damage_weapon_values[str(value)[:60]] += 1
            if etype == "player-killed-player":
                kill_keys |= weaponish_keys(event)

    gaps = []
    for times in position_times.values():
        parsed = [t for t in times if t]
        gaps.append(len(parsed))
    summary = {
        "file": path.rsplit("/", 1)[-1],
        "envelopes": envelopes,
        "full_states": full_states,
        "maps": sorted(maps),
        "clock_seen": clock_seen,
        "map_bounds_seen": bounds_seen,
        "event_types": types.most_common(),
        "fired_like_types": [t for t in types if "fir" in t or "shot" in t
                             or "shoot" in t],
        "damage_weaponish_keys": sorted(damage_keys),
        "kill_weaponish_keys": sorted(kill_keys),
        "damage_weapon_values": damage_weapon_values.most_common(10),
        "inventory_names_top": inventory_names.most_common(20),
        "operator_in_inventory_states": sum(
            n for name, n in inventory_names.items() if "operator" in name.lower()),
        "players_with_positions": len(position_times),
        "position_events_per_player_min_max": [min(gaps), max(gaps)] if gaps else [],
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
