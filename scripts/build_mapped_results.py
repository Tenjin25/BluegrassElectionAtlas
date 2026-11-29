"""Join available Kentucky general elections to 2020 VTDs.

Run after build_atlas.py. Unmatched results remain in county totals, but are not
assigned to a precinct or district. District assignment uses a VTD interior point.
"""

import json
import re
from collections import defaultdict
from pathlib import Path

from shapely.geometry import shape
from shapely.strtree import STRtree


ROOT = Path(__file__).resolve().parents[1]
ATLAS = ROOT / "data" / "atlas"


def read(name):
    return json.loads((ATLAS / name).read_text(encoding="utf-8"))


vtds = read("vtds.geojson")["features"]
results = read("results.json")
districts = {
    name: read(f"{name}.geojson")["features"]
    for name in ("congress", "house", "senate")
}

by_code = defaultdict(dict)
for feature in vtds:
    props = feature["properties"]
    by_code[props["county"].casefold()][props["precinct"].casefold()] = props["geoid"]

district_trees = {}
for name, features in districts.items():
    geometries = [shape(feature["geometry"]) for feature in features]
    district_trees[name] = (STRtree(geometries), features)

district_for_vtd = {}
for feature in vtds:
    point = shape(feature["geometry"]).representative_point()
    assigned = {}
    for name, (tree, features) in district_trees.items():
        matches = [int(i) for i in tree.query(point) if tree.geometries[int(i)].covers(point)]
        if matches:
            assigned[name] = features[matches[0]]["properties"]["district"]
    district_for_vtd[feature["properties"]["geoid"]] = assigned


def votes():
    return {"DEM": 0, "REP": 0}


output = {"election": results["election"], "sources": results["sources"], "contests": {}}
for contest, rows in results["contests"].items():
    counties = defaultdict(votes)
    precincts = defaultdict(votes)
    district_totals = {name: defaultdict(votes) for name in districts}
    matched = 0
    unmatched = 0
    matched_votes = 0
    source_votes = 0
    for key, tally in rows.items():
        county, precinct = key.split("|", 1)
        if precinct == "total":
            continue
        n = int(tally.get("DEM", 0)) + int(tally.get("REP", 0))
        source_votes += n
        for party in ("DEM", "REP"):
            counties[county][party] += int(tally.get(party, 0))

        geoid = by_code[county].get(precinct)
        if geoid is None:
            match = re.match(r"^[a-z]?\d+[a-z]?", precinct)
            if match:
                geoid = by_code[county].get(match.group())
        if geoid is None:
            unmatched += 1
            continue

        matched += 1
        matched_votes += n
        for party in ("DEM", "REP"):
            precincts[geoid][party] += int(tally.get(party, 0))
        for name, district in district_for_vtd[geoid].items():
            for party in ("DEM", "REP"):
                district_totals[name][district][party] += int(tally.get(party, 0))

    output["contests"][contest] = {
        "counties": dict(counties),
        "precincts": dict(precincts),
        "districts": {name: dict(totals) for name, totals in district_totals.items()},
        "coverage": {
            "matched_precincts": matched,
            "unmatched_precincts": unmatched,
            "matched_two_party_votes": matched_votes,
            "source_two_party_votes": source_votes,
        },
    }
    print(f"{contest}: matched {matched:,} result precincts; {unmatched:,} unmatched")

(ATLAS / "mapped_results.json").write_text(
    json.dumps(output, separators=(",", ":")), encoding="utf-8"
)
