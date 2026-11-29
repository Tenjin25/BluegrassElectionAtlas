"""Assign 2020 census blocks to VTDs and 2022 congressional/legislative lines.

The Census block assignment tables supply the district IDs. A block's Census
internal point selects its 2020 VTD. Population weights sum to one per VTD;
unpopulated VTDs use housing units, then block land area, then block counts.
These are allocation estimates, not exact precinct election boundaries.
"""

import csv
import io
import json
import zipfile
from collections import defaultdict
from pathlib import Path

import shapefile
from shapely.geometry import Point, shape
from shapely.strtree import STRtree

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = DATA / "crosswalks"
OUT.mkdir(exist_ok=True)


def dbf_rows(stem):
    with zipfile.ZipFile(DATA / f"{stem}.zip") as archive:
        reader = shapefile.Reader(dbf=io.BytesIO(archive.read(f"{stem}.dbf")))
        for record in reader.iterRecords():
            yield record.as_dict()


assignments = {}
for layer, filename, column in (
    ("congress", "21_KY_CD118.txt", "CDFP"),
    ("house", "21_KY_SLDL22.txt", "SLDLST"),
    ("senate", "21_KY_SLDU22.txt", "SLDUST"),
):
    with (DATA / filename).open(newline="", encoding="utf-8-sig") as stream:
        assignments[layer] = {
            row["GEOID"].strip(): row[column].strip()
            for raw in csv.DictReader(stream)
            for row in [{key.strip(): value for key, value in raw.items()}]
        }

with zipfile.ZipFile(DATA / "tl_2020_21_vtd20.zip") as archive:
    stem = "tl_2020_21_vtd20"
    reader = shapefile.Reader(
        shp=io.BytesIO(archive.read(stem + ".shp")),
        shx=io.BytesIO(archive.read(stem + ".shx")),
        dbf=io.BytesIO(archive.read(stem + ".dbf")),
    )
    vtds = [
        {"properties": {"geoid": row.record["GEOID20"], "county_fp": row.record["COUNTYFP20"],
                        "code": row.record["VTDST20"], "name": row.record["NAME20"]},
         "geometry": row.shape.__geo_interface__}
        for row in reader.iterShapeRecords()
    ]
county_names = {
    row["COUNTYFP20"]: row["NAME20"]
    for row in dbf_rows("tl_2020_21_county20")
}
by_county = defaultdict(list)
for feature in vtds:
    by_county[feature["properties"]["county_fp"]].append(feature)
trees = {}
for county, features in by_county.items():
    trees[county] = (STRtree([shape(feature["geometry"]) for feature in features]), features)

weights = defaultdict(lambda: defaultdict(lambda: [0, 0, 0, 0]))
block_counts = defaultdict(int)
missing = []
for block in dbf_rows("tl_2022_21_tabblock20"):
    geoid = block["GEOID20"]
    point = Point(float(block["INTPTLON20"]), float(block["INTPTLAT20"]))
    tree, features = trees[block["COUNTYFP20"]]
    hits = [int(i) for i in tree.query(point) if tree.geometries[int(i)].covers(point)]
    if len(hits) != 1:
        missing.append((geoid, len(hits)))
        # A 2022 block interior point can lie just across a 2020 VTD edge.
        # Assign to the closest VTD in the same county and retain an audit row.
        nearest = int(tree.nearest(point))
        hits = [nearest] if not hits else [min(hits, key=lambda i: tree.geometries[i].distance(point))]
    vtd = features[hits[0]]["properties"]["geoid"]
    block_counts[vtd] += 1
    for layer in assignments:
        district = assignments[layer].get(geoid)
        if district is None:
            missing.append((geoid, layer))
            continue
        values = weights[(vtd, layer)][district]
        values[0] += int(block["POP20"] or 0)
        values[1] += int(block["HOUSING20"] or 0)
        values[2] += int(block["ALAND20"] or 0)
        values[3] += 1

with (OUT / "block_point_exceptions.csv").open("w", newline="", encoding="utf-8") as stream:
    writer = csv.writer(stream)
    writer.writerow(("block_geoid", "issue"))
    writer.writerows(missing)

with (OUT / "vtd_to_district_2022.csv").open("w", newline="", encoding="utf-8") as stream:
    writer = csv.writer(stream)
    writer.writerow(("vtd_geoid", "county_fp", "vtd_code", "layer", "district_num", "weight", "basis", "population20", "housing20", "block_count"))
    for feature in sorted(vtds, key=lambda f: f["properties"]["geoid"]):
        props = feature["properties"]
        vtd = props["geoid"]
        for layer in assignments:
            entries = weights[(vtd, layer)]
            if not entries:
                raise RuntimeError(f"VTD has no assigned blocks: {vtd}")
            basis_index = next((i for i in range(4) if sum(v[i] for v in entries.values()) > 0), None)
            basis = ("population20", "housing20", "land_area20", "block_count")[basis_index]
            total = sum(v[basis_index] for v in entries.values())
            for district, values in sorted(entries.items()):
                writer.writerow((vtd, props["county_fp"], props["code"], layer, int(district),
                                 f"{values[basis_index] / total:.10f}", basis, values[0], values[1], values[3]))

# Match the NCPrecinctMap convention: one file per target layer and both GEOID
# and human-readable precinct-key variants. ``area_weight`` is the field used
# by the app, but ``weight_source`` states the actual allocation basis.
for layer, suffix, district_type, width, label in (
    ("congress", "cd118", "congressional", 2, "CD"),
    ("house", "2022_state_house", "state_house", 3, "HD"),
    ("senate", "2022_state_senate", "state_senate", 3, "SD"),
):
    for prefix in ("vtd20", "precinct"):
        path = OUT / f"{prefix}_to_{suffix}.csv"
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(("precinct_key", "vtd_geoid20", "countyfp20", "vtdst20", "vtd_name20",
                             "district", "district_geoid", "district_name", "area_weight",
                             "district_num", "district_code", "district_label", "district_type",
                             "target_year", "plan_id", "block_count", "population20",
                             "housing20", "weight_source"))
            for feature in sorted(vtds, key=lambda f: f["properties"]["geoid"]):
                props = feature["properties"]
                vtd = props["geoid"]
                entries = weights[(vtd, layer)]
                basis_index = next(i for i in range(4) if sum(v[i] for v in entries.values()) > 0)
                basis = ("population20", "housing20", "land_area20", "block_count")[basis_index]
                total = sum(v[basis_index] for v in entries.values())
                precinct = props["code"].removeprefix("00").strip()
                precinct_key = f"{county_names[props['county_fp']].upper()} - {precinct.upper()}"
                for district, values in sorted(entries.items()):
                    district_num = int(district)
                    code = f"{district_num:0{width}d}"
                    title = {"congress": "Congressional District", "house": "State House District",
                             "senate": "State Senate District"}[layer]
                    writer.writerow((precinct_key, vtd, props["county_fp"], props["code"],
                                     props["name"], code, f"21{code}", f"{title} {district_num}",
                                     f"{values[basis_index] / total:.10f}", district_num, code,
                                     f"{label}-{code}", district_type, 2022, "ky_2022_lines",
                                     values[3], values[0], values[1], basis))

print(f"{len(vtds)} VTDs, {sum(block_counts.values())} blocks; wrote {OUT / 'vtd_to_district_2022.csv'}")
