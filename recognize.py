"""Entry point used by FrameWindows.swp / FrameWindowsV2.main."""
from pathlib import Path
import ctypes, re, shutil, subprocess, sys, traceback

home=Path(__file__).resolve().parent

def main():
    first=(home/'Start.swb').read_text('cp1251').splitlines()[0]
    if first=="' FW .":active=home
    elif re.fullmatch(r"' FW versions/R\d+-[a-f0-9]{8}",first):active=home/first[5:]
    else:raise ValueError('Повторите Setup.cmd для этой установки.')
    sys.path.insert(0,str(active))
    import choose,updater
    def done(text):
        (home/'status.txt').write_text(text,encoding='ascii')
    while True:
        selected=choose.choose()
        if not selected:return done('Cancelled')
        if selected==6:
            if updater.update():return done('Updated')
            continue
        folder=active/'profiles'/choose.keys[selected-1]
        for name in ('geometry.csv','components.tsv','camera.txt','source_drawing.txt','source_assembly.txt','export.log'):
            src=home/name
            if not src.is_file():raise FileNotFoundError(name)
            shutil.copy2(src,folder/name)
        code=subprocess.call([sys.executable,str(folder/'recognize.py')],cwd=folder,creationflags=0x08000000)
        if 41<=code<=46:
            kind=['P140-25','P150-45','P170-50','PDP 155-45/60','PDP170-50','P170-50 / PDP170-50'][code-41]
            ctypes.windll.user32.MessageBoxW(None,'Проверьте профиль. По деталям ожидается '+kind,'FrameWindows',48)
            continue
        if code:raise RuntimeError('Распознавание не завершено. Код '+str(code))
        shutil.copy2(folder/'status.txt',home/'status.txt')
        return

if __name__=='__main__':
    try:main()
    except Exception:
        (home/'error.txt').write_text(traceback.format_exc(),encoding='utf8')
        sys.exit(1)
