from check import *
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
def tex(path):
    raw=path.read_bytes(); d=mt._inspect(raw);assert d["complete"]
    for lvl in d['levels']:
        rgba=np.array(mt._level(raw,lvl)); h,w=rgba.shape[:2]
        assert rgba[:,:,3].min()==255
        gl.glTexImage2D(3553,lvl["level"],0x8058,w,h,0,6408,5121,addr(rgba))
    gl.glTexParameteri(3553,0x2801,0x2703);gl.glTexParameteri(3553,0x2800,0x2601)
    assert not gl.glGetError()
def render(obj,local,ang,pitch,n,culled,lequal):
    p,norm,uv=mesh_pose.surface(obj,local)
    eye=np.array([np.sin(ang)*np.cos(pitch),np.sin(pitch),np.cos(ang)*np.cos(pitch)])
    right=np.array([np.cos(ang),0.,-np.sin(ang)])
    vtx=(p-(p.max(axis=0)+p.min(axis=0))*.5)@np.stack([right,np.cross(eye,right),-eye]).T
    vtx=np.ascontiguousarray(.92*vtx/np.abs(vtx).max(),dtype='f4')
    norm=norm/np.maximum(.0001,np.linalg.norm(norm,axis=1))[:,None]
    rgb=np.repeat((.66+.33*(norm@np.array([-.2,.85,-.4]))).astype('f4')[:,None],3,axis=1)
    gl.glViewport(0,0,n,n);gl.glClear(0x4100)
    gl.glVertexPointer(3,5126,0,addr(vtx));gl.glColorPointer(3,5126,0,addr(rgb));gl.glTexCoordPointer(2,5126,0,addr(uv))
    gl.glDepthFunc(515 if lequal else 513)
    if culled:gl.glEnable(2884)
    else:gl.glDisable(2884)
    idx=obj.mesh.props['tri'][1]
    gl.glDrawElements(4,idx.size,5125,addr(idx))
    pixels=np.empty((n,n,4),dtype=np.uint8)
    gl.glReadPixels(0,0,n,n,6408,5121,addr(pixels)); assert not gl.glGetError()
    return pixels[::-1,:,:3]
init()
for path in paths:
    a,b,order,seq=data(path)
    for title,files in bindings(path):
        tex(files[2]); cases=changed=pixels=maxpix=maxerr=0
        views=[]
        for j in range(6):
            anim=m.parse(files[j%2].read_bytes()); sample=int((j*.181)*anim.child('info').props['sa'][1][0]);local=mesh_pose.transforms(anim,sample)
            for k in range(14):
                size=[64,132,248,512,768,328][(k+j)%6]
                ang=k*.453+j*.31; pitch=[-.33,.001,.33,1.21,.66,.19][(j+2*k)%6]
                if k==0:ang,pitch,size=[(.82,.3,512),(4.01,.36,512),(1.57,.04,512),(-.85,-.45,512),(-.1,1.13,512),(3.1,.05,512)][j]
                pairs=[render(o,local,ang,pitch,size,k%3!=2,k%2==1) for o in (a,b)]
                err=np.abs(pairs[0].astype('i2')-pairs[1])
                cases+=1
                if err.any():
                    cnt=np.count_nonzero(np.any(err,axis=2));changed+=1;pixels+=cnt
                    if cnt>maxpix:
                        maxpix=cnt;Image.fromarray(np.concatenate([*pairs,np.minimum(255,err*6).astype('u1')],axis=1)).save(D/(title+'-diff.png'))
                    maxerr=max(maxerr,err.max())
                if k==0:views.append(np.concatenate(pairs,axis=1))
        Image.fromarray(np.concatenate(views,axis=0)).resize((648,1944)).save(D/(title+'.png'))
        print(title,'cases',cases,'changed views, pixels, peak pixel count and peak channel delta',changed,pixels,maxpix,maxerr)
