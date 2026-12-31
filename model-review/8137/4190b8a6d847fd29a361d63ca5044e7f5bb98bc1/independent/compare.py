import os, re, subprocess, hashlib, json
from pathlib import Path
import numpy as np, pdx_mesh as m, mesh_pose
from collections import Counter
R=Path(os.environ["R"]); D=Path(os.environ["D"]); A=R/'original'; B=Path(); source="8b2e8f8d962482a728426ea80ad441e43470d78a"
j=json.loads((R/'evidence/inventory.json').read_text()); to={Path(k).name:Path(v).name for k,v in j['pairs'].items()}
import ctypes as c, mesh_textures as mt
from PIL import Image
os.environ.update(EGL_PLATFORM="surfaceless",LIBGL_ALWAYS_SOFTWARE="1",MESA_SHADER_CACHE_DISABLE="true",LP_NUM_THREADS="2")
egl=c.CDLL("libEGL.so.1"); gl=c.CDLL("libGL.so.1")
v=c.c_void_p; i=c.c_int
def ints(*args):return (i*len(args))(*args)
def addr(a):return v(a.ctypes.data)
def init():
    for f in ('eglGetDisplay','eglCreateContext','eglCreatePbufferSurface'):getattr(egl,f).restype=v
    d=v(egl.eglGetDisplay(None)); cfg=v(); num=i()
    assert egl.eglInitialize(d,None,None)
    assert egl.eglBindAPI(0x30a2)
    assert egl.eglChooseConfig(d,ints(0x3033,1,0x3040,8,0x3024,8,0x3023,8,0x3022,8,0x3025,24,0x3038),c.byref(cfg),1,c.byref(num)) and num.value
    ctx=v(egl.eglCreateContext(d,cfg,None,None)); s=v(egl.eglCreatePbufferSurface(d,cfg,ints(0x3057,1024,0x3056,1024,0x3038)))
    assert egl.eglMakeCurrent(d,s,s,ctx)
    gl.glGetString.restype=c.c_char_p
    depth=i();gl.glGetIntegerv(0x0D56,c.byref(depth))
    print(gl.glGetString(0x1F01),gl.glGetString(0x1F02),depth.value)
    gl.glEnable(2929);gl.glEnable(3553);gl.glEnableClientState(0x8074);gl.glEnableClientState(0x8076);gl.glEnableClientState(0x8078)
    gl.glClearColor(*map(c.c_float,[.16,.21,.24,1]))
    assert not gl.glGetError()
def texture(fn,key,new=False):
    raw=Path(fn).read_bytes()
    fmt={b'DXT5':0x83F3,b'DXT1':0x83F1,b'DXT3':0x83F2}[raw[84:88]]
    gl.glBindTexture(3553,key)
    w,h,count=np.frombuffer(raw,'<u4')[4],np.frombuffer(raw,'<u4')[3],np.frombuffer(raw,'<u4')[7]
    offset=128
    out=[]
    for lvl in range(count):
        size=((w+3)//4)*((h+3)//4)*(8 if fmt==0x83F1 else 16)
        pkt=raw[offset:offset+size]
        gl.glCompressedTexImage2D(3553,lvl,fmt,int(w),int(h),0,int(size),pkt);assert not gl.glGetError()
        buf=np.empty((h,w,4),'u1');gl.glGetTexImage(3553,lvl,6408,5121,addr(buf));assert not gl.glGetError()
        out.append(buf)
        w=max(w//2,1);h=max(h//2,1);offset+=size
    gl.glTexParameteri(3553,0x2801,0x2703);gl.glTexParameteri(3553,0x2800,0x2601)
    assert not gl.glGetError() and out[-1].shape[:2]==(1,1) and offset==len(raw)
    return out
if __name__=='__main__':
    init()
    total=saved=0
    for name,dst in [*((f,f) for f in j['files']),*j['pairs'].items()]:
        a=A/name;b=B/dst
        if name!=dst:
            assert a.read_bytes()==b.read_bytes() and not Path(name).exists()
            saved+=a.stat().st_size
        else:
            saved+=a.stat().st_size-b.stat().st_size
            x=np.frombuffer(a.read_bytes()[128:],'<u2').reshape(-1,8)[:,4:]
            y=np.frombuffer(b.read_bytes()[128:],'<u2').reshape(-1,4)
            assert np.array_equal(x,y) and (x[:,0]>=x[:,1]).all() and (x[x[:,0]==x[:,1],2:]==0).all()
        old,now=texture(a,1),texture(b,2)
        if name==dst:assert all((im[:,:,3]==255).all() for im in old+now)
        print(name,len(old),sum(q.size//4 for q in old),max(np.abs(u.astype(int)-v).max() for u,v in zip(old,now)))
        assert len(old)==len(now) and all(np.array_equal(u,v) for u,v in zip(old,now))
        total+=len(old)
    print('levels',total,'gross',saved)
    changed=[*j["files"],*j["pairs"]];slots=Counter()
    for f,refs in j['meshes'].items():
        a=(A/f).read_bytes(); b=Path(f).read_bytes()
        root=m.parse(a); check=[]
        for part in m.mesh_parts(root):
            material=part.mesh.child('material')
            for k,(typ,vals) in material.props.items():
                val=vals[0].rstrip(b'\0').decode('latin1')
                if val in refs:
                    slots[(k,part.shader)]+=1;check.append(val)
                    if val in to:
                        assert k in ('n','spec'); material.props[k]=(typ,[to[val].encode()+b'\0'])
        assert Counter(check)==Counter(refs) and m.write(root)==b
        if a!=b:changed.append(f)
        saved+=len(a)-len(b)
    assert set(changed)==set(subprocess.check_output(['git','diff','--name-only',source]).decode().splitlines())
    baseline=0;now=0; hashfile={}
    for f in changed:
        a=subprocess.check_output(['git','show',source+':'+f])
        assert a==(A/f).read_bytes()
        baseline+=len(a)
        if Path(f).exists():
            now+=Path(f).stat().st_size
            hashfile[f]=hashlib.sha256(Path(f).read_bytes()).hexdigest()
    (D/'sha.json').write_text(json.dumps(hashfile))
    print(slots,baseline,now,saved,baseline-now)
    assert baseline-now==saved
