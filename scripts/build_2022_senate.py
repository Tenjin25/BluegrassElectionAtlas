"""Publish certified county totals and source-based 2022 Senate district estimates."""
import csv, io, zipfile
from collections import Counter, defaultdict
from build_contest_jsons import ROOT, decorate, read, write, rounded_parts, SCOPES

DATA = ROOT / 'data'
SOURCE = 'data/2022-general/2022-ky-local-precinct-general.zip'
CERT = 'data/2022-general/certified_senate_counties.csv'
URL = 'https://elect.ky.gov/results/2020-2029/Documents/1.17.2023%20Certified%20General%20Election%20Results.pdf'
NAMES = {'DEM':'Charles Booker','REP':'Rand Paul'}
PARTIES = ('DEM','REP','OTHER')

def main():
    raw = defaultdict(Counter)
    reported = defaultdict(set)
    offices = {'US HOUSE':'congress','STATE HOUSE':'house','STATE SENATE':'senate'}
    with zipfile.ZipFile(ROOT / SOURCE) as z:
        for r in csv.DictReader(io.TextIOWrapper(z.open('ky22_cleaned.csv'),encoding='utf-8-sig')):
            if r['mode'] != 'TOTAL': continue
            key = (r['county_name'].upper(),r['precinct'].upper())
            if r['office'] == 'US SENATE':
                party = {'DEMOCRAT':'DEM','REPUBLICAN':'REP'}.get(r['party_simplified'],'OTHER')
                raw[key][party] += int(r['votes'])
            elif r['office'] in offices and r['district'].isdigit():
                reported[(key,offices[r['office']])].add(str(int(r['district'])))
    certified = {}
    with (ROOT / CERT).open() as f:
        for r in csv.DictReader(f):
            certified[r['county'].upper()] = Counter(DEM=int(r['DEM']),REP=int(r['REP']),OTHER=int(r['THOMASON'])+int(r['WILSON']))
    assert len(certified)==120 and sum(certified.values(),Counter())==Counter(DEM=564311,REP=913326,OTHER=193)
    vtd = {(p['county'].upper(),p['precinct'].upper()):p['geoid'] for f in read(DATA/'atlas/vtds.geojson')['features'] for p in [f['properties']]}
    county_for = {g:k[0] for k,g in vtd.items()}
    cross = defaultdict(list); county_districts = defaultdict(set)
    with (DATA/'crosswalks/vtd_to_district_2022.csv').open() as f:
        for r in csv.DictReader(f):
            g,layer,d,w = r['vtd_geoid'],r['layer'],str(int(r['district_num'])),float(r['weight'])
            if w>0 and g in county_for:
                cross[g,layer].append((d,w)); county_districts[county_for[g],layer].add(d)
    raw_county = defaultdict(Counter)
    for (c,p),votes in raw.items(): raw_county[c].update(votes)
    discrepancies = {c:{p:certified[c][p]-raw_county[c][p] for p in PARTIES} for c in certified if any(certified[c][p]!=raw_county[c][p] for p in PARTIES)}
    source = sum(raw.values(),Counter()); mapped = sum((v for k,v in raw.items() if k in vtd),Counter())
    meta = {'source':SOURCE+'#ky22_cleaned.csv','source_status':'certified county totals; partial precinct coverage','office':'U.S. Senate','county_totals_source':CERT,'official_totals_source':URL,'target_precincts':'2020 VTDs','district_lines_year':2022,'source_two_party_votes':source['DEM']+source['REP'],'matched_two_party_votes':mapped['DEM']+mapped['REP'],'match_coverage_pct':round(100*(mapped['DEM']+mapped['REP'])/(source['DEM']+source['REP']),2),'unmatched_precinct_keys':sum(k not in vtd for k in raw),'county_source_discrepancies':discrepancies,'note':'County totals are certified. Precinct rows are source reporting units; unmatched units are not drawn on 2020 VTDs. District estimates use reported district IDs when unique, otherwise 2020 VTD weights, and whole-county transfer for single-district counties. Unresolved split-county votes are omitted, not imputed.'}
    rows=[{'year':2022,'county':f'{c} - {p}',**decorate(v,NAMES)} for (c,p),v in sorted(raw.items())]
    def publish(directory,filename,payload,entry):
        folder=DATA/directory; write(folder/filename,payload)
        path=folder/'manifest.json'; entries=[e for e in read(path)['files'] if e['file']!=filename]; entries.append(entry)
        write(path,{'files':sorted(entries,key=lambda e:(e['year'],e['contest_type'],e.get('scope','')))})
    publish('contests','us_senate_2022.json',{'year':2022,'contest_type':'us_senate','meta':meta,'county_totals':{c:decorate(v,NAMES) for c,v in sorted(certified.items())},'rows':rows},{'year':2022,'contest_type':'us_senate','file':'us_senate_2022.json','rows':len(rows)})
    audit={'source_totals':dict(source),'certified_totals':dict(sum(certified.values(),Counter())),'county_discrepancies':discrepancies,'district_layers':{}}
    for scope,layer in SCOPES.items():
        tally=defaultdict(Counter); unresolved=Counter(); methods=Counter()
        for c in certified:
            county_ds=county_districts[c,layer]
            if len(county_ds)==1:
                tally[next(iter(county_ds))].update(certified[c]); methods['whole_county']+=sum(certified[c].values()); continue
            for key,votes in raw.items():
                if key[0]!=c: continue
                ds=reported[key,layer]
                # Countywide reporting units may span multiple districts.
                if len(ds)==1 and key[1] not in {'ABSE','ABSENTEE','PROV','TOTAL','TOTALS','EARL','EARLY'}:
                    weights=[(next(iter(ds)),1)]; method='reported_district'
                else:
                    weights=cross.get((vtd.get(key),layer),[]); method='vtd_crosswalk'
                if not weights:
                    unresolved.update(votes); continue
                methods[method]+=sum(votes.values())
                scale=sum(w for _,w in weights)
                for d,w in weights:
                    for p in PARTIES: tally[d][p]+=votes[p]*w/scale
        allocated={d:{} for d in tally}
        for p in PARTIES:
            for d,v in rounded_parts({d:v[p] for d,v in tally.items()}).items(): allocated[d][p]=v
        results={}
        for d,v in sorted(allocated.items(),key=lambda i:int(i[0])):
            item=decorate(v,NAMES); item['competitiveness']={'color':item.pop('color')}; results[d]=item
        total=Counter({p:sum(v[p] for v in allocated.values()) for p in PARTIES}); cert=sum(certified.values(),Counter()); missing={p:cert[p]-total[p] for p in PARTIES}
        m={**meta,'source_status':'partial district estimates','district_lines_label':'2022 lines','aggregation_methods_votes':dict(methods),'unresolved_source_votes':dict(unresolved),'difference_from_certified':missing,'match_coverage_pct':round(100*(total['DEM']+total['REP'])/(cert['DEM']+cert['REP']),2),'matched_two_party_votes':total['DEM']+total['REP'],'source_two_party_votes':cert['DEM']+cert['REP']}
        filename=f'{scope}_us_senate_2022.json'; publish('district_contests',filename,{'year':2022,'scope':scope,'contest_type':'us_senate','meta':m,'general':{'results':results}},{'year':2022,'scope':scope,'contest_type':'us_senate','file':filename,'districts':len(results),'district_lines_year':2022,'district_lines_label':'2022 lines'})
        audit['district_layers'][scope]={'districts':len(results),'totals':dict(total),'difference_from_certified':missing,'coverage_pct':m['match_coverage_pct'],'methods':dict(methods)}
    write(DATA/'2022-general/senate_aggregation_audit.json',audit)
    print(audit)

if __name__=='__main__': main()
