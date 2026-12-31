import os, json, re, subprocess, hashlib
from pathlib import Path
from collections import OrderedDict,Counter
import numpy as np, mesh_pose
import pdx_mesh as m
R=Path(os.environ['R']); D=Path(os.environ['D']); sizes=(8,16,32,64,128,256)
def cache(stream,size,lru):
    cache=OrderedDict(); count=0
    for k in stream:
        if k in cache:
            if lru: cache.move_to_end(k)
        else:
            if len(cache)==size: cache.popitem(last=False)
            count+=1; cache[k]=True
    return count
def stats(a,p):
    f=a.tolist()
    print('LRU,FIFO',[[cache(f,n,l) for n in sizes] for l in (True,False)])
    for b in (64,128):
        q=[k for i in f for k in range(i*p//b,(i*p+p-1)//b+1)]
        print('line',b,[cache(q,n,True) for n in (32,128,512)])
def rows(p):
    a,attrs,s=p.arrays()
    return [r.tobytes() for r in np.column_stack([v.view('u4') for v in (a,*attrs.values(),*s.values())])]
def data(path):
    name=path.name
    A=subprocess.check_output(['git','show','c165d23d0d:'+str(path)])
    B=path.read_bytes()
    assert A==(R/'before'/name).read_bytes() and B==(R/'after'/name).read_bytes() and len(A)==len(B)
    ar,br=m.parse(A),m.parse(B)
    assert m.write(ar)==A and m.write(br)==B
    (a,)=[p for p in m.mesh_parts(ar) if p.rendered]; (b,)=[p for p in m.mesh_parts(br) if p.rendered]
    va,vb=rows(a),rows(b)
    inv={v:i for i,v in enumerate(va)}
    assert len(inv)==len(va) and Counter(va)==Counter(vb)
    order=np.array([inv[v] for v in vb]); x,y=[p.mesh.props['tri'][1] for p in (a,b)]
    assert 0<=min(x) and max(x)<len(va) and 0<=min(y) and max(y)<len(vb)
    assert list(dict.fromkeys(y.tolist()))==list(range(len(set(y))))
    old=list(map(tuple,x.reshape(-1,3))); new=list(map(tuple,order[y].reshape(-1,3)))
    assert Counter(old)==Counter(new)
    faces={t:i for i,t in enumerate(old)}; assert len(faces)==len(old)
    seq=np.array([faces[t] for t in new])
    for node,node2,keys in [(a.mesh,b.mesh,[*m.VERTEX_ATTRS,'tri']),(a.skin,b.skin,['ix','w'])]:
        for k in keys:
            if k in node.props:node2.props[k]=node.props[k]
    assert m.write(br)==A
    return a,next(p for p in m.mesh_parts(m.parse(B)) if p.rendered),order,seq
paths=[Path('gfx/models/units/vehicles')/f for f in ('geo_land_cruiser70.mesh','SOV/ural.mesh','CHI/sx2190.mesh')]
def bindings(path):
    for j in (R/'before').glob('*.json'):
        if str(path) in j.read_text():
            yield j.stem,[Path(k) for k in re.findall(r'"path": "(.*?\.(?:anim|dds))"',j.read_text())]
if __name__=='__main__':
    for path in paths:
        a,b,order,seq=data(path)
        print(path,hashlib.sha256(path.read_bytes()).hexdigest(),len(order),len(seq),'changed face slots',sum(seq!=np.arange(len(seq))))
        for p in [a,b]:stats(p.mesh.props['tri'][1],len(rows(p)[0]))
        for clip in next(bindings(path))[1][:2]:
            anim=m.parse(clip.read_bytes()); count=int(anim.child('info').props['sa'][1][0])
            for n in range(count):
                local=mesh_pose.transforms(anim,n)
                v=mesh_pose.surface(a,local);w=mesh_pose.surface(b,local)
                assert all(np.array_equal(x[order],y) for x,y in zip(v,w))
            print(clip,count,'valid')
