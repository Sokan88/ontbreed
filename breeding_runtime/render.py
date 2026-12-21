from pathlib import Path
import json
p=Path(__file__).parent;d=json.loads((p/'breeding_graph.json').read_text());(p/'index.html').write_text((p/'template.html').read_text().replace('__DATA__',json.dumps(d,ensure_ascii=False).replace('</','<\\/')))
