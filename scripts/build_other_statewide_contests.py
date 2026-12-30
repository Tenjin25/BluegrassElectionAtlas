"""Publish Kentucky's five other statewide offices from 2011 through 2023."""

import csv
from decimal import Decimal, InvalidOperation
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import pdfplumber

from build_contest_jsons import decorate, read, rounded_parts, write
from reconcile_2023_districts import county_districts, reconcile


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
CONTESTS = DATA / "contests"
DISTRICTS = DATA / "district_contests"
OFFICES = {
    "Secretary of State": "secretary_of_state",
    "Attorney General": "attorney_general",
    "Auditor of Public Accounts": "auditor",
    "State Treasurer": "treasurer",
    "Commissioner of Agriculture": "agriculture_commissioner",
}
SCOPES = {"congressional": "congress", "state_house": "house", "state_senate": "senate"}
CERT_PAGES = {
    "secretary_of_state": range(8, 13),
    "attorney_general": range(14, 19),
    "auditor": range(20, 25),
    "treasurer": range(26, 31),
    "agriculture_commissioner": range(32, 37),
}
CERT_CANDIDATES = {
    "secretary_of_state": {"DEM": 'Charles "Buddy" Wheatley', "REP": "Michael Adams"},
    "attorney_general": {"DEM": "Pamela Stevenson", "REP": "Russell Coleman"},
    "auditor": {"DEM": 'Kimberley "Kim" Reeder', "REP": "Allison Ball"},
    "treasurer": {"DEM": "Michael Bowman", "REP": "Mark H. Metcalf"},
    "agriculture_commissioner": {"DEM": "Sierra J. Enlow", "REP": "Jonathan Shell"},
}


def certified_2023(counties):
    output = {contest: {} for contest in CERT_PAGES}
    with pdfplumber.open(DATA / "2023-general/2023_general_certification.pdf") as pdf:
        for contest, pages in CERT_PAGES.items():
            for page in pages:
                for line in (pdf.pages[page].extract_text() or "").splitlines():
                    match = re.fullmatch(r"([A-Za-z]+)\s+([\d,]+)\s+([\d,]+)(?:\s+([\d,]+))?", line)
                    if match and match.group(1).upper() in counties:
                        name = match.group(1).upper()
                        output[contest][name] = {
                            "REP": int(match.group(2).replace(",", "")),
                            "DEM": int(match.group(3).replace(",", "")),
                            "OTHER": int((match.group(4) or "0").replace(",", "")),
                        }
            if set(output[contest]) != counties:
                raise ValueError(f"Incomplete 2023 certification: {contest} {len(output[contest])} counties")
    return output


def source_rows(year):
    base = DATA / "openelections-data-ky" / str(year)
    if year == 2023:
        paths = sorted((base / "General").glob("*precinct.csv"))
    else:
        paths = sorted(base.glob("*__general*precinct.csv"))
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            yield from csv.DictReader(handle)


