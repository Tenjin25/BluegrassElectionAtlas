// Kentucky-specific assets and capabilities. The shared atlas core reads this
// object after loading; paths are resolved relative to the site root there.
window.KENTUCKY_ATLAS = Object.freeze({
  name: 'Kentucky',
  center: [-85.75, 37.55],
  zoom: 6.5,
  fitBounds: [[-89.6, 36.4], [-81.9, 39.2]],
  paths: {
    counties: './data/atlas/counties.geojson',
    precincts: './data/atlas/vtds.geojson',
    precincts_fallback_vtd20: './data/atlas/vtds.geojson',
    precinct_centroids: './data/atlas/precinct_centroids.geojson',
    precinct_aliases: '',
    precinct_friendly_names: '',
    districts: './data/atlas/congress.geojson',
    districts_2022: './data/atlas/congress.geojson',
    districts_2024: './data/atlas/congress.geojson',
    districts_2026: '',
    state_house: './data/atlas/house.geojson',
    state_house_2022: './data/atlas/house.geojson',
    state_house_2024: './data/atlas/house.geojson',
    state_senate: './data/atlas/senate.geojson',
    state_senate_2022: './data/atlas/senate.geojson',
    state_senate_2024: './data/atlas/senate.geojson',
    county_demographics: '',
    county_population_estimates: '',
    precinct_demographics: '',
    election: '',
    district_election: '',
    district_contests_dir: './data/district_contests',
    district_contests_2020_2024_dir: '',
    districts_info: '',
    districts_info_2026: '',
    state_house_info: '',
    state_senate_info: '',
    district_descriptions: '',
    contests_dir: './data/contests',
    reports_match_year_summary: '',
    reports_top_unmatched: '',
    precinct_variant_overrides: ''
  },
  districtContestsDirs: {
    '2022': './data/district_contests',
    '2024': './data/district_contests',
    '2026': './data/district_contests'
  },
  // County memberships from Kentucky's nine tourism regions (300 KAR 1:010, section 4).
  // https://apps.legislature.ky.gov/law/kar/titles/300/001/010/
  regions: {
    western_lakes: { label: 'Western Lakes & Rivers', counties: ['Ballard', 'Caldwell', 'Calloway', 'Carlisle', 'Christian', 'Crittenden', 'Fulton', 'Graves', 'Hickman', 'Livingston', 'Lyon', 'Marshall', 'McCracken', 'Todd', 'Trigg'] },
    green_river: { label: 'Green River', counties: ['Daviess', 'Hancock', 'Henderson', 'Hopkins', 'McLean', 'Muhlenberg', 'Ohio', 'Union', 'Webster'] },
    cave: { label: 'Cave Country', counties: ['Allen', 'Barren', 'Butler', 'Edmonson', 'Hart', 'Logan', 'Metcalfe', 'Monroe', 'Simpson', 'Warren'] },
    louisville_lincoln: { label: 'Louisville–Lincoln', counties: ['Breckinridge', 'Bullitt', 'Grayson', 'Hardin', 'Henry', 'Jefferson', 'Larue', 'Marion', 'Meade', 'Nelson', 'Oldham', 'Shelby', 'Spencer', 'Trimble', 'Washington'] },
    southern_lakes: { label: 'Southern Lakes & Rivers', counties: ['Adair', 'Casey', 'Clinton', 'Cumberland', 'Green', 'McCreary', 'Pulaski', 'Russell', 'Taylor', 'Wayne'] },
    northern: { label: 'Northern Kentucky', counties: ['Boone', 'Bracken', 'Campbell', 'Carroll', 'Fleming', 'Gallatin', 'Grant', 'Kenton', 'Lewis', 'Mason', 'Owen', 'Pendleton', 'Robertson'] },
    bluegrass: { label: 'Bluegrass', counties: ['Anderson', 'Bourbon', 'Boyle', 'Clark', 'Fayette', 'Franklin', 'Garrard', 'Harrison', 'Jessamine', 'Lincoln', 'Madison', 'Mercer', 'Nicholas', 'Scott', 'Woodford'] },
    eastern_north: { label: 'Eastern Highlands North', counties: ['Bath', 'Boyd', 'Carter', 'Elliott', 'Floyd', 'Greenup', 'Johnson', 'Lawrence', 'Magoffin', 'Martin', 'Menifee', 'Montgomery', 'Morgan', 'Pike', 'Rowan'] },
    eastern_south: { label: 'Eastern Highlands South', counties: ['Bell', 'Breathitt', 'Clay', 'Estill', 'Harlan', 'Jackson', 'Knott', 'Knox', 'Laurel', 'Lee', 'Leslie', 'Letcher', 'Owsley', 'Perry', 'Powell', 'Rockcastle', 'Whitley', 'Wolfe'] }
  },
  // LBL itself lies in Lyon and Trigg counties; county-level summaries cover both whole counties.
  places: {
    land_between_lakes: { label: 'Land Between the Lakes area', counties: ['Lyon', 'Trigg'] }
  },
  // This dataset uses one boundary set for every available election year.
  districtLinesYear: 2022
});
