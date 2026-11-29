"""Place certified county vote residuals when a county has one 2022 district."""

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PARTIES = ("DEM", "REP", "OTHER")
LAYERS = {"congressional": "congress", "state_house": "house", "state_senate": "senate"}


def county_districts():
    county_by_geoid = {
        feature["properties"]["geoid"]: feature["properties"]["county"].upper()
        for feature in json.loads((ROOT / "data/atlas/vtds.geojson").read_text(encoding="utf-8"))["features"]
    }
    districts = defaultdict(set)
    with (ROOT / "data/crosswalks/vtd_to_district_2022.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            county = county_by_geoid.get(row["vtd_geoid"])
            if county and float(row["weight"]) > 0:
                districts[county, row["layer"]].add(str(int(row["district_num"])))
    return districts


def reconcile(scope, district_votes, certified_counties, matched_counties, districts):
    """Add only votes whose county belongs entirely to the target district."""
    layer = LAYERS[scope]
    added = Counter()
    exact_counties = []
    unresolved = Counter()
    unresolved_counties = []
    source_overages = {}
    for county, certified in sorted(certified_counties.items()):
        matched = matched_counties.get(county, {})
        residual = {party: int(certified.get(party, 0)) - int(matched.get(party, 0)) for party in PARTIES}
        if any(v < 0 for v in residual.values()):
            source_overages[county] = {party: -v for party, v in residual.items() if v < 0}
        remaining = {party: max(0, votes) for party, votes in residual.items()}
        if not any(remaining.values()):
            continue
        options = districts.get((county, layer), set())
        if len(options) == 1:
            district = next(iter(options))
            if district not in district_votes:
                district_votes[district] = {}
            for party, votes in remaining.items():
                district_votes[district][party] = district_votes[district].get(party, 0) + votes
            added.update(remaining)
            exact_counties.append(county)
        else:
            unresolved.update(remaining)
            unresolved_counties.append(county)
    return {
        "method": "certified county residual assigned only to counties wholly inside one 2022 district",
        "added_votes": dict(added),
        "counties_with_exact_additions": exact_counties,
        "unresolved_votes": dict(unresolved),
        "unresolved_counties": unresolved_counties,
        "source_overages": source_overages,
    }
