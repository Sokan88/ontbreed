"""R2-4 表型观测矩阵：GDR 出版物数据集 xlsx -> phenotype（长表）。

数据源（GDR /publication_datasets 直接下载，raw/phenotype/）：
- Vanderzande 等苹果树体结构表型（Malus domestica，Accession×性状×Year×Treatment×Tree）
- Crump 等甜樱桃裂果/硬度表型（Prunus avium，Individual×性状_年份_(单位)）

语义纪律：phenotype_observation —— 品种/个体观测值；不同数据集方法口径不可直接合并；
unit/year/treatment/replicate 如实保留。
"""
import os
import re
import sys

import openpyxl

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import db_arg_parser, open_db, clear_table, report, fail, stamp_etl

RAW = os.path.join(os.environ.get('ONTBREED_RAW', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'raw')), 'phenotype')

DDL = '''CREATE TABLE IF NOT EXISTS phenotype (
  accession TEXT NOT NULL,
  species TEXT,
  trait TEXT NOT NULL,
  value REAL,
  unit TEXT,
  year INTEGER,
  treatment TEXT,
  replicate TEXT,
  method TEXT,
  source TEXT NOT NULL,
  UNIQUE(accession, species, trait, year, treatment, replicate, source)
)'''

SRC_VANDERZANDE = 'GDR publication_datasets: Phenotypic_and_Genotypic_data_Stijn_Vanderzande.xlsx (apple tree architecture)'
SRC_CRUMP = 'GDR publication_datasets: Crump_frontiers_supplementary_phen_gen_data_v2.xlsx (sweet cherry cracking/firmness)'
SRC_HOWARD = 'GDR publication_datasets: Howard_2021_Horticulture_Research.xlsx (apple pedigree stock list, Howard et al. 2021)'

DDL_PEDIGREE = '''CREATE TABLE IF NOT EXISTS pedigree (
  accession TEXT NOT NULL,
  genus TEXT,
  species TEXT,
  maternal_parent TEXT,
  paternal_parent TEXT,
  source TEXT NOT NULL,
  UNIQUE(accession, source)
)'''


def load_howard_pedigree(con, path):
    """Howard 2021 stock 表：苹果育种材料的母本/父本（系谱）。Genotype_B 为 SNP 基因型，超出范围不入库。"""
    n = 0
    wb = openpyxl.load_workbook(path, read_only=True)
    ws = wb['stock']
    rows = ws.iter_rows(values_only=True)
    header = next(rows)
    col = {name: i for i, name in enumerate(header) if name}
    for r in rows:
        acc = r[col['stock_name']] if col.get('stock_name') is not None else None
        if not acc:
            continue
        con.execute('INSERT OR IGNORE INTO pedigree VALUES (?,?,?,?,?,?)',
                    (str(acc).strip(),
                     (str(r[col['genus']]).strip() if r[col.get('genus', 0)] else None) if col.get('genus') is not None else None,
                     (str(r[col['species']]).strip() if r[col.get('species', 0)] else None) if col.get('species') is not None else None,
                     (str(r[col['maternal_parent']]).strip() if r[col.get('maternal_parent', 0)] else None) if col.get('maternal_parent') is not None else None,
                     (str(r[col['paternal_parent']]).strip() if r[col.get('paternal_parent', 0)] else None) if col.get('paternal_parent') is not None else None,
                     SRC_HOWARD))
        n += 1
    wb.close()
    return n


def num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if s in ('', 'NA', 'NaN', 'null', '-'):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def load_vanderzande(con, path):
    n = 0
    wb = openpyxl.load_workbook(path, read_only=True)
    ws = wb['Year 1 + Year 2 Phenotypic data']
    rows = ws.iter_rows(values_only=True)
    header = next(rows)
    col = {name: i for i, name in enumerate(header) if name}
    meta_cols = {'Accession', 'Tree', 'Year', 'Treatment'}
    trait_cols = [h for h in header if h and h not in meta_cols]
    for r in rows:
        acc = r[col['Accession']] if col.get('Accession') is not None else None
        if not acc:
            continue
        year = int(num(r[col['Year']]) or 0) or None
        treat = str(r[col['Treatment']] or '') or None
        rep = str(r[col['Tree']] or '') or None
        for t in trait_cols:
            v = num(r[col[t]])
            if v is None:
                continue
            con.execute('INSERT OR IGNORE INTO phenotype VALUES (?,?,?,?,?,?,?,?,?,?)',
                        (str(acc).strip(), 'Malus domestica', str(t).strip(), v, None, year,
                         treat, rep, 'field observation (architecture phenotyping)', SRC_VANDERZANDE))
            n += 1
    wb.close()
    return n


