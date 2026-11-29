"""Download ProPaducah's November 2026 Kentucky county precinct JSON snapshot."""

import csv
import hashlib
import json
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = "https://propaducah.com/data/elections/2026/kentucky/"
OUT = ROOT / "data" / "2026-general" / "precincts"
OUT.mkdir(parents=True, exist_ok=True)


def fetch(url):
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; KYPrecinctMap/1.0)",
        "Referer": INDEX,
    })
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


class CountyLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = {}
        self.current = None

    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get("href", "")
        self.current = href if tag == "a" and re.search(r"/precincts/\d+\.json$", href) else None

    def handle_data(self, data):
        if self.current:
            self.links[self.current] = self.links.get(self.current, "") + data

    def handle_endtag(self, tag):
        if tag == "a":
            self.current = None


parser = CountyLinks()
parser.feed(fetch(INDEX).decode("utf-8"))
links = parser.links
if len(links) != 120:
    raise RuntimeError(f"Expected 120 county precinct links, found {len(links)}")


def download(path):
    url = urllib.parse.urljoin(INDEX, path)
    payload = fetch(url)
    doc = json.loads(payload)
    county_id = str(doc["county_id"])
    if not url.endswith(f"/{county_id}.json") or not isinstance(doc.get("contests"), list):
        raise ValueError(f"Unexpected data at {url}")
    (OUT / f"{county_id}.json").write_bytes(payload)
    return county_id, len(payload), hashlib.sha256(payload).hexdigest(), url


with ThreadPoolExecutor(max_workers=8) as pool:
    results = [future.result() for future in as_completed(pool.submit(download, path) for path in links)]
with (OUT / "manifest.csv").open("w", newline="", encoding="utf-8") as stream:
    writer = csv.writer(stream)
    writer.writerow(("county_id", "county", "url", "bytes", "sha256", "status"))
    for county_id, size, digest, url in sorted(results, key=lambda item: int(item[0])):
        path = next(path for path in links if path.endswith(f"/{county_id}.json"))
        writer.writerow((county_id, links[path].removesuffix(" County").strip(), url,
                         size, digest, "unofficial"))
print(f"Downloaded {len(results)} counties, {sum(size for _, size, _, _ in results):,} bytes to {OUT}")
