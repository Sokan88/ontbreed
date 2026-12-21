"""R3 基因型矩阵入库（零下载）：把 GDR 出版物数据集 xlsx 中此前被 load_phenotype 明确跳过的
SNP 基因型解析进 genotype_source / genotype_marker / genotype_call，并把标记名经本地 gdr_marker
坐标桥挂到 GDDH13 v1.1 基因组位置。

数据已在 ontbreed-v2-data/raw/phenotype（三个文件都是 Phenotypic_and_Genotypic / Howard_2021）：
  - Howard_2021_Horticulture_Research.xlsx     : Genotype_B (样本行 × 标记列, 值 'A|A/A|B/B|B')
  - Phenotypic_and_Genotypic_data_Stijn_Vanderzande.xlsx : Genotypic Data (样本行 × 标记列, 值 AA/AB/BB)
  - Crump_frontiers_supplementary_phen_gen_data_v2.xlsx  : 两个甜樱桃群体
        * Seedling Pop'n : 标记行 × 样本列, 二倍体 'A A/B B/A B'（可定 dosage）
        * Combined Pop'n : 标记行 × 样本列, 单字母等位 'A/G/-'（坍缩/共识编码，无法判杂合 → dosage=NULL，保留等位原文）

语义纪律（genotype_call）：
  - genotype = 观测原始判型（AA/AB/BB 或单字母等位 A/G）；dosage = homo-A=0/het=1/homo-B=2，无法判者 NULL，缺失不插补。
  - A/B 方向按各数据集自身 reference 基线，跨数据集不可未对齐直接合并 (orientation_not_cross_comparable)；
    Combined Pop'n 为单等位坍缩编码（hets 不可辨），仅作等位/剂量（0/2）粗用，需回原文核对。
  - marker→位置经坐标桥（同组装 GDDH13 v1.1）；无匹配 resolved=0 如实缺失（Howard 的 $SNP_FB_* 需 Howard2021 SNP 阵列 map 补）；
    Crump 用数据集内联物理位置（樱桃独立组装）。
"""
import os
import sys

import openpyxl

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import db_arg_parser, open_db, report, fail, stamp_etl

RAW = os.path.join(os.environ.get('ONTBREED_RAW', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'raw')), 'phenotype')
PUB = os.path.join(os.environ.get('ONTBREED_RAW', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'raw')), 'publication_datasets')

DDL = '''
DROP TABLE IF EXISTS genotype_call;
DROP TABLE IF EXISTS genotype_marker;
DROP TABLE IF EXISTS genotype_source;
CREATE TABLE genotype_source (
  dataset TEXT PRIMARY KEY, species TEXT, file TEXT, sheet TEXT,
  n_samples INTEGER, n_markers INTEGER, n_calls INTEGER, n_markers_with_pos INTEGER,
  source_version TEXT
);
CREATE TABLE genotype_marker (
  marker_id INTEGER PRIMARY KEY, dataset TEXT NOT NULL, marker_name TEXT NOT NULL,
  gdr_name TEXT, landmark TEXT, pos_start INTEGER, pos_stop INTEGER, resolved INTEGER DEFAULT 0
);
CREATE INDEX idx_gtmarker_ds_name ON genotype_marker(dataset, marker_name);
CREATE TABLE genotype_call (
  dataset TEXT NOT NULL, marker_id INTEGER NOT NULL, sample TEXT NOT NULL,
  genotype TEXT, dosage INTEGER
);
CREATE INDEX idx_gtcall_marker ON genotype_call(dataset, marker_id);
CREATE INDEX idx_gtcall_sample ON genotype_call(dataset, sample);
'''

VER = 'GDR publication_datasets 2026 (Howard 2021 / Vanderzande 8K / Crump cherry / NIAB apple)'
DOSAGE = {'AA': 0, 'AB': 1, 'BA': 1, 'BB': 2}


def parse_call(val):
    """返回 (genotype, dosage)；缺失返回 (None,None)。二倍体判 dosage，单字母等位保留原文但 dosage=None。"""
    if val is None:
        return None, None
    s = str(val).strip().upper().replace(' ', '').replace('|', '')
    if s in ('', '-', '--'):
        return None, None
    if s in DOSAGE:
        return s, DOSAGE[s]
    if len(s) == 1 and s in 'ACGT':
        return s, None
    return None, None


def norm_marker(name):
    return str(name).strip().lstrip('$').strip()


def to_int(x):
    try:
        if x is None:
            return None
        s = str(x).strip()
        if s == '':
            return None
        return int(float(s))
    except (ValueError, TypeError):
        return None


