"""Exact Zenodo record 14191209 schema; preserve source rows, missingness and management codes."""
import datetime, math
from pathlib import Path
from openpyxl import load_workbook
PHENO=('Row','Position','Genotype','Management','Checks','Year','Country','Envir','Harvest_date','Fruit_weight','Fruit_number','Fruit_weight_single','Color_over','Russet_freq_all','Flowering_intensity','Flowering_begin','Acidity','Sugar','Firmness')
WEATHER=('Date','Temperature','Humidity','Radiation','Location')
SOIL=('Group.1','Group.2','x','Variable')
TABLES={'dc_zenodo_pheno':('Pheno_raw.xlsx',PHENO,33150),'dc_zenodo_weather':('Weather_raw.xlsx',WEATHER,214410),'dc_zenodo_soil':('Soil_raw.xlsx',SOIL,110)}
COLUMNS={'dc_zenodo_pheno':('orchard_row','position','genotype','management','checks','year','country','environment','harvest_date','fruit_weight','fruit_number','fruit_weight_single','color_over','russet_freq_all','flowering_intensity','flowering_begin','acidity','ssc','firmness'), 'dc_zenodo_weather':('timestamp','temperature','humidity','radiation','country'),'dc_zenodo_soil':('country','layer','value','variable')}
COUNTRIES={'BEL','CHE','ESP','FRA','ITA'}
def numeric(x):
    if x is None:return None
    if type(x) not in (int,float) or not math.isfinite(x):raise ValueError('invalid measurement')
    return float(x)
def rows(source,table):
    name,header,count=TABLES[table];w=load_workbook(Path(source)/name,read_only=True,data_only=False)
    try:
        if w.sheetnames!=['Sheet 1']:raise ValueError('unexpected sheets')
        s=w.active;s.reset_dimensions();it=s.values
        if next(it)!=header:raise ValueError('source header mismatch: '+name)
        seen=set();n=0
        for i,r in enumerate(it,2):
            if len(r)!=len(header):raise ValueError('source row width')
            if table=='dc_zenodo_pheno':
                a,b,g,m,ch,y,c,e,*v=r
                if type(a)!=int or type(b)!=int or not isinstance(g,str) or not g or m not in ('1','2') or y not in tuple(map(str,range(2018,2023))) or c not in COUNTRIES or e!=c+'.'+y or (ch is not None and not isinstance(ch,str)):raise ValueError('invalid tree scope')
                key=(c,y,m,a,b);out=(a,b,g,m,ch,int(y),c,e,*map(numeric,v))
            elif table=='dc_zenodo_weather':
                d,t,h,radi,c=r
                if not isinstance(d,datetime.datetime) or c not in COUNTRIES:raise ValueError('invalid weather scope')
                key=(c,d.isoformat());out=(d.isoformat(),numeric(t),numeric(h),numeric(radi),c)
            else:
                c,layer,x,var=r
                if c not in COUNTRIES or layer not in ('lower','upper') or not isinstance(var,str) or not var:raise ValueError('invalid soil scope')
                key=(c,layer,var);out=(c,layer,numeric(x),var)
            if key in seen:raise ValueError('duplicate source key: '+name+':'+str(i))
            seen.add(key);n+=1;yield (i,*out)
        if n!=count:raise ValueError('source count mismatch: '+name)
    finally:w.close()
def parse(con,source,prefix,version):
    counts={}
    for t,cols in COLUMNS.items():
        # Typed columns keep source IDs as text, numerics as REAL, year/plot as INTEGER.
        text={'genotype','management','checks','country','environment','timestamp','layer','variable'};ints={'year','orchard_row','position'}
        ddl=','.join('"'+c+'" '+('TEXT' if c in text else 'INTEGER' if c in ints else 'REAL') for c in cols)
        con.execute(f'CREATE TABLE "{prefix}{t}" (source_row INTEGER PRIMARY KEY,{ddl},source_version TEXT NOT NULL)')
        con.executemany(f'INSERT INTO "{prefix}{t}" VALUES ('+','.join('?' for _ in range(len(cols)+2))+')',((*r,version) for r in rows(source,t)))
        counts[t]=con.execute(f'SELECT count(*) FROM "{prefix}{t}"').fetchone()[0]
    return {'tables':list(TABLES),'counts':counts,'semantic_status':'source_observations_not_genetic_effect'}
def validate(con,prefix,recipe):
    checks=[]
    for t,(_,_,n) in TABLES.items():
        got=con.execute(f'SELECT count(*) FROM "{prefix}{t}"').fetchone()[0]
        if got!=n or recipe['validation']['expected_counts'][t]!=n:raise ValueError('count mismatch')
        checks.append({'check':t,'status':'OK','value':got})
    return {'status':'OK','checks':checks}
