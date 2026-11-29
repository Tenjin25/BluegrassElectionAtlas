"""Aggregate unofficial 2026 U.S. Senate precinct votes to KY map layers."""

import csv
import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ATLAS = ROOT / "data" / "atlas"
SOURCE = ROOT / "data" / "2026-general" / "20261103__ky__general__precinct_unofficial.csv"
bridge = defaultdict(list)
with (ROOT / "data" / "crosswalks" / "precinct_2026_to_vtd20.csv").open(newline="", encoding="utf-8") as stream:
    for row in csv.DictReader(stream):
        bridge[row["precinct_key"]].append((row["vtd20_geoid"], float(row["area_weight"])))
with (ROOT / "data" / "crosswalks" / "precinct_2026_aliases.csv").open(newline="", encoding="utf-8") as stream:
    for row in csv.DictReader(stream):
        source_key = f"{row['county']} - {row['source_code']}"
        if row["target_kind"] == "sbe_code":
            target_key = f"{row['county']} - {row['target_id']}"
            if target_key not in bridge:
                raise ValueError(f"Missing SBE alias target: {target_key}")
            bridge[source_key] = bridge[target_key]
        elif row["target_kind"] == "vtd20_geoid":
            bridge[source_key] = [(row["target_id"], 1.0)]
        else:
            raise ValueError(f"Unknown alias target kind: {row['target_kind']}")
weights = defaultdict(list)
with (ROOT / "data" / "crosswalks" / "vtd_to_district_2022.csv").open(newline="", encoding="utf-8") as stream:
    for row in csv.DictReader(stream):
        weights[(row["vtd_geoid"], row["layer"])].append((str(int(row["district_num"])), float(row["weight"])))

counties = defaultdict(lambda: defaultdict(int))
precincts = defaultdict(lambda: defaultdict(int))
districts = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
unmatched = defaultdict(lambda: defaultdict(int))
all_keys = set()
for row in csv.DictReader(SOURCE.open(newline="", encoding="utf-8")):
    if row["contest"] != "UNITED STATES SENATOR":
        continue
    county = row["county"].upper()
    precinct = row["precinct"].upper()
    code = re.match(r"^([A-Z]\d+[A-Z]?)", precinct)
    party = {"Democratic": "DEM", "Republican": "REP"}.get(row["party"], "OTHER")
    votes = int(row["votes"])
    all_keys.add((county, precinct))
    counties[county][party] += votes
    matches = bridge.get(f"{county} - {code.group(1)}") if code else None
    if not matches:
        unmatched[f"{county} - {precinct}"][party] += votes
        continue
    for vtd, bridge_weight in matches:
        precincts[vtd][party] += votes * bridge_weight
        for layer in ("congress", "house", "senate"):
            for district, district_weight in weights[(vtd, layer)]:
                districts[layer][district][party] += votes * bridge_weight * district_weight

source_votes = sum(t.get("DEM", 0) + t.get("REP", 0) for t in counties.values())
unmatched_votes = sum(t.get("DEM", 0) + t.get("REP", 0) for t in unmatched.values())
source_total = sum(sum(t.values()) for t in counties.values())
payload = {
    "election": "2026 general", "status": "unofficial", "contest": "U.S. Senate",
    "source": str(SOURCE.relative_to(ROOT)).replace("\\", "/"),
    "bridge": "data/crosswalks/precinct_2026_to_vtd20.csv",
    "aliases": "data/crosswalks/precinct_2026_aliases.csv",
    "counties": counties, "precincts": precincts, "districts": districts,
    "coverage": {"counties": len(counties), "source_precinct_keys": len(all_keys),
                 "unmatched_precinct_keys": len(unmatched), "unmatched_two_party_votes": unmatched_votes,
                 "source_two_party_votes": source_votes, "source_total_votes": source_total},
}
(ATLAS / "senate_2026_unofficial.json").write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
with (ATLAS / "senate_2026_unmatched.csv").open("w", newline="", encoding="utf-8") as stream:
    writer = csv.writer(stream)
    writer.writerow(("precinct_key", "dem_votes", "rep_votes"))
    for key, tally in sorted(unmatched.items()):
        writer.writerow((key, tally.get("DEM", 0), tally.get("REP", 0)))
print(json.dumps(payload["coverage"], indent=2))
