"""Recover missing 2023 HD-41 statewide results from Jefferson precinct returns."""

import csv
import re
from collections import defaultdict
from pathlib import Path

from build_contest_jsons import decorate, read, write


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
JEFFERSON_2023 = DATA / "openelections-data-ky/2023/General/20231107__ky__general_jefferson__precinct.csv"
JEFFERSON_2024 = DATA / "openelections-data-ky/2024/20241105__ky__general__precinct.csv"
DISTRICT_DIR = DATA / "district_contests"
REGISTRATION_URL = "https://elect.ky.gov/Resources/Documents/voterstatsprecinct-Nov%20General%202023.pdf#page=84"
OFFICES = {
    "governor": "Governor",
    "secretary_of_state": "Secretary of State",
    "treasurer": "State Treasurer",
    "attorney_general": "Attorney General",
    "auditor": "Auditor of Public Accounts",
    "agriculture_commissioner": "Commissioner of Agriculture",
}
SUMMARY_ROWS = {"write-in totals", "not assigned", "contest totals"}


def house_41_precincts():
    # The 2024 State House ballot identifies each precinct's 2022-line district.
    # Its 627 Jefferson precinct codes match the 2023 file after removing the
    # location suffixes added to some 2024 precinct labels.
    house = defaultdict(set)
    with JEFFERSON_2024.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["county"].upper() != "JEFFERSON" or row["office"] != "State House":
                continue
            number = re.search(r"\d+", row["district"])
            if number:
                house[row["precinct"].split()[0]].add(str(int(number.group())))
    if len(house) != 627 or any(len(districts) != 1 for districts in house.values()):
        raise ValueError("2024 Jefferson House assignments are incomplete or ambiguous")
    selected = {precinct for precinct, districts in house.items() if "41" in districts}
    if len(selected) != 51:
        raise ValueError(f"Expected 51 HD-41 precincts, found {len(selected)}")
    return house, selected


def main():
    house, selected = house_41_precincts()
    with JEFFERSON_2023.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    manifest_path = DISTRICT_DIR / "manifest.json"
    manifest = read(manifest_path)
    for contest_type, office in OFFICES.items():
        contest = read(DATA / "contests" / f"{contest_type}_2023.json")
        certified = contest["county_totals"]["JEFFERSON"]
        office_rows = [row for row in rows if row["office"] == office]
        precincts = {row["precinct"] for row in office_rows}
        if precincts != set(house):
            raise ValueError(f"2023 Jefferson {office} precincts differ from 2024 House assignments")
        county_votes = defaultdict(int)
        district_votes = defaultdict(int)
        for row in office_rows:
            if row["candidate"].strip().casefold() in SUMMARY_ROWS:
                continue
            party = row["party"] if row["party"] in ("DEM", "REP") else "OTHER"
            votes = int(row["votes"] or 0)
            county_votes[party] += votes
            if row["precinct"] in selected:
                district_votes[party] += votes
        for party, field in (("DEM", "dem_votes"), ("REP", "rep_votes"), ("OTHER", "other_votes")):
            if county_votes[party] != certified[field]:
                raise ValueError(f"Jefferson {office} {party} precinct sum differs from certified county total")
        filename = f"state_house_{contest_type}_2023.json"
        path = DISTRICT_DIR / filename
        district = read(path)
        results = district["general"]["results"]
        if "41" in results:
            raise ValueError(f"{filename} already has HD-41; review before replacing")
        candidates = {
            "DEM": certified["dem_candidate"],
            "REP": certified["rep_candidate"],
        }
        result = decorate(district_votes, candidates)
        result["competitiveness"] = {"color": result.pop("color")}
        results["41"] = result
        if len(results) != 100:
            raise ValueError(f"Expected 100 House districts in {filename}, found {len(results)}")
        district["general"]["results"] = dict(sorted(results.items(), key=lambda item: int(item[0])))
        district["meta"]["recovered_districts"] = {
            "41": {
                "county": "JEFFERSON",
                "precincts": len(selected),
                "votes_source": str(JEFFERSON_2023.relative_to(ROOT)).replace("\\", "/"),
                "district_source": str(JEFFERSON_2024.relative_to(ROOT)).replace("\\", "/"),
                "2023_registration_source_url": REGISTRATION_URL,
            }
        }
        district["meta"]["note"] = "HD-41 uses complete 2023 Jefferson precinct returns that reconcile to certified county totals. Other split-county district overlays retain partial coverage."
        write(path, district)
        entry = next(entry for entry in manifest["files"] if entry["file"] == filename)
        entry["districts"] = 100
        print(f"Recovered {filename}: {result['total_votes']} votes")
    write(manifest_path, manifest)


if __name__ == "__main__":
    main()
