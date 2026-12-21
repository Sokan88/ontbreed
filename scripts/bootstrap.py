#!/usr/bin/env python3
"""Bootstrap the data tree: fetch what can be fetched, place what you downloaded,
and report exactly what is still missing.

The plugin ships code + knowledge pack only. This script prepares `assets/raw/`
so that `etl/*.py` can build the full database locally (nothing is redistributed
by the repository itself; every file comes from its official source).

Subcommands
  check                 show which required files are present (default)
  fetch [--only PAT]    download the automatically fetchable sources
  place --from DIR      copy files you downloaded by hand (matches by basename)
  verify                run reference row-count check on the user database

Env
  ONTBREED_RAW   raw tree (default: <repo>/assets/raw)
  ONTBREED_DB    sqlite path (default: %LOCALAPPDATA%/OntBreeding/ontbreed.sqlite on Windows; ~/OntBreeding/ontbreed.sqlite elsewhere)

Examples
  python scripts/bootstrap.py check
  python scripts/bootstrap.py fetch
  python scripts/bootstrap.py place --from ~/Downloads
  python scripts/bootstrap.py verify
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RAW = os.environ.get('ONTBREED_RAW', os.path.join(ROOT, 'assets', 'raw'))

# ---------------------------------------------------------------------------
# Manifest. Every entry says where the file must live and where it comes from.
#   mode=auto   : URL can be fetched directly
#   mode=manual : official source requires a browser/session/account; fetch by
#                 hand, then `place --from <dir>`
#   mode=etl    : produced at build time by an etl loader (no download needed)
# ---------------------------------------------------------------------------
FILES = [
    # --- STRING (CC BY 4.0) -------------------------------------------------
    dict(path='string/3750.protein.links.v12.0.txt.gz', mode='auto', size_mb=98,
         url='https://stringdb-downloads.org/download/protein.links.v12.0/3750.protein.links.v12.0.txt.gz'),
    dict(path='string/3750.protein.sequences.v12.0.fa.gz', mode='auto', size_mb=10,
         url='https://stringdb-downloads.org/download/protein.sequences.v12.0/3750.protein.sequences.v12.0.fa.gz'),
    dict(path='string/3750.protein.aliases.v12.0.txt.gz', mode='auto', size_mb=2,
         url='https://stringdb-downloads.org/download/protein.aliases.v12.0/3750.protein.aliases.v12.0.txt.gz'),

    # --- Ensembl Plants (open) ---------------------------------------------
    dict(path='ensembl_plants/Prunus_persica.pep.all.fa.gz', mode='auto', size_mb=9,
         url='https://ftp.ensemblgenomes.ebi.ac.uk/pub/plants/release-57/fasta/prunus_persica/pep/'
             'Prunus_persica.Prunus_persica_NCBIv2.pep.all.fa.gz'),
    dict(path='ensembl_plants/Prunus_persica.NCBIv2.57.gff3.gz', mode='auto', size_mb=8,
         url='https://ftp.ensemblgenomes.ebi.ac.uk/pub/plants/release-57/gff3/prunus_persica/'
             'Prunus_persica.Prunus_persica_NCBIv2.57.gff3.gz'),

    # --- GO / TAIR (CC BY 4.0) ---------------------------------------------
    dict(path='orthologs/tair.gaf.gz', mode='auto', size_mb=15,
         url='https://current.geneontology.org/annotations/tair.gaf.gz'),

    # --- GEO expression -----------------------------------------------------
    dict(path='expression/GSE345841_GDDH13_featureCounts_raw_counts_21libraries.tsv.gz', mode='manual', size_mb=5,
         note='NCBI GEO GSE345841 supplementary (browser or ftp.ncbi.nlm.nih.gov/geo/series/GSE345nnn/GSE345841/suppl/).'),

    dict(path='expression/SRR3384922.quant.sf', mode='manual', size_mb=2, optional=True,
         note='salmon quant.sf produced on your alignment server (optional; only for that dataset).'),
    dict(path='markers/480K_snp_pos_GDDH13.gff3', mode='manual', size_mb=45, optional=True,
         note='GDR 480K SNP positions lifted to GDDH13 (optional; improves marker coordinates).'),

    # --- GDR: core tables + genome annotation (academic-use terms) ----------
    dict(path='gdr/gdr_germplasm_malus_x_domestica.tsv', mode='manual', size_mb=15,
         note='GDR germplasm export (Malus x domestica), tab-separated, first row header.'),
    dict(path='gdr/gdr_qtl_gwas_all_rosaceae.tsv', mode='manual', size_mb=18,
         note='GDR QTL/GWAS export (all Rosaceae), tab-separated.'),
    dict(path='gdr/gdr_markers_malus_x_domestica.tsv', mode='manual', size_mb=400,
         note='GDR marker export (Malus x domestica) — the single largest file.'),
    dict(path='gdr/GDDH13_v1.1_gene_models_20170612.gff3.gz', mode='manual', size_mb=8,
         note='GDR GDDH13 v1.1 gene models GFF3.'),
    dict(path='gdr/GDDH13_v1.1_prot.fasta.gz', mode='manual', size_mb=10,
         note='GDDH13 v1.1 protein FASTA (needed by the STRING sequence bridge).'),
    dict(path='gdr/GDDH13_v1.1_vs_swissprot.xlsx', mode='manual', size_mb=3,
         note='GDR SwissProt alignment table for GDDH13 gene annotation.'),
    dict(path='gdr/GDDH13_v1.1_interpro.txt.tar.gz', mode='manual', size_mb=5,
         note='GDR InterProScan output for GDDH13 (domains, GO).'),
    dict(path='gdr/GDDH13_v1.1_KEGG-orthologs.txt.gz', mode='manual', size_mb=2, optional=True,
         note='KEGG orthologs. KEGG academic-use terms; skip to leave the pathway tab empty.',
         terms='KEGG: academic, non-commercial. You accept KEGG terms yourself; it is never redistributed.'),
    dict(path='gdr/GDDH13_v1.1_KEGG-pathways.txt.gz', mode='manual', size_mb=1, optional=True,
         note='KEGG pathways (same terms as above).'),

    # --- Genesys passport (provider terms) ----------------------------------
    dict(path='genesys/genesys_passport_genus_malus.tsv', mode='manual', size_mb=12,
         note='Genesys MCPD export, genus Malus. Repeat for apple, prunus, vitis, pyrus, fragaria, citrus, musa, rubus, fruit_trees.'),
    dict(path='genesys/genesys_passport_genus_prunus.tsv', mode='manual', size_mb=8, optional=True),
    dict(path='genesys/genesys_passport_genus_vitis.tsv', mode='manual', size_mb=16, optional=True),
    dict(path='genesys/genesys_passport_genus_pyrus.tsv', mode='manual', size_mb=5, optional=True),
    dict(path='genesys/genesys_passport_genus_fragaria.tsv', mode='manual', size_mb=2, optional=True),
    dict(path='genesys/genesys_passport_genus_citrus.tsv', mode='manual', size_mb=1, optional=True),
    dict(path='genesys/genesys_passport_genus_musa.tsv', mode='manual', size_mb=1, optional=True),
    dict(path='genesys/genesys_passport_genus_rubus.tsv', mode='manual', size_mb=1, optional=True),
    dict(path='genesys/genesys_passport_fruit_trees.tsv', mode='manual', size_mb=2, optional=True),
    dict(path='genesys/genesys_passport_apple.tsv', mode='manual', size_mb=8, optional=True),

    # --- Ensembl BioMart ortholog exports -----------------------------------
    dict(path='orthologs/ensembl_mdgolden_genes.tsv', mode='manual', size_mb=3,
         note='Ensembl BioMart: Malus domestica GDDH13 genes (gene id, chromosome, start, end).'),
    dict(path='orthologs/ensembl_mdgolden_homologs.tsv', mode='manual', size_mb=8,
         note='Ensembl BioMart Compara: apple↔peach / apple↔Arabidopsis one-to-one homologs.'),

    # --- CropOntology --------------------------------------------------------
    dict(path='cropontology/CO_370-variables.json', mode='manual', size_mb=1,
         note='CropOntology CO_370 variables JSON (cropontology.org -> CO_370 -> Download).'),

    # --- GDR publication datasets (phenotype/genotype/peidgree) -------------
    dict(path='phenotype/Howard_2021_Horticulture_Research.xlsx', mode='manual', size_mb=2,
         note='GDR publication_datasets: Howard 2021 Horticulture Research (pedigree).'),
    dict(path='phenotype/Phenotypic_and_Genotypic_data_Stijn_Vanderzande.xlsx', mode='manual', size_mb=3),
    dict(path='phenotype/Crump_frontiers_supplementary_phen_gen_data_v2.xlsx', mode='manual', size_mb=2),
    dict(path='publication_datasets/mcl_template_genotype NIAB apple pop.xlsx', mode='manual', size_mb=5),
    dict(path='publication_datasets/map(qtl)_data_template NIAB V2.xlsx', mode='manual', size_mb=5),
    dict(path='publication_datasets/phenotype_data_NIAB_apple V2.xlsx', mode='manual', size_mb=3),
    dict(path='publication_datasets/probe/tfGDR1048_FQ.xlsx', mode='manual', size_mb=10),
    dict(path='phenotype/refpop/P8_OOF_PREDICTIONS_v1.tsv', mode='manual', size_mb=1, optional=True,
         note='REFPOP quality phenotypes: not redistributed; ask the panel authors for access.'),

    # --- generated by the ETL itself ----------------------------------------
    dict(path='literature/europepmc_cache', mode='etl',
         note='Fetched at build time by etl/load_literature*.py (Europe PMC REST).'),
    dict(path='literature/fulltext', mode='etl',
         note='Fetched at build time by etl/load_literature_fulltext.py for the OA subset.'),
]


def human(n):
    for unit in ('B', 'KB', 'MB', 'GB'):
        if n < 1024:
            return '%.1f %s' % (n, unit)
        n /= 1024.0
    return '%.1f TB' % n


def sha256(path, limit=None):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        left = limit
        while True:
            chunk = f.read(1 << 20 if left is None else min(1 << 20, left))
            if not chunk:
                break
            h.update(chunk)
            if left is not None:
                left -= len(chunk)
                if left <= 0:
                    break
    return h.hexdigest()


def target(e):
    return os.path.join(RAW, e['path'])


def present(e):
    p = target(e)
    if e.get('mode') == 'etl':
        return os.path.isdir(p)
    return os.path.isfile(p) and os.path.getsize(p) > 0


def cmd_check(args):
    rows_ok, rows_miss, gen = [], [], []
    for e in FILES:
        p = target(e)
        if present(e):
            n = os.path.getsize(p) if os.path.isfile(p) else 0
            rows_ok.append((e['path'], n))
        elif e.get('mode') == 'etl':
            gen.append(e)
        else:
            rows_miss.append(e)
    if gen:
        print('generated at build time (not required now): %d' % len(gen))
    print('raw tree:', RAW)
    print('ready  : %d' % len(rows_ok))
    print('missing: %d  (optional missing: %d)' % (len(rows_miss), sum(1 for e in rows_miss if e.get('optional'))))
    if rows_miss:
        print('\n%-66s %10s %s' % ('MISSING', 'expected', 'how'))
        for e in rows_miss:
            how = e.get('mode')
            if e.get('optional'):
                how += ' (optional)'
            print('%-66s %9s MB %s' % (e['path'], e.get('size_mb', '?'), how))
        manual = [e for e in rows_miss if e.get('mode') == 'manual']
        if manual:
            print('\nManual sources (download by hand, then `place --from <dir>`):')
            for e in manual:
                print('  - %s' % e['path'])
                if e.get('note'):
                    print('      %s' % e['note'])
                if e.get('terms'):
                    print('      terms: %s' % e['terms'])
    required = [e for e in rows_miss if not e.get('optional')]
    if not required:
        print('\nAll required files are in place. Next: run the ETL order in docs/data-build.md, then `verify`.')
    return 0 if not required else 2


def download(url, dest, expect_mb=None, retries=3):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    part = dest + '.part'
    start = os.path.getsize(part) if os.path.exists(part) else 0
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'OntBreeding-bootstrap/1.0'})
            if start:
                req.add_header('Range', 'bytes=%d-' % start)
            t0 = time.time()
            with urllib.request.urlopen(req, timeout=120) as r:
                total = int(r.headers.get('Content-Length') or 0) + (start if r.status == 206 else 0)
                mode = 'ab' if (start and r.status == 206) else 'wb'
                got = start
                with open(part, mode) as f:
                    while True:
                        chunk = r.read(1 << 20)
                        if not chunk:
                            break
                        f.write(chunk)
                        got += len(chunk)
                        if total:
                            pct = got * 100.0 / total
                            sys.stdout.write('\r  %s  %5.1f%%  %s/%s  %.0fs' % (
                                os.path.basename(dest)[:28], pct, human(got), human(total), time.time() - t0))
                            sys.stdout.flush()
            sys.stdout.write('\n')
            os.replace(part, dest)
            return True
        except Exception as ex:
            print('\n  attempt %d/%d failed: %s' % (attempt, retries, ex))
            start = os.path.getsize(part) if os.path.exists(part) else 0
            time.sleep(3 * attempt)
    return False


def cmd_fetch(args):
    auto = [e for e in FILES if e.get('mode') == 'auto']
    if args.only:
        auto = [e for e in auto if args.only.lower() in e['path'].lower()]
    if not auto:
        print('nothing to fetch')
        return 0
    failed = []
    for e in auto:
        dest = target(e)
        if present(e) and not args.force:
            print('skip (exists) %s' % e['path'])
            continue
        print('fetch %s  (~%s MB)' % (e['path'], e.get('size_mb', '?')))
        if not download(e['url'], dest, retries=args.retries):
            failed.append(e['path'])
            continue
        print('  ok %s  sha256=%s...' % (human(os.path.getsize(dest)), sha256(dest, 1 << 20)[:16]))
    if failed:
        print('\nfailed: %d' % len(failed))
        for f in failed:
            print('  - %s' % f)
        print('Retry with: python scripts/bootstrap.py fetch --only %s' % failed[0].split('/')[-1])
        return 2
    print('\nfetch done. Remaining manual files: see `check`.')
    return 0


def cmd_place(args):
    src = args.from_dir
    if not os.path.isdir(src):
        sys.exit('not a directory: ' + src)
    by_name = {os.path.basename(e['path']): e for e in FILES if e.get('mode') == 'manual'}
    moved, unknown = [], []
    for name in os.listdir(src):
        p = os.path.join(src, name)
        if not os.path.isfile(p):
            continue
        e = by_name.get(name)
        if not e:
            unknown.append(name)
            continue
        dest = target(e)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if os.path.abspath(p) != os.path.abspath(dest):
            shutil.copy2(p, dest)
        moved.append((name, os.path.getsize(dest)))
        print('placed %-60s %s' % (name, human(os.path.getsize(dest))))
    if unknown:
        print('\nignored %d file(s) with unknown names:' % len(unknown))
        for n in unknown[:20]:
            print('  - ' + n)
    print('\nplaced %d file(s).' % len(moved))
    return 0


def cmd_verify(args):
    sys.path.insert(0, HERE)
    sys.path.insert(0, ROOT)
    import verify_db  # noqa: E402
    from engine.provider import default_paths  # noqa: E402
    argv = ['verify_db.py', '--db', default_paths(ROOT)[0]]
    if args.strict:
        argv.append('--strict')
    sys.argv = argv
    verify_db.main()
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd')
    sub.add_parser('check')
    f = sub.add_parser('fetch')
    f.add_argument('--only', default='')
    f.add_argument('--force', action='store_true')
    f.add_argument('--retries', type=int, default=3)
    p = sub.add_parser('place')
    p.add_argument('--from', dest='from_dir', required=True)
    v = sub.add_parser('verify')
    v.add_argument('--strict', action='store_true')
    args = ap.parse_args()
    cmd = args.cmd or 'check'
    if cmd == 'check':
        sys.exit(cmd_check(args))
    if cmd == 'fetch':
        sys.exit(cmd_fetch(args))
    if cmd == 'place':
        sys.exit(cmd_place(args))
    if cmd == 'verify':
        sys.exit(cmd_verify(args))


if __name__ == '__main__':
    main()
