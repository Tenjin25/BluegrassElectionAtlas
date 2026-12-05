"""Fill 2024 presidential HD-41 and HD-62 from same-year precinct returns."""

import csv
import re
from collections import defaultdict
from pathlib import Path

from build_contest_jsons import decorate, read, write


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
JEFFERSON = DATA / "openelections-data-ky/2024/20241105__ky__general__precinct.csv"
SCOTT = DATA / "2024-general/scott_president_precincts.csv"
DISTRICT = DATA / "district_contests/state_house_president_2024.json"
MANIFEST = DATA / "district_contests/manifest.json"
CANDIDATES = {"DEM": "Kamala D. Harris", "REP": "Donald J. Trump"}
SCOTT_VOTES_URL = "https://akashic.app/county/21209/"
SCOTT_DISTRICTS_URL = "https://elect.ky.gov/Resources/Documents/voterstatsprecinct-November%20General%202024.pdf#page=142"


def jefferson_votes(certified):
    with JEFFERSON.open(encoding="utf-8-sig", newline="") as stream:
        rows = [row for row in csv.DictReader(stream) if row["county"].upper() == "JEFFERSON"]
    house = defaultdict(set)
    for row in rows:
        if row["office"] == "State House":
            number = re.search(r"\d+", row["district"])
            if number:
                house[row["precinct"]].add(str(int(number.group())))
    president = [row for row in rows if row["office"] == "President"]
    precincts = {row["precinct"] for row in president}
    if precincts != set(house) or any(len(house[precinct]) != 1 for precinct in precincts):
        raise ValueError("2024 Jefferson presidential precincts lack unique House assignments")
    totals = defaultdict(int)
    recovered = defaultdict(int)
    write_ins = 0
    district_write_ins = 0
    for row in president:
        candidate = row["candidate"].casefold()
        if candidate == "contest totals":
            continue
        votes = int(row["votes"] or 0)
        if candidate == "write-ins":
            write_ins += votes
            if "41" in house[row["precinct"]]:
                district_write_ins += votes
            continue
        party = row["party"] if row["party"] in ("DEM", "REP") else "OTHER"
        totals[party] += votes
        if "41" in house[row["precinct"]]:
            recovered[party] += votes
    expected = certified["JEFFERSON"]
    for party, field in (("DEM", "dem_votes"), ("REP", "rep_votes")):
        if totals[party] != expected[field]:
            raise ValueError(f"Jefferson {party} precinct sum differs from certified county total")
    official_write_ins = expected["other_votes"] - totals["OTHER"]
    if not 0 <= official_write_ins <= write_ins:
        raise ValueError("Jefferson certified minor-candidate totals do not reconcile")
    # OpenElections' pooled write-in row exceeds the certified write-in total.
    # Allocate the certified write-in votes in proportion to those pooled rows.
    recovered["OTHER"] += round(official_write_ins * district_write_ins / write_ins)
    return recovered, sum("41" in house[precinct] for precinct in precincts)


def scott_votes(certified):
    with SCOTT.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 11 or len({row["precinct"] for row in rows}) != 11:
        raise ValueError("Expected all 11 unique 2024 Scott precincts")
    # The district codes are from the state board's September 2024 general-election report.
    house_62 = {"A101", "B100", "C101", "D100", "E101", "F100", "G101"}
    if {row["precinct"] for row in rows if row["house_district"] == "62"} != house_62:
        raise ValueError("Scott HD-62 precinct assignments changed")
    totals = defaultdict(int)
    recovered = defaultdict(int)
    for row in rows:
        for party, field in (("DEM", "dem_votes"), ("REP", "rep_votes"), ("OTHER", "other_votes")):
            votes = int(row[field])
            totals[party] += votes
            if row["house_district"] == "62":
                recovered[party] += votes
    for party, field in (("DEM", "dem_votes"), ("REP", "rep_votes"), ("OTHER", "other_votes")):
        if totals[party] != certified["SCOTT"][field]:
            raise ValueError(f"Scott {party} precinct sum differs from certified county total")
    return recovered, len(house_62)


def main():
    certified = read(DATA / "contests/president_2024.json")["county_totals"]
    jeff_votes, jeff_count = jefferson_votes(certified)
    scott_votes_62, scott_count = scott_votes(certified)
    district = read(DISTRICT)
    results = district["general"]["results"]
    for number, votes in (("41", jeff_votes), ("62", scott_votes_62)):
        result = decorate(votes, CANDIDATES)
        result["competitiveness"] = {"color": result.pop("color")}
        results[number] = result
    district["general"]["results"] = dict(sorted(results.items(), key=lambda item: int(item[0])))
    district["meta"]["recovered_districts"] = {
        "41": {"county": "JEFFERSON", "precincts": jeff_count, "source": str(JEFFERSON.relative_to(ROOT)).replace("\\", "/")},
        "62": {"county": "SCOTT", "precincts": scott_count, "source": str(SCOTT.relative_to(ROOT)).replace("\\", "/"),
               "precinct_results_url": SCOTT_VOTES_URL, "district_assignments_url": SCOTT_DISTRICTS_URL},
    }
    district["meta"]["note"] = "HD-41 and HD-62 use complete 2024 precinct major-party returns. Scott's precinct totals reconcile fully with certification. Jefferson's pooled write-in rows exceed certified write-ins, so HD-41 write-ins are allocated proportionally; other district overlays retain partial coverage."
    if len(results) != 100:
        raise ValueError(f"Expected 100 House district results, found {len(results)}")
    matched_two_party = sum(result["dem_votes"] + result["rep_votes"] for result in results.values())
    certified_two_party = sum(result["dem_votes"] + result["rep_votes"] for result in certified.values())
    district["meta"]["district_two_party_coverage_pct"] = round(100 * matched_two_party / certified_two_party, 2)
    write(DISTRICT, district)
    manifest = read(MANIFEST)
    entry = next(entry for entry in manifest["files"] if entry["file"] == DISTRICT.name)
    entry["districts"] = len(results)
    write(MANIFEST, manifest)
    print(f"Recovered 2024 presidential HD-41 ({jeff_count} precincts) and HD-62 ({scott_count} precincts)")


if __name__ == "__main__":
    main()
