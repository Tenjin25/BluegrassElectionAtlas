"""Reconcile 2024 presidential district overlays with certified county returns."""

import csv
import re
from collections import Counter, defaultdict
from pathlib import Path

import pdfplumber
from shapely.geometry import shape
from shapely.strtree import STRtree

from build_contest_jsons import PARTIES, SCOPES, decorate, read, rounded_parts, write
from reconcile_2023_districts import county_districts, reconcile


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
JEFFERSON = DATA / "openelections-data-ky/2024/20241105__ky__general__precinct.csv"
REGISTRATION = JEFFERSON.with_name("voterstatsprecinct-November General 2024.pdf")
REGISTRATION_URL = "https://elect.ky.gov/Resources/Documents/voterstatsprecinct-November%20General%202024.pdf#page=72"
SCOTT = DATA / "2024-general/scott_president_precincts.csv"
DISTRICT_DIR = DATA / "district_contests"
MANIFEST = DISTRICT_DIR / "manifest.json"
CANDIDATES = {"DEM": "Kamala D. Harris", "REP": "Donald J. Trump"}
VOTE_FIELDS = {party: f"{party.lower()}_votes" for party in PARTIES}
JEFFERSON_OFFICES = {"congressional": "U.S. House", "state_house": "State House", "state_senate": "State Senate"}
ADDITIONAL_COUNTIES = {
    "congressional": {"ANDERSON": (3, 3), "BATH": (6, 6), "CARTER": (26, 26), "LOGAN": (103, 103), "NELSON": (124, 124)},
    "state_senate": {"BOONE": (8, 9), "FAYETTE": (40, 46), "KENTON": (90, 91), "WARREN": (152, 153)},
}
NON_VOTE_ROWS = {"contest totals", "under votes", "over votes"}
SCOTT_VOTES_URL = "https://akashic.app/county/21209/"
SCOTT_DISTRICTS_URL = "https://elect.ky.gov/Resources/Documents/voterstatsprecinct-November%20General%202024.pdf#page=142"


def registration_assignments(pdf, county, page_range):
    """Read the congressional, Senate, and House codes in the C-S-LD-SC column."""
    pattern = re.compile(r"^([A-Z0-9]+)\s+.+?\s+(\d+)-(\d+)-(\d+)-\d+\s+")
    assignments = defaultdict(dict)
    offices = ("U.S. House", "State Senate", "State House")
    first, last = page_range
    for page in pdf.pages[first - 1:last]:
        lines = (page.extract_text() or "").splitlines()
        if not any(re.fullmatch(rf"\d{{3}} {county}", line) for line in lines):
            raise ValueError(f"Unexpected county on registration page {page.page_number}")
        for line in lines:
            match = pattern.match(line)
            if not match:
                continue
            precinct, *codes = match.groups()
            for office, code in zip(offices, codes):
                if precinct in assignments[office]:
                    raise ValueError(f"Repeated {county} registration precinct: {precinct}")
                assignments[office][precinct] = str(int(code))
    return assignments


def precinct_returns(rows):
    votes_by_precinct = defaultdict(Counter)
    write_ins_by_precinct = Counter()
    for row in rows:
        if row["office"] != "President":
            continue
        candidate = row["candidate"].strip().casefold()
        if candidate in NON_VOTE_ROWS:
            continue
        precinct = row["precinct"]
        votes = int(row["votes"].replace(",", "") or 0)
        if candidate == "write-ins":
            write_ins_by_precinct[precinct] += votes
        else:
            party = row["party"] if row["party"] in ("DEM", "REP") else "OTHER"
            votes_by_precinct[precinct][party] += votes
    return votes_by_precinct, write_ins_by_precinct


def district_returns(precinct_votes, precinct_write_ins, assignment, certified_write_ins):
    by_district = defaultdict(Counter)
    write_ins_by_district = Counter()
    counts = Counter()
    for precinct, votes in precinct_votes.items():
        number = assignment[precinct]
        by_district[number].update(votes)
        write_ins_by_district[number] += precinct_write_ins[precinct]
        counts[number] += 1
    write_ins = precinct_write_ins.total()
    if write_ins:
        allocated = rounded_parts({
            number: certified_write_ins * votes / write_ins
            for number, votes in write_ins_by_district.items()
        })
        for number, votes in allocated.items():
            by_district[number]["OTHER"] += votes
    return by_district, counts


