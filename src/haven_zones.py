"""Map zone resolver (Haven and Ascent) from public valorant-api.com callouts.

Calibration verified 24 December 2026: swapped UV projection puts
85/85 bomb plants inside [0,1] across two probed series, and Haven
plant median distance to nearest site anchor was 2.9 m in the
80-series scan. Nearest-callout is an approximation, labelled as
such: it names the closest public anchor, not a surveyed zone
polygon. Garage is C sector in the data, not Mid.
"""

import json
import math
from pathlib import Path

SECTORS = {"a": "A", "b": "B", "c": "C", "mid": "Mid",
           "attacker side": "Attack Spawn",
           "defender side": "Defense Spawn"}
MAX_CALLOUT_DIST_CM = 2500.0


class MapZoneMap:
    def __init__(self, map_entry):
        self.display_name = map_entry.get("displayName") or "Map"
        self.x_mult = float(map_entry["xMultiplier"])
        self.y_mult = float(map_entry["yMultiplier"])
        self.x_add = float(map_entry["xScalarToAdd"])
        self.y_add = float(map_entry["yScalarToAdd"])
        self.callouts = []
        for raw in map_entry.get("callouts") or []:
            loc = raw.get("location") or {}
            if not isinstance(loc.get("x"), (int, float)):
                continue
            super_region = (raw.get("superRegionName") or "").strip()
            region = (raw.get("regionName") or "").strip()
            label = region if region.lower().startswith(
                super_region.lower() + " ") or \
                region.lower() == super_region.lower() \
                else f"{super_region} {region}".strip()
            self.callouts.append({
                "callout": label, "region_name": region,
                "super_region": super_region,
                "sector": SECTORS.get(super_region.lower(), "Other"),
                "x": float(loc["x"]), "y": float(loc["y"]),
                "z": float(loc["z"]) if isinstance(loc.get("z"), (int, float)) else None,
                "is_site": region.lower() == "site"})
        if not self.callouts:
            raise ValueError(f"{self.display_name} callouts missing")

    @classmethod
    def from_cache(cls, cache_path, map_name="Haven"):
        raw = json.loads(Path(cache_path).read_text(encoding="utf-8"))
        entries = raw.get("data", []) if isinstance(raw, dict) else raw
        for entry in entries or []:
            if (entry.get("displayName") or "").lower() == \
                    map_name.lower() and entry.get("callouts"):
                return cls(entry)
        raise ValueError(f"{map_name} missing from map cache")

    def project_uv(self, x, y):
        # Swapped axes, verified against bomb plants.
        return (y * self.x_mult + self.x_add,
                x * self.y_mult + self.y_add)

    def resolve(self, x, y):
        nearest = min(self.callouts,
                      key=lambda a: math.hypot(x - a["x"], y - a["y"]))
        dist = math.hypot(x - nearest["x"], y - nearest["y"])
        u, v = self.project_uv(x, y)
        return {"callout": nearest["callout"],
                "region_name": nearest["region_name"],
                "sector": nearest["sector"],
                "dist_cm": round(dist, 1),
                "out_of_callout_range": dist > MAX_CALLOUT_DIST_CM,
                "u": round(u, 5), "v": round(v, 5),
                "in_uv_bounds": 0.0 <= u <= 1.0 and 0.0 <= v <= 1.0}

    def public_callout_table(self):
        return [{"callout": a["callout"], "sector": a["sector"],
                 "is_site": a["is_site"],
                 "u": round(self.project_uv(a["x"], a["y"])[0], 5),
                 "v": round(self.project_uv(a["x"], a["y"])[1], 5)}
                for a in self.callouts]


class HavenZoneMap(MapZoneMap):
    """Backwards-compatible Haven alias."""

    @classmethod
    def from_cache(cls, cache_path, map_name="Haven"):
        return super().from_cache(cache_path, map_name)
