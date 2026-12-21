"""Parser for REFPOP v2 unadjusted tree-year observations, not the historical OOF data."""
import csv, math, re
from pathlib import Path

COLS=('Year','Country','Row','Position','Genotype','Management','Sugar','Acidity')
COUNTRIES={'BEL','CHE','ESP','FRA','ITA','POL'}
TABLE='dc_refpop_tree_observation'

def number(s):
    s=s.strip()
    if s in ('','NA','NaN','N/A','.','NULL'):return None
    # Decimal comma allowed only in a non-comma-delimited source field.
    if re.fullmatch(r'[+-]?\d+,\d+',s):s=s.replace(',','.')
    x=float(s)
    if not math.isfinite(x) or x<0:raise ValueError('invalid measurement; no imputation')
    return x

def read_rows(source):
    with Path(source).open(encoding='utf-8-sig',newline='') as f:
        line=f.readline();f.seek(0)
        matches=[]
        for delim in ('\t',';',','):
            hdr=next(csv.reader([line],delimiter=delim))
            if set(COLS)<=set(x.strip() for x in hdr):matches.append(delim)
        if len(matches)!=1:raise ValueError('unrecognized REFPOP header/delimiter')
        reader=csv.DictReader(f,delimiter=matches[0]);reader.fieldnames=[x.strip() for x in reader.fieldnames]
        if len(reader.fieldnames)!=len(set(reader.fieldnames)):raise ValueError('duplicate columns')
        seen=set();rows=[]
        for line_no,r in enumerate(reader,2):
            if None in r or any(r.get(c) is None for c in COLS):raise ValueError('malformed row')
            year=int(r['Year']);country=r['Country'].strip();row=r['Row'].strip();pos=r['Position'].strip();gid=r['Genotype'].strip();management=r['Management'].strip()
            # A tree-year is one record; unknown identity is not invented.
            if year not in (2017,2018,2019,2020) or country not in COUNTRIES or management!='M1' or not all(v and v not in ('NA','NaN','.') for v in (row,pos,gid)):raise ValueError('unrecognized scope or incomplete tree identity')
            key=(year,country,row,pos,management)
            if key in seen:raise ValueError('duplicate tree-year identity')
            seen.add(key);rows.append((line_no,year,country,row,pos,gid,management,number(r['Sugar']),number(r['Acidity'])))
        if not rows or not any(r[-2] is not None for r in rows):raise ValueError('empty usable dataset')
        return rows

def parse(con,source,prefix,version):
    rows=read_rows(source)
    con.execute(f'CREATE TABLE "{prefix}{TABLE}" (source_row INTEGER PRIMARY KEY,year INTEGER,country TEXT,orchard_row TEXT,position TEXT,genotype TEXT,management TEXT,ssc REAL,acidity REAL,source_version TEXT)')
    con.executemany(f'INSERT INTO "{prefix}{TABLE}" VALUES (?,?,?,?,?,?,?,?,?,?)',[(*r,version) for r in rows])
    return {'tables':[TABLE],'counts':{TABLE:len(rows)},'semantic_status':'observed_tree_year_not_genetic_effect'}

def validate(con,prefix,recipe):
    n,ssc=con.execute(f'SELECT COUNT(*),COUNT(ssc) FROM "{prefix}{TABLE}"').fetchone()
    if n!=recipe['validation']['expected_counts'][TABLE] or n<=0 or ssc<=0:raise ValueError('REFPOP count/measurement validation failed')
    return {'status':'OK','checks':[{'check':'row_count','value':n,'status':'OK'},{'check':'ssc_nonmissing','value':ssc,'status':'OK'}]}
