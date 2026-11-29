"""Crosswalk the current official SBE precinct polygons to 2020 Census VTDs.

Area overlaps are measured in EPSG:5070 and normalized within each source
precinct. This is an allocation estimate for mapping current results onto the
older display layer, not a historical reconstruction.
"""

import csv
import io
import json
import zipfile
from collections import defaultdict
from pathlib import Path

import shapefile
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import transform
from shapely.strtree import STRtree

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = DATA / "crosswalks" / "precinct_2026_to_vtd20.csv"
project = Transformer.from_crs("EPSG:4326", "EPSG:5070", always_xy=True).transform

with zipfile.ZipFile(DATA / "tl_2020_21_vtd20.zip") as archive:
    stem = "tl_2020_21_vtd20"
    reader = shapefile.Reader(
        shp=io.BytesIO(archive.read(stem + ".shp")),
        shx=io.BytesIO(archive.read(stem + ".shx")),
        dbf=io.BytesIO(archive.read(stem + ".dbf")),
    )
    vtds = defaultdict(list)
    for item in reader.iterShapeRecords():
        row = item.record.as_dict()
        vtds[row["COUNTYFP20"]].append((row["GEOID20"], transform(project, shape(item.shape.__geo_interface__))))
trees = {county: (STRtree([geom for _, geom in items]), items) for county, items in vtds.items()}

features = json.loads((DATA / "sbe_precincts_2026.geojson").read_text(encoding="utf-8"))["features"]
exceptions = []
output = []
for feature in features:
    p = feature["properties"]
    county = p["CountyName"].strip().upper()
    code = p["PrecinctCode"].strip().upper()
    county_fp = str(p["PrecinctID"])[:5][-3:]
    geom = transform(project, shape(feature["geometry"]))
    tree, items = trees[county_fp]
    overlaps = []
    for index in tree.query(geom):
        i = int(index)
        area = geom.intersection(tree.geometries[i]).area
        if area > 0:
            overlaps.append((items[i][0], area))
    fallback = not overlaps
    if not overlaps:
        i = int(tree.nearest(geom))
        overlaps = [(items[i][0], 1.0)]
        exceptions.append((county, code, "nearest_vtd"))
    raw_total = sum(area for _, area in overlaps)
    kept = [(vtd, area) for vtd, area in overlaps if area / raw_total >= 1e-4]
    if not kept:
        kept = [max(overlaps, key=lambda row: row[1])]
    total = sum(area for _, area in kept)
    for vtd, area in kept:
        output.append((f"{county} - {code}", p["PrecinctID"], vtd,
                       f"{area / total:.12f}", f"{area:.3f}", f"{geom.area:.3f}",
                       "nearest_vtd" if fallback else "area_overlap"))

with OUT.open("w", newline="", encoding="utf-8") as stream:
    writer = csv.writer(stream)
    writer.writerow(("precinct_key", "precinct_id", "vtd20_geoid", "area_weight",
                     "overlap_area_m2", "precinct_area_m2", "match_method"))
    writer.writerows(sorted(output))
with (DATA / "crosswalks" / "precinct_2026_to_vtd20_exceptions.csv").open("w", newline="", encoding="utf-8") as stream:
    writer = csv.writer(stream)
    writer.writerow(("county", "precinct_code", "issue"))
    writer.writerows(exceptions)
print(f"{len(features)} source precincts -> {len(output)} overlap rows; {len(exceptions)} nearest fallbacks")
