"""FrameWindows: private GitHub releases. No repository credentials stored here."""
import ctypes, hashlib, io, json, os, re, shutil, subprocess, sys, tempfile, uuid, zipfile
from pathlib import Path
from urllib import request, error, parse

ROOT=Path(__file__).resolve().parent
HOME=ROOT.parent.parent if ROOT.parent.name=='versions' and re.fullmatch(r'R\d+-[0-9a-f]{8}',ROOT.name) else ROOT
OWNER='21monstarvgta-netizen'
API='https://api.github.com/repos/'+OWNER+'/FrameWindows'
TEMPLATE='A2-A-1 (Iliushenko).slddrt'
KEYS=('P140','P150','P170','PDP155','PDP170')
LIMIT=96*1024*1024

def version(folder):
    tag=(folder/'VERSION').read_text('ascii').strip()
    if not re.fullmatch('R[1-9][0-9]{0,7}',tag):raise ValueError('Повреждён номер сборки.')
    return tag

def credential():
    exe=next((p for p in (Path(os.getenv('ProgramFiles','C:/Program Files'))/'Git/cmd/git.exe',Path(os.getenv('LOCALAPPDATA',''))/'Programs/Git/cmd/git.exe') if p.is_file()),None) or shutil.which('git.exe')
    if not exe:raise ValueError('Для закрытого репозитория установите Git for Windows с Git Credential Manager. Затем повторите проверку.')
    def git(args,data=b''):
        return subprocess.run([str(exe),*args],input=data,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,cwd=Path(os.environ['SystemRoot']),creationflags=0x08000000,timeout=150,env=dict(os.environ,GIT_TERMINAL_PROMPT='0'))
    known=git(['credential-manager','github','list']).stdout.decode(errors='ignore').splitlines()
    account=('username='+OWNER+'\n') if OWNER in known else ''
    out=git(['credential','fill'],('protocol=https\nhost=github.com\n'+account+'\n').encode())
    key=dict(l.split(b'=',1) for l in out.stdout.splitlines() if b'=' in l).get(b'password')
    if out.returncode or not key:raise ValueError('Войдите в GitHub через Git Credential Manager с правом чтения FrameWindows.')
    return key.decode('ascii')

