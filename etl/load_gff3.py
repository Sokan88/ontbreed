"""GDDH13 GFF3 基因模型 -> gene_exon / transcript_structure。
用途：实体详情补外显子/转录本结构；校验现有 has_transcript。
"""
import gzip
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import db_arg_parser, open_db, clear_table, report, fail, stamp_etl


def _attrs(s):
    out = {}
    for kv in s.split(';'):
        if '=' in kv:
            k, v = kv.split('=', 1)
            out[k] = v
    return out


def main():
    args = db_arg_parser().parse_args()
    path = os.path.join(args.raw, 'gdr', 'GDDH13_v1.1_gene_models_20170612.gff3.gz')
    if not os.path.exists(path):
        fail('load_gff3', 'missing file: ' + path)
    con = open_db(args.db)
    clear_table(con, 'gene_exon')
    clear_table(con, 'transcript_structure')
    VER = 'GDDH13 v1.1 gene models 20170612 (GDR)'
    # transcript -> (gene_id, chr, start, end, strand, bio_type)
    tx = {}
    exons = defaultdict(list)   # transcript_id -> [(start, end)]
    n_lines = 0
    with gzip.open(path, 'rt', encoding='utf-8', errors='replace') as f:
        for line in f:
            if line.startswith('#'):
                continue
            n_lines += 1
            parts = line.rstrip('\n').split('\t')
            if len(parts) < 9:
                continue
            seqid, _src, ftype, start, end, _score, strand, _frame, attr_s = parts
            a = _attrs(attr_s)
            if ftype == 'exon':
                parent = (a.get('Parent') or '')
                for pid in parent.split(','):
                    if pid:
                        try:
                            exons[pid].append((int(start), int(end)))
                        except ValueError:
                            pass
            elif ftype in ('mRNA', 'ncRNA', 'rRNA', 'tRNA', 'transcript'):
                tid = a.get('ID') or ''
                gid = (a.get('Parent') or '').replace('gene:', '', 1)
                if tid:
                    tx[tid] = (gid, seqid, int(start) if start.isdigit() else None,
                               int(end) if end.isdigit() else None, strand, ftype)
            elif ftype == 'gene':
                pass
    n_exon_rows = 0
    batch = []
    for tid, elist in exons.items():
        t = tx.get(tid)
        gid = t[0] if t else (tid.split('.')[0] if tid.startswith('MD') else None)
        elist.sort()
        for i, (s, e) in enumerate(elist, 1):
            n_exon_rows += 1
            batch.append((gid, tid, i, s, e, VER))
            if len(batch) >= 5000:
                con.executemany('INSERT INTO gene_exon VALUES (?,?,?,?,?,?)', batch); batch = []
    if batch:
        con.executemany('INSERT INTO gene_exon VALUES (?,?,?,?,?,?)', batch)
    batch = []
    for tid, (gid, seqid, s, e, strand, ftype) in tx.items():
        batch.append((tid, gid, seqid, s, e, strand, ftype, len(exons.get(tid, [])), VER))
        if len(batch) >= 5000:
            con.executemany('INSERT INTO transcript_structure VALUES (?,?,?,?,?,?,?,?,?)', batch); batch = []
    if batch:
        con.executemany('INSERT INTO transcript_structure VALUES (?,?,?,?,?,?,?,?,?)', batch)
    con.commit()
    counts = {
        'gene_exon': con.execute('SELECT COUNT(*) FROM gene_exon').fetchone()[0],
        'transcript_structure': con.execute('SELECT COUNT(*) FROM transcript_structure').fetchone()[0],
        'transcript_structure_genes': con.execute('SELECT COUNT(DISTINCT gene_id) FROM transcript_structure').fetchone()[0],
    }
    samples = [dict(r) for r in con.execute('SELECT * FROM transcript_structure LIMIT 2')]
    samples += [dict(r) for r in con.execute('SELECT * FROM gene_exon LIMIT 2')]
    stamp_etl(con, 'load_gff3')
    con.close()
    report('load_gff3', counts, samples,
           warnings=['parsed_lines=%d；exon 无 Parent 指向已知转录本时按 ID 前缀回退基因号，可能略少于 mRNA 表（源模型含非登记转录本）。' % n_lines])


if __name__ == '__main__':
    main()
