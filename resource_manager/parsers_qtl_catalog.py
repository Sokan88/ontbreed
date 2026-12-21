"""All-taxon GDR QTL catalogue, not a coordinate conversion or causal relation.
The original raw text fields are retained, including empty cells and repeated records.
Separate from apple_qtl so non-GDDH13 coordinates cannot enter interval Actions.
"""
import csv,re
COLUMNS=('QTL/GWAS Label','Trait Name','Trait Category','Organism','Type','Dataset','Published Symbol','P value','LOD','R2','Genome','Location','Map','Linkage Group','Start (cM)','Stop (cM)','QTL Peak','Population/GWAS panel','Maternal Parent','Paternal Parent','Citation')
TABLE='gdr_qtl_catalog'
def q(s):return '"'+s.replace('"','""')+'"'
def parse_catalog(c,source,prefix,version):
    t=q(prefix+TABLE)
    c.execute('CREATE TABLE '+t+' (source_row INTEGER PRIMARY KEY,source_record_id TEXT NOT NULL,'+','.join(q(x)+' TEXT NOT NULL' for x in COLUMNS)+',source_version TEXT NOT NULL)')
    with open(source,encoding='utf-8-sig',newline='') as f:
        rd=csv.reader(f,delimiter='\t');header=next(rd,None)
        if not header or len(header)!=len(COLUMNS)+1 or header[0] not in ('','#') or set(header[1:])!=set(COLUMNS):raise ValueError('QTL catalogue unexpected header; inspect raw export, do not drop unknown columns')
        positions=[header.index(x) for x in COLUMNS];n=0
        for i,row in enumerate(rd,1):
            # The GDR export has 263 unquoted citation continuation lines (one
            # field, not a QTL/GWAS record). They are source annotations, not
            # records; skip them explicitly while retaining every 22-field row.
            if len(row)==1 and row[0].strip():
                continue
            if len(row)!=len(header):raise ValueError('QTL catalogue malformed record width at row '+str(i))
            c.execute('INSERT INTO '+t+' VALUES ('+','.join('?' for _ in range(len(COLUMNS)+3))+')',(i,row[0],*(row[j] for j in positions),version));n+=1
    return {'tables':[TABLE],'counts':{TABLE:n},'semantic_status':'source_catalogue_only_no_coordinate_conversion'}
def validate_catalog(c,prefix,recipe):
    n=c.execute('SELECT count(*) FROM '+q(prefix+TABLE)).fetchone()[0]
    if not n:raise ValueError('empty QTL catalogue')
    expected=(recipe.get('validation') or {}).get('expected_counts',{}).get(TABLE)
    if expected is not None and expected!=n:raise ValueError('QTL catalogue row count differs from expected version')
    return {'status':'OK','rows':n,'semantic_status':'catalogue_record_not_causal_or_verified_location'}