class Download(request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        u=parse.urlsplit(newurl)
        if u.scheme!='https' or u.hostname!='codeload.github.com':raise ValueError('Неожиданный адрес загрузки GitHub.')
        return request.Request(newurl,headers={'User-Agent':'FrameWindows'})

def get(path,key):
    req=request.Request(API+path,headers={'User-Agent':'FrameWindows','Accept':'application/vnd.github+json'})
    req.add_unredirected_header('Authorization','Bearer '+key)
    with request.build_opener(Download()).open(req,timeout=50) as r:
        data=r.read(LIMIT+1)
        if len(data)>LIMIT:raise ValueError('Архив слишком большой.')
        return data

def message(tag,code,detail=''):
    text=detail or ('Установлена последняя версия '+tag+'.' if code==0 else 'Установлена '+tag+'. Запустите макрос повторно. Старые вкладки каркасов закройте.')
    ctypes.windll.user32.MessageBoxW(None,text,'FrameWindows · Обновление',0x10000+(48 if detail else 64))

def unpack(blob,folder,tag,digest):
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        entries=[e for e in z.infolist() if not e.is_dir()]
        if len(entries)>500 or sum(e.file_size for e in entries)>LIMIT:raise ValueError('Превышен лимит распаковки.')
        names=set()
        for e in entries:
            parts=e.filename.split('/')[1:]
            if not parts or any(not re.fullmatch(r'[A-Za-z0-9_. -]+',s) or s.startswith('.') and s not in ('.gitignore','.gitattributes') or s.endswith(('.',' ')) or re.fullmatch(r'(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?',s) for s in parts):raise ValueError('Недопустимое имя в архиве.')
            name='/'.join(parts)
            if name.lower() in names or name.lower().endswith('.slddrt'):raise ValueError('Недопустимый файл в обновлении.')
            names.add(name.lower())
            dest=folder.joinpath(*parts)
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(z.read(e))
    raw=(folder/'manifest.json').read_bytes()
    if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('Контрольная сумма выпуска не совпадает.')
    expected=json.loads(raw)
    actual={p.relative_to(folder).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob('*') if p.is_file() and p!=folder/'manifest.json'}
    if actual!=expected or version(folder)!=tag:raise ValueError('Неполный или изменённый выпуск.')
    for k in KEYS:
        for name in ['recognize.py','solidworks_bridge.py','viewer_template.html','Pdp170.swb' if k=='PDP170' else 'Draw15.swb']:
            if not (folder/'profiles'/k/name).is_file():raise ValueError('Отсутствует модуль '+k)
    for path in folder.rglob('*.py'):compile(path.read_bytes(),str(path),'exec')

def atomic(path,data):
    tmp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        tmp.write_bytes(data)
        os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def active_folder(home):
    line=(home/'Start.swb').read_text('cp1251').splitlines()[0]
    if line=="' FW .":return home
    if not re.fullmatch(r"' FW versions/R\d+-[a-f0-9]{8}",line):raise ValueError('Неизвестная версия Start.swb')
    return home/line[5:]

def swp_bytes(folder):
    macro=(folder/'FrameWindows.swp').read_bytes()
    if len(macro)<512 or not macro.startswith(bytes.fromhex('D0CF11E0A1B11AE1')):
        raise ValueError('Некорректный FrameWindows.swp')
    manifest=json.loads((folder/'manifest.json').read_bytes())
    if hashlib.sha256(macro).hexdigest()!=manifest['FrameWindows.swp']:raise ValueError('Изменён FrameWindows.swp')
    return macro

def sync_swp(folder,home,wait=False):
    import time
    target=home/'FrameWindows.swp'
    if folder==home and target.is_file():return
    source=swp_bytes(folder)
    if target.exists():
        current=target.read_bytes()
        if current==source:return
        atomic(home/'FrameWindows.previous.swp',current)
    for n in range(61 if wait else 1):
        try:
            if active_folder(home)!=folder:return
            atomic(target,source)
            return
        except PermissionError:
            if not wait or n==60:raise
            time.sleep(1)

def apply_version(home,folder):
    # R24 knows only Start.swb. Its first run of this release completes migration.
    if active_folder(home)!=folder:return
    if folder!=home:
        src=(folder/'recognize.py').read_bytes()
        dest=home/'recognize.py'
        if dest.read_bytes()!=src:
            atomic(home/'recognize.previous.py',dest.read_bytes())
            atomic(dest,src)
        for name in ('rollback.py','Rollback.cmd'):
            if not (home/name).exists() or (home/name).read_bytes()!=(folder/name).read_bytes():atomic(home/name,(folder/name).read_bytes())
    sync_swp(folder,home)

def deferred_swp(folder):
    subprocess.Popen([str(Path(sys.executable).with_name('pythonw.exe')),str(folder/'updater.py'),'--finish-swp'],cwd=folder,creationflags=0x08000000)

def activate(folder,home):
    relative=folder.relative_to(home).as_posix()
    python=Path(sys.executable).with_name('python.exe')
    for base in (folder,*(folder/'profiles'/k for k in KEYS)):
        atomic(base/'python-path.txt',str(python).encode('mbcs','strict'))
    raw=(folder/'start_source.txt').read_text('cp1251')
    text=("' FW "+relative+"\n"+raw.replace('__ROOT__',str(folder)).replace('__PYTHON__',str(python.with_name('pythonw.exe'))))
    start=home/'Start.swb'
    if start.exists() and start.read_bytes()!=text.replace('\n','\r\n').encode('cp1251'):
        atomic(home/'Start.previous.swb',start.read_bytes())
    atomic(start,text.replace('\n','\r\n').encode('cp1251'))

def install(home,source,blob,tag,digest):
    versions=home/'versions'
    versions.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=versions) as stage:
        stage=Path(stage)
        unpack(blob,stage,tag,digest)
        swp_bytes(stage)
        for k in KEYS:
            local=source/'profiles'/k/TEMPLATE
            if local.exists():shutil.copy2(local,stage/'profiles'/k/TEMPLATE)
        dest=versions/(tag+'-'+uuid.uuid4().hex[:8])
        stage.rename(dest)
    activate(dest,home)
    try:apply_version(home,dest)
    except PermissionError:deferred_swp(dest)

import threading
TITLE26='FrameWindows · Проверка обновлений'
def focus_check():
    user=ctypes.WinDLL('user32')
    user.FindWindowW.restype=ctypes.c_void_p
    hwnd=user.FindWindowW('Static',TITLE26)
    if hwnd:
        user.SetForegroundWindow(ctypes.c_void_p(hwnd))
        return True
    return False

