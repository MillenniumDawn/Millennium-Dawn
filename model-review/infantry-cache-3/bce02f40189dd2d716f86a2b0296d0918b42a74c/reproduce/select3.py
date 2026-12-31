import csv,hashlib,collections
from pathlib import Path
base=Path(__file__).parent
groups=collections.defaultdict(list)
for r in csv.DictReader((base/'inventory.csv').open()):
 if r['Primary result']=='Packing or cache':groups[r['Body signature including rig']].append(r)
assert len(groups)==201
rows=[dict(id=i,**r) for i,g in enumerate(sorted(groups.values(),key=lambda g:len(g)>1)[150:],151) for r in g]
assert len(rows)==59
