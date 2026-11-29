"""Build 2020 presidential and Senate slices from VEST's Kentucky archives.

VEST's reporting-unit file preserves the original returns. Its VTD file
models the votes that Kentucky reported only at county or vote-center level.
"""

import csv
import io
import json
import zipfile
from collections import defaultdict
from pathlib import Path

import shapefile


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
ATLAS = DATA / "atlas"
SOURCE = DATA / "2020-general"
PARTIES = ("DEM", "REP", "OTHER")
ELECTIONS = {
    "president": {
        "contest": "President",
        "columns": {"DEM": ("G20PREDBID",), "REP": ("G20PRERTRU",),
                    "OTHER": ("G20PRELJOR", "G20PREIWES", "G20PREIPIE")},
        "filename": "president_2020.json",
    },
    "us_senate": {
        "contest": "U.S. Senate",
        "columns": {"DEM": ("G20USSDMCG",), "REP": ("G20USSRMCC",),
                    "OTHER": ("G20USSLBAR",)},
        "filename": "senate_2020.json",
    },
}


def read_dbf(stem):
    with zipfile.ZipFile(SOURCE / f"{stem}.zip") as archive:
        reader = shapefile.Reader(
            shp=io.BytesIO(archive.read(f"{stem}.shp")),
            shx=io.BytesIO(archive.read(f"{stem}.shx")),
            dbf=io.BytesIO(archive.read(f"{stem}.dbf")),
        )
        return [record.as_dict() for record in reader.iterRecords()]


def votes(record, columns):
    return {party: sum(int(record[column]) for column in fields)
            for party, fields in columns.items()}


def main():
    reporting = read_dbf("ky_2020")
    estimates = read_dbf("ky_2020_vtd_estimates")
    vtds = {feature["properties"]["geoid"]: feature["properties"]
            for feature in json.loads((ATLAS / "vtds.geojson").read_text())["features"]}
    if set(row["GEOID20"] for row in estimates) != set(vtds):
        raise ValueError("VEST estimate GEOIDs do not match Kentucky's 2020 VTD layer")
    county_name = {props["county_fp"]: props["county"].upper() for props in vtds.values()}

    crosswalk = defaultdict(lambda: defaultdict(list))
    with (DATA / "crosswalks/vtd_to_district_2022.csv").open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            crosswalk[row["layer"]][row["vtd_geoid"]].append(
                (row["district_num"], float(row["weight"]))
            )
    for kind, info in ELECTIONS.items():
        counties = defaultdict(lambda: {party: 0 for party in PARTIES})
        for record in reporting:
            tally = votes(record, info["columns"])
            county = county_name[record["COUNTYFP20"]]
            for party in PARTIES:
                counties[county][party] += tally[party]
        precincts = {}
        districts = {layer: defaultdict(lambda: defaultdict(float))
                     for layer in ("congress", "house", "senate")}
        for record in estimates:
            geoid = record["GEOID20"]
            tally = votes(record, info["columns"])
            precincts[geoid] = tally
            for layer in districts:
                for district, weight in crosswalk[layer][geoid]:
                    for party in PARTIES:
                        districts[layer][district][party] += tally[party] * weight
        for party in PARTIES:
            original = sum(tally[party] for tally in counties.values())
            estimated = sum(tally[party] for tally in precincts.values())
            if original != estimated:
                raise ValueError(f"{kind} {party} does not reconcile: {original} != {estimated}")
        payload = {
            "election": "2020 general",
            "contest": info["contest"],
            "source": "VEST ky_2020.zip and ky_2020_vtd_estimates.zip",
            "status": "county totals from reporting units; precinct and district votes estimated",
            "counties": dict(sorted(counties.items())),
            "precincts": precincts,
            "districts": {layer: {key: dict(vote_counts) for key, vote_counts in results.items()}
                          for layer, results in districts.items()},
            "coverage": {
                "counties": len(counties),
                "source_reporting_units": len(reporting),
                "source_precinct_keys": len(estimates),
                "unmatched_precinct_keys": 0,
                "unmatched_two_party_votes": 0,
                "source_two_party_votes": sum(v["DEM"] + v["REP"] for v in counties.values()),
                "source_total_votes": sum(sum(v.values()) for v in counties.values()),
            },
        }
        path = ATLAS / info["filename"]
        path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        print(f"{path.relative_to(ROOT)}: {len(counties)} counties, {len(precincts)} estimated VTDs")


if __name__ == "__main__":
    main()
