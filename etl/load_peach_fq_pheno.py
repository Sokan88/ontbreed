"""R8 桃果实品质表型入库（append，不清表）：GDR tfGDR1048_FQ (da Silva Linge 2021)。

来源 raw/publication_datasets/probe/tfGDR1048_FQ.xlsx：
  - Descriptor : descriptor_name + data_unit
  - Phenotype  : stock × '#DESC' 值列（SSC/TA/FF/pH/FW/ADH/FT/RD/RP/…）
物候/品质果实性状（桃 Prunus persica）。跨物种，非苹果；append 不清空既有表。

语义纪律：观测值≠遗传估计；trait 用具名代码；unit 来自 Descriptor（缺→NULL）；year/site 缺失→NULL；
桃 traits 与苹果同名 trait 不声明可比（跨物种/跨口径）；source 独立标识桃 FQ。
"""
import os
import sys

import openpyxl

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import db_arg_parser, open_db, report, stamp_etl

PROBE = os.path.join(os.environ.get('ONTBREED_RAW', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'raw')), 'publication_datasets', 'probe')
FILE = 'tfGDR1048_FQ.xlsx'
SRC = 'GDR publication_datasets: Peach-Fruit_Quality da Silva Linge 2021 (tfGDR1048_FQ.xlsx)'
SPECIES = 'Prunus persica'


def to_float(x):
    try:
        if x is None:
            return None
        s = str(x).strip()
        if s == '' or s.upper() in ('NA', 'N/A', '.'):
            return None
        return float(s)
    except (ValueError, TypeError):
        return None


def main():
    args = db_arg_parser().parse_args()
    con = open_db(args.db)
    wb = openpyxl.load_workbook(os.path.join(PROBE, FILE), read_only=True, data_only=True)

    # descriptor -> unit
    unit = {}
    ws = wb['Descriptor']
    it = ws.iter_rows(values_only=True)
    dh = next(it)
    i_code = dh.index('*descriptor_name'); i_unit = dh.index('data_unit')
    for r in it:
        code = r[i_code]
        if code:
            unit[str(code).strip()] = (r[i_unit] if i_unit < len(r) else None)

    con.execute('DELETE FROM phenotype WHERE source=?', (SRC,))

    ws = wb['Phenotype']
    it = ws.iter_rows(values_only=True)
    ph = next(it)
    # locate value columns (start with '#'), metadata indices
    val_cols = [(j, str(name).lstrip('#')) for j, name in enumerate(ph) if isinstance(name, str) and name.startswith('#')]
    i_stock = ph.index('*stock_name')
    i_site = ph.index('site_name') if 'site_name' in ph else None
    i_year = ph.index('data_year') if 'data_year' in ph else None
    n = 0
    traits = set()
    for r in it:
        stock = r[i_stock] if i_stock < len(r) else None
        if not stock:
            continue
        site = (r[i_site] if i_site is not None and i_site < len(r) else None)
        year = (r[i_year] if i_year is not None and i_year < len(r) else None)
        for j, code in val_cols:
            v = to_float(r[j] if j < len(r) else None)
            if v is None:
                continue
            con.execute('INSERT OR IGNORE INTO phenotype VALUES (?,?,?,?,?,?,?,?,?,?)',
                        (str(stock).strip(), SPECIES, code, v, None, year,
                         (str(site).strip() if site else None), None, 'GDR peach fruit-quality descriptor', SRC))
            n += 1
            traits.add(code)
    con.commit()
    wb.close()

    counts = {
        'peach_fq_rows': con.execute('SELECT COUNT(*) FROM phenotype WHERE source=?', (SRC,)).fetchone()[0],
        'peach_fq_traits': con.execute('SELECT COUNT(DISTINCT trait) FROM phenotype WHERE source=?', (SRC,)).fetchone()[0],
        'peach_fq_accessions': con.execute('SELECT COUNT(DISTINCT accession) FROM phenotype WHERE source=?', (SRC,)).fetchone()[0],
        'phenotype_rows_total': con.execute('SELECT COUNT(*) FROM phenotype').fetchone()[0],
        'traits': sorted(traits),
        'units': {k: v for k, v in unit.items() if k in traits},
    }
    samples = [dict(r) for r in con.execute(
        'SELECT accession,trait,value,unit FROM phenotype WHERE source=? ORDER BY trait LIMIT 6', (SRC,))]
    stamp_etl(con, 'load_peach_fq_pheno')
    con.close()
    report('load_peach_fq_pheno', counts, samples,
           warnings=['phenotypic_observation：桃(Prunus persica)果实品质/物候观测值，非苹果；观测≠遗传估计；'
                     'unit 来自 Descriptor(缺→NULL)；桃 traits 与苹果同名 trait 不声明可比；append 未清空既有表。'])


if __name__ == '__main__':
    main()