def jefferson_votes(certified, rows, registration):
    districts = {office: defaultdict(set) for office in JEFFERSON_OFFICES.values()}
    for row in rows:
        if row["office"] in districts:
            number = re.search(r"\d+", row["district"])
            if number:
                districts[row["office"]][row["precinct"]].add(str(int(number.group())))
    president = [row for row in rows if row["office"] == "President"]
    precinct_votes, precinct_write_ins = precinct_returns(rows)
    if set(precinct_votes) != {row["precinct"] for row in president}:
        raise ValueError("Some Jefferson precincts lack named presidential candidate rows")
    totals = sum(precinct_votes.values(), Counter())
    expected = certified["JEFFERSON"]
    for party, field in (("DEM", "dem_votes"), ("REP", "rep_votes")):
        if totals[party] != expected[field]:
            raise ValueError(f"Jefferson {party} precinct sum differs from certified county total")
    official_write_ins = expected["other_votes"] - totals["OTHER"]
    write_ins = precinct_write_ins.total()
    if not 0 <= official_write_ins <= write_ins:
        raise ValueError("Jefferson certified minor-candidate totals do not reconcile")
    # OpenElections' pooled write-in row exceeds the certified write-in total.
    # Allocate only the certified write-in count while preserving its county sum.
    recovered = {}
    counts = {}
    precinct_codes = {precinct: precinct.split()[0] for precinct in precinct_votes}
    if set(precinct_codes.values()) != set(registration["State Senate"]) or len(precinct_codes) != len(registration["State Senate"]):
        raise ValueError("Jefferson presidential and registration precinct codes differ")
    for scope, office in JEFFERSON_OFFICES.items():
        assignment = {precinct: registration[office][code] for precinct, code in precinct_codes.items()}
        ballot = districts[office]
        if not ballot or not set(ballot) <= set(assignment) or any(
            options != {assignment[precinct]} for precinct, options in ballot.items()
        ):
            raise ValueError(f"Jefferson {office} ballot and registration district assignments differ")
        if office != "State Senate" and set(ballot) != set(assignment):
            raise ValueError(f"Jefferson {office} ballot assignments are incomplete")
        by_district, counts[scope] = district_returns(precinct_votes, precinct_write_ins, assignment, official_write_ins)
        if sum(by_district.values(), Counter()) != Counter({party: expected[field] for party, field in VOTE_FIELDS.items()}):
            raise ValueError(f"Jefferson {office} district totals differ from certification")
        recovered[scope] = by_district
    return recovered, counts


def legacy_county_votes(atlas, layer, precincts, vtds, district_votes, counties):
    """Recover county contributions with the original VTD point assignment."""
    features = read(atlas / f"{layer}.geojson")["features"]
    tree = STRtree([shape(feature["geometry"]) for feature in features])
    totals = defaultdict(Counter)
    by_county = defaultdict(lambda: defaultdict(Counter))
    for geoid, votes in precincts.items():
        vtd = vtds[geoid]
        point = shape(vtd["geometry"]).representative_point()
        matches = [int(index) for index in tree.query(point) if tree.geometries[index].covers(point)]
        if not matches:
            raise ValueError(f"{layer}: cannot reproduce legacy assignment for VTD {geoid}")
        number = str(int(features[matches[0]]["properties"]["district"]))
        totals[number].update(votes)
        county = vtd["properties"]["county"].upper()
        if county in counties:
            by_county[county][number].update(votes)
    if totals != district_votes:
        raise ValueError(f"{layer}: replayed VTD assignments differ from legacy district votes")
    return by_county


def additional_county_votes(county, scope, rows, registration, certified):
    office = JEFFERSON_OFFICES[scope]
    precinct_votes, precinct_write_ins = precinct_returns(rows)
    if county == "FAYETTE":
        codes = {precinct: precinct.split("-", 1)[0] for precinct in precinct_votes}
    elif county == "KENTON":
        codes = {precinct: precinct.split()[0] for precinct in precinct_votes}
    elif county == "WARREN":
        # Some returns append a subprecinct suffix. The one-to-one check below
        # requires exactly one return code for each registered precinct.
        codes = {precinct: re.sub(r"^([A-Z]\d{3})[A-Z]$", r"\1", precinct) for precinct in precinct_votes}
    else:
        codes = {precinct: precinct for precinct in precinct_votes}
    if set(codes.values()) != set(registration[office]) or len(codes) != len(registration[office]):
        raise ValueError(f"{county}: presidential and registration precinct codes differ")
    assignment = {precinct: registration[office][code] for precinct, code in codes.items()}
    for row in rows:
        if row["office"] != office or not row["district"]:
            continue
        number = str(int(re.search(r"\d+", row["district"]).group()))
        precinct = row["precinct"]
        # Kenton's zero-vote A124 is coded 16 in the registration PDF and
        # appears on district 23's ballot, which agrees with the 2022 crosswalk.
        if county == "KENTON" and codes.get(precinct) == "A124" and number == "23":
            if not precinct_votes[precinct].total() and not precinct_write_ins[precinct]:
                assignment[precinct] = number
        if assignment.get(precinct) != number:
            raise ValueError(f"{county}: {office} ballot and registration district assignments differ")
    totals = sum(precinct_votes.values(), Counter())
    write_ins = precinct_write_ins.total()
    certified_write_ins = certified["OTHER"] - totals["OTHER"]
    # The Fayette compilation falls short of certification by 3 REP and 6 write-ins.
    expected_gap = Counter({"REP": 3, "OTHER": 6}) if county == "FAYETTE" else Counter()
    if county == "FAYETTE":
        certified_write_ins = write_ins
    totals["OTHER"] += certified_write_ins
    if not 0 <= certified_write_ins <= write_ins or Counter(certified) - totals != expected_gap or totals - Counter(certified):
        raise ValueError(f"{county}: precinct returns differ unexpectedly from certification")
    by_district, counts = district_returns(precinct_votes, precinct_write_ins, assignment, certified_write_ins)
    return by_district, counts, totals