def load_crump(con, path):
    n = 0
    wb = openpyxl.load_workbook(path, read_only=True)
    ws = wb['Phenotypic data']
    rows = ws.iter_rows(values_only=True)
    header = next(rows)
    col = {name: i for i, name in enumerate(header) if name}
    meta_cols = {'Individual', 'Parent 1', 'Parent 2'}
    for r in rows:
        acc = r[col['Individual']] if col.get('Individual') is not None else None
        if not acc:
            continue
        for h in header:
            if not h or h in meta_cols:
                continue
            v = num(r[col[h]])
            if v is None:
                continue
            m = re.match(r'^(.+?)_(\d{4})(?:\s*\((.+?)\))?$', str(h).strip())
            if m:
                trait, year, unit = m.group(1).strip(), int(m.group(2)), m.group(3)
            else:
                trait, year, unit = re.sub(r'\s*\(.+?\)\s*$', '', str(h).strip()), None, None
                mu = re.search(r'\((.+?)\)\s*$', str(h).strip())
                if mu:
                    unit = mu.group(1)
            con.execute('INSERT OR IGNORE INTO phenotype VALUES (?,?,?,?,?,?,?,?,?,?)',
                        (str(acc).strip(), 'Prunus avium', trait, v, unit, year,
                         None, None, 'multi-year field phenotyping (cracking %, firmness g/mm)', SRC_CRUMP))
            n += 1
    wb.close()
    return n


def main():
    ap = db_arg_parser()
    args = ap.parse_args()
    con = open_db(args.db)
    con.execute(DDL)
    con.execute(DDL_PEDIGREE)
    clear_table(con, 'phenotype')
    clear_table(con, 'pedigree')
    n1 = load_vanderzande(con, os.path.join(RAW, 'Phenotypic_and_Genotypic_data_Stijn_Vanderzande.xlsx'))
    n2 = load_crump(con, os.path.join(RAW, 'Crump_frontiers_supplementary_phen_gen_data_v2.xlsx'))
    n3 = load_howard_pedigree(con, os.path.join(RAW, 'Howard_2021_Horticulture_Research.xlsx'))
    con.commit()
    counts = {
        'phenotype': con.execute('SELECT COUNT(*) FROM phenotype').fetchone()[0],
        'phenotype_accessions': con.execute('SELECT COUNT(DISTINCT accession) FROM phenotype').fetchone()[0],
        'phenotype_traits': con.execute('SELECT COUNT(DISTINCT trait) FROM phenotype').fetchone()[0],
        'phenotype_species': con.execute('SELECT COUNT(DISTINCT species) FROM phenotype').fetchone()[0],
        'pedigree': con.execute('SELECT COUNT(*) FROM pedigree').fetchone()[0],
        'pedigree_with_both_parents': con.execute('SELECT COUNT(*) FROM pedigree WHERE maternal_parent IS NOT NULL AND paternal_parent IS NOT NULL').fetchone()[0],
    }
    samples = [dict(r) for r in con.execute('SELECT * FROM phenotype LIMIT 3')]
    stamp_etl(con, 'load_phenotype')
    con.close()
    report('load_phenotype', counts, samples,
           warnings=['phenotype_observation：观测值非遗传估计；两数据集方法/尺度不同，不可直接合并；'
                     'vanderzande_rows=%d crump_rows=%d；howard_pedigree_rows=%d（系谱为育种材料亲本记录，非完整系谱图；SNP 基因型不入库）' % (n1, n2, n3)])


if __name__ == '__main__':
    main()
