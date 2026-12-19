from pathlib import Path
import sys,shutil,re
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
from updater import activate,KEYS,TEMPLATE
folder=root
if (root/'Start.swb').is_file():
    line=(root/'Start.swb').read_text('cp1251').splitlines()[0]
    if re.fullmatch(r"' FW versions/R[0-9]+-[0-9a-f]{8}",line):
        folder=root/line[5:]
        if not folder.is_dir():raise SystemExit('Missing active version')
source=next((p for p in [root/TEMPLATE,*(base/'profiles'/k/TEMPLATE for base in (folder,root) for k in KEYS)] if p.is_file()),None)
if source:
    for k in KEYS:
        dest=folder/'profiles'/k/TEMPLATE
        if not dest.exists():shutil.copy2(source,dest)
else:print('Local A2 template missing. Copy A2-A-1 (Iliushenko).slddrt next to Setup.cmd and repeat setup before drawing.')
activate(folder,root)
if folder!=root:
    from updater import apply_version
    apply_version(root,folder)
