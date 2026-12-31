from pathlib import Path
import mesh_components as mc,pdx_mesh as pd
import json
R=Path(__file__).parent
mc.TRIANGLE_PAIR_LIMIT=200000
d=mc.compare(*[pd.parse((R/s/'sx2190.mesh').read_bytes()) for s in ['before','after']],contacts=True)
a=d['contacts']
print({k:len(v) if isinstance(v,list) else v for k,v in a.items()})
assert a['before_complete'] and a['after_complete'] and a['before']==a['after']
(R/'evidence'/'sx2190-contacts.json').write_text(json.dumps(a,indent=2))
