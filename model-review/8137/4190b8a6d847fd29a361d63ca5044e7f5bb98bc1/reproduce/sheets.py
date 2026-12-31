from pathlib import Path
from PIL import Image
import os,json
R=Path(os.environ['B']); E=R/'evidence'
rows=sorted((R/'tiles').glob('*.png'));assert len(rows)==29
groups=[[p for p in rows if u<=int(p.name[:2])<=v] for u,v in [(1,4),(5,7),(8,8),(9,9),(10,13),(14,16),(17,19)]]
results=[x for p in sorted((R/'tiles').glob('*.json')) for x in json.loads(p.read_text())]
assert len(results)==29 and sum(len(x['samples']) for x in results)==145
(E/'views.json').write_text(json.dumps(results,indent=2))
for n,group in enumerate(groups,1):
 img=Image.new('RGB',(1390,482*len(group)),'#162636')
 for i,p in enumerate(group):img.paste(Image.open(p),(0,482*i))
 img.save(E/f'sheet-{n}.png')
 img.thumbnail((570,1800),Image.Resampling.LANCZOS);img.save(R/f'thumb-{n}.png')
