# First Shot data gate

Checked 24 December 2026 against the official Devpost submission
specifics, the official GRID starter repository, and two real series
feeds streamed locally: Cloud9 vs NRG (VCT Americas Stage 2 2025,
series 2843069) and HIMMERS vs Cloud9 GC (Game Changers NA Split 2
2026, series 2972936). Only aggregate counts are recorded here.

## Gate 1: lawful access — PASS

- Official starter repository `cloud9esports/stl-hackathon-2026-grid-starter`
  is public: 857 VALORANT series, 2,081 games, VCT Americas, Masters
  and Game Changers, with an ability-cast supplement for 856 series.
- Licence: hackathon use only, during the hackathon. Never commit
  data files or extracts to the project repo, public or private.
  Code, charts, screenshots and aggregate results may be committed.
- Alex is registered solo for the hackathon, so use is covered.
- Data stays outside `firstshot/`, referenced by `STL_DATA_DIR`.

## Gate 2: Operator event definition — PASS, with exact wording

- There is **no weapon-fired event** in either feed. A missed
  Operator shot is invisible. The honest event is **first Operator
  contact**: first Operator damage or kill by a player in a round.
- Damage weapon is explicit:
  `actor.stateDelta.game.damageDealtSources[].source.name`.
- Kill weapon is explicit:
  `actor.stateDelta.game.weaponKills` keys.
- Operator holders are explicit in full-state inventory items.
- Counts: VCT series 61 rounds, 11 Operator-holder rounds at freeze
  end, 4 first contacts. GC series 62 rounds, 18 holder rounds,
  7 first contacts. Operator play is rare, so Map #1 needs volume
  across many series, not one showcase match.
- Valid games by map in the full corpus: Haven 396, Lotus 330,
  Split 221, Ascent 184, Pearl 174. Haven and Lotus lead on volume;
  Operator-contact volume per map still needs the wider scan.

## Gate 3: movement observability — PASS, event-driven

- Every event's partial `seriesState` carries all 10 players with
  positions. Median snapshot gap about 0.55 s in both series,
  p90 about 4.5-4.9 s (buy phase and quiet moments).
- This is not 5 Hz movement truth. Replay must show verified ticks
  with dashed connectors, not fake smooth paths.
- The ability supplement is the 5 Hz source (1 Hz in VCT Americas
  2025), but only around ability casts: caster position, aim and
  velocity, joined on `grid_event_id`. GC series supplement quality:
  2,141 ok, 10 gap_exceeded.
- Next-move classification from snapshots works on the 11 contacts
  found: stayed 4, moved_short 5, moved_far 1, death 1. Thresholds
  are v0 and need map-zone calibration before coach labels
  (re-peek / fallback / rotate) replace movement classes.

## Gate 4: minimap calibration — PASS on two series

- valorant-api.com map transforms and callouts exist in the expected
  shape. Swapped projection `u = y*xMultiplier + xScalarToAdd`,
  `v = x*yMultiplier + yScalarToAdd` put 85/85 bomb plants inside
  [0,1] across Haven, Corrode, Lotus, Abyss and Ascent. Direct
  projection failed on Haven and Ascent (0 in range).
- Median plant distance to nearest Site callout: 1.7 m Haven,
  5.3-9.4 m Lotus, 8.7 m Corrode, 9.0 m Abyss, 10.9 m Ascent.
  GRID coordinates and callout coordinates share a frame.

## Pasted probe script check, 24 December 2026

Useful parts: map ranking by Operator-contact volume, supplement
join audit, rolled-back map filtering, calibration check, aggregate
only report.

Must fix before use:

1. Its weapon detection misses the real damage field
   (`damageDealtSources[].source.name`), so damage contacts fall
   back to inventory: any damage by an Operator holder, even pistol
   or ability damage, would count as an Operator contact. Kill
   detection via `weaponKills` is correct.
