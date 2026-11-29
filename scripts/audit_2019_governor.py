"""Compare the 2019 governor precinct compilation with the state certification."""

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CONTEST = ROOT / "data/contests/governor_2019.json"
OUTPUT = ROOT / "data/2019-general/governor_source_audit.json"
CERTIFICATION = ROOT / "data/2019-general/2019_general_certified_results.pdf"
CERTIFIED = {"DEM": 709890, "REP": 704754, "OTHER": 28433, "WRITE_IN": 46}


def main():
    if not CERTIFICATION.is_file():
        raise FileNotFoundError(CERTIFICATION)
    contest = json.loads(CONTEST.read_text(encoding="utf-8"))
    counties = contest["county_totals"]
    compiled = {
        party: sum(votes[f"{party.lower()}_votes"] for votes in counties.values())
        for party in ("DEM", "REP", "OTHER")
    }
    audit = {
        "contest": "governor_2019",
        "source": "data/openelections-data-ky/2019",
        "source_counties": len(counties),
        "certification": str(CERTIFICATION.relative_to(ROOT)).replace("\\", "/"),
        "certification_url": "https://elect.ky.gov/results/2010-2019/Documents/2019%20General%20Certified%20Results.pdf",
        "compiled_votes": compiled,
        "certified_votes": CERTIFIED,
        "missing_from_compilation": {
            party: CERTIFIED[party] - compiled[party] for party in compiled
        },
        "note": "OpenElections covers all 120 counties but does not sum to the certified statewide vote. Write-ins are not in the compiled contest.",
    }
    OUTPUT.write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    main()
