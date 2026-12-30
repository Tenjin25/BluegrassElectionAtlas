"""Publish the active, NC-style contest slices in data/contests directories."""

import json
import math
import csv
import re
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ATLAS = ROOT / "data" / "atlas"
PARTIES = ("DEM", "REP", "OTHER")
SCOPES = {"congressional": "congress", "state_house": "house", "state_senate": "senate"}
SEAT_RACE_SCOPE = {
    "us_house": "congressional",
    "state_house": "state_house",
    "state_senate": "state_senate",
}


def keep_district_entry(entry):
    contest_type = entry["contest_type"]
    if contest_type not in SEAT_RACE_SCOPE:
        return True
    return entry["year"] >= 2022 and entry["scope"] == SEAT_RACE_SCOPE[contest_type]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def rounded_parts(values):
    """Round a set of weighted vote counts while preserving its rounded total."""
    floors = {key: math.floor(max(0, value)) for key, value in values.items()}
    remaining = round(sum(values.values())) - sum(floors.values())
    order = sorted(values, key=lambda key: (-(values[key] - floors[key]), str(key)))
    for key in order[:remaining]:
        floors[key] += 1
    return floors


def decorate(votes, candidates):
    dem = int(votes.get("DEM", 0))
    rep = int(votes.get("REP", 0))
    other = int(votes.get("OTHER", 0))
    total = dem + rep + other
    margin = rep - dem
    pct = round(100 * margin / total, 4) if total else 0
    winner = "REP" if margin > 0 else "DEM" if margin < 0 else "TIE"
    color = "#cb181d" if winner == "REP" else "#6baed6" if winner == "DEM" else "#bdbdbd"
    return {
        "dem_votes": dem, "rep_votes": rep, "other_votes": other,
        "total_votes": total,
        "dem_candidate": candidates["DEM"], "rep_candidate": candidates["REP"],
        "margin": margin, "margin_pct": pct, "winner": winner, "color": color,
    }


def normalize_office(raw):
    name = raw.strip().casefold()
    if name in ("president", "u.s. senate", "u.s senate", "u.s. house", "u.s house", "us representative", "state house", "state senate"):
        return {"u.s senate": "U.S. Senate", "u.s house": "U.S. House", "us representative": "U.S. House"}.get(name, name.title().replace("U.S.", "U.S."))
    if name in ("governor", "governor and lieutenant governor"):
        return "Governor"
    if name.startswith("state representative"):
        return "State House"
    return None


def candidate_label(names, votes):
    names = {name for name, count in names.items() if count > 0 and name.strip()}
    if len(names) == 1:
        name = next(iter(names)).title()
        name = re.sub(r"\bMc([a-z])", lambda match: "Mc" + match.group(1).upper(), name)
        name = re.sub(r"\b(Iii|Ii|Iv)\b", lambda match: match.group().upper(), name)
        return name
    if len(names) > 1:
        return "Multiple candidates"
    return "No candidate" if votes == 0 else "Unknown candidate"


def candidate_index(raw_results):
    indexed = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(int)))))
    # key: contest -> level -> geography -> party -> candidate vote count
    for year, paths in raw_results["sources"].items():
        for source_path in paths:
            with (ROOT / source_path).open(encoding="utf-8-sig", newline="") as handle:
                for row in csv.DictReader(handle):
                    office = normalize_office(row.get("office", ""))
                    party = row.get("party", "").strip().upper()
                    candidate = row.get("candidate", "").strip()
                    if office is None or party not in ("DEM", "REP") or not candidate:
                        continue
                    try:
                        votes = int(row["votes"].replace(",", ""))
                    except (ValueError, KeyError, AttributeError):
                        continue
                    if votes <= 0:
                        continue
                    contest = f"{year}|{office}"
                    county = row["county"].strip().casefold()
                    precinct = row["precinct"].strip().casefold()
                    district_text = row.get("district", "").strip()
                    district_match = re.search(r"\d+", district_text)
                    district = str(int(district_match.group())) if district_match else ""
                    for level, key in (("precinct", f"{county}|{precinct}"), ("county", county), ("state", "state")):
                        indexed[contest][level][key][party][candidate] += votes
                    if district:
                        indexed[contest]["district"][district][party][candidate] += votes
    return indexed