2. Setup clones all `val` plus supplements (about 1.4 GB) and
   assumes `~/hackathon/first-shot`; our project is `firstshot/`
   and Alex's PC data and disk are limited. Scan in the Muse VM
   first, download only chosen series.
3. It needs Python 3.14 or pip `zstandard`; our tools stream via
   the `zstd` command with no install.
4. Peak RAM under 150 MB is unproven: it keeps every position dt,
   plant, freeze point and contact across all series in lists.
5. Its cadence measures event-snapshot gaps, not the supplement
   1 Hz / 5 Hz movement sample rate. Label them separately.
6. Ability-window counting misses casts before T0, because the
   contact record does not exist yet when they stream past.
7. `--dump-schema` prints raw event samples. Do not paste that
   output into chat, docs or the repo.
8. Report aggregates are fine to keep under the licence; raw data,
   extracts and caches are not.

Alex chose the corrected build on 24 December 2026.
`scripts/probe_first_shot.py` merges the pasted audit scope with
the verified explicit detection above, bounded-memory histograms,
no pip install (stdlib zstd, zstandard, or zstd CLI), separate
snapshot and supplement cadence, pre-contact cast counting, and
no raw schema dump.

Smoke validation on the two probed series matched the extractor:
11 first contacts, 29 holder rounds, supplement 4,168 matched of
4,550 rows with the remaining 382 in_grid=false, observability
11/11 verifiable within 10 s, median 7 position samples in 10 s.
One bug was found and fixed during validation: ability events
carry no round segments in partial state, so their IDs and
snapshots must be collected before the round check, reusing the
last known round.

Balanced map scan: 40 VCT + 40 Game Changers series, evenly
spaced by date. Note the corpus VCT coverage is 2025 Americas
plus Masters Toronto (130 series), while Game Changers runs into
2026 (727 series), so VCT evidence is older and mostly 1 Hz
supplement cadence.

## Map scan results, 24 December 2026

80 series scanned, 20 rolled-back games dropped, 640 first
Operator contacts. Observability: position at T0 for 640/640,
post-contact position within 4 s for 550, within 10 s for 627,
verifiable outcome for 627 (98%), immediate round end 25,
median 6 position samples in the 10 s window. Supplement:
146,910 rows, 134,781 matched to GRID ability events, 11,170
in_grid=false; frame intervals cluster near 200 ms (5 Hz,
88,313 rows) and near 1 s (52,711 rows, VCT Americas 2025).
Calibration holds at scale: bomb plants inside [0,1] UV on
every map, freeze-time positions 100% inside map bounds.

| Map | Games | Holder rounds | Contacts | VCT | GC | Players >=8 |
|---|---:|---:|---:|---:|---:|---:|
| Haven | 34 | 214 | 124 | 27 | 97 | 2 |
| Ascent | 20 | 145 | 85 | 36 | 49 | 1 |
| Pearl | 20 | 152 | 82 | 51 | 31 | 1 |
| Lotus | 29 | 139 | 78 | 34 | 44 | 1 |
| Icebox | 17 | 116 | 67 | 57 | 10 | 2 |
| Split | 19 | 118 | 57 | 24 | 33 | 1 |

Map #1 recommendation: **Haven**. Most contacts (124), most
games, two players with at least 8 contacts (StarBound 12,
JAWGEMO 8), best plant calibration (median 2.9 m to a Site
callout), both circuits present. Honest weakness: Haven
evidence is Game Changers heavy (97 of 124); Ascent is the
balanced Map #2 candidate (36 VCT, 49 GC, 85 contacts), and
Pearl carries the strongest Cloud9 name (OXY, 10 contacts).

Next-move classes on Haven: moved_short 53, moved_far 40,
death 15, stayed 10, unknown 6. Stayed is rare inside an 8 s
window, so coach labels need a shorter decision window and
map-zone calibration before re-peek, fallback and rotate
replace movement classes. Average ability casts around Haven
contacts: 1.6 in the 4 s before, 1.34 in the 4 s after.

