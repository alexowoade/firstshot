#!/usr/bin/env python3
"""Pre-registered holdout test on later series. NOT YET RUN.

No results are recorded until this runs on the licensed GRID data.

Method, fixed on 24 December 2026 before any result was seen:
1. Within each circuit, the earliest 70% of selected series train and
   the rest test. The cut uses dates only, before outcomes are read.
   Series sharing the cut-off date all go to test. One global cut
   would mostly compare 2025 VCT with 2026 Game Changers.
2. Four forecasts learn from training rounds only: uniform, Haven
   baseline, circuit baseline, player-only. Each outcome gets
   (count + 0.5) / (known + 2.5), so none has zero probability.
3. Score known test outcomes by log loss, Brier score and top-choice
   accuracy. Unknown rates are reported separately.
4. The main comparison uses players with 5+ known training rounds.
   Its 90% interval resamples test series (2,000 draws, fixed seed).
5. Interval check: does each player's test count of their top outcome
   fall inside an 80% beta-binomial predictive interval?
6. Player forecasts keep the word "forecast" only if player-only beats
   the Haven baseline on log loss and the interval excludes zero.
   Under 30 scored rounds is "inconclusive"; anything else is
   "historical tendency".
Limit: label thresholds were chosen on all 412 contacts, so this
tests the forecast, not the labels. Output is aggregate only.

Usage:
    STL_DATA_DIR=../stl-hackathon-2026-grid-starter \
      python3 scripts/holdout_forecast.py
"""

import collections
import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sensitivity_haven import (SEED, classify_circuit,  # noqa: E402
                               collect_contacts, label_contacts, load,
                               matches_pack, parser, top_outcome)

KNOWN = ("die", "re-peek", "hold", "fall_back", "rotate")
ALPHA = 0.5
TRAIN_SHARE = 0.7
MIN_TRAIN = 5
MIN_SCORED = 30
DRAWS = 2000


def split_series(rows):
    """Series ids held out for testing, from dates alone."""
    by_circuit = collections.defaultdict(list)
    for r in rows:
        by_circuit[classify_circuit(r["event"])].append(
            (r["scheduled_start"][:10], r["series_id"]))
    test = set()
    for items in by_circuit.values():
        items.sort()
        cutoff = items[min(int(TRAIN_SHARE * len(items)), len(items) - 1)][0]
        test |= {sid for day, sid in items if day >= cutoff}
    return test


def probabilities(labels):
    counts = collections.Counter(x for x in labels if x != "unknown")
    n = sum(counts.values())
    return {o: (counts[o] + ALPHA) / (n + ALPHA * len(KNOWN)) for o in KNOWN}


def score(p, truth):
    best = max(p.values())
    tied = [o for o in KNOWN if math.isclose(p[o], best)]
    return {"log_loss": -math.log(p[truth]),
            "brier": sum((p[o] - (o == truth)) ** 2 for o in KNOWN),
            "top_choice": (truth in tied) / len(tied)}


def beta_binomial_pmf(m, a, b):
    def log_beta(x, y):
        return math.lgamma(x) + math.lgamma(y) - math.lgamma(x + y)
    return [math.exp(math.log(math.comb(m, k))
                     + log_beta(k + a, m - k + b) - log_beta(a, b))
            for k in range(m + 1)]


def predictive_interval(k, n, m, level=0.8):
    """Central interval for a future count, and its actual coverage."""
    pmf = beta_binomial_pmf(m, k + ALPHA, n - k + ALPHA * (len(KNOWN) - 1))
    tail, cum, lo, hi = (1 - level) / 2, 0.0, None, m
    for i, p in enumerate(pmf):
        cum += p
        if lo is None and cum > tail:
            lo = i
        if cum >= 1 - tail:
            hi = i
            break
    return lo, hi, sum(pmf[lo:hi + 1])


