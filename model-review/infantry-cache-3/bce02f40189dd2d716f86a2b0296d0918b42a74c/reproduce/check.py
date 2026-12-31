from build import *
from concurrent.futures import ThreadPoolExecutor
def run(pair):
 i,r=pair
 f=Path(r['Main file']);src=base/'original'/f.name;dst=base/'candidate'/f.name
 if src.read_bytes()==dst.read_bytes():return
 args=[sys.executable,'tools/assets/optimise_models.py','check',str(src),str(dst),'--json','--cache-sweep',','.join(map(str,sizes))]
 p=subprocess.run(args,capture_output=True)
 (base/f'check{i}.json').write_bytes(p.stdout)
 if p.returncode:print(i,'FAILED',p.stderr[-300:],p.stdout[-300:],flush=True);return
 data=json.loads(p.stdout)
 assert data['cache_sweep']['same_oriented_corners']
 print(i,'passed',flush=True)
with ThreadPoolExecutor(2) as pool:list(pool.map(run,enumerate(rows)))
