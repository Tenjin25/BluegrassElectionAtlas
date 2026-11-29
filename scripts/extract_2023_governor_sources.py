"""Extract certified county totals and two official missing county recap PDFs."""

import csv
import json
import re
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "2023-general"
COUNTIES = {
    f["properties"]["name"].upper()
    for f in json.loads((ROOT / "data" / "atlas" / "counties.geojson").read_text(encoding="utf-8"))["features"]
}

certified = {}
with pdfplumber.open(OUT / "2023_general_certification.pdf") as pdf:
    for page in pdf.pages[1:7]:
        for line in (page.extract_text() or "").splitlines():
            match = re.fullmatch(r"([A-Za-z]+)\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)", line)
            if match and match.group(1).upper() in COUNTIES:
                certified[match.group(1).upper()] = tuple(int(match.group(i).replace(",", "")) for i in (2, 3, 4))
if set(certified) != COUNTIES:
    raise ValueError(f"Certification county mismatch: missing {sorted(COUNTIES-set(certified))}")
with (OUT / "certified_governor_counties.csv").open("w", newline="", encoding="utf-8") as stream:
    writer = csv.writer(stream)
    writer.writerow(("county", "dem_votes", "rep_votes", "write_in_votes"))
    writer.writerows((county, *votes) for county, votes in sorted(certified.items()))

dest = OUT / "official-missing"
dest.mkdir(exist_ok=True)
for county in ("Leslie", "Rockcastle"):
    rows = {}
    with pdfplumber.open(OUT / "official-recaps" / f"{county}.pdf") as pdf:
        for page_number, page in enumerate(pdf.pages, 1):
            lines = (page.extract_text() or "").splitlines()
            if "GOVERNOR AND LIEUTENANT GOVERNOR" not in lines:
                continue
            county_line = next(i for i, line in enumerate(lines) if "County KY" in line)
            precinct_match = re.match(r"^([A-Z]\d{3}[A-Z]?)\b", lines[county_line + 1])
            if not precinct_match:
                raise ValueError(f"Missing precinct: {county} page {page_number}")
            precinct = precinct_match.group(1)
            if precinct in rows:
                raise ValueError(f"Duplicate governor precinct: {county} {precinct}")
            contest_line = lines.index("GOVERNOR AND LIEUTENANT GOVERNOR")
            contest_end = next(i for i in range(contest_line + 1, len(lines)) if lines[i].startswith("Contest Totals"))
            result = {}
            for line in lines[contest_line:contest_end]:
                for party, name in (("REP", "Daniel CAMERON"), ("DEM", "Andy BESHEAR")):
                    prefix = f"{party} {name} "
                    if line.startswith(prefix):
                        result[party] = int(line[len(prefix):].split()[0].replace(",", ""))
            if set(result) != {"DEM", "REP"}:
                raise ValueError(f"Missing candidate: {county} {precinct} page {page_number}")
            rows[precinct] = result
    sums = {party: sum(t[party] for t in rows.values()) for party in ("DEM", "REP")}
    expected = certified[county.upper()]
    if (sums["DEM"], sums["REP"]) != expected[:2]:
        print(f"REJECTED {county} recap: D {sums['DEM']}, R {sums['REP']} vs certified D {expected[0]}, R {expected[1]}")
        continue
    with (dest / f"20231107__ky__general__{county.lower()}__precinct.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("county", "precinct", "office", "district", "party", "candidate", "votes"))
        for precinct, tally in sorted(rows.items()):
            for party, name in (("DEM", "Andy BESHEAR / Jacqueline COLEMAN"),
                                ("REP", 'Daniel CAMERON / Robert M. "Robby" MILLS')):
                writer.writerow((county, precinct, "Governor", "", party, name, tally[party]))
    print(f"{county}: {len(rows)} precincts, D {sums['DEM']}, R {sums['REP']}")
print(f"Certified governor totals: {len(certified)} counties")

# Other OpenElections county files fail the certification check. Grant and
# Whitley have precinct recaps; Boyd's posted recap is countywide only.
for county in ("Grant", "Whitley"):
    rows = {}
    with pdfplumber.open(OUT / "official-recaps" / f"{county}.pdf") as pdf:
        for page_number, page in enumerate(pdf.pages, 1):
            lines = (page.extract_text() or "").splitlines()
            if not any(line.startswith("GOVERNOR and LIEUTENANT GOVERNOR") for line in lines):
                continue
            precinct_match = next((m for line in lines if (m := re.match(r"^([A-Z]\d{3}[A-Z]?(?:\s+-\s+\S+)?)\s+[\d,]+ ballots cast", line))), None)
            if not precinct_match:
                raise ValueError(f"Missing precinct: {county} page {page_number}")
            precinct = precinct_match.group(1)
            if precinct in rows:
                raise ValueError(f"Duplicate governor precinct: {county} {precinct}")
            result = {}
            for line in lines:
                for party, prefix in (("REP", "Daniel CAMERON REP "), ("DEM", "Andy BESHEAR DEM ")):
                    if line.startswith(prefix):
                        match = re.search(r"\s+([\d,]+)\s+\d+(?:\.\d+)?%$", line)
                        if not match:
                            raise ValueError(f"Missing vote total: {county} page {page_number} {line}")
                        result[party] = int(match.group(1).replace(",", ""))
            if set(result) != {"DEM", "REP"}:
                raise ValueError(f"Missing candidate: {county} {precinct} page {page_number}")
            rows[precinct] = result
    sums = {party: sum(t[party] for t in rows.values()) for party in ("DEM", "REP")}
    expected = certified[county.upper()]
    if (sums["DEM"], sums["REP"]) != expected[:2]:
        raise ValueError(f"Recap does not match certification for {county}: {sums} vs {expected}")
    with (dest / f"20231107__ky__general__{county.lower()}__precinct.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("county", "precinct", "office", "district", "party", "candidate", "votes"))
        for precinct, tally in sorted(rows.items()):
            for party, name in (("DEM", "Andy BESHEAR / Jacqueline COLEMAN"),
                                ("REP", 'Daniel CAMERON / Robert M. "Robby" MILLS')):
                writer.writerow((county, precinct, "Governor", "", party, name, tally[party]))
    print(f"{county}: {len(rows)} precincts, D {sums['DEM']}, R {sums['REP']}")