Gate verdict: PASS for a Haven-first build. Event, positions,
calibration, supplement join and contact volume are all proven
with denominators. Remaining before wide build: genuine
WebStorm session on Alex's PC, coach-label calibration, and a
licence-safe demo slice (aggregates only in public).

## V1 review patches, adopted 24 December 2026

A pasted v1 review was checked against the real files; Alex
adopted three patches plus a Haven-targeted extraction:

1. Classifier requires a post-contact sample (t > 0) before any
   movement class; t=0 alone is unknown, not stayed. The
   80-series scan already passed only post-contact samples, so
   its classes stand.
2. Round end clips observation: samples after round end are not
   collected and classification stops at round end.
3. `lethal` flag on first contact: paired Operator kill within
   0.5 s splits opening pick from non-lethal tag. Smoke check:
   10 of 11 contacts lethal in the two probed series.

Context fields verified in feed and now recorded per contact:
side (attacker/defender), agent (`character.name`), money,
loadout value, armor, and ability casts before/after with
ally/enemy allegiance and supplement ability names. Partial
state drops some fields, so last known values are kept.

Haven corpus ceiling counted: 396 valid Haven games, only 47
VCT and 349 Game Changers; Cloud9/GC Haven games total 12.
Haven extraction therefore takes all 47 VCT Haven series, an
evenly spaced 80-series Game Changers Haven set, and every
Cloud9/GC Haven series: 131 series selected. Results below.

## Haven extraction results, 24 December 2026

131 of 131 selected series scanned, 131 Haven games, 2,678
rounds, 795 Operator-holder rounds, 412 first Operator contacts:
VCT 112, Game Changers 300. Aggregate report:
`reports/haven_aggregates.json`. No raw rows written.

- Lethal first contact: 391 of 412 (95%). VCT 104 of 112,
  Game Changers 287 of 300. Non-lethal tag is rare, so the
  product moment is an opening pick, then the next decision.
- Side: defender 355, attacker 57. Haven Operator first contact
  is overwhelmingly a defensive angle.
- Movement classes: moved_short 153, moved_far 126, death 62,
  unknown 41, stayed 30.
- Verifiable outcome within 10 s: 384 of 412 (93%). Median
  position samples in 10 s: 6. Immediate round end: 18.
  Second Operator contact within 6 s: 25.
- Agents: jett 120, neon 100, yoru 59, chamber 54, omen 28.
  Escape vocabulary observed in supplement strings: tailwind,
  rendezvous, gatecrash, shrouded-step, updraft, high-gear,
  light-speed, refract. No dismiss.
- Armor at contact: heavy 281, light 105, none 26. Loadout
  value: over 6500 in 258 contacts, 4700 to 6500 in 154, none
  below 4700. Economy bands are therefore armor-first: Full
  (heavy), Light, Glass (no armor), loadout as secondary.
- Players with at least 8 contacts: 9, grouped by player_id
  (StarBound Wadada/Wadadaa merged). Top: StarBound 18,
  DGZ (LOUD) 16, JAWGEMO (G2) 15, Ayumiii 13, dods 13.
  Cloud9 OXY 7, Cloud9 GC marceline 6.
- Utility around contact, casts in 4 s windows: before, ally
  327 and enemy 407; after, ally 360 and enemy 294. Top before:
  enemy dark-cover 65, ally dark-cover 42, enemy recon-bolt 38.
  Top after: ally dark-cover 43, enemy dark-cover 42, ally
  cloudburst 32, ally rendezvous 17.

Coach layer adopted after these counts: die, re-peek, fall_back,
rotate, unknown in `src/classify.py`, Haven zones in
`src/haven_zones.py`, Dirichlet forecast with unknown explicit
and punish cues tied to observed counts and timing only in
`src/forecast.py`. Threshold calibration percentiles:
`reports/haven_calibration.json` from `scripts/calibrate_haven.py`,
same 131-series selection, aggregate only.

