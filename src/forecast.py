"""Honest outcome forecast: counts first, interval second.

Dirichlet-Multinomial with a weak prior, reported as a Beta
credible interval per label. Unknown rounds stay explicit in the
denominator and are never folded into known outcomes. Punish cues
cite observed counts and, only when supplied, observed timing from
the matching rounds. No invented timing windows.
"""

import math

PRIOR_ALPHA = 0.5
CREDIBLE_LEVEL = 0.80


def _betacf(a, b, x):
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) >= 1e-30 else 1e-30)
    h = d
    for m in range(1, 201):
        m2 = 2 * m
        for aa in (m * (b - m) * x / ((qam + m2) * (a + m2)),
                   -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))):
            d = 1.0 + aa * d
            d = 1.0 / (d if abs(d) >= 1e-30 else 1e-30)
            c = 1.0 + aa / c
            c = c if abs(c) >= 1e-30 else 1e-30
            h *= d * c
        if abs(d * c - 1.0) < 3e-12:
            break
    return h


def beta_cdf(x, a, b):
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                  + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def beta_ppf(p, a, b):
    lo, hi = 0.0, 1.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if beta_cdf(mid, a, b) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def confidence_tier(known_n, top_low):
    if known_n < 5:
        return "low"
    if known_n >= 12 and top_low >= 0.45:
        return "high"
    return "medium"


def forecast_distribution(counts, unknown_count=0,
                          alpha=PRIOR_ALPHA,
                          credible_level=CREDIBLE_LEVEL):
    clean = {k: int(v) for k, v in counts.items() if int(v) > 0}
    known_n = sum(clean.values())
    total_n = known_n + int(unknown_count)
    k_cats = 5  # die, re-peek, hold, fall_back, rotate
    tail = (1.0 - credible_level) / 2.0
    items = []
    for label, k in sorted(clean.items(), key=lambda kv: (-kv[1], kv[0])):
        a = k + alpha
        b = (known_n - k) + (k_cats - 1) * alpha
        lo = beta_ppf(tail, a, b)
        hi = beta_ppf(1.0 - tail, a, b)
        items.append({"label": label, "count": k, "of_known": known_n,
                      "of_total": total_n,
                      "mean_prob": round(a / (a + b), 3),
                      "ci_low": round(lo, 3), "ci_high": round(hi, 3),
                      "range_pct": f"{round(lo * 100)}%-{round(hi * 100)}%"})
    top = items[0] if items and (len(items)==1 or items[0]["count"]>items[1]["count"]) else None
    return {"known_rounds": known_n, "unknown_rounds": int(unknown_count),
            "total_rounds": total_n, "credible_level": credible_level,
            "confidence_tier": confidence_tier(
                known_n, top["ci_low"] if top else 0.0),
            "top": top, "split": bool(items and top is None), "items": items}


def build_punish_cue(dominant_outcome, top_next_callout, tier,
                     observed_median_s=None, count=None, of_known=None, split=False):
    """Cue tied to observed counts; timing only when observed."""
    if split:
        return ("Outcomes are split; no confident anti-Op prep. "
                "Confirm on VOD before committing.")
    if tier == "low" or not dominant_outcome:
        return ("Small sample (under 5 known rounds). Confirm on VOD "
                "before committing a dedicated anti-Op prep.")
    # With a destination, count/of_known are rounds reaching it out of
    # rounds with that outcome. Without one, they are rounds with that
    # outcome out of all known rounds.
    target = top_next_callout if dominant_outcome != "die" else None
    toward = f" toward {target}" if target else ""
    on = f" on {target}" if target else ""
    evidence = ""
    if count is not None and of_known:
        if target:
            evidence = (f" Seen in {count} of {of_known} rounds "
                        "with that outcome.")
        else:
            evidence = f" That outcome was {count} of {of_known} known rounds"
            evidence += "." if dominant_outcome == "die" \
                else "; no destination repeated."
    timing = ""
    if observed_median_s is not None:
        timing = (f" Median observed timing {observed_median_s:.1f}s "
                  "after first contact.")
    cues = {
        "fall_back": ("Bait first contact with a jump-spot or info utility"
                      + (f", then take space{toward}" if target else "")
                      + " instead of dry-swinging the opening angle."),
        "re-peek": (f"Do not walk single-file after first contact; pair "
                    f"a counter-flash or double-swing{on} to "
                    "punish the re-peek."),
        "rotate": (f"Expect an early lane abandonment{toward}; "
                   "hold fast space on the vacated site or pinch the "
                   "rotate choke."),
        "die": ("This player often dies on the opening line; keep "
                "a trade partner tight behind the entry."),
        "hold": (f"Expect a hold{on or ' near the contact angle'}; clear it with utility "
                 "before committing the entry."),
    }
    return cues.get(dominant_outcome,
                    "Outcomes are split; verify exact timing on VOD.") \
        + evidence + timing
