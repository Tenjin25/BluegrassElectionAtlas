"""Normalize published presidential/gubernatorial ticket labels without changing votes."""
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
NAMES = {
 ('president',2000):('Al Gore','George W. Bush'),
 ('president',2004):('John Kerry','George W. Bush'),
 ('president',2008):('Barack Obama','John McCain'),
 ('president',2012):('Barack Obama','Mitt Romney'),
 ('president',2016):('Hillary Clinton','Donald Trump'),
 ('president',2020):('Joseph R. Biden','Donald J. Trump'),
 ('president',2024):('Kamala D. Harris','Donald J. Trump'),
 ('governor',2003):('Ben Chandler','Ernie Fletcher'),
 ('governor',2007):('Steve Beshear','Ernie Fletcher'),
 ('governor',2011):('Steve Beshear','David Williams'),
 ('governor',2015):('Jack Conway','Matt Bevin'),
 ('governor',2019):('Andy Beshear','Matthew G. Bevin'),
 ('governor',2023):('Andy Beshear','Daniel Cameron'),
}

def normalize(obj,names):
    count=0
    if isinstance(obj,dict):
        for party,name in zip(('dem','rep'),names):
            key=party+'_candidate'
            if key in obj and isinstance(obj[key],str) and obj[key].casefold() not in ('no candidate','unknown candidate','varies by source district','') and obj[key]!=name:
                obj[key]=name; count+=1
        for v in obj.values(): count+=normalize(v,names)
    elif isinstance(obj,list):
        for v in obj: count+=normalize(v,names)
    return count

def main():
    changes=0; files=0
    for directory in ('data/contests','data/district_contests','data/atlas/contests','data/atlas/district_contests','data/archive/contests_inactive','data/archive/district_contests_inactive'):
        for path in (ROOT/directory).glob('*.json'):
            for (contest,year),names in NAMES.items():
                if path.stem==f'{contest}_{year}' or path.stem.endswith(f'_{contest}_{year}'):
                    obj=json.loads(path.read_text(encoding='utf-8')); n=normalize(obj,names)
                    if n:
                        path.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n',encoding='utf-8'); changes+=n; files+=1
                    break
    print(f'Normalized {changes} candidate labels across {files} files')

if __name__=='__main__': main()