def candidates_for(index, level, key, votes):
    names = index[level].get(key, {})
    return {
        party: candidate_label(names.get(party, {}), votes.get(party, 0))
        for party in ("DEM", "REP")
    }


def migrate_legacy(directory):
    source = ATLAS / directory
    target = ROOT / "data" / directory
    target.mkdir(parents=True, exist_ok=True)
    return target, read(source / "manifest.json")["files"]


def main():
    contest_dir, contest_manifest = migrate_legacy("contests")
    # Seat races belong to their own district lines, not the county/precinct
    # aggregation manifest. Keep only statewide offices in this directory.
    contest_manifest = [entry for entry in contest_manifest if entry["contest_type"] not in SEAT_RACE_SCOPE]
    district_dir, district_manifest = migrate_legacy("district_contests")
    district_manifest = [entry for entry in district_manifest if keep_district_entry(entry)]
    mapped_legacy = read(ATLAS / "mapped_results.json")["contests"]
    candidate_sources = candidate_index(read(ATLAS / "results.json"))
    office_names = {
        "president": "President", "us_senate": "U.S. Senate",
        "governor": "Governor", "us_house": "U.S. House",
        "state_house": "State House", "state_senate": "State Senate",
    }
    for entry in contest_manifest:
        year, contest_type = entry["year"], entry["contest_type"]
        raw = read(ATLAS / "contests" / entry["file"])
        mapped = mapped_legacy[f"{year}|{office_names[contest_type]}"]
        names = candidate_sources[f"{year}|{office_names[contest_type]}"]
        cov = mapped["coverage"]
        meta = {
            "source": "data/atlas/results.json",
            "office": office_names[contest_type],
            "district_lines_year": 2022,
            "match_coverage_pct": round(100 * cov["matched_two_party_votes"] / max(1, cov["source_two_party_votes"]), 2),
            "matched_two_party_votes": cov["matched_two_party_votes"],
            "source_two_party_votes": cov["source_two_party_votes"],
            "unmatched_precinct_keys": cov["unmatched_precincts"],
        }
        county_totals = {
            county.upper(): decorate(votes, candidates_for(names, "county", county, votes))
            for county, votes in sorted(mapped["counties"].items())
        }
        rows = []
        for row in raw["rows"]:
            county, precinct = row["county"].split(" - ", 1)
            votes = {"DEM": row["dem_votes"], "REP": row["rep_votes"], "OTHER": row.get("other_votes", 0)}
            rows.append({
                "year": year, "county": f"{county.upper()} - {precinct}",
                **decorate(votes, candidates_for(names, "precinct", f"{county.casefold()}|{precinct.casefold()}", votes)),
            })
        write(contest_dir / entry["file"], {
            "year": year, "contest_type": contest_type,
            "meta": meta, "county_totals": county_totals, "rows": rows,
        })
    for entry in district_manifest:
        year, contest_type, scope = entry["year"], entry["contest_type"], entry["scope"]
        mapped = mapped_legacy[f"{year}|{office_names[contest_type]}"]
        names = candidate_sources[f"{year}|{office_names[contest_type]}"]
        cov = mapped["coverage"]
        results = {}
        for district, votes in sorted(mapped["districts"][SCOPES[scope]].items(), key=lambda item: int(item[0])):
            if contest_type in ("president", "governor", "us_senate"):
                candidate_names = candidates_for(names, "state", "state", votes)
            elif year >= 2022 and scope == "congressional" and contest_type == "us_house":
                candidate_names = candidates_for(names, "district", str(int(district)), votes)
            elif year >= 2022 and scope == contest_type:
                candidate_names = candidates_for(names, "district", str(int(district)), votes)
            else:
                candidate_names = {party: "Varies by source district" if votes.get(party, 0) else "No candidate" for party in ("DEM", "REP")}
            candidate_names = {
                party: "Varies by source district" if name == "Unknown candidate" else name
                for party, name in candidate_names.items()
            }
            result = decorate(votes, candidate_names)
            result["competitiveness"] = {"color": result.pop("color")}
            results[str(int(district))] = result
        write(district_dir / entry["file"], {
            "year": year, "scope": scope, "contest_type": contest_type,
            "meta": {
                "source": "data/atlas/mapped_results.json",
                "office": office_names[contest_type],
                "match_coverage_pct": round(100 * cov["matched_two_party_votes"] / max(1, cov["source_two_party_votes"]), 2),
                "district_lines_year": 2022, "district_lines_label": "2022 lines",
            },
            "general": {"results": results},
        })
    by_geoid = {
        feature["properties"]["geoid"]: feature["properties"]
        for feature in read(ATLAS / "vtds.geojson")["features"]
    }
    elections = [
        (2020, "president", "president_2020.json", {"DEM": "Joseph R. Biden", "REP": "Donald J. Trump"}),
        (2020, "us_senate", "senate_2020.json", {"DEM": "Amy McGrath", "REP": "Mitch McConnell"}),
        (2023, "governor", "governor_2023.json", {"DEM": "Andy Beshear", "REP": "Daniel Cameron"}),
        (2026, "us_senate", "senate_2026_unofficial.json", {"DEM": "Charles Booker", "REP": "Andy Barr"}),
    ]
    for year, contest_type, source_name, candidates in elections:
        source = read(ATLAS / source_name)
        coverage = source["coverage"]
        source_total = coverage["source_two_party_votes"]
        matched = source_total - coverage["unmatched_two_party_votes"]
        coverage_pct = round(100 * matched / source_total, 2)
        meta = {
            "source": source.get("source", source.get("source_dir")),
            "source_status": source.get("status", "certified county totals; incomplete precinct results" if year == 2023 else "unofficial"),
            "target_precincts": "2020 VTDs",
            "district_lines_year": 2022,
            "match_coverage_pct": coverage_pct,
            "matched_two_party_votes": matched,
            "source_two_party_votes": source_total,
            "unmatched_precinct_keys": coverage["unmatched_precinct_keys"],
        }
        if year == 2020:
            meta["reporting_units_source"] = "data/2020-general/ky_2020.zip"
            meta["vtd_estimates_source"] = "data/2020-general/ky_2020_vtd_estimates.zip"
            meta["source_documentation"] = "https://election.lab.ufl.edu/data-downloads/resultsdata/2020/precinct/documentation.txt"
            meta["official_totals_source"] = "https://elect.ky.gov/results/2020-2029/Documents/2020%20General%20Election%20Results.pdf"
            meta["note"] = "County major-party totals match certified results. VTD and 2022-line district votes are VEST estimates because most 2020 returns were not reported by precinct. Other votes omit write-ins and minor candidates absent from VEST."
        elif year == 2023:
            meta["missing_precinct_counties"] = coverage["missing_counties"]
            meta["county_totals_source"] = "data/2023-general/certified_governor_counties.csv"
            meta["note"] = "County totals are certified. Precinct rows and districts omit unmatched 2023 precincts and four counties without complete precinct files."
        else:
            meta["bridge"] = "data/crosswalks/precinct_2026_to_vtd20.csv"
            meta["aliases"] = "data/crosswalks/precinct_2026_aliases.csv"
            meta["note"] = "2026 precinct votes are estimated on 2020 VTDs using area overlap; results are unofficial."

        county_totals = {
            county: decorate(votes, candidates)
            for county, votes in sorted(source["counties"].items())
        }
        precinct_votes = source["precincts"]
        # The 2026 bridge creates fractional VTD allocations. Preserve each
        # county-party's whole-vote sum when publishing the row contract.
        rows_by_county = defaultdict(dict)
        for geoid, votes in precinct_votes.items():
            props = by_geoid.get(geoid)
            if props is None:
                raise ValueError(f"Unknown VTD GEOID: {geoid}")
            rows_by_county[props["county"].upper()][geoid] = votes
        rounded = {}
        for county, precincts in rows_by_county.items():
            rounded.update({geoid: {} for geoid in precincts})
            for party in PARTIES:
                allocated = rounded_parts({key: votes.get(party, 0) for key, votes in precincts.items()})
                for geoid, value in allocated.items():
                    rounded[geoid][party] = value
        rows = []
        for geoid in sorted(rounded):
            props = by_geoid[geoid]
            rows.append({
                "year": year,
                "county": f"{props['county'].upper()} - {props['precinct']}",
                **decorate(rounded[geoid], candidates),
            })
        filename = f"{contest_type}_{year}.json"
        write(contest_dir / filename, {
            "year": year, "contest_type": contest_type,
            "meta": meta, "county_totals": county_totals, "rows": rows,
        })
        contest_manifest.append({"year": year, "contest_type": contest_type, "file": filename, "rows": len(rows)})

        if year == 2023:
            from reconcile_2023_districts import county_districts, reconcile
            district_membership = county_districts()
            matched_counties = defaultdict(lambda: defaultdict(int))
            for geoid, votes in precinct_votes.items():
                county = by_geoid[geoid]["county"].upper()
                for party in PARTIES:
                    matched_counties[county][party] += int(votes.get(party, 0))
        for scope, source_scope in SCOPES.items():
            raw_results = source["districts"][source_scope]
            reconciliation = None
            if year == 2023:
                reconciliation = reconcile(scope, raw_results, source["counties"], matched_counties, district_membership)
            allocated = {key: {} for key in raw_results}
            for party in PARTIES:
                rounded_party = rounded_parts({key: votes.get(party, 0) for key, votes in raw_results.items()})
                for key, value in rounded_party.items():
                    allocated[key][party] = value
            results = {}
            for district in sorted(allocated, key=int):
                result = decorate(allocated[district], candidates)
                result["competitiveness"] = {"color": result.pop("color")}
                results[str(int(district))] = result
            district_filename = f"{scope}_{contest_type}_{year}.json"
            district_meta = {**meta, "district_lines_label": "2022 lines"}
            if reconciliation is not None:
                district_meta["county_reconciliation"] = reconciliation
                total_two_party = sum(v["DEM"] + v["REP"] for v in allocated.values())
                certified_two_party = sum(v.get("DEM", 0) + v.get("REP", 0) for v in source["counties"].values())
                district_meta["match_coverage_pct"] = round(100 * total_two_party / certified_two_party, 2)
                district_meta["matched_two_party_votes"] = total_two_party
                district_meta["source_two_party_votes"] = certified_two_party
                district_meta["note"] = "Certified county residuals are assigned to districts only where the whole county lies in one 2022 district; split-county residuals remain unassigned. Precinct rows remain partial."
            write(district_dir / district_filename, {
                "year": year, "scope": scope, "contest_type": contest_type,
                "meta": district_meta,
                "general": {"results": results},
            })
            district_manifest.append({
                "year": year, "scope": scope, "contest_type": contest_type,
                "file": district_filename, "districts": len(results),
                "district_lines_year": 2022, "district_lines_label": "2022 lines",
            })
    contest_manifest.sort(key=lambda entry: (entry["year"], entry["contest_type"]))
    district_manifest.sort(key=lambda entry: (entry["year"], entry["contest_type"], entry["scope"]))
    write(contest_dir / "manifest.json", {"files": contest_manifest})
    write(district_dir / "manifest.json", {"files": district_manifest})
    # The three seat-race series use their reported district identifiers,
    # which are more accurate than the generic legacy VTD projection above.
    from build_recent_district_contests import main as build_recent_district_contests
    build_recent_district_contests()
    from build_other_statewide_contests import main as build_other_statewide_contests
    build_other_statewide_contests()
    from build_2000s_statewide_contests import main as build_2000s_statewide_contests
    build_2000s_statewide_contests()
    from build_2024_president_counties import main as build_2024_president_counties
    build_2024_president_counties()
    from recover_2024_house_president import main as recover_2024_house_president
    recover_2024_house_president()
    from recover_2023_house_41 import main as recover_2023_house_41
    recover_2023_house_41()
    from build_2022_senate import main as build_2022_senate
    build_2022_senate()
    from normalize_ticket_labels import main as normalize_ticket_labels
    normalize_ticket_labels()
    from reconcile_2020_legislative_overlays import main as reconcile_2020_legislative_overlays
    reconcile_2020_legislative_overlays()
    contest_count = len(read(contest_dir / "manifest.json")["files"])
    district_count = len(read(district_dir / "manifest.json")["files"])
    print(f"Published {contest_count} contests and {district_count} district slices")


if __name__ == "__main__":
    main()
