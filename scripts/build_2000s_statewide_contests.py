"""Publish county-level statewide general results from Kentucky SBE reports."""

import re
from collections import defaultdict
from pathlib import Path

from build_contest_jsons import decorate, read, write
from download_2000s_statewide_reports import REPORTS


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OFFICES = {
    "U.S. PRESIDENT": "president",
    "U.S. SENATE": "us_senate",
    "GOVERNOR & LT. GOVERNOR": "governor",
    "SECRETARY OF STATE": "secretary_of_state",
    "ATTORNEY GENERAL": "attorney_general",
    "AUDITOR OF PUBLIC ACCTS": "auditor",
    "STATE TREASURER": "treasurer",
    "COMM. OF AGRICULTURE": "agriculture_commissioner",
}
OFFICE_RE = re.compile(r"OFFICE:\s+\S+\s+(.+?)\s*$")
HEADER_RE = re.compile(r"\*[A-Z]{3,4}(?=\s|$)")
COUNTY_CODES = {"GREENUP": "GREU", "MCCRACKEN": "MCCK", "MCCREARY": "MCCR", "MCLEAN": "MCLE"}


def parse_office(lines, start, counties, year, contest):
    county_votes = defaultdict(lambda: defaultdict(int))
    names = []
    headers = 0
    i = start + 1
    while i < len(lines) and headers < len(counties):
        line = lines[i]
        if "OFFICE:" in line:
            break
        marks = list(HEADER_RE.finditer(line))
        if not marks:
            i += 1
            continue
        header_counties = counties[headers:headers + len(marks)]
        for county, mark in zip(header_counties, marks):
            if not mark.group().endswith(COUNTY_CODES.get(county, county[:4])):
                raise ValueError(f"{year} {contest}: county sequence mismatch at {county}: {line}")
        headers += len(marks)
        i += 1
        group_names = []
        while i < len(lines):
            candidate_line = lines[i]
            if not candidate_line.strip() or "OFFICE:" in candidate_line or HEADER_RE.search(candidate_line):
                break
            name = " ".join(candidate_line[:33].split())
            if not name or not re.search(r"\d", candidate_line[33:]):
                break
            group_names.append(name)
            if not names:
                pass
            assigned = {}
            for token in re.finditer(r"[\d,]+", candidate_line[33:]):
                end = token.end() + 33
                slot = min(range(len(marks)), key=lambda n: abs(end - (marks[n].start() + 6)))
                if slot in assigned or abs(end - (marks[slot].start() + 6)) > 3:
                    raise ValueError(f"{year} {contest}: ambiguous vote cell in {candidate_line!r}")
                assigned[slot] = int(token.group().replace(",", ""))
            for slot, county in enumerate(header_counties):
                county_votes[county][name] += assigned.get(slot, 0)
            i += 1
        if not names:
            names = group_names
        elif group_names != names:
            raise ValueError(f"{year} {contest}: candidate columns changed: {group_names}")
    if headers != len(counties) or len(county_votes) != len(counties):
        raise ValueError(f"{year} {contest}: parsed {headers} county columns, {len(county_votes)} counties")
    if len(names) < 2:
        raise ValueError(f"{year} {contest}: missing major-party candidate")
    reported_totals = {}
    for tail in lines[i:]:
        if "OFFICE:" in tail:
            break
        for name in names:
            match = re.fullmatch(rf"\s*{re.escape(name)}\s+([\d,]+)\s*", " ".join(tail.split()))
            if match:
                reported_totals[name] = int(match.group(1).replace(",", ""))
    for name in names:
        actual = sum(votes[name] for votes in county_votes.values())
        if reported_totals.get(name) != actual:
            raise ValueError(f"{year} {contest} {name}: counties sum to {actual}; report says {reported_totals.get(name)}")
    return county_votes, names


def main():
    county_names = [f["properties"]["name"].upper() for f in read(DATA / "atlas/counties.geojson")["features"]]
    county_by_code = {COUNTY_CODES.get(county, county[:4]): county for county in county_names}
    if len(county_by_code) != 120:
        raise ValueError("County report code collision")
    reference = (DATA / "2000s-general/2000_statewide_by_county.txt").read_text(encoding="cp1252")
    reference_codes = [mark.group()[1:] for line in reference.splitlines() for mark in HEADER_RE.finditer(line)][:120]
    counties = [county_by_code[code] for code in reference_codes]
    if len(set(counties)) != 120:
        raise ValueError("Incomplete reference county order")
    manifest_path = DATA / "contests/manifest.json"
    manifest = read(manifest_path)["files"]
    for year, source_url in REPORTS.items():
        path = DATA / "2000s-general" / f"{year}_statewide_by_county.txt"
        lines = path.read_text(encoding="cp1252").splitlines()
        for index, line in enumerate(lines):
            office_match = OFFICE_RE.search(line)
            if not office_match:
                continue
            office = office_match.group(1).strip()
            contest = OFFICES.get(office)
            if not contest:
                continue
            county_votes, candidates = parse_office(lines, index, counties, year, contest)
            # The reports order the Republican candidate first, except in 2000.
            dem_name, rep_name = (candidates[:2] if year == 2000 else candidates[1::-1])
            display_names = {"DEM": dem_name, "REP": rep_name}
            county_totals = {}
            for county in counties:
                candidates_votes = county_votes[county]
                county_totals[county] = decorate({
                    "DEM": candidates_votes[dem_name],
                    "REP": candidates_votes[rep_name],
                    "OTHER": sum(v for name, v in candidates_votes.items() if name not in (dem_name, rep_name)),
                }, display_names)
            # A county row keeps the existing app's statewide/region/county views
            # usable; its name has no precinct separator and cannot be matched as
            # an observed precinct result.
            rows = [{"year": year, "county": county, **county_totals[county]} for county in counties]
            filename = f"{contest}_{year}.json"
            write(DATA / "contests" / filename, {
                "year": year, "contest_type": contest,
                "meta": {
                    "source": source_url,
                    "source_status": "Kentucky SBE official election-night tally by county",
                    "geographic_resolution": "county",
                    "office": office,
                    "counties_with_results": len(counties),
                    "precinct_results_available": False,
                    "district_overlays_available": False,
                },
                "county_totals": county_totals,
                "rows": rows,
            })
            manifest = [entry for entry in manifest if not (entry["year"] == year and entry["contest_type"] == contest)]
            manifest.append({"year": year, "contest_type": contest, "file": filename, "rows": len(rows)})
            print(year, contest, len(counties), display_names)
    manifest.sort(key=lambda entry: (entry["year"], entry["contest_type"]))
    write(manifest_path, {"files": manifest})


if __name__ == "__main__":
    main()
