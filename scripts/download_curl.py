"""Chunked parallel downloader using curl subprocesses (robust where urllib threads fail)."""
import gzip, os, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor

CURL = shutil.which('curl.exe') or shutil.which('curl') or 'curl'

def head_size(url):
    p = subprocess.run([CURL, '-sIL', '--max-time', '60', url], capture_output=True, text=True)
    size = 0
    for line in p.stdout.splitlines():
        if line.lower().startswith('content-length:'):
            try:
                size = int(line.split(':')[1].strip())
            except Exception:
                pass
    return size

def chunk(url, a, b, path):
    subprocess.run([CURL, '-sL', '--max-time', '1800', '-r', f'{a}-{b}', '-o', path, url], check=False)
    return os.path.getsize(path) if os.path.exists(path) else 0

def download(url, out, workers=8, verify_gz=True):
    total = head_size(url)
    if not total:
        raise RuntimeError('no content-length for ' + url)
    tmp = tempfile.mkdtemp(prefix='dl_')
    chunk_size = total // workers + 1
    ranges = [(i * chunk_size, min(total - 1, (i + 1) * chunk_size - 1)) for i in range(workers)]
    paths = [os.path.join(tmp, f'p{i}') for i in range(len(ranges))]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        sizes = list(ex.map(lambda t: chunk(url, t[1][0][0], t[1][0][1], t[1][1]), enumerate(zip(ranges, paths))))
    got = sum(sizes)
    if got != total:
        raise RuntimeError(f'bytes mismatch got={got} want={total} parts={sizes}')
    with open(out, 'wb') as w:
        for p in paths:
            with open(p, 'rb') as r:
                shutil.copyfileobj(r, w)
    shutil.rmtree(tmp, ignore_errors=True)
    if verify_gz:
        with gzip.open(out, 'rb') as f:
            while f.read(1 << 20):
                pass
    return total

if __name__ == '__main__':
    url, out = sys.argv[1], sys.argv[2]
    workers = int(sys.argv[3]) if len(sys.argv) > 3 else 8
    n = download(url, out, workers)
    print('OK', os.path.basename(out), n, flush=True)