def progress26(stop,ready):
    u=ctypes.WinDLL('user32')
    u.CreateWindowExW.restype=ctypes.c_void_p
    w,h=410,105
    x=(u.GetSystemMetrics(0)-w)//2
    y=(u.GetSystemMetrics(1)-h)//2
    hwnd=ctypes.c_void_p(u.CreateWindowExW(0x88,'Static',TITLE26,0x80C00000,x,y,w,h,None,None,None,None))
    if hwnd:
        u.CreateWindowExW(0,'Static','Проверяю обновления… Подождите.',0x50000201,0,0,w,h-34,hwnd,None,None,None)
        u.ShowWindow(hwnd,5)
        u.UpdateWindow(hwnd)
    ready.set()
    msg=ctypes.create_string_buffer(80)
    while not stop.wait(.04):
        while u.PeekMessageW(msg,None,0,0,1):
            u.TranslateMessage(msg)
            u.DispatchMessageW(msg)
    if hwnd:u.DestroyWindow(hwnd)

def check():
    if focus_check():return None
    stop,ready=threading.Event(),threading.Event()
    thread=threading.Thread(target=progress26,args=(stop,ready),daemon=True)
    thread.start()
    ready.wait(1)
    try:
        result=check_release()
    finally:
        stop.set()
        thread.join(1)
    if result:message(result,1)
    return bool(result)

def check_release():
    import msvcrt
    with (HOME/'update.lock').open('a+b') as lock:
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise ValueError('Проверка уже запущена.')
        head=(HOME/'Start.swb').read_text('cp1251').splitlines()[0]
        if head!="' FW "+ROOT.relative_to(HOME).as_posix():raise ValueError('Версия изменилась. Запустите Start.swb ещё раз.')
        key=credential()
        release=json.loads(get('/releases/latest',key))
        tag=release['tag_name']
        if not re.fullmatch('R[1-9][0-9]{0,7}',tag):raise ValueError('Неверный номер версии.')
        if int(tag[1:])<=int(version(ROOT)[1:]):return False
        digest=re.search(r'Manifest SHA256: ([0-9a-f]{64})',release.get('body') or '')
        if not digest:raise ValueError('Нет контрольной суммы выпуска.')
        blob=get('/zipball/'+tag,key)
        install(HOME,ROOT,blob,tag,digest[1])
        return tag

def update():
    try:
        checked=check()
        if checked is None:return False
        if checked:return True
        message(version(ROOT),0)
    except error.HTTPError as e:
        message('',0,'GitHub '+str(e.code)+'. Проверьте вход и право чтения закрытого FrameWindows. Текущая версия сохранена.')
    except (error.URLError,TimeoutError,subprocess.TimeoutExpired):
        message('',0,'GitHub недоступен или время ожидания истекло. Текущая версия сохранена.')
    except Exception as e:
        message('',0,'Обновление не установлено. '+(str(e) if isinstance(e,(ValueError,OSError)) else type(e).__name__))
    return False

if __name__=='__main__' and '--finish-swp' in sys.argv:
    import time
    try:
        for attempt in range(61):
            try:
                apply_version(HOME,ROOT)
                break
            except PermissionError:
                if attempt==60:raise
                time.sleep(1)
    except Exception:
        message('',0,'Закройте редактор макроса и запустите Start.swb для завершения замены FrameWindows.swp.')

if __name__=='__main__' and '--rollback' in sys.argv:
    old=HOME/'Start.previous.swb'
    if not old.exists():sys.exit('No previous release')
    current=(HOME/'Start.swb').read_bytes()
    atomic(HOME/'Start.swb',old.read_bytes())
    try:
        prev=active_folder(HOME)
        if prev==HOME:
            backup=HOME/'FrameWindows.previous.swp'
            if backup.exists():
                expected=json.loads((HOME/'manifest.json').read_bytes()).get('FrameWindows.swp')
                if expected and hashlib.sha256(backup.read_bytes()).hexdigest()==expected:
                    atomic(HOME/'FrameWindows.swp',backup.read_bytes())
        elif (prev/'FrameWindows.swp').exists():
            apply_version(HOME,prev)
    except Exception:
        atomic(HOME/'Start.swb',current)
        raise
    atomic(old,current)
    print('OK')
