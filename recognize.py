from choose import choose,keys,ROOT
import shutil,subprocess,sys
def expected(path):
    import re
    from collections import Counter
    names=[' '.join(line.split('\t')[1::2]).upper().replace('С','C').replace('А','A').replace('Р','P') for line in path.read_text('cp1251').splitlines() if '\t' in line]
    if any(re.search(r'PDP\s*[12]70[- ]50',n) for n in names):return 'PDP170'
    for tag,key in [('AFG 430-25','P140'),('AFG 530-45','P150'),('AFGDP 45-60','PDP155')]:
        if sum(tag in n for n in names)==8:return key
    if sum('AC 730-50' in n for n in names)==8:return 'P170' if any('P170-' in n for n in names) else 'P170/PDP170'
    return ''
if __name__=='__main__':
    selected=choose()
    if not selected:
        (ROOT/'status.txt').write_text('Cancelled')
        sys.exit(0)
    import ctypes
    kind=expected(ROOT/'components.tsv') if (ROOT/'components.tsv').exists() else ''
    while kind and keys[selected-1] not in kind.split('/'):
        ctypes.windll.user32.MessageBoxW(None,'Детали сборки соответствуют '+kind+'. Проверьте профиль и повторите выбор.','FrameWindows',48)
        selected=choose()
        if not selected:
            (ROOT/'status.txt').write_text('Cancelled')
            sys.exit(0)
    folder=ROOT/'profiles'/keys[selected-1]
    for name in ('geometry.csv','components.tsv','camera.txt','source_drawing.txt','source_assembly.txt','export.log'):
        if (ROOT/name).exists():shutil.move(ROOT/name,folder/name)
    code=subprocess.call([sys.executable,str(folder/'recognize.py')],cwd=folder)
    if not code:shutil.copy2(folder/'status.txt',ROOT/'status.txt')
    sys.exit(code)
