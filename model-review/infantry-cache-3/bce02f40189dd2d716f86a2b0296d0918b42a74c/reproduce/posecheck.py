from screen import *
data=[]
for i,r in enumerate(routes):
 if i in (19,43) or not r['clips']:continue
 f=Path(r['path']);clip=next(k for k in r['clips'] if 'support' in k)
 pair,ma,inv=models(i)
 p=pair[0][0]
 local=pose.transforms(pd.parse(Path(clip).read_bytes()),0)
 points,label=pose.deform(p,local)
 frame=mp.frame(points);view=mp.VIEWS[0]
 coords=mp.project(mp.to_blender(points),frame,view,1024)
 hand='LeftHand' if i%2 else 'RightHand'
 center=coords[label==hand].mean(axis=0)
 x,y=np.clip(center.astype(int)-120,0,784)
 args=[sys.executable,'tools/assets/optimise_models.py','pose',clip,'0',str(base/'original'/f.name),str(f),'--view','front','--crop',*map(str,[x,y,x+240,y+240])]
 report=json.loads(subprocess.check_output(args))
 a,b=report['meshes'];assert a['covered']==b['covered'] and a['covered']>0 and b['lost']==b['gained']==0
 print(f,hand,b['covered'],flush=True)
 data.append(dict(path=str(f),clip=clip,sample=0,hand=hand,box=report['box'],stride=report['stride'],hits=b['covered'],lost=b['lost'],gained=b['gained'],separated_before=a['separated_corners'],separated_after=b['separated_corners']))
 csvout('pose.csv',data)
