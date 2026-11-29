"""Flatten downloaded 2026 precinct JSON into a candidate-vote CSV."""

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "2026-general" / "precincts"
OUTPUT = ROOT / "data" / "2026-general" / "20261103__ky__general__precinct_unofficial.csv"

with (SOURCE / "manifest.csv").open(newline="", encoding="utf-8") as stream:
    counties = {row["county_id"]: row["county"] for row in csv.DictReader(stream)}
if len(counties) != 120:
    raise RuntimeError(f"Expected 120 counties, found {len(counties)}")

count = 0
with OUTPUT.open("w", newline="", encoding="utf-8") as stream:
    writer = csv.writer(stream)
    writer.writerow(("date", "county", "precinct_id", "precinct", "contest_id", "contest",
                     "option_id", "candidate", "party", "votes", "status", "retrieved_at", "source_file"))
    for county_id, county in sorted(counties.items(), key=lambda item: int(item[0])):
        path = SOURCE / f"{county_id}.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        if str(doc["county_id"]) != county_id:
            raise ValueError(f"County ID mismatch: {path}")
        for contest in doc["contests"]:
            options = contest["options"]
            for precinct_id, precinct, votes in contest["rows"]:
                if len(votes) != len(options):
                    raise ValueError(f"Option count mismatch: {path}, contest {contest['id']}")
                for option, vote in zip(options, votes):
                    if vote is None:
                        continue
                    writer.writerow(("2026-11-03", county, precinct_id, precinct, contest["id"],
                                     contest["title"], option["id"], option["label"],
                                     option.get("party") or "", vote, doc["status"],
                                     contest.get("retrieved_at", ""), path.name))
                    count += 1
print(f"{count:,} candidate/option rows from {len(counties)} counties -> {OUTPUT}")
