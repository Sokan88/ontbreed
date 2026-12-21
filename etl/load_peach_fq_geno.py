"""R9 桃 FQ 基因型入库（append，不清苹果表）：tfGDR1048_FQ Genotype_B (632 stocks × 4004 SNP_IGA)。

dosage: AA=homo-A=0, AB=het=1, BB=homo-B=2（与既有苹果数据同约定）；缺失/NA 跳过。
SNP_IGA 在 gdr_marker 无物理位置（已查 0 条）→ resolved=0，如实。
marker_id 用整数 PK，接在现有 max(marker_id) 之后，避免与苹果数据集冲突。
新 dataset='peach_fq_daSilvaLinge2021'，先删后插（幂等），不清空其他数据集。

语义纪律：观测判型(AA/AB/BB)≠育种结论；无物理位置→关联只能到标记名级，无基因邻近；append 未动苹果数据。
"""
import os
import sys

import openpyxl

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import db_arg_parser, open_db, report, stamp_etl

PROBE = os.path.join(os.environ.get('ONTBREED_RAW', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'raw')), 'publication_datasets', 'probe')
FILE = 'tfGDR1048_FQ.xlsx'
DS = 'peach_fq_daSilvaLinge2021'
SRCVER = 'GDR publication_datasets tfGDR1048_FQ (da Silva Linge 2021 peach fruit quality)'
DOS = {'AA': 0, 'AB': 1, 'BB': 2}


def main():
    args = db_arg_parser().parse_args()
    con = open_db(args.db)
    con.execute('DELETE FROM genotype_call WHERE dataset=?', (DS,))
    con.execute('DELETE FROM genotype_marker WHERE dataset=?', (DS,))
    con.execute('DELETE FROM genotype_source WHERE dataset=?', (DS,))

    wb = openpyxl.load_workbook(os.path.join(PROBE, FILE), read_only=True, data_only=True)
    ws = wb['Genotype_B']
    it = ws.iter_rows(values_only=True)
    h = next(it)
    i_stock = h.index('*stock_name')
    marker_cols = [(j, str(name).strip()) for j, name in enumerate(h) if j > i_stock and isinstance(name, str) and name.startswith('SNP_')]
    start_id = (con.execute('SELECT COALESCE(MAX(marker_id),0) FROM genotype_marker').fetchone()[0]) + 1
    mid = {}
    for k, (j, name) in enumerate(marker_cols):
        mid[j] = start_id + k
        con.execute('INSERT INTO genotype_marker(marker_id,dataset,marker_name,gdr_name,landmark,pos_start,pos_stop,resolved)'
                    ' VALUES (?,?,?,?,?,?,?,?)', (mid[j], DS, name, None, None, None, None, 0))
    samples = set()
    n_calls = 0
    pending = []
    for r in it:
        stock = r[i_stock] if i_stock < len(r) else None
        if not stock:
            continue
        s = str(stock).strip()
        samples.add(s)
        for j, m_id in mid.items():
            g = r[j] if j < len(r) else None
            if g is None:
                continue
            gs = str(g).strip()
            d = DOS.get(gs)
            if d is None:
                continue
            pending.append((DS, m_id, s, gs, d))
            n_calls += 1
        if len(pending) >= 100000:
            con.executemany('INSERT INTO genotype_call(dataset,marker_id,sample,genotype,dosage) VALUES (?,?,?,?,?)', pending)
            con.commit(); pending = []
    if pending:
        con.executemany('INSERT INTO genotype_call(dataset,marker_id,sample,genotype,dosage) VALUES (?,?,?,?,?)', pending)
    con.commit()
    wb.close()
    con.execute('INSERT INTO genotype_source(dataset,species,file,sheet,n_samples,n_markers,n_calls,n_markers_with_pos,source_version)'
                ' VALUES (?,?,?,?,?,?,?,?,?)',
                (DS, 'Prunus persica', FILE, 'Genotype_B', len(samples), len(marker_cols), n_calls, 0, SRCVER))
    con.commit()

    counts = {
        'dataset': DS, 'n_samples': len(samples), 'n_markers': len(marker_cols), 'n_calls': n_calls,
        'calls_in_db': con.execute('SELECT COUNT(*) FROM genotype_call WHERE dataset=?', (DS,)).fetchone()[0],
        'with_dosage': con.execute('SELECT COUNT(*) FROM genotype_call WHERE dataset=? AND dosage IS NOT NULL', (DS,)).fetchone()[0],
        'markers_in_db': con.execute('SELECT COUNT(*) FROM genotype_marker WHERE dataset=?', (DS,)).fetchone()[0],
        'total_genotype_calls_all': con.execute('SELECT COUNT(*) FROM genotype_call').fetchone()[0],
        # pairing with peach phenotype
        'peach_pair_accessions': con.execute(
            'SELECT COUNT(*) FROM (SELECT DISTINCT sample FROM genotype_call WHERE dataset=? '
            "INTERSECT SELECT DISTINCT accession FROM phenotype WHERE species='Prunus persica')", (DS,)).fetchone()[0],
    }
    stamp_etl(con, 'load_peach_fq_geno')
    con.close()
    report('load_peach_fq_geno', counts, [],
           warnings=['genotype：AA/AB/BB→0/1/2 剂量观测；SNP_IGA 无物理位置(gdr_marker 0)→resolved=0，关联只到标记名级无基因邻近；'
                     'append 未清空苹果基因型；观测判型≠育种结论。'])


if __name__ == '__main__':
    main()