def scott_votes(certified):
    with SCOTT.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 11 or len({row["precinct"] for row in rows}) != 11:
        raise ValueError("Expected all 11 unique 2024 Scott precincts")
    # The district codes are from the state board's September 2024 general-election report.
    house_62 = {"A101", "B100", "C101", "D100", "E101", "F100", "G101"}
    assignments = {row["precinct"]: row["house_district"] for row in rows}
    if set(assignments.values()) != {"62", "88"} or {
        precinct for precinct, district in assignments.items() if district == "62"
    } != house_62:
        raise ValueError("Scott House precinct assignments changed")
    totals = Counter()
    recovered = defaultdict(Counter)
    for row in rows:
        votes = {party: int(row[field]) for party, field in VOTE_FIELDS.items()}
        totals.update(votes)
        recovered[row["house_district"]].update(votes)
    for party, field in VOTE_FIELDS.items():
        if totals[party] != certified["SCOTT"][field]:
            raise ValueError(f"Scott {party} precinct sum differs from certified county total")
    return recovered, Counter(assignments.values())


def main():
    contest = read(DATA / "contests/president_2024.json")
    certified = contest["county_totals"]
    certified_votes = {
        county: {party: row[field] for party, field in VOTE_FIELDS.items()}
        for county, row in certified.items()
    }
    certified_two_party = sum(votes["DEM"] + votes["REP"] for votes in certified_votes.values())
    atlas = DATA / "atlas"
    mapped = read(atlas / "mapped_results.json")["contests"]["2024|President"]
    vtds = {
        feature["properties"]["geoid"]: feature
        for feature in read(atlas / "vtds.geojson")["features"]
    }
    matched_counties = defaultdict(Counter)
    matched_total = Counter()
    for geoid, votes in mapped["precincts"].items():
        matched_counties[vtds[geoid]["properties"]["county"].upper()].update(votes)
        matched_total.update(votes)
    membership = county_districts()
    source_counties = {"JEFFERSON"} | {county for counties in ADDITIONAL_COUNTIES.values() for county in counties}
    source_rows = defaultdict(list)
    with JEFFERSON.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            county = row["county"].upper()
            if county in source_counties:
                source_rows[county].append(row)
    with pdfplumber.open(REGISTRATION) as pdf:
        jeff_votes, jeff_counts = jefferson_votes(
            certified, source_rows["JEFFERSON"], registration_assignments(pdf, "JEFFERSON", (72, 86)),
        )
        other_recoveries = {
            scope: {
                county: additional_county_votes(
                    county, scope, source_rows[county], registration_assignments(pdf, county, pages),
                    certified_votes[county],
                )
                for county, pages in counties.items()
            }
            for scope, counties in ADDITIONAL_COUNTIES.items()
        }
    scott_by_district, scott_counts = scott_votes(certified)
    scott_sources = {
        number: {
            "county": "SCOTT", "precincts": count, "source": SCOTT.relative_to(ROOT).as_posix(),
            "precinct_results_url": SCOTT_VOTES_URL, "district_assignments_url": SCOTT_DISTRICTS_URL,
        }
        for number, count in sorted(scott_counts.items())
    }
    manifest = read(MANIFEST)
    pending = {}
    for scope, layer in SCOPES.items():
        filename = f"{scope}_president_2024.json"
        path = DISTRICT_DIR / filename
        district = read(path)
        district_votes = {
            str(int(number)): Counter(votes)
            for number, votes in mapped["districts"][layer].items()
        }
        if sum(district_votes.values(), Counter()) != matched_total:
            raise ValueError(f"{scope}: legacy district totals differ from mapped precinct totals")
        covered_counties = dict(matched_counties)
        note = (
            "Certified county residuals are assigned where the whole county lies in one 2022 district. "
            "Split-county residuals remain unassigned unless precinct returns identify their districts."
        )
        if scope in jeff_votes:
            additional = other_recoveries.get(scope, {})
            old_counties = legacy_county_votes(
                atlas, layer, mapped["precincts"], vtds, district_votes, {"JEFFERSON", *additional},
            )
            for by_district in old_counties.values():
                for number, votes in by_district.items():
                    district_votes[number].subtract(votes)
            for number, votes in jeff_votes[scope].items():
                district_votes.setdefault(number, Counter()).update(votes)
            covered_counties["JEFFERSON"] = Counter(certified_votes["JEFFERSON"])
            if additional:
                district["meta"]["additional_county_recoveries"] = {}
                for county, (by_district, counts, totals) in additional.items():
                    for number, votes in by_district.items():
                        district_votes.setdefault(number, Counter()).update(votes)
                    covered_counties[county] = totals
                    district["meta"]["additional_county_recoveries"][county] = {
                        "precincts_by_district": dict(sorted(counts.items(), key=lambda item: int(item[0]))),
                        "district_assignments_url": REGISTRATION_URL.split("#")[0] + f"#page={ADDITIONAL_COUNTIES[scope][county][0]}",
                    }
                note += " Additional county returns use precinct assignments from the state's 2024 registration report."
            assignment_source = {"district_assignments": JEFFERSON_OFFICES[scope]}
            if scope == "state_senate":
                assignment_source = {
                    "district_assignments": REGISTRATION.relative_to(ROOT).as_posix(),
                    "district_assignments_url": REGISTRATION_URL,
                }
                note += " Jefferson's state Senate assignments come from the Kentucky State Board of Elections registration report."
                note += " Fayette's precinct returns are short of certification by three Republican votes and six write-ins."
            district["meta"]["recovered_districts"] = {
                number: {
                    "county": "JEFFERSON", "precincts": jeff_counts[scope][number],
                    "source": JEFFERSON.relative_to(ROOT).as_posix(),
                    **assignment_source,
                }
                for number in sorted(jeff_counts[scope], key=int)
            }
            note += " Jefferson County uses same-election district assignments; certified Jefferson write-ins are allocated proportionally."
        if scope == "state_house":
            if matched_counties.get("SCOTT"):
                raise ValueError("House recovery would overlap the legacy district results")
            covered_counties["SCOTT"] = sum(scott_by_district.values(), Counter())
            for number, votes in scott_by_district.items():
                district_votes.setdefault(number, Counter()).update(votes)
            district["meta"]["recovered_districts"].update(scott_sources)
        reconciliation = reconcile(scope, district_votes, certified_votes, covered_counties, membership)
        if reconciliation["source_overages"]:
            raise ValueError(f"{scope}: mapped precinct votes exceed certification in some counties")
        totals = sum((Counter(votes) for votes in district_votes.values()), Counter())
        for party in PARTIES:
            official = sum(votes[party] for votes in certified_votes.values())
            unassigned = reconciliation["unresolved_votes"].get(party, 0)
            if totals[party] + unassigned != official:
                raise ValueError(f"{scope}: {party} district totals do not reconcile to certification")
        previous = district["general"]["results"]
        results = {}
        for number, votes in sorted(district_votes.items(), key=lambda item: int(item[0])):
            result = decorate(votes, CANDIDATES)
            color = result.pop("color")
            old = previous.get(number, {})
            if old.get("winner") == result["winner"]:
                color = old.get("competitiveness", {}).get("color", color)
            result["competitiveness"] = {"color": color}
            results[number] = result
        expected_count = {"congressional": 6, "state_house": 100, "state_senate": 38}[scope]
        if set(results) != {str(number) for number in range(1, expected_count + 1)}:
            raise ValueError(f"{scope}: expected all {expected_count} districts")
        district["general"]["results"] = results
        matched_two_party = totals["DEM"] + totals["REP"]
        coverage_pct = round(100 * matched_two_party / certified_two_party, 2)
        if coverage_pct == 100 and matched_two_party < certified_two_party:
            coverage_pct = round(100 * matched_two_party / certified_two_party, 5)
        district["meta"].update({
            "match_coverage_pct": coverage_pct,
            "district_two_party_coverage_pct": coverage_pct,
            "matched_two_party_votes": matched_two_party,
            "source_two_party_votes": certified_two_party,
            "county_totals_source": contest["meta"]["county_totals_source"],
            "county_reconciliation": reconciliation,
            "note": note,
        })
        entry = next(entry for entry in manifest["files"] if entry["file"] == filename)
        entry["districts"] = len(results)
        pending[path] = district
        print(f"2024 president {scope}: {matched_two_party:,} two-party votes ({coverage_pct}% of certification)")
    for path, district in pending.items():
        write(path, district)
    write(MANIFEST, manifest)


if __name__ == "__main__":
    main()
