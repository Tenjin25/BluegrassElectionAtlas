"""Build compact Kentucky map layers and 2024 election summaries from local files."""

import csv
import io
import json
import zipfile
from collections import defaultdict
from pathlib import Path

import shapefile
from shapely.geometry import mapping, shape


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = DATA / "atlas"
OUT.mkdir(exist_ok=True)


def features(archive, stem, properties, tolerance=0.00025):
    with zipfile.ZipFile(DATA / archive) as z:
        reader = shapefile.Reader(
            shp=io.BytesIO(z.read(stem + ".shp")),
            shx=io.BytesIO(z.read(stem + ".shx")),
            dbf=io.BytesIO(z.read(stem + ".dbf")),
        )
        result = []
        for item in reader.iterShapeRecords():
            row = item.record.as_dict()
            geometry = shape(item.shape.__geo_interface__).simplify(
                tolerance, preserve_topology=True
            )
            result.append(
                {
                    "type": "Feature",
                    "properties": {key: row[value] for key, value in properties.items()},
                    "geometry": mapping(geometry),
                }
            )
        return result


counties = features(
    "tl_2020_21_county20.zip",
    "tl_2020_21_county20",
    {"county_fp": "COUNTYFP20", "name": "NAME20", "geoid": "GEOID20"},
)
county_names = {f["properties"]["county_fp"]: f["properties"]["name"] for f in counties}
for feature in counties:
    props = feature["properties"]
    props.update({"COUNTYFP20": props["county_fp"], "NAME20": props["name"], "GEOID20": props["geoid"]})
vtds = features(
    "tl_2020_21_vtd20.zip",
    "tl_2020_21_vtd20",
    {"county_fp": "COUNTYFP20", "code": "VTDST20", "name": "NAME20", "geoid": "GEOID20"},
)
for feature in vtds:
    props = feature["properties"]
    props["county"] = county_names[props["county_fp"]]
    props["precinct"] = props["code"].removeprefix("00").strip()
    props.update({"COUNTYFP20": props["county_fp"], "VTDST20": props["precinct"], "GEOID20": props["geoid"], "county_nam": props["county"], "prec_id": props["precinct"], "enr_desc": props["name"]})

districts = {}
for name, archive, stem, id_field in [
    ("congress", "tl_2022_21_cd118.zip", "tl_2022_21_cd118", "CD118FP"),
    ("house", "tl_2022_21_sldl.zip", "tl_2022_21_sldl", "SLDLST"),
    ("senate", "tl_2022_21_sldu.zip", "tl_2022_21_sldu", "SLDUST"),
]:
    districts[name] = features(archive, stem, {"district": id_field}, 0.00045)
    for feature in districts[name]:
        feature["properties"].update({"DISTRICT": feature["properties"]["district"], id_field: feature["properties"]["district"]})

for name, layer in [("counties", counties), ("vtds", vtds), *districts.items()]:
    path = OUT / f"{name}.geojson"
    path.write_text(
        json.dumps({"type": "FeatureCollection", "features": layer}, separators=(",", ":")),
        encoding="utf-8",
    )
    print(f"{path.relative_to(ROOT)}: {len(layer)} features, {path.stat().st_size:,} bytes")

centroids = []
for feature in vtds:
    props = feature["properties"]
    point = shape(feature["geometry"]).representative_point()
    centroids.append({
        "type": "Feature",
        "properties": {
            "county_nam": props["county"],
            "prec_id": props["precinct"],
            "precinct_norm": f"{props['county']} - {props['precinct']}".upper(),
            "precinct_full_name": props["name"],
        },
        "geometry": mapping(point),
    })
centroid_path = OUT / "precinct_centroids.geojson"
centroid_path.write_text(json.dumps({"type": "FeatureCollection", "features": centroids}, separators=(",", ":")), encoding="utf-8")

def normalize_office(raw):
    name = raw.strip().casefold()
    if name == "president":
        return "President"
    if name in ("u.s. senate", "u.s senate"):
        return "U.S. Senate"
    if name in ("u.s. house", "u.s house", "us representative"):
        return "U.S. House"
    if name in ("governor", "governor and lieutenant governor"):
        return "Governor"
    if name.startswith("state representative") or name == "state house":
        return "State House"
    if name == "state senate":
        return "State Senate"
    return None


results = defaultdict(lambda: defaultdict(lambda: {"DEM": 0, "REP": 0}))
sources = defaultdict(list)
repo = DATA / "openelections-data-ky"
for year_dir in sorted(repo.iterdir()):
    if not year_dir.is_dir() or not year_dir.name.isdigit():
        continue
    for source in sorted(year_dir.glob("[0-9]*__ky__general*precinct.csv")):
        # Prefer the statewide file where both statewide and county files exist.
        if source.name.count("__") > 3 and any(
            p.name.count("__") == 3
            for p in year_dir.glob("[0-9]*__ky__general*precinct.csv")
        ):
            continue
        sources[year_dir.name].append(str(source.relative_to(ROOT)).replace("\\", "/"))
        with source.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                office = normalize_office(row.get("office", ""))
                party = row.get("party", "").strip().upper()
                if office is None or party not in ("DEM", "REP"):
                    continue
                try:
                    count = int(row["votes"].replace(",", ""))
                except (ValueError, TypeError, AttributeError):
                    continue
                if count < 0:
                    continue
                key = row["county"].strip().casefold() + "|" + row["precinct"].strip().casefold()
                results[f"{year_dir.name}|{office}"][key][party] += count

payload = {
    "election": "Kentucky general elections",
    "sources": dict(sources),
    "contests": {contest: dict(rows) for contest, rows in results.items()},
}
(OUT / "results.json").write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
print(f"data/atlas/results.json: {len(results)} year/office contests")
