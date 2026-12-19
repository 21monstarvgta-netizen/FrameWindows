"""Run only in a clean source checkout."""
from pathlib import Path
import hashlib,json,sys
root=Path(__file__).resolve().parent
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    data={}
    for p in sorted(root.rglob('*')):
        parts=p.relative_to(root).parts
        if '.git' in parts or '__pycache__' in parts or not p.is_file() or p==root/'manifest.json':continue
        if (p.suffix.lower()==".swp" and p!=root/"FrameWindows.swp") or p.suffix.lower() in {'.slddrt','.sldasm','.sldprt','.slddrw','.csv','.tsv','.log','.lock','.pyc'} or p.name in {'Start.swb','python-path.txt','WindowFont.swb'} or any(k in parts for k in ['versions','runtime313','project_registry']):
            sys.exit('Build only from clean sources: '+p.name)
        data[p.relative_to(root).as_posix()]=digest(p)
    output=root/'manifest.json'
    output.write_bytes((json.dumps(data,indent=2,sort_keys=True)+'\n').encode('utf8'))
    print('Manifest SHA256: '+digest(output))
if __name__=='__main__':main()
