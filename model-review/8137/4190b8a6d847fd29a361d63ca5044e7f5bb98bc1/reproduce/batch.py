from pathlib import Path
import collections,hashlib,subprocess,sys,struct,json,os
import mesh_sharing as ms,mesh_textures as mt,mesh_bindings as mb,mesh_pack as mp,pdx_mesh as pd,numpy as np
B=Path(os.environ['B']);base=B/'original';report=B/'evidence';work=Path.cwd()
root=Path('gfx/models/units')
lookup={p.name:p.relative_to(base) for p in (base/root).rglob('*.dds')}
files=[lookup[p] for p in ['SLO_medium_tank_02_T72M1_wheels.dds','CZE_medium_tank_04_T72_Scarab_chassie.dds','KOR_IFV_K21.dds','CHI_IFV_VN_17.dds','CHI_medium_tank_VT_4.dds','IRQ_medium_tank_T_55_Enigma.dds']]
pairs={lookup[f'{a}{s}tex.dds']:lookup[f'generic_tank_{s}_texture.dds'] for a in ['SOV_vehicle_generic_','DEN_vehicle_','ISR_vehicle_','SPR_vehicle_','ITA_vehicle_'] for s in ['normal','specular']}
def rgba(b):
 d=mt._inspect(b);assert d['complete'] and d['payload_bytes']+128==len(b)
 return [mt._level(b,l) for l in d['levels']]
def pack(b):
 assert b[84:88]==b'DXT5'
 levels=rgba(b);assert all(l.getextrema()[3]==(255,255) for l in levels)
 arr=np.frombuffer(b[128:],dtype='<u2').reshape(-1,8)
 assert (arr[:,4]>=arr[:,5]).all()
 eq=arr[arr[:,4]==arr[:,5],6:]
 assert not ((eq & (eq>>1))&0x5555).any()
 h=bytearray(b[:128]);h[84:88]=b'DXT1'
 w,y=levels[0].size
 struct.pack_into('<I',h,20,((w+3)//4)*((y+3)//4)*8)
 out=bytes(h)+arr[:,4:].tobytes()
 assert [l.tobytes() for l in levels]==[l.tobytes() for l in rgba(out)]
 return out
def share(b,paths):
 obj=pd.parse(b);assert pd.write(obj)==b
 changes=[]
 for i,part in mp.rendered_parts(obj):
  mat=part.mesh.child('material')
  for slot in ['n','spec']:
   if slot not in mat.props:continue
   key,val=mat.props[slot];raw=val[0];name=raw.rstrip(b'\0').decode('latin-1')
   if name in paths:
    new=paths[name].encode('latin-1')+raw[len(name):];mat.props[slot]=(key,[new]);changes.append([i,slot,name,paths[name]])
 return pd.write(obj),changes
def inventory():
 names=[p.name for p in files+list(pairs)+list(set(pairs.values()))]
 sizes,refs=ms._scan(base,{n.lower() for n in names},{})
 targets=collections.defaultdict(list)
 for p in files+list(pairs)+list(set(pairs.values())):
  row=refs[p.name.lower()]
  assert row['files']==[str(p)] and row['references']
  if p in pairs:assert (base/p).read_bytes()==(base/pairs[p]).read_bytes()
  for v in row['references']:
   assert v['literal']==p.name and v['path'].endswith('.mesh'),v
   if p in files or p in pairs:targets[v['path']].append(p.name)
 assert len(targets)==19
 records={'files':[str(x) for x in files],'pairs':{str(a):str(b) for a,b in pairs.items()},'meshes':dict(targets),'references':refs}
 (report/'inventory.json').write_text(json.dumps(records,indent=2))
 print('inventory',len(targets),flush=True)
if __name__=='__main__':inventory()