def difference_interval(rows, draws=DRAWS, seed=SEED):
    """90% interval of mean log-loss difference, by test series.

    rows: (series_id, player-only loss minus baseline loss).
    """
    by_series = collections.defaultdict(lambda: [0.0, 0])
    for sid, diff in rows:
        by_series[sid][0] += diff
        by_series[sid][1] += 1
    groups = list(by_series.values())
    rng = random.Random(seed)
    means = []
    for _ in range(draws):
        pick = rng.choices(groups, k=len(groups))
        means.append(sum(g[0] for g in pick) / sum(g[1] for g in pick))
    means.sort()
    return [round(means[int(q * (draws - 1))], 4) for q in (.05, .95)]


def verdict(scored, interval):
    if scored < MIN_SCORED or interval is None:
        return "inconclusive"
    return "forecast" if interval[1] < 0 else "historical tendency"


def evaluate(contacts, labels, test_ids):
    train, test = [], []
    for c, label in zip(contacts, labels):
        (test if c["series_id"] in test_ids else train).append((c, label))
    by_player = collections.defaultdict(list)
    by_circuit = collections.defaultdict(list)
    for c, label in train:
        by_circuit[c["circuit"]].append(label)
        if label != "unknown":
            by_player[c["player_id"]].append(label)
    haven = probabilities([label for _c, label in train])
    circuits = {k: probabilities(v) for k, v in by_circuit.items()}
    players = {k: v for k, v in by_player.items() if len(v) >= MIN_TRAIN}

    scores = {"all_test": collections.defaultdict(list),
              "eligible_players": collections.defaultdict(list)}
    diffs, future = [], collections.defaultdict(list)
    for c, label in test:
        if label == "unknown":
            continue
        models = {"uniform": probabilities([]), "haven": haven,
                  "circuit": circuits.get(c["circuit"], haven)}
        for name, p in models.items():
            scores["all_test"][name].append(score(p, label))
        if c["player_id"] in players:
            models["player_only"] = probabilities(players[c["player_id"]])
            result = {name: score(p, label) for name, p in models.items()}
            for name, s in result.items():
                scores["eligible_players"][name].append(s)
            diffs.append((c["series_id"], result["player_only"]["log_loss"]
                          - result["haven"]["log_loss"]))
            future[c["player_id"]].append(label)

    checked = inside = 0
    expected = 0.0
    for player, seen in future.items():
        top = top_outcome(players[player])
        if top == "split":
            continue
        lo, hi, mass = predictive_interval(
            players[player].count(top), len(players[player]), len(seen))
        checked += 1
        inside += lo <= seen.count(top) <= hi
        expected += mass
    interval = difference_interval(diffs) if diffs else None

    def unknown_rate(part):
        return round(sum(x == "unknown" for _c, x in part)
                     / len(part), 3) if part else None
    return {
        "train_contacts": len(train), "test_contacts": len(test),
        "train_unknown_rate": unknown_rate(train),
        "test_unknown_rate": unknown_rate(test),
        "scores": {cohort: {name: {"n": len(v), **{
            k: round(sum(s[k] for s in v) / len(v), 4) for k in v[0]}}
            for name, v in models.items()} for cohort, models in scores.items()},
        "player_minus_haven_log_loss_90pct": interval,
        "intervals": {"players": checked, "inside": inside,
                      "expected_inside": round(expected, 2)},
        "verdict": verdict(len(diffs), interval)}


def main(argv=None):
    args = parser("Haven forecast holdout",
                  "reports/holdout_forecast.json").parse_args(argv)
    loaded = load(args)
    if loaded is None:
        return 1
    rows, zones = loaded
    test_ids = split_series(rows)  # fixed before outcomes are read
    contacts = collect_contacts(rows, args.data_dir, args.workers)
    if not matches_pack(contacts, zones.resolve, args.pack):
        return 2
    report = evaluate(contacts, label_contacts(contacts, zones.resolve),
                      test_ids)
    report.update(train_series=len(rows) - len(test_ids),
                  test_series=len(test_ids), seed=SEED, draws=DRAWS)
    args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Holdout report: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
