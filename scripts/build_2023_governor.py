"""Aggregate available OpenElections 2023 Governor precinct returns to KY layers."""

import csv
import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "openelections-data-ky" / "2023" / "General"
OUT = ROOT / "data" / "atlas"
VTD = json.loads((OUT / "vtds.geojson").read_text(encoding="utf-8"))["features"]
COUNTIES = json.loads((OUT / "counties.geojson").read_text(encoding="utf-8"))["features"]


def key(county, precinct):
    return f"{county.strip().upper()} - {precinct.strip().upper()}"


vtd_by_key = {key(f["properties"]["county"], f["properties"]["precinct"]):
              f["properties"]["geoid"] for f in VTD}
weights = defaultdict(list)
with (ROOT / "data" / "crosswalks" / "vtd_to_district_2022.csv").open(newline="", encoding="utf-8") as stream:
    for row in csv.DictReader(stream):
        weights[(row["vtd_geoid"], row["layer"])].append((str(int(row["district_num"])), float(row["weight"])))

county_totals = defaultdict(lambda: defaultdict(int))
precinct_totals = defaultdict(lambda: defaultdict(int))
district_totals = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
unmatched = defaultdict(lambda: defaultdict(int))
replaced = {"boyd", "grant", "whitley"}
source_files = [p for p in sorted(SOURCE.glob("20231107*precinct.csv"))
                if not any(f"_{county}__precinct.csv" in p.name for county in replaced)]
source_files += sorted((ROOT / "data" / "2023-general" / "official-missing").glob("20231107*precinct.csv"))
source_votes = 0
seen = set()
for path in source_files:
    with path.open(newline="", encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            if row.get("office", "").strip().casefold() != "governor" or row.get("party") not in ("DEM", "REP"):
                continue
            county, precinct, party = row["county"].strip(), row["precinct"].strip(), row["party"]
            votes = int(row["votes"] or 0)
            source_votes += votes
            source_key = key(county, precinct)
            seen.add(source_key)
            county_totals[county.upper()][party] += votes
            vtd = vtd_by_key.get(source_key)
            if vtd is None:
                code = re.match(r"^[A-Z]\d+[A-Z]?", precinct.upper())
                if code:
                    vtd = vtd_by_key.get(key(county, code.group()))
            if vtd is None:
                unmatched[source_key][party] += votes
                continue
            precinct_totals[vtd][party] += votes
            for layer in ("congress", "house", "senate"):
                for district, weight in weights[(vtd, layer)]:
                    district_totals[layer][district][party] += votes * weight

certified = {}
with (ROOT / "data" / "2023-general" / "certified_governor_counties.csv").open(newline="", encoding="utf-8") as stream:
    for row in csv.DictReader(stream):
        certified[row["county"]] = {"DEM": int(row["dem_votes"]), "REP": int(row["rep_votes"]),
                                    "OTHER": int(row["write_in_votes"])}
if len(certified) != 120:
    raise RuntimeError(f"Expected 120 certified county totals, got {len(certified)}")
discrepancies = {
    county: {"precinct_sum": dict(county_totals[county]), "certified": certified[county]}
    for county in county_totals
    if any(county_totals[county][party] != certified[county][party] for party in ("DEM", "REP"))
}

payload = {
    "election": "2023 general", "contest": "Governor", "source_dir": str(SOURCE.relative_to(ROOT)).replace("\\", "/"),
    "counties": certified, "source_precinct_county_sums": county_totals,
    "precincts": precinct_totals, "districts": district_totals,
    "coverage": {
        "county_files": len(source_files),
        "counties_with_precinct_results": len(county_totals),
        "counties_with_certified_results": len(certified),
        "missing_counties": sorted({f["properties"]["name"].upper() for f in COUNTIES} - set(county_totals)),
        "county_precinct_sum_discrepancies": len(discrepancies),
        "source_precinct_keys": len(seen),
        "unmatched_precinct_keys": len(unmatched),
        "unmatched_two_party_votes": sum(sum(v.values()) for v in unmatched.values()),
        "source_two_party_votes": source_votes,
    },
}
(OUT / "governor_2023.json").write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
(OUT / "governor_2023_county_discrepancies.json").write_text(json.dumps(discrepancies, indent=2), encoding="utf-8")
with (OUT / "governor_2023_unmatched.csv").open("w", newline="", encoding="utf-8") as stream:
    writer = csv.writer(stream)
    writer.writerow(("precinct_key", "dem_votes", "rep_votes"))
    for source_key, tally in sorted(unmatched.items()):
        writer.writerow((source_key, tally.get("DEM", 0), tally.get("REP", 0)))
print(json.dumps(payload["coverage"], indent=2))
