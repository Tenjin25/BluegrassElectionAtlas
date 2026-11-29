"""Replace incomplete 2024 presidential county sums with certified returns."""

import re
from collections import defaultdict
from pathlib import Path

import pdfplumber

from build_contest_jsons import decorate, read, write


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PDF = DATA / "2024-general/2024_general_certification.pdf"
CONTEST = DATA / "contests/president_2024.json"
SOURCE_URL = (
    "https://elect.ky.gov/results/2020-2029/Documents/"
    "2024%20General%20Election%20Certification%20as%20Amended%20on%20December%209th%202024.pdf"
)
CANDIDATES = {"DEM": "Kamala D. Harris", "REP": "Donald J. Trump"}


def certified_counties(counties):
    results = {}
    statewide = None
    with pdfplumber.open(PDF) as pdf:
        for page in pdf.pages[1:7]:
            for line in (page.extract_text() or "").splitlines():
                parts = line.split()
                if not parts:
                    continue
                if parts[0].upper() in counties and len(parts) > 1 and re.fullmatch(r"[\d,]+", parts[1]):
                    if len(parts) != 18 or not all(re.fullmatch(r"[\d,]+", part) for part in parts[1:]):
                        raise ValueError(f"Unexpected 2024 presidential county row: {line}")
                    values = [int(part.replace(",", "")) for part in parts[1:]]
                    results[parts[0].upper()] = {
                        "REP": values[0], "DEM": values[1], "OTHER": sum(values[2:]),
                    }
                elif parts[:2] == ["Total", "Votes"]:
                    statewide = [int(part.replace(",", "")) for part in parts[2:]]
    if set(results) != counties or statewide is None or len(statewide) != 17:
        raise ValueError(f"Incomplete 2024 presidential certification: {len(results)} counties")
    for index, party in enumerate(("REP", "DEM", "OTHER")):
        expected = statewide[index] if party != "OTHER" else sum(statewide[2:])
        actual = sum(votes[party] for votes in results.values())
        if actual != expected:
            raise ValueError(f"2024 {party} county sum {actual} differs from certification {expected}")
    return results


def main():
    counties = {f["properties"]["name"].upper() for f in read(DATA / "atlas/counties.geojson")["features"]}
    official = certified_counties(counties)
    contest = read(CONTEST)
    precinct = defaultdict(lambda: defaultdict(int))
    for row in contest["rows"]:
        county = row["county"].split(" - ", 1)[0].upper()
        for party, field in (("DEM", "dem_votes"), ("REP", "rep_votes"), ("OTHER", "other_votes")):
            precinct[county][party] += row[field]
    incomplete = sorted(
        county for county in precinct
        if any(precinct[county][party] != official[county][party] for party in ("DEM", "REP"))
    )
    contest["county_totals"] = {
        county: decorate(official[county], CANDIDATES) for county in sorted(counties)
    }
    contest["meta"].update({
        "source_status": "certified county totals; incomplete precinct compilation",
        "county_totals_source": str(PDF.relative_to(ROOT)).replace("\\", "/"),
        "official_source_url": SOURCE_URL,
        "official_two_party_votes": sum(v["DEM"] + v["REP"] for v in official.values()),
        "counties_with_precinct_results": len(precinct),
        "missing_precinct_counties": sorted(counties - set(precinct)),
        "counties_with_incomplete_precinct_totals": incomplete,
        "note": "County totals are certified. Precinct rows and 2022-line district overlays remain partial OpenElections estimates.",
    })
    write(CONTEST, contest)
    print(f"2024 president: {len(official)} certified counties, {len(precinct)} precinct-source counties, {len(incomplete)} incomplete county precinct sums")


if __name__ == "__main__":
    main()
