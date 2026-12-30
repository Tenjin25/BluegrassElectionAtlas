# Kentucky layer crosswalks

Run `python scripts/build_layer_crosswalks.py` from the project root. It reads
2020 VTD and 2022 block shapefiles plus the Census 2022 block assignment tables.
The output follows the `NCPrecinctMap/data/crosswalks` naming and key pattern:
`vtd20_to_cd118.csv`, `vtd20_to_2022_state_house.csv`,
`vtd20_to_2022_state_senate.csv`, and corresponding `precinct_to_*` files.

`precinct_key` is `COUNTY - CODE` (for example, `ADAIR - A102`). The
`area_weight` column is retained for compatibility with the NC aggregation
code, **but it is a block population share**, not a geometric area share.
`weight_source` records the actual basis. Where a VTD has no population, the
builder falls back to housing units, land area, then block count. The combined
`vtd_to_district_2022.csv` has the same weights with shorter column names.

These weights allocate precinct returns across district lines. They do not
resolve precinct name changes or reconstruct historical precinct boundaries.
`block_point_exceptions.csv` lists block points needing a nearest-VTD fallback;
the current build has zero. The 11,151 combined rows cover 3,693 VTDs and
132,662 blocks, with each VTD's weights summing to 1 for every layer.

## Result coverage

