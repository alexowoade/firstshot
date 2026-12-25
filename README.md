# First Shot

Category 1 (VALORANT / Game Changers) entry for Cloud9 x JetBrains:
Sky's The Limit Hackathon 2026, by Alex Owoade (solo).

## See it

**Live demo: <https://alexowoade.github.io/firstshot/>**

![First Shot showing how to punish StarBound on Haven: the cue, the contact map, and Reposition in 12 of 17 known rounds with 1 unknown](docs/screenshots/flat.png)

The one-page brief a coach prints:

<img src="docs/screenshots/brief.png" width="480" alt="Printed anti-Operator brief for StarBound with the punish cue, outcome counts, map and honest limits">

<!-- TODO before submission: add the video link here. Check the length limit in the official rules. -->

Run it locally, no install needed:

```bash
python3 -m http.server 4174 --directory web
# open http://localhost:4174
```

## The one moment

The enemy Operator makes first contact. What does that player do next,
and how can Cloud9 punish it?

First Shot replays that single moment on the round clock, from four
seconds before the Operator's first contact to the next movement
decision, then counts what usually happens next for that opponent on
that map: re-peek, hold, reposition, rotate, die, or unknown. Every count
shows its denominator. The output a coach keeps is a one-page
anti-Operator brief.

Two maps, same one question: Haven and Ascent. The map switch changes
the dataset, canvas, anchors and brief; nothing else widens. Inside
each map, the View selector also groups the same moment by the
Operator player's agent (agents with at least 10 contacts), so a coach
can compare, for example, Jett on Ascent (240 contacts) with Neon on
Haven (100 contacts; Neon has only 3 Ascent contacts, so no Ascent
Neon profile is shown). Agent profiles group many players and both
circuits; they show agent tendency, not one opponent.

## Honest event definition (data gate, 24 December 2026)

The official GRID starter feed was probed on 24 December 2026.
It has no weapon-fired event, so a missed Operator shot is
invisible in the data, and this tool says **first Operator
contact** (first Operator damage or kill), not first shot. The name
stays First Shot; the claim stays exact. See `docs/DATA_GATE.md`.

## Data licence rules

Match data comes from the official hackathon starter repository
(`cloud9esports/stl-hackathon-2026-grid-starter`), licensed only for
building this hackathon project during the hackathon.

- Never commit GRID data files, decompressed copies, extracts,
  databases or caches to this project repository, public or private.
- Clone the data repository next to this project, not inside it, and
  point `STL_DATA_DIR` at it.
- Code, charts, screenshots and aggregate results may be committed.
- No commercial use, no redistribution, no use after the hackathon.

The `.gitignore` in this project blocks the licensed file types as a
second line of defence. Check before every push:

```bash
git ls-files | grep -Ei '\.(zst|jsonl|parquet|sqlite|duckdb)$|stl-hackathon-2026-grid-starter'
# should print nothing
```

## Status

Started 24 December 2026. Data gate PASS for a Haven-first build:
80-series balanced scan found 640 first Operator contacts, 627
verifiable within 10 s. Haven extraction over 131 series found 412
contacts, 391 lethal, 355 defender-side. Coach layer (die, re-peek,
hold, reposition, rotate, unknown), map zones and historical tendency
counts with unknown kept explicit are in `src/`. Haven baseline: reposition 196,
re-peek 25, hold 41, die 46, rotate 41, unknown 63 of 412.

Ascent added 25 December 2026 with the same recipe and thresholds:
all 32 VCT Ascent series in the corpus, an evenly spaced 80-series
Game Changers set, and every Cloud9 Ascent series, 113 series and
113 Ascent games scanned, 481 contacts (VCT 163, Game Changers 318),
447 lethal, 390 defender-side. Ascent baseline: reposition 234,
re-peek 33, hold 56, die 51, rotate 62, unknown 45 of 481. Top
contact anchors: B Main 76, A Rafters 66, B Site 55, Mid Market 45.
Agent profiles with at least 10 contacts: Haven Jett 120, Neon 100,
Yoru 59, Chamber 54, Omen 28, Sova 16, Waylay 15; Ascent Jett 240,
Yoru 88, Chamber 78, Waylay 28, Vyse 12. Outcome thresholds were
calibrated on Haven and applied unchanged to Ascent; Ascent
sensitivity has not been run, and the validation below is Haven only.

