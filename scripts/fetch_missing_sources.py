"""Fetch available 2023 recaps and the current official Kentucky precinct layer."""

import hashlib
import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "data" / "2023-general" / "official-recaps"
RESULTS.mkdir(parents=True, exist_ok=True)
MAP = ROOT / "data" / "sbe_precincts_2026.geojson"
BASE = "https://services3.arcgis.com/ghsX9CKghMvyYjBU/ArcGIS/rest/services/SBE_Voting_Precincts_with_Attributes/FeatureServer/0"


def get(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (KYPrecinctMap research)"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


sources = {}
for county in ("Leslie", "Rockcastle"):
    url = f"https://elect.ky.gov/results/2020-2029/2023ElectionReports/GeneralRecaps/{county}.pdf"
    payload = get(url)
    if not payload.startswith(b"%PDF"):
        raise ValueError(f"Unexpected response for {county}")
    (RESULTS / f"{county}.pdf").write_bytes(payload)
    sources[county] = {"url": url, "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}

features = []
for offset in (0, 2000):
    query = urllib.parse.urlencode({
        "where": "1=1", "outFields": "CountyName,PrecinctCode,PrecinctName,PrecinctID",
        "returnGeometry": "true", "outSR": 4326, "resultOffset": offset,
        "resultRecordCount": 2000, "f": "geojson",
    })
    doc = json.loads(get(f"{BASE}/query?{query}"))
    if doc.get("type") != "FeatureCollection":
        raise ValueError(f"Unexpected ArcGIS response at offset {offset}: {doc}")
    features.extend(doc["features"])
if len(features) != 3193 or len({f["properties"]["PrecinctID"] for f in features}) != 3193:
    raise ValueError(f"Unexpected statewide precinct count or IDs: {len(features)}")
MAP.write_text(json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":")), encoding="utf-8")
(ROOT / "data" / "missing_sources_manifest.json").write_text(json.dumps({
    "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
    "official_2023_recaps": sources,
    "current_precinct_layer": {"url": BASE, "path": str(MAP.relative_to(ROOT)).replace("\\", "/"),
                               "features": len(features), "note": "Current state layer, not a 2023 snapshot"},
}, indent=2), encoding="utf-8")
print(f"Saved 2 official 2023 recap PDFs and {len(features)} current precinct geometries")