def main(years=(2011, 2015, 2019, 2023)):
    vtds = {
        f"{feature['properties']['county'].upper()} - {feature['properties']['precinct'].upper()}": feature['properties']['geoid']
        for feature in read(DATA / "atlas/vtds.geojson")["features"]
    }
    counties = {f["properties"]["name"].upper() for f in read(DATA / "atlas/counties.geojson")["features"]}
    crosswalk = defaultdict(lambda: defaultdict(list))
    with (DATA / "crosswalks/vtd_to_district_2022.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            crosswalk[row["layer"]][row["vtd_geoid"]].append((str(int(row["district_num"])), float(row["weight"])))
    official = certified_2023(counties) if 2023 in years else {}
    district_membership = county_districts() if 2023 in years else {}
    contest_manifest = read(CONTESTS / "manifest.json")["files"]
    district_manifest = read(DISTRICTS / "manifest.json")["files"]
    for year in years:
        offices = dict(OFFICES)
        if year == 2019:
            offices["Governor"] = "governor"
        precinct_votes = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(int))))
        candidate_votes = defaultdict(lambda: defaultdict(Counter))
        for row in source_rows(year):
            office_name = row.get("office", "")
            if year == 2019 and office_name == "Governor and Lieutenant Governor":
                office_name = "Governor"
            contest = offices.get(office_name)
            party = row.get("party", "").strip().upper()
            if contest is None or party not in ("DEM", "REP", "LIB") or (party == "LIB" and year != 2019):
                continue
            if party == "LIB":
                party = "OTHER"
            if not row.get("candidate", "").strip():
                continue
            precinct = row.get("precinct", "").strip().upper()
            if precinct in ("TOTAL", "TOTALS"):
                continue
            try:
                number = Decimal(row["votes"].replace(",", ""))
                if not number.is_finite() or number != number.to_integral_value():
                    raise ValueError("Non-integral vote count")
                votes = int(number)
            except (ValueError, KeyError, AttributeError, InvalidOperation):
                continue
            if votes < 0:
                continue
            county = row["county"].strip().upper()
            if county not in counties:
                continue
            precinct_votes[contest][county][precinct][party] += votes
            candidate_votes[contest][party][row["candidate"].strip().title()] += votes
        for office, contest in offices.items():
            by_county = precinct_votes[contest]
            if year == 2023:
                county_totals_raw = official[contest]
                names = CERT_CANDIDATES[contest]
            else:
                county_totals_raw = {
                    county: {party: sum(v.get(party, 0) for v in precincts.values()) for party in ("DEM", "REP", "OTHER")}
                    for county, precincts in by_county.items()
                }
                names = {party: candidate_votes[contest][party].most_common(1)[0][0] for party in ("DEM", "REP")}
            if year == 2019 and contest == "governor":
                names = {"DEM": "Andy Beshear", "REP": "Matthew G. Bevin"}
            if year == 2019 and set(county_totals_raw) != counties:
                raise ValueError(f"Incomplete 2019 {contest}: {sorted(counties - set(county_totals_raw))}")
            county_totals = {county: decorate(votes, names) for county, votes in sorted(county_totals_raw.items())}
            rows = []
            district_float = {scope: defaultdict(lambda: defaultdict(float)) for scope in SCOPES}
            matched_counties = defaultdict(lambda: defaultdict(int))
            source_votes = 0
            matched_votes = 0
            unmatched_keys = 0
            for county, precincts in sorted(by_county.items()):
                for precinct, votes in sorted(precincts.items()):
                    rows.append({"year": year, "county": f"{county} - {precinct}", **decorate(votes, names)})
                    n = votes.get("DEM", 0) + votes.get("REP", 0)
                    source_votes += n
                    key = f"{county} - {precinct}"
                    geoid = vtds.get(key)
                    if geoid is None:
                        prefix = re.match(r"^[A-Z]\d{3}[A-Z]?", precinct)
                        if prefix:
                            geoid = vtds.get(f"{county} - {prefix.group()}")
                    if geoid is None:
                        unmatched_keys += 1
                        continue
                    matched_votes += n
                    for party in ("DEM", "REP", "OTHER"):
                        matched_counties[county][party] += votes.get(party, 0)
                    for scope, layer in SCOPES.items():
                        for district, weight in crosswalk[layer][geoid]:
                            for party in ("DEM", "REP", "OTHER"):
                                district_float[scope][district][party] += votes.get(party, 0) * weight
            meta = {
                "source": "data/openelections-data-ky" if year != 2023 else "data/openelections-data-ky/2023/General",
                "source_status": "certified county totals; partial precinct coverage" if year == 2023 else "OpenElections precinct compilation",
                "office": office,
                "district_lines_year": 2022,
                "match_coverage_pct": round(100 * matched_votes / source_votes, 2) if source_votes else 0,
                "matched_two_party_votes": matched_votes,
                "source_two_party_votes": source_votes,
                "unmatched_precinct_keys": unmatched_keys,
                "counties_with_precinct_results": len(by_county),
            }
            if year == 2023:
                meta["county_totals_source"] = "data/2023-general/2023_general_certification.pdf"
                meta["missing_precinct_counties"] = sorted(counties - set(by_county))
            contest_filename = f"{contest}_{year}.json"
            write(CONTESTS / contest_filename, {
                "year": year, "contest_type": contest, "meta": meta,
                "county_totals": county_totals, "rows": rows,
            })
            contest_manifest = [e for e in contest_manifest if not (e["year"] == year and e["contest_type"] == contest)]
            contest_manifest.append({"year": year, "contest_type": contest, "file": contest_filename, "rows": len(rows)})
            for scope in SCOPES:
                reconciliation = None
                if year == 2023:
                    reconciliation = reconcile(scope, district_float[scope], county_totals_raw, matched_counties, district_membership)
                allocated = {district: {} for district in district_float[scope]}
                for party in ("DEM", "REP", "OTHER"):
                    rounded = rounded_parts({district: votes.get(party, 0) for district, votes in district_float[scope].items()})
                    for district, value in rounded.items():
                        allocated[district][party] = value
                results = {}
                for district in sorted(allocated, key=int):
                    item = decorate(allocated[district], names)
                    item["competitiveness"] = {"color": item.pop("color")}
                    results[district] = item
                filename = f"{scope}_{contest}_{year}.json"
                district_meta = {**meta, "district_lines_label": "2022 lines"}
                if reconciliation is not None:
                    district_meta["county_reconciliation"] = reconciliation
                    total_two_party = sum(v["DEM"] + v["REP"] for v in allocated.values())
                    certified_two_party = sum(v.get("DEM", 0) + v.get("REP", 0) for v in county_totals_raw.values())
                    district_meta["match_coverage_pct"] = round(100 * total_two_party / certified_two_party, 2)
                    district_meta["matched_two_party_votes"] = total_two_party
                    district_meta["source_two_party_votes"] = certified_two_party
                    district_meta["note"] = "Certified county residuals are assigned to districts only where the whole county lies in one 2022 district; split-county residuals remain unassigned. Precinct rows remain partial."
                write(DISTRICTS / filename, {
                    "year": year, "scope": scope, "contest_type": contest,
                    "meta": district_meta,
                    "general": {"results": results},
                })
                district_manifest = [e for e in district_manifest if not (e["year"] == year and e["scope"] == scope and e["contest_type"] == contest)]
                district_manifest.append({"year": year, "scope": scope, "contest_type": contest,
                                          "file": filename, "districts": len(results),
                                          "district_lines_year": 2022, "district_lines_label": "2022 lines"})
            print(year, contest, len(county_totals), len(rows), meta["match_coverage_pct"])
    contest_manifest.sort(key=lambda entry: (entry["year"], entry["contest_type"]))
    district_manifest.sort(key=lambda entry: (entry["year"], entry["contest_type"], entry["scope"]))
    write(CONTESTS / "manifest.json", {"files": contest_manifest})
    write(DISTRICTS / "manifest.json", {"files": district_manifest})


if __name__ == "__main__":
    main()
