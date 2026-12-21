"""ETL 公共工具：DB 连接、幂等建表、结果汇报。"""
import argparse
import json
import os
import sqlite3
import sys

DEFAULT_DB = os.environ.get('ONTBREED_DB', os.path.join(_ROOT, 'data', 'ontbreed.sqlite'))
DEFAULT_RAW = os.environ.get('ONTBREED_RAW', os.path.join(_ROOT, 'assets', 'raw'))
SCHEMA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'schema.sql')


def db_arg_parser():
    p = argparse.ArgumentParser()
    p.add_argument('--db', default=DEFAULT_DB)
    p.add_argument('--raw', default=DEFAULT_RAW)
    return p


def open_db(path):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA journal_mode=WAL')
    with open(SCHEMA, encoding='utf-8') as f:
        con.executescript(f.read())
    con.execute('CREATE TABLE IF NOT EXISTS etl_stamp (version INTEGER PRIMARY KEY, loader TEXT, updated_at TEXT)')
    return con


def stamp_etl(con, loader):
    """每代 ETL 完成后自增版本号；data-query.py 的查询缓存按此版本失效。"""
    import time as _t
    v = (con.execute('SELECT COALESCE(MAX(version),0)+1 FROM etl_stamp').fetchone()[0])
    con.execute('INSERT INTO etl_stamp VALUES (?,?,?)', (v, loader, _t.strftime('%Y-%m-%d %H:%M:%S')))
    con.commit()
    return v


def clear_table(con, table):
    con.execute('DELETE FROM %s' % table)


def report(loader, table_counts, samples, warnings=None):
    out = {'loader': loader, 'tables': table_counts, 'samples': samples,
           'warnings': warnings or [], 'status': 'OK'}
    print(json.dumps(out, ensure_ascii=False, indent=1))


def fail(loader, msg):
    print(json.dumps({'loader': loader, 'status': 'ERROR', 'error': msg}, ensure_ascii=False))
    sys.exit(1)