def load_positions(con):
    """gdr_marker 标记名 -> (landmark, pos_start, pos_stop)；只保留有 landmark+基因组位置的（首个优良记录）。"""
    d = {}
    for name, land, s, e in con.execute(
            'SELECT "Marker Name",Landmark,"Genome Position (Start)","Genome Position (Stop)" FROM gdr_marker'):
        if not name:
            continue
        n = str(name).strip()
        if n in d:
            continue
        if land not in (None, '') and s not in (None, ''):
            d[n] = (str(land), to_int(s), to_int(e))
    return d


class Buf:
    def __init__(self, con, batch=20000):
        self.con = con
        self.batch = batch
        self.rows = []
        self.total = 0

    def add(self, r):
        self.rows.append(r)
        if len(self.rows) >= self.batch:
            self.flush()

    def flush(self):
        if self.rows:
            self.con.executemany(
                'INSERT INTO genotype_call(dataset,marker_id,sample,genotype,dosage) VALUES (?,?,?,?,?)', self.rows)
            self.total += len(self.rows)
            self.rows = []


def _insert_marker(con, ctr, dataset, raw, pos):
    mid = ctr[0]
    ctr[0] += 1
    nm = norm_marker(raw)
    gnam = None
    land = ps = pe = None
    resolved = 0
    if nm in pos:
        land, ps, pe = pos[nm]
        gnam = nm
        resolved = 1
    con.execute('INSERT INTO genotype_marker(marker_id,dataset,marker_name,gdr_name,landmark,pos_start,pos_stop,resolved)'
                ' VALUES (?,?,?,?,?,?,?,?)', (mid, dataset, str(raw).strip(), gnam, land, ps, pe, resolved))
    return mid, resolved


def _store_source(con, dataset, species, file, sheet, nsamp, nmark, ncalls, nmapped):
    con.execute('INSERT OR REPLACE INTO genotype_source VALUES (?,?,?,?,?,?,?,?,?)',
                (dataset, species, file, sheet, nsamp, nmark, ncalls, nmapped, VER))


def load_howard(con, pos, ctr):
    file = 'Howard_2021_Horticulture_Research.xlsx'
    wb = openpyxl.load_workbook(os.path.join(RAW, file), read_only=True, data_only=True)
    ws = wb['Genotype_B']
    it = ws.iter_rows(values_only=True)
    header = next(it)
    hi = {h: i for i, h in enumerate(header) if h}
    sidx = hi.get('*stock_name')
    start = 4
    markers = list(header[start:])
    ncol = len(markers)
    ds = 'howard2021_genotype_B'
    mid_map = []
    nmapped = 0
    for m in markers:
        mid, res = _insert_marker(con, ctr, ds, m, pos)
        mid_map.append(mid)
        nmapped += res
    buf = Buf(con)
    nsamp = 0
    for row in it:
        if sidx is None or sidx >= len(row):
            continue
        sample = row[sidx]
        if not sample:
            continue
        nsamp += 1
        sample = str(sample).strip()
        for j in range(ncol):
            k = start + j
            v = row[k] if k < len(row) else None
            g, dg = parse_call(v)
            if g is not None:
                buf.add((ds, mid_map[j], sample, g, dg))
    buf.flush()
    wb.close()
    _store_source(con, ds, 'Malus x domestica', file, 'Genotype_B', nsamp, ncol, buf.total, nmapped)
    return ds, nsamp, ncol, buf.total, nmapped


def load_vanderzande(con, pos, ctr):
    file = 'Phenotypic_and_Genotypic_data_Stijn_Vanderzande.xlsx'
    wb = openpyxl.load_workbook(os.path.join(RAW, file), read_only=True, data_only=True)
    ws = wb['Genotypic Data']
    rows = list(ws.iter_rows(values_only=True))
    wb.close()
    header = rows[1]
    start = 1
    markers = list(header[start:])
    ncol = len(markers)
    ds = 'vanderzande_8k'
    mid_map = []
    nmapped = 0
    for m in markers:
        mid, res = _insert_marker(con, ctr, ds, m, pos)
        mid_map.append(mid)
        nmapped += res
    buf = Buf(con)
    nsamp = 0
    for r in rows[2:]:
        sample = r[0] if r else None
        if not sample:
            continue
        nsamp += 1
        sample = str(sample).strip()
        for j in range(ncol):
            k = start + j
            v = r[k] if k < len(r) else None
            g, dg = parse_call(v)
            if g is not None:
                buf.add((ds, mid_map[j], sample, g, dg))
    buf.flush()
    _store_source(con, ds, 'Malus domestica', file, 'Genotypic Data', nsamp, ncol, buf.total, nmapped)
    return ds, nsamp, ncol, buf.total, nmapped


