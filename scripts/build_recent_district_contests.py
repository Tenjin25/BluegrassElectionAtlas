"""Publish actual district-race returns for 2022, 2024, and 2026."""

import csv
import io
import json
import re
import zipfile
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "district_contests"
RACES = {
    "US HOUSE": ("congressional", "us_house"),
    "STATE HOUSE": ("state_house", "state_house"),
    "STATE SENATE": ("state_senate", "state_senate"),
}
SEAT_RACE_SCOPE = {contest_type: scope for scope, contest_type in RACES.values()}
PARTIES = {"DEMOCRAT": "DEM", "DEMOCRATIC": "DEM", "REPUBLICAN": "REP"}
NON_VOTE_ROWS = {"under votes", "over votes", "contest totals", "state representative district"}


def clean_name(name):
    name = re.sub(r"\s+(DEM|REP)$", "", name.strip(), flags=re.IGNORECASE).title()
    name = re.sub(r"\bMc([a-z])", lambda match: "Mc" + match.group(1).upper(), name)
    name = re.sub(r"\b(Iii|Ii|Iv)\b", lambda match: match.group().upper(), name)
    return re.sub(r"\b(Jr|Sr)\.?$", lambda match: match.group(1) + ".", name)


def district_number(text):
    match = re.search(r"\d+", text or "")
    return str(int(match.group())) if match else None


def source_rows_2022():
    path = ROOT / "data/2022-general/2022-ky-local-precinct-general.zip"
    with zipfile.ZipFile(path) as archive:
        with archive.open("ky22_cleaned.csv") as data:
            yield from csv.DictReader(io.TextIOWrapper(data, encoding="utf-8-sig"))


def source_rows_2024():
    path = ROOT / "data/openelections-data-ky/2024/20241105__ky__general__precinct.csv"
    with path.open(encoding="utf-8-sig", newline="") as data:
        yield from csv.DictReader(data)


def source_rows_2026():
    path = ROOT / "data/2026-general/20261103__ky__general__precinct_unofficial.csv"
    with path.open(encoding="utf-8-sig", newline="") as data:
        yield from csv.DictReader(data)


def normalize(year, row, precinct_districts, candidate_districts):
    if year == 2022:
        office = row["office"]
        district = district_number(row["district"])
        party = row["party_simplified"].strip().upper()
        candidate = row["candidate"]
        precinct = row["precinct"]
        county = row["county_name"]
        count = row["votes"]
        if row["mode"] != "TOTAL":
            return None
    elif year == 2024:
        office = {"U.S. House": "US HOUSE", "State House": "STATE HOUSE", "State Senate": "STATE SENATE"}.get(row["office"])
        district = district_number(row["district"])
        party = {"DEM": "DEMOCRAT", "REP": "REPUBLICAN"}.get(row["party"].strip().upper(), "OTHER")
        candidate = row["candidate"]
        precinct = row["precinct"]
        county = row["county"]
        count = row["votes"]
        if party == "OTHER":
            match = re.search(r"\s+(DEM|REP)$", candidate, re.IGNORECASE)
            if match:
                party = "DEMOCRAT" if match.group(1).upper() == "DEM" else "REPUBLICAN"
                candidate = candidate[:match.start()]
        if district is None and office in RACES:
            possible = candidate_districts.get((office, clean_name(candidate)), set())
            if len(possible) != 1:
                key = (office, county.upper(), precinct.upper().split()[0])
                possible = precinct_districts.get(key, set())
            if len(possible) == 1:
                district = next(iter(possible))
    else:
        contest = row["contest"].upper()
        office = "US HOUSE" if contest.startswith("UNITED STATES REPRESENTATIVE IN CONGRESS") else "STATE HOUSE" if contest.startswith("STATE REPRESENTATIVE") else "STATE SENATE" if contest.startswith("STATE SENATOR") else None
        district = district_number(contest)
        party = row["party"].strip().upper()
        candidate = row["candidate"]
        precinct = row["precinct_id"]
        county = row["county"]
        count = row["votes"]
    if office not in RACES or district is None or candidate.strip().casefold() in NON_VOTE_ROWS:
        return None
    try:
        votes = int(str(count).replace(",", ""))
    except ValueError:
        return None
    if votes < 0:
        return None
    return office, district, PARTIES.get(party, "OTHER"), clean_name(candidate), county.upper(), precinct, votes


def winner_color(margin, total):
    if not total or not margin:
        return "#bdbdbd"
    share = abs(margin) / total
    if margin > 0:
        return "#67000d" if share >= .4 else "#a50f15" if share >= .2 else "#cb181d"
    return "#08519c" if share >= .4 else "#3182bd" if share >= .2 else "#6baed6"


