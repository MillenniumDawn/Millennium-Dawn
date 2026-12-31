from compare import *
from functools import lru_cache
ev=json.loads((R/'evidence/verified.json').read_text())
init()
def build():
    sh=gl.glCreateShader(0x8B30)
    src=c.c_char_p(b"""#version 120
uniform sampler2D albedo;
uniform sampler2D normalMap;
uniform sampler2D specMap;
void main(){
 vec2 uv=gl_TexCoord[0].xy;
 vec4 d=texture2D(albedo,uv), s=texture2D(specMap,uv);
 vec2 nm=texture2D(normalMap,uv).ra*2.0-1.0;
 vec3 N=normalize(gl_Color.rgb*2.0-1.0);
 vec3 T=normalize(dFdx(gl_TexCoord[1].xyz)*dFdy(uv.y)-dFdy(gl_TexCoord[1].xyz)*dFdx(uv.y));
 vec3 B=cross(N,T);
 N=normalize(N*sqrt(max(0.0,1.0-dot(nm,nm)))+T*nm.x+B*nm.y);
 float light=max(0.0,dot(N,normalize(vec3(.35,1.,.53))));
 gl_FragColor=vec4(d.rgb*(.59+.67*light)+vec3(s.g*pow(light,4.+s.a*20.)*.4),d.a);
}""")
    gl.glShaderSource(sh,1,c.byref(src),None);gl.glCompileShader(sh)
    prog=gl.glCreateProgram();gl.glAttachShader(prog,sh);gl.glLinkProgram(prog);gl.glUseProgram(prog)
    for n,name in enumerate((b'albedo',b'normalMap',b'specMap')):
        gl.glUniform1i(gl.glGetUniformLocation(prog,name),n)
    assert not gl.glGetError()
    gl.glClientActiveTexture(0x84C1);gl.glEnableClientState(0x8078);gl.glClientActiveTexture(0x84C0)
build()
records={}
def get(fn):
    if fn not in records:
        id=len(records)+1; records[fn]=(id,texture(fn,id))
    return records[fn]
def render(objects,material,local,angle,pitch,width,base):
    geo=[mesh_pose.surface(o,local) for o in objects]
    pos=np.concatenate([g[0] for g in geo])
    eye=np.array([np.sin(angle)*np.cos(pitch),np.sin(pitch),np.cos(angle)*np.cos(pitch)])
    right=np.array([np.cos(angle),0.,-np.sin(angle)])
    M=np.stack([right,np.cross(eye,right),-eye]).T
    center=(pos.max(axis=0)+pos.min(axis=0))*.5
    M*=.94/np.abs((pos-center)@M).max()
    gl.glViewport(0,0,width,width);gl.glClear(0x4100);gl.glEnable(2884)
    for o,(p,N,uv),mat in zip(objects,geo,material,strict=True):
        assert mat['shader']==o.shader and mat['shape']==o.shape.name
        for k,key in enumerate(('texture_diffuse','texture_normal','texture_specular')):
            gl.glActiveTexture(0x84C0+k)
            tex=mat['textures'][key]
            fn=base/tex['path']; assert hashlib.sha256(fn.read_bytes()).hexdigest()==tex['sha256']
            idx,_=get(fn);gl.glBindTexture(3553,idx)
        vtx=np.ascontiguousarray((p-center)@M,dtype='f4')
        normal=np.ascontiguousarray(.5+.5*N/np.maximum(.0001,np.linalg.norm(N,axis=1))[:,None],dtype='f4')
        xyz=np.ascontiguousarray(p,dtype='f4')
        gl.glVertexPointer(3,5126,0,addr(vtx));gl.glColorPointer(3,5126,0,addr(normal));gl.glTexCoordPointer(2,5126,0,addr(uv))
        gl.glClientActiveTexture(0x84C1);gl.glTexCoordPointer(3,5126,0,addr(xyz));gl.glClientActiveTexture(0x84C0)
        idx=o.mesh.props['tri'][1];gl.glDrawElements(4,idx.size,5125,addr(idx))
    pixels=np.empty((width,width,4),dtype=np.uint8)
    gl.glReadPixels(0,0,width,width,6408,5121,addr(pixels));assert not gl.glGetError()
    return pixels[::-1]
shots=[];clips=set()
for f,e in ev['meshes'].items():
    objs=[[o for o in m.mesh_parts(m.parse((folder/f).read_bytes())) if o.rendered] for folder in (A,B)]
    for n,var in enumerate(e['variants']):
        mats=[var['before'],var['after']]
        locals={'bind':None}
        for file,(id,count) in var['clips'].items():
            assert (A/file).read_bytes()==Path(file).read_bytes(); clips.add(file)
            clip=m.parse(Path(file).read_bytes())
            assert clip.child('info').props['sa'][1][0]==count
            if 'idle' in Path(file).name: id='idle'
            if id in ('idle','move'):locals[id]=mesh_pose.transforms(clip,count*2//3)
        for a,b in zip(*mats):
            for key,y in a['textures'].items():
                z=b['textures'][key]
                assert (y['path']==z['path'] or j['pairs'][y['path']]==z['path']) and y['status']==z['status']=='resolved'
                im1=get(A/y['path'])[1];im2=get(B/z['path'])[1];assert all(np.array_equal(x,t) for x,t in zip(im1,im2,strict=True))
        for state,ang,pitch,size in [('bind',.93,.35,416),('move',-1.38,.12,176),('idle',3.94,1.04,83)]:
            pair=[render(o,mat,locals[state],ang,pitch,size,folder) for o,mat,folder in zip(objs,mats,(A,B))]
            assert np.array_equal(*pair) and len(np.unique(pair[0][:,:,0]))>12
            if state=='bind':shots.append(Image.fromarray(np.concatenate(pair,axis=1)[:,:,:3]).resize((420,210)))
        print(f,n,'ok')
        if len(shots)%10==0 or len(shots)==29:
            offset=(len(shots)-1)//10;out=Image.new('RGB',(840,1050))
            for k,im in enumerate(shots[offset*10:]):out.paste(im,((k%2)*420,(k//2)*210))
            out.save(D/('sheet'+str(offset)+'.png'))
print(len(shots),len(clips),len(records),sum(len(v[1]) for k,v in records.items() if k.is_absolute()))
