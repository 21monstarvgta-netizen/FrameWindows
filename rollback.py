from pathlib import Path
import subprocess,sys,re
home=Path(__file__).resolve().parent
line=(home/'Start.swb').read_text('cp1251').splitlines()[0]
if not re.fullmatch(r"' FW (?:[.]|versions/R[0-9]+-[a-f0-9]{8})",line):sys.exit('Invalid launcher')
sys.exit(subprocess.call([sys.executable,str(home/line[5:]/'updater.py'),'--rollback']))
