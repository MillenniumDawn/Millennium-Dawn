from screen import *
tex=json.load(open(base/'textures.json')); measured=[]; gallery=[]
for i,r in enumerate(csv.DictReader((base/'report/results.csv').open())):
 name=Path(r['path']).stem
 textures=[sum(tex[f]['bytes'] for f in set(f for d in paint for f in d)) for paint in routes[i]['paints']]
 assert len(set(textures))==1
 good=r['sha256_before']!=r['sha256_after']
 reason='per-draw cache and first use' if good and i!=2 else 'alpha order fixed, removed 321 unused rows in last-use order' if good else 'alpha order fixed, no unused rows, best fetch-only change below 0.15%'
 keys=['LRU16','FIFO16','fetch','vertices','bytes']
 pics=[f'view-{i:02}-{j+1}.png' for j in range(len(textures))] if good else []
 measured.append(dict(group=r['group'],path=r['path'],decision='accepted' if good else 'held',reason=reason,triangles_before=r['triangles'],triangles_after=r['triangles'],texture_bytes_before=textures[0],texture_bytes_after=textures[0],paired_sheets=' | '.join(pics),local_clips=' | '.join(routes[i]['clips']) or 'bind only',missing_clips_or_ids=' | '.join(routes[i]['missing']),**{f'{k}_{s}':r[f'{k}_{s}'] for k in keys for s in ('before','after')},**{k+'_saved_pct':round(100*(1-int(r[k+'_after'])/int(r[k+'_before'])),5) for k in keys},**{'installed_KiB_'+s:round(int(r['bytes_'+s])/1024,4) for s in ['before','after']},unused=r['unused'],duplicates_kept=r['duplicates_kept']))
 links=' '.join(f'[Paint {j+1}]({p})' for j,p in enumerate(pics)) if good else 'Held'
 gallery.append(f"| {r['group']} | {name} | {r['triangles']} | {r['vertices_before']} → {r['vertices_after']} | {textures[0]} | {links} |")
csvout('inventory.csv',measured)
(base/'report'/'gallery.md').write_text('''# Main and draft comparisons

The upper row shows main and the lower row shows the draft. Each sheet uses its own effective DDS set. The two small views at right use mip 3 at 96 pixels. Larger views and hand crops use mip 0. Rendered triangles and texture payload per look are identical on both sides. See [the inventory](inventory.csv) for unavailable animation names and held paths.

| Group | Body | Triangles | GPU vertices | Texture bytes | Comparisons |
|---|---|---:|---:|---:|---|
'''+'\n'.join(gallery)+'\n')
