"""Export Kentucky returns to the existing atlas's contest-slice contract."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ATLAS = ROOT / "data" / "atlas"
OUT = ATLAS / "contests"
DISTRICTS = ATLAS / "district_contests"
OUT.mkdir(exist_ok=True)
DISTRICTS.mkdir(exist_ok=True)

raw = json.loads((ATLAS / "results.json").read_text(encoding="utf-8"))
mapped = json.loads((ATLAS / "mapped_results.json").read_text(encoding="utf-8"))
types = {
    "President": "president",
    "U.S. Senate": "us_senate",
    "Governor": "governor",
    "U.S. House": "us_house",
    "State House": "state_house",
    "State Senate": "state_senate",
}
manifest = []
district_manifest = []


def write(path, payload):
    path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")


for contest, precincts in raw["contests"].items():
    year, office = contest.split("|", 1)
    contest_type = types[office]
    key = f"{contest_type}_{year}"
    rows = []
    for location, votes in precincts.items():
        county, precinct = location.split("|", 1)
        if precinct == "total":
            continue
        dem, rep = int(votes["DEM"]), int(votes["REP"])
        total = dem + rep
        rows.append({
            "county": f"{county.title()} - {precinct.upper()}",
            "dem_votes": dem,
            "rep_votes": rep,
            "other_votes": 0,
            "total_votes": total,
            "margin_pct": (rep - dem) / total * 100 if total else 0,
            "winner": "REPUBLICAN" if rep > dem else "DEMOCRAT" if dem > rep else "TIE",
        })
    file = f"{key}.json"
    write(OUT / file, {"year": int(year), "contest_type": contest_type, "rows": rows})
    manifest.append({"year": int(year), "contest_type": contest_type, "file": file, "rows": len(rows)})

    for scope, layer in (("congressional", "congress"), ("state_house", "house"), ("state_senate", "senate")):
        results = {}
        for district, votes in mapped["contests"][contest]["districts"][layer].items():
            dem, rep = int(votes["DEM"]), int(votes["REP"])
            total = dem + rep
            results[str(int(district))] = {
                "dem_votes": dem,
                "rep_votes": rep,
                "other_votes": 0,
                "total_votes": total,
                "margin_pct": (rep - dem) / total * 100 if total else 0,
                "winner": "REPUBLICAN" if rep > dem else "DEMOCRAT" if dem > rep else "TIE",
            }
        district_file = f"{scope}_{key}.json"
        write(DISTRICTS / district_file, {
            "meta": {
                "year": int(year),
                "contest_type": contest_type,
                "scope": scope,
                "lines_year": 2022,
                "match_coverage_pct": round(100 * mapped["contests"][contest]["coverage"]["matched_two_party_votes"] / max(1, mapped["contests"][contest]["coverage"]["source_two_party_votes"]), 2),
            },
            "general": {"results": results},
        })
        district_manifest.append({"year": int(year), "contest_type": contest_type, "scope": scope, "file": district_file, "districts": len(results)})

write(OUT / "manifest.json", {"files": manifest})
write(DISTRICTS / "manifest.json", {"files": district_manifest})
print(f"Exported {len(manifest)} Kentucky contests and {len(district_manifest)} district slices")