CRUMP_META = {'rs_SNP_Name', 'Original_Array_Name', 'SNP_Name', 'Chromosome_Physical',
              'Position_Physical (bp)', 'Chromosome_Genetic', 'Position_Genetic (cM)',
              'Position_Geneteic (cM)', 'Cracking_reduced_included', 'Firmness_reduced_included'}


def load_crump(con, pos, ctr, sheet, ds):
    file = 'Crump_frontiers_supplementary_phen_gen_data_v2.xlsx'
    wb = openpyxl.load_workbook(os.path.join(RAW, file), read_only=True, data_only=True)
    ws = wb[sheet]
    it = ws.iter_rows(values_only=True)
    header = next(it)
    hi = {h: i for i, h in enumerate(header) if h}
    sample_cols = [i for i, h in enumerate(header) if h and h not in CRUMP_META]
    nsamp = len(sample_cols)
    i_snp = hi.get('SNP_Name') or hi.get('rs_SNP_Name')
    i_land = hi.get('Chromosome_Physical')
    i_pos = hi.get('Position_Physical (bp)')
    buf = Buf(con)
    nmark = 0
    nmapped = 0
    for row in it:
        if i_snp is None or i_snp >= len(row):
            continue
        raw = row[i_snp]
        if not raw:
            continue
        mid = ctr[0]
        ctr[0] += 1
        nmark += 1
        nm = norm_marker(raw)
        land = row[i_land] if (i_land is not None and i_land < len(row)) else None
        ps = to_int(row[i_pos]) if (i_pos is not None and i_pos < len(row)) else None
        gnam = None
        resolved = 0
        if nm in pos:
            land, ps, pe = pos[nm]
            gnam = nm
            resolved = 1
        elif land not in (None, '') and ps is not None:
            resolved = 1
            land = str(land).strip()
        con.execute('INSERT INTO genotype_marker(marker_id,dataset,marker_name,gdr_name,landmark,pos_start,pos_stop,resolved)'
                    ' VALUES (?,?,?,?,?,?,?,?)',
                    (mid, ds, str(raw).strip(), gnam,
                     (str(land).strip() if land not in (None, '') else None), ps, ps, resolved))
        if resolved:
            nmapped += 1
        for i in sample_cols:
            v = row[i] if i < len(row) else None
            g, dg = parse_call(v)
            if g is not None:
                buf.add((ds, mid, str(header[i]).strip(), g, dg))
    buf.flush()
    wb.close()
    _store_source(con, ds, 'Prunus avium', file, sheet, nsamp, nmark, buf.total, nmapped)
    return ds, nsamp, nmark, buf.total, nmapped


def norm_dip(v):
    """NIAB 二倍体判型 'A|G' -> ('A','G')（排序）；缺失/无法判 -> None。"""
    if v is None:
        return None
    s = str(v).strip().upper()
    if s in ('', '-', '--', 'NA', 'NAN'):
        return None
    if '|' in s:
        parts = [p.strip() for p in s.split('|') if p.strip()]
    elif '/' in s:
        parts = [p.strip() for p in s.split('/') if p.strip()]
    elif len(s) == 2:
        parts = [s[0], s[1]]
    elif len(s) == 1:
        parts = [s]
    else:
        return None
    parts = [p for p in parts if p and len(p) <= 8]
    if not parts:
        return None
    return tuple(sorted(parts))


def load_niab(con, pos, ctr):
    """NIAB 苹果多亲群体 genotype_snp_wide_form：491 stock × SNP_FB/AX 标记。
    无物理位置(cM 遗传图) -> resolved 靠 gdr_marker 命中；dosage 相对每标记二态等位(首等位=0/杂合=1/次等位=2)。"""
    file = 'mcl_template_genotype NIAB apple pop.xlsx'
    path = os.path.join(PUB, file)
    ds = 'niab_apple'
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb['genotype_snp_wide_form']
    it = ws.iter_rows(values_only=True)
    header = next(it)
    hi = {h: i for i, h in enumerate(header) if h}
    sidx = hi.get('*stock_name', 1)
    start = 4
    markers = [str(h).lstrip('#') for h in header[start:]]
    ncol = len(markers)
    # pass1: 每标记等位集（判定二态 ref/alt）
    wb1 = openpyxl.load_workbook(path, read_only=True, data_only=True)
    it1 = wb1['genotype_snp_wide_form'].iter_rows(min_row=2, values_only=True)
    allele_sets = [set() for _ in range(ncol)]
    for row in it1:
        L = len(row)
        for j in range(ncol):
            k = start + j
            if k >= L:
                continue
            g = norm_dip(row[k])
            if g:
                allele_sets[j].update(g)
    wb1.close()
    refalt = []
    for s in allele_sets:
        al = sorted(s)
        if len(al) == 2:
            refalt.append((al[0], al[1]))
        elif len(al) == 1:
            refalt.append((al[0], al[0]))
        else:
            refalt.append(None)
    mid_map = []
    nmapped = 0
    for m in markers:
        mid, res = _insert_marker(con, ctr, ds, m, pos)
        mid_map.append(mid)
        nmapped += res
    buf = Buf(con)
    nsamp = 0
    for row in it:
        L = len(row)
        if sidx >= L:
            continue
        sample = row[sidx]
        if not sample:
            continue
        nsamp += 1
        sample = str(sample).strip()
        for j in range(ncol):
            k = start + j
            if k >= L:
                continue
            g = norm_dip(row[k])
            if not g:
                continue
            ra = refalt[j]
            if ra is None:
                dosage = None
            elif len(set(g)) == 1:
                dosage = 0 if g[0] == ra[0] else 2
            else:
                dosage = 1
            buf.add((ds, mid_map[j], sample, '/'.join(g), dosage))
    buf.flush()
    wb.close()
    _store_source(con, ds, 'Malus domestica', file, 'genotype_snp_wide_form', nsamp, ncol, buf.total, nmapped)
    return ds, nsamp, ncol, buf.total, nmapped


