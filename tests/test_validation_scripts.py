"""Validation-script tests on synthetic contacts. No GRID data, and
nothing here is a result about Haven."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import holdout_forecast as holdout  # noqa: E402
import sensitivity_haven as sensitivity  # noqa: E402


def resolver(x, y):
    return {"callout": "A Long", "sector": "A"}


def contact(series, player, metres, circuit="VCT"):
    """A player who moves the given distance and is seen until 5 s."""
    cm = metres * 100
    return {"series_id": series, "player_id": player, "circuit": circuit,
            "pos": (0, 0), "samples": [(1.0, cm, 0), (5.0, cm, 0)],
            "timing": {}}


class Sensitivity(unittest.TestCase):
    def test_threshold_moves_label_and_is_restored(self):
        contacts = [contact("s1", "p1", 5)]  # 500 cm
        knobs = sensitivity.KNOBS["joint"]
        for cm, expected in ((350, "fall_back"), (450, "fall_back"),
                             (600, "hold")):
            self.assertEqual(sensitivity.label_contacts(
                contacts, resolver, knobs, cm), [expected])
        self.assertEqual(sensitivity.classify.FALLBACK_MIN_CM, 450)
        self.assertEqual(sensitivity.classify.REPEEK_RADIUS_CM, 450)

    def test_analysis_counts_changes(self):
        contacts = [contact(f"s{i}", "p1", m)
                    for i, m in enumerate((1, 1, 5, 9, 9, 9))]
        report = sensitivity.analyse(contacts, resolver)
        self.assertEqual(report["table"]["joint_450"]["labels_changed"], 0)
        self.assertEqual(report["table"]["joint_600"]["labels_changed"], 1)
        self.assertEqual(report["table"]["joint_600"]["top_outcome"], "split")
        self.assertEqual(report["table"]["joint_600"]["players_top_changed"], 1)
        self.assertEqual(report["verdict"], "threshold-sensitive")


class Holdout(unittest.TestCase):
    def test_split_is_later_within_circuit_and_keeps_dates_together(self):
        rows = [{"series_id": f"v{i}", "event": "VCT Americas",
                 "scheduled_start": f"2025-01-{min(i, 7) + 1:02d}T10:00"}
                for i in range(10)]
        self.assertEqual(holdout.split_series(rows), {"v7", "v8", "v9"})
        rows[6]["scheduled_start"] = rows[7]["scheduled_start"]
        self.assertEqual(holdout.split_series(rows),
                         {"v6", "v7", "v8", "v9"})

    def test_probabilities_keep_unseen_outcomes(self):
        p = holdout.probabilities(["fall_back"] * 5 + ["unknown"])
        self.assertAlmostEqual(sum(p.values()), 1)
        self.assertAlmostEqual(p["fall_back"], 5.5 / 7.5)
        self.assertGreater(p["die"], 0)

    def test_predictive_interval_covers_stated_level(self):
        self.assertAlmostEqual(sum(holdout.beta_binomial_pmf(9, 2.5, 4)), 1)
        for m in range(1, 12):
            lo, hi, mass = holdout.predictive_interval(6, 10, m)
            self.assertTrue(0 <= lo <= hi <= m and mass >= 0.8 - 1e-9)

    def test_verdict_rule(self):
        self.assertEqual(holdout.verdict(29, [-2, -1]), "inconclusive")
        self.assertEqual(holdout.verdict(30, [-2, -1]), "forecast")
        self.assertEqual(holdout.verdict(30, [-2, 1]), "historical tendency")

    def test_player_forecast_wins_when_players_differ(self):
        contacts, labels = [], []
        for player, label in (("p1", "hold"), ("p2", "rotate")):
            for i in range(40):
                contacts.append(contact(f"s{i}", player, 1))
                labels.append(label)
        report = holdout.evaluate(contacts, labels,
                                  {f"s{i}" for i in range(20, 40)})
        self.assertEqual(report["train_contacts"], 40)
        self.assertEqual(report["scores"]["eligible_players"]
                         ["player_only"]["n"], 40)
        self.assertEqual(report["verdict"], "forecast")


class PublishedHoldout(unittest.TestCase):
    def test_report_follows_its_own_rules(self):
        root = Path(__file__).resolve().parents[1]
        report = json.loads((root / "reports" / "holdout.json").read_text())
        pack = json.loads((root / "web" / "public" / "haven_pack.json")
                          .read_text(encoding="utf-8"))
        self.assertEqual(report["train_contacts"] + report["test_contacts"],
                         pack["contacts"])
        self.assertEqual(report["train_series"] + report["test_series"],
                         pack["series_scanned"])
        scored = report["scores"]["eligible_players"]["player_only"]["n"]
        self.assertEqual(report["verdict"], holdout.verdict(
            scored, report["player_minus_haven_log_loss_90pct"]))


class MissingData(unittest.TestCase):
    def test_no_data_means_no_results(self):
        for module in (sensitivity, holdout):
            with tempfile.TemporaryDirectory() as tmp, \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                out = Path(tmp) / "report.json"
                self.assertEqual(module.main(
                    ["--data-dir", tmp, "--out", str(out)]), 1)
                self.assertFalse(out.exists())
                self.assertIn("no results were written", err.getvalue())


if __name__ == "__main__":
    unittest.main()
