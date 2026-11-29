"""Extract federal and legislative precinct votes from 2026 SBE recap PDFs.

Reads every PDF in data/2026-general/official-recaps. Each output row retains
the source page so questionable rows can be checked against the original.
"""

import csv
import re
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "2026-general" / "official-recaps"
OUTPUT = ROOT / "data" / "2026-general" / "official_recap_precinct_sample.csv"
PARTY = re.compile(r"^(.+?)\s+(REP|DEM|KY|IND|LIB|GRN|NPA)\s+")
VOTES = re.compile(r"\s+(\d[\d,]*)\s+\d+(?:\.\d+)?%$")
PRECINCT = re.compile(r"^(.+?)\s+\d+ of \d+ registered voters")
OFFICES = (
    ("UNITED STATES SENATOR", "U.S. Senate"),
    ("UNITED STATES REPRESENTATIVE", "U.S. House"),
    ("STATE SENATOR", "State Senate"),
    ("STATE REPRESENTATIVE", "State Representative"),
)

rows = []
for pdf_path in sorted(SOURCE.glob("*.pdf")):
    with pdfplumber.open(pdf_path) as pdf:
        for page_number, page in enumerate(pdf.pages, 1):
            lines = (page.extract_text() or "").splitlines()
            precinct_match = next((m for line in lines if (m := PRECINCT.match(line))), None)
            if not precinct_match:
                raise ValueError(f"Missing precinct on {pdf_path.name} page {page_number}")
            precinct = precinct_match.group(1)
            office = district = ""
            in_table = False
            for line in lines:
                heading = next(((name, line) for prefix, name in OFFICES if line.startswith(prefix)), None)
                if heading:
                    office, title = heading
                    district_match = re.search(r"\b(\d+)(?:st|nd|rd|th)\s+(?:Congressional|Senatorial|Representative) District", title, re.I)
                    district = district_match.group(1) if district_match else ""
                    in_table = False
                    continue
                if line.startswith("Choice Party "):
                    in_table = bool(office)
                    continue
                if line.startswith(("Cast Votes:", "Undervotes:", "Overvotes:")):
                    in_table = False
                    if line.startswith("Overvotes:"):
                        office = district = ""
                    continue
                if not in_table:
                    continue
                party_match = PARTY.match(line)
                vote_match = VOTES.search(line)
                if not party_match or not vote_match:
                    continue
                rows.append(("2026-11-03", pdf_path.stem, precinct, office, district,
                             party_match.group(2), party_match.group(1),
                             int(vote_match.group(1).replace(",", "")), pdf_path.name, page_number))

with OUTPUT.open("w", newline="", encoding="utf-8") as stream:
    writer = csv.writer(stream)
    writer.writerow(("date", "county", "precinct", "office", "district", "party",
                     "candidate", "votes", "source_file", "source_page"))
    writer.writerows(rows)
print(f"{len(rows)} rows from {len(list(SOURCE.glob('*.pdf')))} county PDFs -> {OUTPUT}")