Calibration percentiles (412 contacts, aggregate only):
max displacement median 234 cm at 2 s, 490 cm at 4 s, 763 cm
at 6 s, 1,204 cm at 10 s. First move median 2.01 s. Death
within 10 s: 75 contacts, median 2.75 s, displacement at death
median 439 cm, p75 876 cm. Second contact within 10 s: 43,
median 5.52 s, displacement median 537 cm. Escape cast by the
contact player within 4 s: 67 contacts (tailwind 19,
rendezvous 16, high-gear 11, gatecrash 7, updraft 7,
shrouded-step 3, light-speed 3, refract 1), median 1.18 s,
p75 2.45 s. Locked from these: re-peek radius 450 cm, fallback
minimum 450 cm in 6 s, die window 4.5 s under 1,200 cm, escape
window 3.0 s, second-contact window 8 s.


## V2 audit fixes and canvas rules, 24 December 2026

Four checked fixes: paired kill no longer double-counts as
second contact (elif); post-death snapshots clipped at death;
coach tests wrapped in unittest so discover runs all 21 with no
pytest; players grouped by player_id. Rerun: same 412 contacts,
percentiles unchanged except sample span (death clipping).

UI name locked: Calibrated Haven Canvas (with aim rays). Aim
rays project two world points through swapped UV, 5 m stub,
aggregate circular mean per callout/ability/side/window, arrow
only when n>=3 and R>=0.5, otherwise cast marker. Cast height
relative to nearest public callout anchor. Sector tint is
nearest-anchor Voronoi, labelled as such. Tilted tactical
plane toggle: flat minimap z=0, ticks flat, only supplement
cast points and aim rays elevate. No fake walls or height.

V3 audit fixes: same-zone holds separated from cross-callout
transitions (top cross A Long -> A Site 14; top hold C Site 54,
rendered as ring), B Back/C Cubby label fix with regression test
(22 tests), VCT/GC slices and player badges, height above
standing origin, Play/Reset -4s..+8s aggregate clock, legend,
brief canvas snapshot, honest footer.

## Ascent second map and agent slice, 25 December 2026

Alex approved both expansions, narrow-deep preserved: same one
Operator first-contact question, no extra tabs. Ascent corpus:
184 valid games/series, VCT 32, Game Changers 152, Cloud9 4 series.
Same selection recipe as Haven: all VCT, evenly spaced 80 GC,
every Cloud9 series = 113 series. Swapped-UV calibration for
Ascent was already verified in the 24 December scan (bomb plants
inside [0,1]; direct projection failed). Ascent callouts: 22
public anchors, sectors A/B/Mid plus spawns, nearest-anchor
labelling unchanged.

Ascent pack (`web/public/ascent_pack.json`, aggregate only):
113 series, 113 Ascent games, 2,242 rounds, 869 Operator-holder
rounds, 481 contacts (VCT 163, Game Changers 318), 447 lethal
(VCT 154, GC 293), defender 390 / attacker 91. Baseline outcomes:
reposition 234, re-peek 33, hold 56, die 51, rotate 62,
unknown 45 of 481. Top anchors B Main 76, A Rafters 66,
B Site 55, Mid Market 45. Players with at least 5 contacts: 36;
top StarBound (Wadada) 25, Jazzyk1ns 15, yay 14, BABYBAY 14.

Agent slice (View selector, both maps, agents with at least 10
contacts): Haven Jett 120, Neon 100, Yoru 59, Chamber 54,
Omen 28, Sova 16, Waylay 15. Ascent Jett 240, Yoru 88,
Chamber 78, Waylay 28, Vyse 12; Neon has only 3 Ascent contacts
and gets no Ascent profile. Agent profiles group many players
and both circuits: agent tendency, not one opponent.

Limits: outcome thresholds were calibrated on Haven contacts
and applied unchanged to Ascent. Ascent sensitivity and holdout
have not been run; validation claims remain Haven only. No raw
GRID data in either pack; n<3 timings/markers/beats suppressed,
unknown explicit, historical tendency wording unchanged.
