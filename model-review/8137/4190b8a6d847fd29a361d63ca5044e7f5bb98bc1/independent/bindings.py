from compare import *
import mesh_bindings as mb
ev=json.loads((R/'evidence/verified.json').read_text())
current=mb.BindingResolver(Path.cwd()); seen=set(); clips=set()
for f,st in ev['meshes'].items():
    sigs=[]
    def key(mats):
        return tuple((mat['shape'],mat['index'],mat['shader'],tuple(mat['textures'][slot]['path'] for slot in sorted(mat['textures']))) for mat in mats)
    for ent in st['entities']:
        d=current.entity_report(ent);assert d['complete']
        for variant in d['variants']:
            if variant['mesh']['path']!=f:continue
            seen.add((ent,f)); sigs.append(key(variant['materials']))
            for clip in variant['clips']:
                path=clip['asset']['path'];clips.add(path)
                assert Path(path).read_bytes()==(A/path).read_bytes()
    assert set(sigs)==set(key(v['after']) for v in st['variants'])
print(len(clips),len(seen))
for name,sha in json.loads((D/'sha.json').read_text()).items():assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==sha
print('HASHES OK')