Single-screen UI in `web/` with a Haven/Ascent map switch, Calibrated
Canvas (with cast direction), tilted tactical plane toggle and
printable one-page brief. See `docs/DATA_GATE.md`.
Planned submission 11 January 2027, then freeze. Deadline
12 January 2027, 20:00 WAT.

## Corrected probe

```bash
STL_DATA_DIR=../stl-hackathon-2026-grid-starter \
  python3 scripts/probe_first_shot.py --limit 20
```

The probe streams series files, counts first Operator contacts
from explicit weapon fields only, ranks maps by contact volume
across VCT and Game Changers, audits the ability supplement join,
reports snapshot and supplement cadence separately, and checks
bomb-plant calibration against valorant-api.com transforms.
Output is aggregate counts only. See `docs/DATA_GATE.md`.

## Rebuild and test

```bash
# 1. The probe above also saves the public map data the pack needs.
# 2. Rebuild the public aggregate packs (Haven, then Ascent):
STL_DATA_DIR=../stl-hackathon-2026-grid-starter \
  python3 scripts/build_haven_pack.py
STL_DATA_DIR=../stl-hackathon-2026-grid-starter \
  python3 scripts/build_haven_pack.py --map Ascent
# 3. Run the tests. The print test needs Chrome or Chromium.
python3 -m unittest discover -s tests
```

## Validation results

Both methods and pass rules were fixed in code before any result was
seen, then run on the full 131-series Haven selection (412 contacts).

| Question | Verdict | Result |
|---|---|---|
| Do the labels hold at 350, 450 and 600 cm? | **Robust** | Reposition is the top outcome at all three. 12 and 31 of 412 labels change against the shipped 450 cm. |
| Does a player's own history predict later series better than the Haven baseline? | **Inconclusive** | Only 5 test rounds came from players with enough history, and the rule needs 30. On those 5, player history did worse: log loss 1.44 against 1.19. |
| Does the Haven baseline beat a uniform guess on later series? | Yes, on this split | Log loss 1.32 against 1.61 over 117 known test rounds. Its top choice was right 54% of the time, against 20% for a uniform guess. |

Lower log loss is better. What this means for a coach:

- Player profiles show **historical tendency**: what a player did in past
  rounds. They are not shown to predict that player's next round.
- The baseline always names one outcome, Reposition. It is a useful
  starting point, not a read on one opponent.
- The 450 cm threshold was chosen using all 412 contacts, so the holdout
  tests the predictions, not the labels.

Holdout report: `reports/holdout.json`, from
`scripts/holdout_forecast.py`. The sensitivity figures come from a run of
`scripts/sensitivity_haven.py`; report in reports/sensitivity.json.

## JetBrains tooling

WebStorm is the IDE for this project. The genuine WebStorm session,
any Junie Lite work, tests run there, and corrections are recorded
honestly in `AI_SHOWCASE.md` as they happen. Nothing is claimed
before it happens.

## Credits and legal

- Map image, map transforms and callout positions come from
  [valorant-api.com](https://valorant-api.com), an unofficial
  community API.
- Match data comes from GRID through the official hackathon starter
  repository, under the licence rules above.
- The MIT licence in `LICENSE` covers this project's own code. It does
  not cover Riot Games assets such as `web/public/haven.png`, or GRID
  data.

First Shot was created under Riot Games' "Legal Jibber Jabber" policy
using assets owned by Riot Games. Riot Games does not endorse or
sponsor this project.