def main():
    args = db_arg_parser().parse_args()
    con = open_db(args.db)
    con.executescript(DDL)
    con.execute('PRAGMA synchronous=OFF')
    con.execute('PRAGMA cache_size=-262144')
    con.commit()
    pos = load_positions(con)
    print('gdr_marker positions loaded: %d' % len(pos), file=sys.stderr)
    ctr = [1]
    results = []
    results.append(load_howard(con, pos, ctr))
    con.commit()
    results.append(load_vanderzande(con, pos, ctr))
    con.commit()
    results.append(load_crump(con, pos, ctr, "Genotypic Data - Seedling Pop'n", 'crump_seedling'))
    con.commit()
    results.append(load_crump(con, pos, ctr, "Genotypic Data - Combined Pop'n", 'crump_combined'))
    con.commit()
    results.append(load_niab(con, pos, ctr))
    con.commit()
    con.execute('ANALYZE')

    counts = {
        'genotype_source_datasets': con.execute('SELECT COUNT(*) FROM genotype_source').fetchone()[0],
        'genotype_marker': con.execute('SELECT COUNT(*) FROM genotype_marker').fetchone()[0],
        'genotype_marker_resolved': con.execute('SELECT COUNT(*) FROM genotype_marker WHERE resolved=1').fetchone()[0],
        'genotype_call': con.execute('SELECT COUNT(*) FROM genotype_call').fetchone()[0],
        'genotype_call_with_dosage': con.execute('SELECT COUNT(*) FROM genotype_call WHERE dosage IS NOT NULL').fetchone()[0],
        'genotype_samples': con.execute('SELECT COUNT(DISTINCT sample) FROM genotype_call').fetchone()[0],
    }
    per = [dict(r) for r in con.execute(
        'SELECT dataset,species,n_samples,n_markers,n_calls,n_markers_with_pos FROM genotype_source ORDER BY dataset')]
    samples = [dict(r) for r in con.execute(
        'SELECT c.dataset AS dataset, c.marker_id AS marker_id, c.sample AS sample, c.genotype AS genotype,'
        ' c.dosage AS dosage, m.marker_name AS marker_name, m.landmark AS landmark, m.pos_start AS pos_start'
        ' FROM genotype_call c JOIN genotype_marker m ON m.marker_id=c.marker_id LIMIT 4')]
    stamp_etl(con, 'load_genotype')
    con.close()
    report('load_genotype', counts, samples,
           warnings=['genotype_observation：genotype=观测判型, dosage=homo-A0/het1/homo-B2(无法判者 NULL)，缺失不插补；'
                     'A/B 方向按各数据集 reference 基线，跨数据集不可未对齐直接合并(orientation_not_cross_comparable)；'
                     'Combined Pop\'n 为单等位坍缩编码(hets 不可辨, dosage 全 NULL)；'
                     '标记→位置经 gdr_marker 坐标桥(GDDH13 v1.1)，Howard 的 $SNP_FB_* 未匹配需 Howard2021 SNP map 补；Crump 用内联物理位置(樱桃独立组装)；'
                     'NIAB 苹果(491 stock)为 cM 遗传图无物理位置，dosage 相对每标记二态等位(首等位=0/次等位=2)，多等位标记 dosage=NULL。'
                     'per_dataset=' + str(per)])
    print('genotype_source per dataset:', per, file=sys.stderr)


if __name__ == '__main__':
    main()
