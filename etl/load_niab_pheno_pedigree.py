"""R5 NIAB 苹果多亲群体（append，不清表）：canker（溃疡病抗性）表型 BLUP + 系谱。

数据源（GDR publication_datasets 直下载，raw/publication_datasets/map(qtl)_data_template NIAB V2.xlsx）：
  - QTL_Trait_Data : stock × descriptor(canker 8 性状) × mean(=基因型 BLUP) → phenotype
  - Stock          : stock 母本/父本 → pedigree
genotype 已由 load_genotype.load_niab 入库（niab_apple, 490 stocks × 5915 markers）。

语义纪律（append 不清空既有表，INSERT OR IGNORE）：
  - phenotype：值为基因型 BLUP（≈最佳估计，非单株原始重复）；trait 为 canker 疾病抗性（非果实糖酸），treatment 记 site 以区分多地点；unit/year NULL 如实缺失；source 独立标识。
  - pedigree：NIAB 系谱 source 与 Howard 系谱分开（UNIQUE(accession,source)），同名材料两源并存不覆盖。
  - 不声称 NIAB stock 与 GDR passport 同一 accession。
"""
import os
import sys

import openpyxl

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import db_arg_parser, open_db, report, stamp_etl

PUB = os.path.join(os.environ.get('ONTBREED_RAW', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'raw')), 'publication_datasets')
FILE = 'map(qtl)_data_template NIAB V2.xlsx'
SRC = 'GDR publication_datasets: NIAB apple MPP canker QTL (map(qtl)_data_template NIAB V2.xlsx)'
METHOD = 'NIAB apple MPP genotype BLUP (canker disease resistance); not single-tree replicate'
SPECIES = 'Malus domestica'


def clean_trait(s):
    return str(s).strip().lstrip('.').strip()


def to_float(x):
    try:
        if x is None or str(x).strip() == '':
            return None
        return float(x)
    except (ValueError, TypeError):
        return None


def main():
    args = db_arg_parser().parse_args()
    con = open_db(args.db)
    wb = openpyxl.load_workbook(os.path.join(PUB, FILE), read_only=True, data_only=True)

    # phenotype from QTL_Trait_Data
    ws = wb['QTL_Trait_Data']
    it = ws.iter_rows(min_row=2, values_only=True)
    n_ph = 0
    traits = set()
    for r in it:
        L = len(r)
        stock = r[1] if L > 1 else None
        desc = r[4] if L > 4 else None
        site = r[6] if L > 6 else None
        mean = r[7] if L > 7 else None
        v = to_float(mean)
        if not stock or not desc or v is None:
            continue
        trait = clean_trait(desc)
        traits.add(trait)
        con.execute('INSERT OR IGNORE INTO phenotype VALUES (?,?,?,?,?,?,?,?,?,?)',
                    (str(stock).strip(), SPECIES, trait, v, None, None,
                     (str(site).strip() if site else None), None, METHOD, SRC))
        n_ph += 1
    con.commit()

    # pedigree from Stock
    ws = wb['Stock']
    it = ws.iter_rows(min_row=2, values_only=True)
    n_ped = 0
    for r in it:
        L = len(r)
        stock = r[0] if L > 0 else None
        genus = r[2] if L > 2 else None
        species = r[3] if L > 3 else None
        maternal = r[9] if L > 9 else None
        paternal = r[8] if L > 8 else None
        if not stock:
            continue
        con.execute('INSERT OR IGNORE INTO pedigree(accession,genus,species,maternal_parent,paternal_parent,source)'
                    ' VALUES (?,?,?,?,?,?)',
                    (str(stock).strip(), (genus or 'Malus'), (species or 'domestica'),
                     (str(maternal).strip() if maternal else None),
                     (str(paternal).strip() if paternal else None), SRC))
        n_ped += 1
    con.commit()
    wb.close()

    counts = {
        'niab_phenotype_rows': con.execute('SELECT COUNT(*) FROM phenotype WHERE source=?', (SRC,)).fetchone()[0],
        'niab_phenotype_traits': con.execute('SELECT COUNT(DISTINCT trait) FROM phenotype WHERE source=?', (SRC,)).fetchone()[0],
        'niab_phenotype_accessions': con.execute('SELECT COUNT(DISTINCT accession) FROM phenotype WHERE source=?', (SRC,)).fetchone()[0],
        'niab_pedigree_rows': con.execute('SELECT COUNT(*) FROM pedigree WHERE source=?', (SRC,)).fetchone()[0],
        'niab_pedigree_with_both_parents': con.execute('SELECT COUNT(*) FROM pedigree WHERE source=? AND maternal_parent IS NOT NULL AND paternal_parent IS NOT NULL', (SRC,)).fetchone()[0],
        'phenotype_rows_total': con.execute('SELECT COUNT(*) FROM phenotype').fetchone()[0],
        'pedigree_rows_total': con.execute('SELECT COUNT(*) FROM pedigree').fetchone()[0],
        'traits': sorted(traits),
    }
    samples = [dict(r) for r in con.execute(
        'SELECT accession,trait,value,treatment FROM phenotype WHERE source=? ORDER BY trait LIMIT 4', (SRC,))]
    stamp_etl(con, 'load_niab_pheno_pedigree')
    con.close()
    report('load_niab_pheno_pedigree', counts, samples,
           warnings=['phenotypic_observation：NIAB 值为基因型 BLUP(canker 疾病抗性，非果实糖酸)，treatment=site 区分多地点；'
                     'unit/year 缺失→NULL；append 未清空既有表；NIAB 系谱 source 独立，同名材料与 Howard 并存不覆盖；'
                     'NIAB stock 与 GDR passport 未声称同一 accession。'])


if __name__ == '__main__':
    main()
