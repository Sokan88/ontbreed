import hashlib,json
from pathlib import Path
p=Path(__file__).parent
m=json.loads((p/'manifest.sha256.json').read_text())
errors=[]
for name,expected in m.items():
 f=p/name
 if not f.is_file():errors.append(f'MISSING {name}')
 elif hashlib.sha256(f.read_bytes()).hexdigest()!=expected:errors.append(f'HASH MISMATCH {name}')
print(json.dumps({'status':'FAIL' if errors else 'PASS','checked':len(m),'errors':errors},ensure_ascii=False))
raise SystemExit(bool(errors))
