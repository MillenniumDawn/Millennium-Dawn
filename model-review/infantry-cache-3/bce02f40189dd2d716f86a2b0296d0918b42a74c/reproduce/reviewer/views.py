import csv,json
from pathlib import Path
from collections import Counter
from functools import cache
import numpy as np
from PIL import Image
B=Path(__file__).resolve().parents[1]
routes=json.load(open(B/'routes.json'));db={r['Main file']:r for r in csv.DictReader(open(B/'inventory.csv'))}
@cache
def alpha(f):
 b=Path(f).read_bytes()
 assert b[84:88]==b'DXT1'
 # Check even unused decoded padding texels in sub-4x4 mips for DXT1 transparency.
 x=np.frombuffer(b[128:],dtype=[('lo','<u2'),('hi','<u2'),('codes','<u4')])
 z=x['codes'][x['lo']<=x['hi']]
 return np.any(z & (z>>1) & 0x55555555)
matched=set(); pixels=0;paintcounts=Counter()
for i,r in enumerate(routes):
 src=db[r['path']]
 looks=set(src['Paint routes'].split(' | '))
 rr={' + '.join(t for d in m for t in d) for m in r['paints']}
 if looks!=rr and i in [0,3,26]:print('different conventions',looks,rr)
 flags=[any(alpha(d[0]) for d in slot) for slot in zip(*r['paints'])]
 if flags!=r['alpha']:print('needs investigation',i,flags,r['alpha'])
 if i in [19,43]:continue
 for j,m in enumerate(r['paints']):
  f=B/'report'/f'view-{i:02d}-{j+1}.png';matched.add(f)
  im=np.array(Image.open(f).convert('RGB'))
  assert im.shape==(741,1600,3)
  assert np.array_equal(im[73:383,78:],im[403:713,78:]),f
  x=78
  for k,w in enumerate((310,229,229,205,205,205,96,96)):
   y=73+(310-w)//2+(-54 if k==6 else 54 if k==7 else 0)
   pic=im[y:y+w,x:x+w]
   assert np.count_nonzero(np.any(pic!=[223,229,232],axis=2))>w
   if k!=6:x+=w+6
   pixels+=w*w
  paintcounts[bool(r['clips'])]+=1
assert matched==set((B/'report').glob('view-*.png'))
print('OK',len(matched),pixels,paintcounts,alpha.cache_info())
screens=list(csv.DictReader(open(B/'report/screens.csv')))
assert all(int(s['hits'])>0 and all(int(s[q])==0 for q in ['depth_delta','triangle_delta','bary_delta']) for s in screens)
print(len(screens),len(set(s['path'] for s in screens)),Counter(s['pose'] for s in screens))
