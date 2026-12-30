"""Add certified 2020 vote residuals to the current Kentucky legislative overlays."""

import math
import re
from pathlib import Path

import pdfplumber

from build_contest_jsons import PARTIES, SCOPES, decorate, read, rounded_parts, write
from reconcile_2023_districts import county_districts, reconcile


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
CERTIFICATION = DATA / "2020-general/2020_general_certification.pdf"
CERTIFICATION_URL = "https://elect.ky.gov/results/2020-2029/Documents/2020%20General%20Election%20Results.pdf"
CONTESTS = {
    "president": ("president_2020.json", slice(1, 6), 16),
    "us_senate": ("senate_2020.json", slice(7, 10), 8),
}
SCOPES_TO_UPDATE = ("state_house", "state_senate")


def certified_counties(pages, counties, column_count):
    rows = {}
    statewide = None
    for page in pages:
        for line in (page.extract_text() or "").splitlines():
            words = line.split()
            if not words:
                continue
            county = words[0].upper()
            if county in counties and len(words) > 1 and re.fullmatch(r"[\d,]+", words[1]):
                if county in rows:
                    raise ValueError(f"Repeated county in the 2020 certification: {county}")
                rows[county] = words[1:]
            elif words[:2] == ["Total", "Votes"]:
                if statewide is not None:
                    raise ValueError("Repeated statewide total in the 2020 certification")
                statewide = words[2:]
    if set(rows) != counties or statewide is None:
        raise ValueError("The 2020 certification must contain every county and the statewide total")

    def values(fields):
        if len(fields) != column_count or any(not re.fullmatch(r"[\d,]+", field) for field in fields):
            raise ValueError(f"Unexpected 2020 certification row: {fields}")
        return [int(field.replace(",", "")) for field in fields]

    table = {county: values(fields) for county, fields in rows.items()}
    if [sum(row[i] for row in table.values()) for i in range(column_count)] != values(statewide):
        raise ValueError("2020 candidate-by-county returns do not add up to the certified statewide totals")
    return {county: {"REP": row[0], "DEM": row[1], "OTHER": sum(row[2:])} for county, row in table.items()}


def reconcile_overlay(contest, scope, source, certified, membership):
    path = DATA / "district_contests" / f"{scope}_{contest}_2020.json"
    payload = read(path)
    base = source["districts"][SCOPES[scope]]
    district_votes = {str(int(number)): dict(votes) for number, votes in base.items()}
    for party in PARTIES:
        mapped = sum(row[party] for row in district_votes.values())
        vest = sum(row[party] for row in source["counties"].values())
        if not math.isclose(mapped, vest, rel_tol=0, abs_tol=0.001):
            raise ValueError(f"{contest} {scope}: {party} votes do not survive the district crosswalk")
    audit = reconcile(scope, district_votes, certified, source["counties"], membership)
    if audit["source_overages"]:
        raise ValueError(f"{contest} {scope}: VEST counts exceed certification")
    allocated = {
        party: rounded_parts({number: row[party] for number, row in district_votes.items()})
        for party in PARTIES
    }
    for party, district_counts in allocated.items():
        official = sum(row[party] for row in certified.values())
        if sum(district_counts.values()) + audit["unresolved_votes"].get(party, 0) != official:
            raise ValueError(f"{contest} {scope}: assigned and unresolved {party} votes do not reconcile")
    previous = payload["general"]["results"]
    if set(previous) != set(district_votes):
        raise ValueError(f"{contest} {scope}: published district IDs differ from the source")
    for number, old in previous.items():
        result = decorate({party: allocated[party][number] for party in PARTIES}, {
            "DEM": old["dem_candidate"], "REP": old["rep_candidate"],
        })
        color = result.pop("color")
        result["competitiveness"] = old["competitiveness"] if old["winner"] == result["winner"] else {"color": color}
        previous[number] = result
    added = audit["added_votes"].get("OTHER", 0)
    unresolved = audit["unresolved_votes"].get("OTHER", 0)
    payload["meta"].update({
        "district_two_party_coverage_pct": 100.0,
        "county_totals_source": CERTIFICATION.relative_to(ROOT).as_posix(),
        "official_totals_source": CERTIFICATION_URL,
        "county_reconciliation": audit,
        "note": (
            "District totals use VEST precinct estimates on the 2022 lines. "
            f"Certified county returns add {added:,} minor-candidate and write-in votes where a county lies wholly inside one district. "
            f"{unresolved:,} such votes in split counties remain unassigned."
        ),
    })
    return path, payload, added, unresolved


def main():
    membership = county_districts()
    pending = []
    with pdfplumber.open(CERTIFICATION) as pdf:
        for contest, (filename, pages, columns) in CONTESTS.items():
            source = read(DATA / "atlas" / filename)
            county_totals = source["counties"]
            certified = certified_counties(pdf.pages[pages], set(county_totals), columns)
            for county, votes in county_totals.items():
                if any(votes[party] != certified[county][party] for party in ("DEM", "REP")):
                    raise ValueError(f"{contest}: {county} major-party returns differ from certification")
            for scope in SCOPES_TO_UPDATE:
                pending.append(reconcile_overlay(contest, scope, source, certified, membership))
    for path, payload, added, unresolved in pending:
        write(path, payload)
        print(f"{path.name}: {added:,} certified votes added, {unresolved:,} unassigned")


if __name__ == "__main__":
    main()
