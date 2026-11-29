# Bluegrass Election Atlas

An interactive Kentucky election atlas. Open `index.html` through a local web
server to explore statewide contests by county and precinct and 2022–2026
U.S. House and state legislative contests on their respective district lines.

## Run locally

```sh
python -m http.server 8000
```

Then open <http://localhost:8000/>.

The published data is in `data/atlas`, `data/contests`, and
`data/district_contests`. Method and source notes are in
[`data/crosswalks/README.md`](data/crosswalks/README.md). Large raw geometry
archives and the separate OpenElections source checkout are omitted from this
repository; the site uses the published data files directly.
