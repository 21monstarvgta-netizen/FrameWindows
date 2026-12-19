"""Drawing-only component depth filtering, in assembly coordinates (mm)."""
from pathlib import Path
import re

def depth(lo,hi,plane):
    return max(0.,lo-plane,plane-hi)

def build(folder, model, target):
    from recognize import load_geometry
    folder=Path(folder)
    parts={}
    for line in (folder/'components.tsv').read_text('cp1251').splitlines():
        fields=line.split('\t')
        if len(fields)>=3:parts[fields[0]]=fields[1:]
    bodies=load_geometry(folder/'geometry.csv')
    extents={}
    for bid,vertices in bodies.items():
        if vertices:
            extents.setdefault(bid.split(':')[0],[]).append([(min(a),max(a)) for a in zip(*vertices)])
    ids={rail['bodyId'].split(':')[0] for rail in model['rails']}
    def identity(fields):
        return (fields[1].casefold(),fields[2:] and fields[2].casefold() or '')
    profiles={identity(parts[i]) for i in ids if i in parts and parts[i][1]}
    rows=[]
    for i,boxes in extents.items():
        if i not in parts:continue
        fields=parts[i]
        name=fields[0]
        label=name.rsplit('/',1)[-1].casefold()
        extra=re.search(r'косын|усилит|накладк|кроншт|пластин|листов|gusset|stiffener|bracket',label)
        profile=not extra and (i in ids or identity(fields) in profiles or re.search(r'перемыч|профиль|pdp\s*[12]70-50',label))
        for face in model['faces']:
            a=face['axis'];p=face['plane']
            if profile:
                # Preserve the original outer-lip rule even for through members.
                endpoint=min(b[a][0] for b in boxes) if face['id'][1]=='-' else max(b[a][1] for b in boxes)
                d=abs(endpoint-p)
            else:
                d=min(depth(*b[a],p) for b in boxes)
            rows.append('\t'.join([face['id'],name,'5' if profile else '100',format(d,'.8f')]))
    if not rows:raise ValueError('Нет геометрии деталей для расчёта видимости.')
    Path(target).write_text('\n'.join(rows)+'\n','cp1251')
