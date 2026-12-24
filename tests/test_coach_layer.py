"""Coach layer, zones and forecast tests. Synthetic geometry only;
threshold calibration against Haven percentiles is recorded in
reports/haven_calibration.json, not proven by these fixtures."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from classify import ESCAPE_ABILITIES, classify_coach_outcome  # noqa: E402
from forecast import build_punish_cue, forecast_distribution  # noqa: E402
from haven_zones import HavenZoneMap  # noqa: E402


def resolver(x, y):
    if x > 3000:
        return {"callout": "C Site", "sector": "C"}
    if x > 1200:
        return {"callout": "A Link", "sector": "A"}
    return {"callout": "A Long", "sector": "A"}


def _check_escape_names_are_observed_kebab_case():
    assert "shrouded-step" in ESCAPE_ABILITIES
    assert "shrouded step" not in ESCAPE_ABILITIES
    assert "dismiss" not in ESCAPE_ABILITIES


def _check_die_before_exiting_angle():
    r = classify_coach_outcome((0, 0), [(1.0, 100, 0)], resolver,
                               death_after_seconds=2.0)
    assert r["outcome"] == "die"


def _check_repeek_second_contact_near():
    r = classify_coach_outcome((0, 0), [(1.0, 50, 0)], resolver,
                               second_contact_after_seconds=3.0,
                               second_contact_pos=(200, 0))
    assert r["outcome"] == "re-peek"


def _check_fall_back_same_sector():
    r = classify_coach_outcome(
        (0, 0), [(1.0, 600, 0), (3.0, 900, 0)], resolver)
    assert r["outcome"] == "fall_back"


def _check_rotate_cross_sector():
    r = classify_coach_outcome(
        (0, 0), [(2.0, 1500, 0), (6.0, 3500, 0)], resolver)
    assert r["outcome"] == "rotate"
    assert r["next_sector"] == "C"


def _check_held_angle_repeek():
    r = classify_coach_outcome(
        (0, 0), [(1.0, 50, 0), (2.5, 80, 0), (4.0, 60, 0)], resolver)
    assert r["outcome"] == "hold"
    assert r["reason"] == "held_angle_4s"


def _check_unknown_no_samples():
    r = classify_coach_outcome((0, 0), [], resolver)
    assert r["outcome"] == "unknown"


def _check_escape_fallback_no_samples():
    r = classify_coach_outcome(
        (0, 0), [], resolver, escape_ability_after_seconds=0.8,
        escape_ability_name="tailwind")
    assert r["outcome"] == "fall_back"


def _check_round_end_clips_samples():
    r = classify_coach_outcome(
        (0, 0), [(5.0, 3500, 0)], resolver, round_end_after_seconds=1.0)
    assert r["outcome"] == "unknown"
    assert r["reason"] == "round_ended"


def _check_forecast_keeps_unknown_explicit():
    f = forecast_distribution({"fall_back": 8, "re-peek": 2},
                              unknown_count=3)
    assert f["known_rounds"] == 10
    assert f["unknown_rounds"] == 3
    assert f["total_rounds"] == 13
    assert f["top"]["label"] == "fall_back"
    assert 0 <= f["top"]["ci_low"] < f["top"]["ci_high"] <= 1


def _check_punish_cue_no_invented_timing():
    cue = build_punish_cue("fall_back", "A Link", "medium",
                           count=8, of_known=10)
    assert "8 of 10" in cue
    assert "+1.5s" not in cue and "within 2s" not in cue
    cue2 = build_punish_cue("fall_back", "A Link", "medium",
                            observed_median_s=2.4, count=8, of_known=10)
    assert "2.4s" in cue2


def _check_tied_outcomes_are_split():
    f = forecast_distribution({"die": 2, "fall_back": 2, "re-peek": 1})
    assert f["split"] and f["top"] is None
    cue = build_punish_cue(None, None, f["confidence_tier"], split=f["split"])
    assert "split" in cue and "under 5" not in cue
    assert not forecast_distribution({"die": 1, "fall_back": 2})["split"]


def _check_no_repeated_destination_names_no_place():
    for outcome in ("fall_back", "re-peek", "rotate", "hold"):
        cue = build_punish_cue(outcome, None, "medium", count=4, of_known=6)
        assert "4 of 6 known rounds; no destination repeated." in cue
        assert "toward" not in cue and "None" not in cue, cue
    die = build_punish_cue("die", "A Long", "medium", count=4, of_known=6)
    assert "A Long" not in die and "destination" not in die


def _check_haven_zones_real_transform():
    entry = {"displayName": "Haven", "xMultiplier": 7.5e-05,
             "yMultiplier": -7.5e-05, "xScalarToAdd": 1.09345,
             "yScalarToAdd": 0.642728,
             "callouts": [
                 {"superRegionName": "C", "regionName": "Garage",
                  "location": {"x": 0, "y": 0}},
                 {"superRegionName": "A", "regionName": "Site",
                  "location": {"x": 5000, "y": 5000}}]}
    zones = HavenZoneMap(entry)
    assert zones.resolve(10, 10)["sector"] == "C"
    assert zones.resolve(10, 10)["callout"] == "C Garage"
    u, v = zones.project_uv(0, 0)
    assert abs(u - 1.09345) < 1e-9 and abs(v - 0.642728) < 1e-9


def _check_callout_label_word_boundary():
    entry = {"displayName": "Haven", "xMultiplier": 7.5e-05,
             "yMultiplier": -7.5e-05, "xScalarToAdd": 1.09345,
             "yScalarToAdd": 0.642728,
             "callouts": [
                 {"superRegionName": "B", "regionName": "Back",
                  "location": {"x": 0, "y": 0}},
                 {"superRegionName": "C", "regionName": "Cubby",
                  "location": {"x": 5000, "y": 5000}}]}
    labels = [c["callout"] for c in HavenZoneMap(entry).callouts]
    assert labels == ["B Back", "C Cubby"], labels


class CoachLayer(unittest.TestCase):
    """unittest wrapper: discover runs all tests, no pytest needed."""

    def test_escape_names_are_observed_kebab_case(self):
        _check_escape_names_are_observed_kebab_case()

    def test_die_before_exiting_angle(self):
        _check_die_before_exiting_angle()

    def test_repeek_second_contact_near(self):
        _check_repeek_second_contact_near()

    def test_fall_back_same_sector(self):
        _check_fall_back_same_sector()

    def test_rotate_cross_sector(self):
        _check_rotate_cross_sector()

    def test_held_angle_repeek(self):
        _check_held_angle_repeek()

    def test_unknown_no_samples(self):
        _check_unknown_no_samples()

    def test_escape_fallback_no_samples(self):
        _check_escape_fallback_no_samples()

    def test_round_end_clips_samples(self):
        _check_round_end_clips_samples()

    def test_forecast_keeps_unknown_explicit(self):
        _check_forecast_keeps_unknown_explicit()

    def test_punish_cue_no_invented_timing(self):
        _check_punish_cue_no_invented_timing()

    def test_tied_outcomes_are_split(self):
        _check_tied_outcomes_are_split()

    def test_no_repeated_destination_names_no_place(self):
        _check_no_repeated_destination_names_no_place()

    def test_haven_zones_real_transform(self):
        _check_haven_zones_real_transform()

    def test_callout_label_word_boundary(self):
        _check_callout_label_word_boundary()


if __name__ == "__main__":
    unittest.main()
