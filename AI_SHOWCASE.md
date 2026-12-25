# AI workflow record: First Shot

Honest record for the Best AI-Powered Workflow Story bonus and the
tooling explanation. Entries are added only after the work happens.

- 24 December 2026: project started. Data licence and Category 1
  requirements checked against the official Devpost submission
  specifics and the official GRID starter repository README before
  building. Scaffold, licence guard, data-gate probe and
  classification tests prepared with Muse.
- 24 December 2026: corrected probe, balanced 80-series map scan
  (640 contacts), three checked patches (post-contact sample rule,
  round-end clipping, lethal flag), 131-series Haven extraction
  (412 contacts) and coach layer with zones and forecast, prepared
  with Muse. Pasted blueprints were checked against real data
  before adoption; wrong ability strings and invented punish-cue
  timing were rejected.
- 24 December 2026: v2 audit fixes (paired-kill elif, death
  clipping, unittest 21/21, player_id grouping), Haven pack on
  single engine, Calibrated Haven Canvas with aim rays and
  tilted tactical plane, prepared with Muse.

## 24 December 2026 WebStorm + Junie Lite session
Opened ~/firstshot in WebStorm. Junie Lite task: VOD-scrubber
keyboard shortcuts in web/app.js (Space, R, T, Left/Right),
ignored in select/input/textarea. Result: 9-line addition,
reviewed in session. Tests: python3 -m unittest discover -s tests -v
Ran 22 tests OK. Shortcuts proven live in browser.

## Opus review passes 24 December 2026
JetBrains Claude Opus review found punish-cue count mismatch, small-sample timings, invented animation timing, split ties, Hold/Reposition labels, print breakage. Fixes applied and checked in browser; tests 22/22. Design passes v18-v20.

## 24 December 2026 pre-GitHub session with Claude Opus
Run as a Claude agent session from WebStorm. Alex set the task list;
Claude edited the files and ran the checks below. No Junie work here.

- Caught a bad earlier fix: seven player cues said "take space toward
  no repeated destination" with "3 of 3 rounds" as evidence. They now
  name no place and give the outcome count, such as 4 of 6 known rounds.
  Only those seven cue strings in the public pack were regenerated,
  from aggregates already in it. The pack was not rebuilt from GRID data.
- Caught overlapping rings in the tilted view. Each branch now has its
  own ring, and the legend matches the outcome colours in both views.
- Put the cue first in the app and the printed brief, made Print the
  one primary button, and showed observed death and second-contact times.
- Added 14 tests (36 in total): split and no-destination cues, public
  pack limits, one-page printing, and the validation scripts. The print
  test was checked against the broken v20 stylesheet and failed there
  with 6 pages, as it should.
- Wrote `scripts/sensitivity_haven.py` and `scripts/holdout_forecast.py`
  with the method and pass rule fixed in advance. Both were exercised on
  made-up data only. Neither has run on GRID data, so there are no
  results to claim.

## 24 December 2026 redesign and validation with Claude Opus
- Claude rendered three first-screen designs from the real pack. Alex
  chose the broadcast layout: cue banner, map left, verdict right. A
  timeline-first design was ranked last because only 1 of 31 players has
  a branch with three or more rounds, so it would be empty for the rest.
- Both validation scripts were then run on the GRID data, away from this
  PC. Alex supplied the results. Claude checked `reports/holdout.json`
  against the pack and the pass rule before writing it up. The
  sensitivity figures are recorded as Alex reported them, because that
  report file was not available to check.
- Labels came out robust. The player holdout was inconclusive: 5 usable
  test rounds against a minimum of 30, and player history did worse than
  the baseline on those 5. The pass rule was not changed. The app and
  README now say "historical tendency", not "forecast" or "likely".
- The new wording pushed the baseline brief onto a second page. The print
  test caught it, the print spacing was tightened, and all 114
  combinations of view and contact spot were measured to fit on one page
  (Letter and A4). 37 tests pass.

## 25 December 2026 Ascent second map and agent slice with Muse
Alex approved both expansions on 25 December 2026, narrow-deep kept:
same one Operator first-contact question, no new tabs. Muse (not
Junie, no JetBrains credits used) generalized the pack builder, zone
resolver and series selection by map, built the Ascent aggregate pack
(113 series, 481 contacts, VCT 163 / Game Changers 318, 447 lethal,
unknown 45), added the Haven/Ascent map switch and agent profiles
(agents with at least 10 contacts on each map) to the View selector,
and updated tests to cover both packs. Corrections and limits kept
honest: thresholds were calibrated on Haven and applied unchanged to
Ascent, Ascent sensitivity has not been run, validation remains
Haven only, and agent profiles group many players and both circuits.
Nothing was committed, pushed or deployed in this session; Alex
checks the result on his PC first.
