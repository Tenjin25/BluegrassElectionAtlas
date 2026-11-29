"""Download Kentucky SBE general-election candidate-by-county reports."""

from pathlib import Path
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "2000s-general"
BASE = "https://elect.ky.gov/SiteCollectionDocuments/Election%20Results/2000-2009"
REPORTS = {
    2000: f"{BASE}/2000/00Gen_Statewidebycounty.txt",
    2002: f"{BASE}/2002/General%20Election/2002statebycounty.txt",
    2003: f"{BASE}/2003/General%20Election/statewidebycounty.txt",
    2004: f"{BASE}/2004/General%20Election/2004statebyCOUNTY.txt",
    2007: f"{BASE}/2007/General%20Election/statewidebyCOUNTY.txt",
    2008: f"{BASE}/2008/General%20Election/STATEwide%20by%20candidate%20by%20county%20gen%2008.txt",
}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for year, url in REPORTS.items():
        request = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(request, timeout=30) as response:
            body = response.read()
        path = OUT / f"{year}_statewide_by_county.txt"
        path.write_bytes(body)
        print(year, len(body), path)


if __name__ == "__main__":
    main()