- `python scripts/build_2020_results.py` reads the public VEST Kentucky
  reporting-unit and VTD-estimate archives in `data/2020-general`, then writes
  `data/atlas/president_2020.json` and `data/atlas/senate_2020.json`.
  County major-party totals match Kentucky's certified 2020 results: President
  Biden 772,474 and Trump 1,326,646; Senate McGrath 816,257 and McConnell
  1,233,315. VEST estimates vote totals for all 3,693 2020 VTDs because most
  counties reported 2020 votes by county or vote center rather than precinct.
  The 2022-line district allocations are estimates based on those VTD values
  and the block-population crosswalk. For the state House and Senate overlays,
  `reconcile_2020_legislative_overlays.py` adds votes missing from VEST using
  the [certified county totals](https://elect.ky.gov/results/2020-2029/Documents/2020%20General%20Election%20Results.pdf).
  It assigns the difference where the county falls wholly within one district.
  The remaining split-county votes are recorded in each overlay's reconciliation
  metadata. The precinct estimates still use VEST's published candidate totals.
- `python scripts/build_2023_governor.py` reads the OpenElections 2023 general
  precinct files, selected official county recaps, and the statewide
  certification. It writes `data/atlas/governor_2023.json` plus unmatched keys.
  Certified county totals cover all 120 counties. Complete precinct results
  cover 116 counties; Boyd, Leslie, Owsley, and Wolfe still lack complete
  precinct files. Rockcastle, Grant, and Whitley precincts came from official
  recaps and reconcile to certified totals. 465 of 3,540 reported precinct
  keys remain unmatched to 2020 VTDs, accounting for 160,852 of 1,305,267
  reported two-party precinct votes. District totals include matched votes only.
- `python scripts/download_2026_general_precincts.py` downloads 120 unofficial
  county precinct JSON files from [ProPaducah's public data release](https://propaducah.com/data/elections/2026/kentucky/).
  `python scripts/normalize_2026_general_precincts.py` writes 182,691 candidate
  and option rows to `data/2026-general/20261103__ky__general__precinct_unofficial.csv`.
  The release was captured November 7, 2026 from Kentucky's election-night
  reporting. The county JSON hashes are in `data/2026-general/precincts/manifest.csv`.
- `python scripts/build_2026_precinct_bridge.py` builds an area-overlap bridge
  from the current SBE precinct layer to 2020 VTDs. Five documented code/name
  differences are in `precinct_2026_aliases.csv`. Then
  `python scripts/build_2026_senate.py` writes
  `data/atlas/senate_2026_unofficial.json`. All 120 counties and 3,165 source
  precinct keys are represented with zero unmatched votes. The 2020 VTD and
  2022 district allocations are estimates. Statewide DEM 612,357, REP 784,869,
  and OTHER 30,044 match the source release.

Run `python scripts/build_contest_jsons.py` after those builders to publish
pretty-printed, NC-style JSONs under `data/contests` and
`data/district_contests`. The app reads these folders. The 51 contest files
have `meta`, `county_totals`, and `rows`; the 108 active district files have `meta`
and nested `general.results`. The 2023 governor county totals are certified,
while its precinct and district estimates remain incomplete.

The contest builder also publishes the five other statewide offices for 2011,
2015, 2019, and 2023 through `build_other_statewide_contests.py`. The 2023
county totals come from the state certification; earlier county totals are
derived from the local OpenElections precinct compilation. The 2019 source
covers 104 counties. The 2023 precinct rows do not cover every county. All
2022-line district overlays use only precinct rows matched to 2020 VTDs, so
they are partial estimates rather than complete official district totals.

The 18 general-election statewide contests from 2000, 2002, 2003, 2004,
2007, and 2008 come from Kentucky SBE's official election-night
candidate-by-county reports. Run `download_2000s_statewide_reports.py` to
refresh the source files in `data/2000s-general`; the contest builder parses
them and verifies each candidate's 120 county values against the printed
statewide total. These JSONs have county-only rows and no precinct results or
2022-line district overlays. No U.S. House or state legislative county series
is published from these reports.

The county/precinct contest manifest contains statewide offices only. Legacy
U.S. House and state legislative contest JSONs were moved to
`data/archive/contests_inactive` and are excluded on rebuild. Their active
results are available only as 2022–2026 district slices on their respective
lines.

For the 2024 presidential contest, `build_2024_president_counties.py` replaces
the incomplete OpenElections-derived county sums with all 120 county totals
from Kentucky's amended official certification. Scott and Hancock have no
precinct rows in the source compilation; McCracken and Magoffin have sharply
incomplete precinct rows. Fayette and Whitley have small precinct/certification
differences. The county map uses certified totals. The district builder
assigns certified vote residuals where a county lies wholly in one 2022
district. All 627 Jefferson precincts use 2024 district assignments from
their congressional and state House ballots and the Kentucky State
Board of Elections' September 2024 registration report. The report
supplies state Senate assignments for all precincts and agrees with all
387 precincts that reported a state Senate race. These returns replace
the earlier VTD estimates. Jefferson's certified write-ins are allocated
proportionally to the pooled precinct write-in counts. The House overlay
also includes Scott precinct returns for HD-62 and the Scott portion of HD-88.
The 2024 registration report also places returns for the remaining five split
congressional counties and for Boone, Fayette, Kenton, and Warren in the
Senate overlay. In Kenton, A124 has zero presidential votes and uses its
Senate ballot assignment of district 23, which agrees with the 2022
crosswalk. Fayette's precinct compilation is three Republican votes and six
write-ins short of certification. Those votes remain unassigned. District
coverage is the share of certified statewide two-party votes represented
on each overlay.

For actual seat races, `build_contest_jsons.py` also runs
`scripts/build_recent_district_contests.py`. The latter publishes the three
requested district series for 2022, 2024, and 2026:
`congressional_us_house`, `state_house_state_house`, and
`state_senate_state_senate`. It aggregates by each source's reported district,
not by allocating a statewide vote across the crosswalk. The 2022 source is
the MIT Election Data + Science Lab official precinct compilation. The 2024
source is OpenElections; 2024 rows with omitted district identifiers are
resolved from candidate names and, when needed, the 2022 precinct crosswalk.
The 2026 source is the captured unofficial precinct release. The 2026 totals
for all three series match the captured statewide result CSV exactly.
The active district manifest keeps statewide contests for all available years.
Seat-race results appear only from 2022 onward and on their respective lines:
U.S. House on congressional, state House on state House, and state Senate on
state Senate. Inactive older seat-race and cross-scope JSONs are preserved in
`data/archive/district_contests_inactive`; they are not read by the app or
recreated by the contest builder.

The [Kentucky State Board of Elections](https://elect.ky.gov/results/2020-2029/Pages/2026.aspx)
also publishes official county recap PDFs. `data/2026-general/official-recaps/Adair.pdf`
is a source sample. Its U.S. Senate candidate totals match the unofficial
county JSON, though the PDF divides some precincts into subprecinct pages.