def result(votes, candidate_votes):
    dem, rep, other = (votes.get(party, 0) for party in ("DEM", "REP", "OTHER"))
    total = dem + rep + other
    margin = rep - dem
    names = {}
    for party in ("DEM", "REP"):
        candidates = {name: count for name, count in candidate_votes[party].items() if count > 0 and name.lower() not in ("write-in", "write-ins")}
        names[party] = max(candidates, key=candidates.get) if len(candidates) == 1 else "Multiple candidates" if len(candidates) > 1 else "No candidate"
    return {
        "dem_votes": dem, "rep_votes": rep, "other_votes": other,
        "total_votes": total, "dem_candidate": names["DEM"], "rep_candidate": names["REP"],
        "margin": margin, "margin_pct": round(100 * margin / total, 4) if total else 0,
        "winner": "REP" if margin > 0 else "DEM" if margin < 0 else "TIE",
        "competitiveness": {"color": winner_color(margin, total)},
    }


def main():
    manifest_path = OUT / "manifest.json"
    manifest = json.loads(manifest_path.read_text())["files"]
    manifest = [entry for entry in manifest if (
        entry["contest_type"] not in SEAT_RACE_SCOPE or
        (entry["year"] >= 2022 and
         entry["scope"] == SEAT_RACE_SCOPE[entry["contest_type"]])
    )]
    precinct_districts = defaultdict(set)
    for office, (scope, _) in RACES.items():
        path = ROOT / "data/crosswalks" / {
            "congressional": "vtd20_to_cd118.csv",
            "state_house": "vtd20_to_2022_state_house.csv",
            "state_senate": "vtd20_to_2022_state_senate.csv",
        }[scope]
        with path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                county, precinct = row["precinct_key"].split(" - ", 1)
                precinct_districts[(office, county, precinct)].add(str(int(row["district_num"])))
    for year, source_rows, source in (
        (2022, source_rows_2022, "data/2022-general/2022-ky-local-precinct-general.zip#ky22_cleaned.csv"),
        (2024, source_rows_2024, "data/openelections-data-ky/2024/20241105__ky__general__precinct.csv"),
        (2026, source_rows_2026, "data/2026-general/20261103__ky__general__precinct_unofficial.csv"),
    ):
        tallies = defaultdict(lambda: defaultdict(int))
        candidates = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
        precincts = defaultdict(set)
        raw_rows = list(source_rows()) if year == 2024 else source_rows()
        candidate_districts = defaultdict(set)
        if year == 2024:
            for raw in raw_rows:
                office = {"U.S. House": "US HOUSE", "State House": "STATE HOUSE", "State Senate": "STATE SENATE"}.get(raw["office"])
                district = district_number(raw["district"])
                if office and district and raw["candidate"].strip().casefold() not in NON_VOTE_ROWS:
                    candidate_districts[(office, clean_name(raw["candidate"]))].add(district)
        for raw in raw_rows:
            normalized = normalize(year, raw, precinct_districts, candidate_districts)
            if normalized is None:
                continue
            office, district, party, candidate, county, precinct, votes = normalized
            key = (office, district)
            tallies[key][party] += votes
            candidates[key][party][candidate] += votes
            precincts[key].add((county, precinct))
        for office, (scope, contest_type) in RACES.items():
            districts = sorted((district for race, district in tallies if race == office), key=int)
            results = {district: result(tallies[(office, district)], candidates[(office, district)]) for district in districts}
            filename = f"{scope}_{contest_type}_{year}.json"
            payload = {
                "year": year, "scope": scope, "contest_type": contest_type,
                "meta": {
                    "source": source,
                    "source_status": "unofficial" if year == 2026 else "MEDSL official precinct compilation" if year == 2022 else "OpenElections precinct compilation",
                    "office": office,
                    "aggregation": "source district field",
                    "district_lines_year": 2022,
                    "district_lines_label": "2022 lines",
                    "districts_with_results": len(results),
                    "source_precinct_district_keys": sum(len(precincts[(office, district)]) for district in districts),
                },
                "general": {"results": results},
            }
            (OUT / filename).write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            manifest = [entry for entry in manifest if not (entry["year"] == year and entry["scope"] == scope and entry["contest_type"] == contest_type)]
            manifest.append({"year": year, "scope": scope, "contest_type": contest_type, "file": filename,
                             "districts": len(results), "district_lines_year": 2022, "district_lines_label": "2022 lines"})
            print(f"{filename}: {len(results)} districts, {sum(v['total_votes'] for v in results.values()):,} votes")
    manifest.sort(key=lambda entry: (entry["year"], entry["contest_type"], entry["scope"]))
    manifest_path.write_text(json.dumps({"files": manifest}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
