"""Local browser-to-SolidWorks bridge. Serves only on loopback."""

from __future__ import annotations
import sys, os
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))

import csv
import json
import math
import msvcrt
import subprocess
import threading
import shutil
from project_storage import resolve, save_settings
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
from project_storage import bridge_port
HOST, PORT = "127.0.0.1", bridge_port(ROOT)
FACES = {"X-", "X+", "Y-", "Y+", "Z-", "Z+"}
DRAW_LOCK = threading.Lock()


def partial19(win, q):
    center=list(win['center'])
    size=list(win['size'])
    if q is None:return center,size,[]
    a=q['axis']; sign=q['sign']; mm=float(q['mm'])
    if type(a)!=int or a not in range(3) or a=='XYZ'.index(win['face'][0]) or sign not in (-1,1) or not 0<mm<size[a]:
        raise ValueError('Проверьте кромки и размер неполной панели')
    center[a]+=sign*(size[a]-mm)/2
    size[a]=mm
    return center,size,[a,sign,format(mm,'.10f').rstrip('0').rstrip('.')]

def prepare_font(record, spec):
    mm=float(spec.get('drawingFontMm',0))
    if mm!=0 and not 1<=mm<=20:raise ValueError('Неверная высота текста')
    import re
    page=Path(record['page']).read_text('utf8')
    model=json.loads(re.search(r'const data=(.*?);const storageKey=',page,re.S)[1])
    items={w['id']:w for w in model['windows']}
    lines=[record['assembly'],str(mm)]
    for w in spec['windows']:
        win=items[w['id']]
        center19,size19,_=partial19(win,w.get('partial'))
        name=w['name']
        if not name or any(ord(ch)<32 for ch in name):raise ValueError('Проверьте имена окон')
        lines.append('\t'.join([name]+[str(round(v,6)) for v in center19+size19]))
    if len(lines)==2:raise ValueError('Нет видимых окон')
    (ROOT/'font.tsv').write_text('\n'.join(lines)+'\n','cp1251')
    out=ROOT/'font.status'
    out.unlink(missing_ok=True)
    macro=ROOT/'WindowFont.swb'
    macro.write_text((ROOT/'font_source.txt').read_text('cp1251').replace('__ROOT__',str(ROOT)),'cp1251')
    return macro,out

def apply_font(record,spec):
    macro,out=prepare_font(record,spec)
    proc=subprocess.run(['cscript.exe','//nologo',str(ROOT/'font.vbs'),str(macro)],timeout=60,capture_output=True,creationflags=0x08000000)
    return font_result(out)

def font_result(out):
    if not out.exists():raise ValueError('Откройте чертёж и активируйте лист окон в SolidWorks.')
    answer=out.read_text('cp1251').strip().split('|')
    if answer[0]!='OK':raise ValueError(answer[-1])
    return {'ok':True,'updated':int(answer[1]),'missed':int(answer[2])}

def validated_rows(spec: dict) -> list[list[object]]:
    frame = str(spec.get("frameName", "")).strip()
    service, connection = spec.get("serviceFace"), spec.get("connectionFace")
    if not frame or service not in FACES or connection not in FACES:
        raise ValueError("Укажите имя каркаса и обе стороны.")
    faces = spec.get("faces")
    windows = spec.get("windows")
    if not isinstance(faces, list) or {f.get("id") for f in faces} != FACES:
        raise ValueError("В модели должны быть все шесть сторон.")
    if not isinstance(windows, list) or not windows:
        raise ValueError("Нет выбранных окон.")
    profile = 'PDP170-50'
    if profile not in {"P140-25", "P150-45", "P170-50", "PDP 155-45/60", "PDP170-50"}:
        raise ValueError("Неизвестный профиль каркаса.")
    rows = [["FRAME", frame, service, connection], ["PROFILE", profile]]
    mm=float(spec.get('drawingFontMm',0))
    if mm!=0 and not 1<=mm<=20: raise ValueError('Неверная высота подписей окон')
    rows.append(['FONT',mm])
    panel_sides = spec.get("panelSides") or {}
    top = panel_sides.get("В", "Z-" if service[0]=="Y" else "Y+")
    bottom = panel_sides.get("Н",top[0]+("-" if top[1]=="+" else "+"))
    if top not in FACES or bottom not in FACES or top[0] != bottom[0] or top == bottom:
        raise ValueError("Неверно заданы верх и низ каркаса.")
    if service[0]==top[0]:raise ValueError('Верх должен быть перпендикулярен стороне обслуживания.')
    names=[w['name'].strip().casefold() for w in windows]
    if len(set(names))!=len(names):raise ValueError('Повторяются имена окон.')
    rows.append(["SIDES", top, bottom])
    for face in faces:
        row = ["FACE", face["id"], face["axis"], face["plane"], *face["bounds"]]
        if len(row) != 8 or not all(math.isfinite(float(v)) for v in row[2:]):
            raise ValueError("Неверные координаты стороны.")
        rows.append(row)
    for win in windows:
        if win.get("face") not in FACES:
            raise ValueError("Неизвестная сторона окна.")
        row = ["WINDOW", win["face"], win["name"], win["width"], win["height"], *win["center"], *win["size"]]
        if len(row) != 11 or not all(math.isfinite(float(v)) for v in row[3:]):
            raise ValueError("Неверные размеры окна.")
        row.extend(partial19(win,win.get('partial'))[2])
        rows.append(row)
    removable = spec.get('removableRails', [])
    if not isinstance(removable, list) or len(removable) > 1000:
        raise ValueError('Invalid removable rail list')
    for rail in removable:
        if rail.get('face') not in FACES or not isinstance(rail.get('bodyId'), str) or not rail['bodyId'] or any(ord(c)<32 for c in rail['bodyId']):
            raise ValueError('Invalid removable rail identity')
        coords = rail.get('center', [])
        if len(coords) != 3 or not all(math.isfinite(float(x)) for x in coords):
            raise ValueError('Invalid removable rail center')
        rows.append(['REMOVABLE', rail['face'], rail['bodyId'], *coords])
    return rows


def settings_dialog(record, saving):
    import os
    env=dict(os.environ, FRAME_FOLDER=str(Path(record["assembly"]).parent),
             FRAME_FILE=Path(record["assembly"]).stem+"_окна.json")
    script = """
Add-Type -AssemblyName System.Windows.Forms
$dialog = New-Object System.Windows.Forms.MODEDialog
$dialog.InitialDirectory = $env:FRAME_FOLDER
$dialog.Filter = 'FrameWindows (*.json)|*.json'
$dialog.DefaultExt = 'json'
$dialog.FileName = $env:FRAME_FILE
$owner = New-Object System.Windows.Forms.Form
$owner.TopMost = $true
$owner.ShowInTaskbar = $false
$owner.Opacity = 0
$owner.Show()
if ($dialog.ShowDialog($owner) -eq 'OK') {
 [Console]::Write([Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($dialog.FileName)))
}
$owner.Dispose()
""".replace('MODEDialog','SaveFileDialog' if saving else 'OpenFileDialog')
    import base64
    result=subprocess.run(['powershell.exe','-NoProfile','-STA','-Command',script],env=env,
                          capture_output=True,check=True,creationflags=0x08000000)
    if not result.stdout.strip(): return None
    path=Path(base64.b64decode(result.stdout.strip()).decode('utf8'))
    if path.suffix.lower()!='.json': raise ValueError('Выберите файл JSON.')
    return path

def project_action(action,spec):
    from project_storage import atomic_write
    import re,datetime
    token=spec['projectId']
    record=resolve(token)
    page=Path(record['page'])
    settings=spec['settings']
    if not isinstance(settings,dict): raise ValueError('Неверные настройки')
    path=None
    if action!='/reset':
        path=settings_dialog(record,action=='/save-copy')
        if path is None: return dict(ok=True,cancelled=True)
    with DRAW_LOCK:
        text=page.read_text('utf8')
        model=json.loads(re.search(r'const data=(.*?);const storageKey=',text,re.S)[1])
        current=json.loads(re.search(r'<script id="frame-settings" type="application/json">(.*?)</script>',text,re.S)[1])
        if model.get('profileProgram')!=ROOT.name or current.get('_revision','')!=settings.get('_revision',''):raise ValueError('Обновите страницу перед загрузкой или сбросом.')
        fingerprint=model['geometryHash']
        if not fingerprint or spec['hash']!=fingerprint: raise ValueError('Обновите страницу каркаса.')
        if action=='/save-copy':
            atomic_write(path,json.dumps(dict(format='FrameWindows/1',profile=ROOT.name,projectId=token,geometryHash=fingerprint,settings=settings),ensure_ascii=False,indent=2))
            return dict(ok=True,name=path.name)
        if action=='/load-copy':
            content=json.loads(path.read_text('utf-8-sig'))
            if content.get('format')!='FrameWindows/1' or content.get('geometryHash')!=fingerprint or content.get('profile',ROOT.name)!=ROOT.name or not isinstance(content.get('settings'),dict):
                raise ValueError('Настройки относятся к другому каркасу или другой геометрии.')
            settings=content['settings']
        else:
            import recognize as rec
            rec.ROOT=Path(record['folder'])
            bodies=rec.load_geometry(rec.ROOT/'geometry.csv')
            if rec.geometry_fingerprint(bodies)!=fingerprint: raise ValueError('Повторно запустите макрос для новой геометрии.')
            windows,faces=rec.detect(bodies)
            model=rec.model3d_data(dict(windows=windows,faces=faces))
            model['projectId']=token
            settings={}
        backup=page.with_name(page.stem+'_backup_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.json')
        atomic_write(backup,json.dumps(dict(format='FrameWindows/1',profile=ROOT.name,projectId=token,geometryHash=fingerprint,settings=spec['settings']),ensure_ascii=False))
        import uuid
        settings['_revision']=uuid.uuid4().hex
        enc=lambda x:json.dumps(x,ensure_ascii=False).replace('<',chr(92)+'u003c')
        html=(ROOT/'viewer_template.html').read_text('utf8').replace('__BRIDGE_PORT__',str(PORT)).replace('/*FRAME_DATA*/',enc(model))
        html=html.replace('type="application/json">{}</script>','type="application/json">'+enc(settings)+'</script>')
        atomic_write(page,html)
        return dict(ok=True,backup=backup.name)

def layout_dimensions(rows):
    service=rows[0][2]
    top=next(row[1] for row in rows if row[0]=='SIDES')
    front='XYZ'.index(service[0])
    up='XYZ'.index(top[0])
    if front==up:
        up=1 if front!=1 else 2
    spans={}
    for row in rows:
        if row[0]!='FACE': continue
        indices=[i for i in range(3) if i!=int(row[2])]
        for j,i in enumerate(indices):
            spans[i]=max(spans.get(i,0),abs(float(row[6+j])-float(row[4+j])))
    return '|'.join(f'{spans[i]:.4f}' for i in (3-front-up,front,up))

class Handler(BaseHTTPRequestHandler):
    def _json(self, status: int, obj: dict) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "null")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        if self.path not in {"/bom", "/font", "/draw", "/state", "/save-copy", "/load-copy", "/reset"}:
            self.send_error(404)
            return
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "null")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:
        if self.path == "/health":
            self._json(200, {"ok": True, "mode": "direct-v1"})
        elif self.path == "/":
            body = (ROOT / "model3d.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path not in ('/draw','/font','/bom'):return self.process_job()
        with (ROOT.parent.parent/'solidworks14.lock').open('a+b') as lock:
            lock.seek(0)
            try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            except OSError:return self._json(409,dict(ok=False,error='Дождитесь окончания работы SolidWorks.'))
            return self.process_job()

    def process_job(self) -> None:
        if self.path not in {"/bom", "/font", "/draw", "/state", "/save-copy", "/load-copy", "/reset"}:
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 1_000_000:
                raise ValueError("Слишком большой запрос.")
            spec = json.loads(self.rfile.read(length))
            if self.path in {"/save-copy","/load-copy","/reset"}:
                self._json(200,project_action(self.path,spec))
                return
            if self.path == "/state":
                with DRAW_LOCK:
                    save_settings(spec.get("projectId"), spec.get("settings"),spec)
                self._json(200, {"ok": True,"revision":spec["settings"]["_revision"]})
                return
            record = resolve(spec.get("projectId"))
            import re
            page=Path(record['page']).read_text('utf8')
            model=json.loads(re.search(r'const data=(.*?);const storageKey=',page,re.S)[1])
            if model.get('profileProgram')!=ROOT.name or spec.get('geometryHash')!=model['geometryHash']:
                raise ValueError('Устаревшая модель. Запустите макрос и обновите вкладку.')
            if self.path=='/bom':
                run=subprocess.run(['cscript.exe','//nologo',str(ROOT/'recount.vbs'),record['assembly']],capture_output=True,timeout=45,creationflags=0x08000000)
                if run.returncode or b'OK' not in run.stdout:raise ValueError('Проверьте активный лист ОКНА_, профиль и строки таблицы. Код '+str(run.returncode))
                return self._json(200,dict(ok=True))
            if self.path=='/draw':
                dims={w['id']:(w['face'],w['size'],w['center']) for w in model['windows']}
                if any(dims.get(w['id'])!=(w['face'],w['size'],w['center']) for w in spec['windows']):
                    raise ValueError('Геометрия окон изменилась. Обновите страницу.')
            if self.path=="/font":
                if not DRAW_LOCK.acquire(blocking=False):raise ValueError('Дождитесь окончания построения.')
                try:self._json(200,apply_font(record,spec))
                finally:DRAW_LOCK.release()
                return
            if not (ROOT/'A2-A-1 (Iliushenko).slddrt').is_file():
                raise ValueError('Нет локального шаблона A2-A-1 (Iliushenko).slddrt. Положите его рядом с Setup.cmd и повторите установку.')
            rows = validated_rows(spec)
            if spec.get('removableRails'):
                mapping=Path(record['folder'])/'components.tsv'
                names={a[0]:a[1] for line in mapping.read_text('cp1251').splitlines() if len(a:=line.split(chr(9)))>=2}
                for row in rows:
                    if row[0]=='REMOVABLE': row.append(names[row[2].split(':')[0]])
            assembly = str(spec.get("sourceAssembly") or "").strip()
            if not assembly or Path(assembly).suffix.lower() != ".sldasm":
                raise ValueError("Модель не привязана к сборке. Запустите макрос распознавания заново.")
            expected = record["assembly"]
            if Path(assembly).resolve() != Path(expected).resolve():
                raise ValueError("Модель относится к другому каркасу. Запустите макрос распознавания заново.")
            if not Path(assembly).is_file():
                raise FileNotFoundError(f"Сборка не найдена: {assembly}")
            drawing = str(spec.get("sourceDrawing") or "").strip()
            if drawing and Path(drawing).suffix.lower() != ".slddrw":
                raise ValueError("Неверный путь исходного чертежа.")
            if drawing and not Path(drawing).is_file():
                drawing = ""
            if not DRAW_LOCK.acquire(blocking=False):
                raise ValueError("Построение уже выполняется.")
            try:
                # Legacy VBA drawing entry reads its job files beside the macro.
                # Copy only the current job; permanent frame data stays beside its assembly.
                for name in ("geometry.csv", "source_assembly.txt", "source_drawing.txt"):
                    source = Path(record["folder"]) / name
                    if source.exists():
                        shutil.copy2(source, ROOT / name)
                import visibility15
                visibility15.build(record['folder'],model,ROOT/'depth15.tsv')
                status_file = ROOT / "drawing_status.txt"
                status_file.unlink(missing_ok=True)
                with (ROOT / "drawing_input.tsv").open("w", encoding="utf-8-sig", newline="") as f:
                    writer = csv.writer(f, delimiter="\t", lineterminator="\r\n")
                    writer.writerows(rows)
                (ROOT/'layout_r8.txt').write_text(layout_dimensions(rows),encoding='ascii')
                macro = ROOT / 'Pdp170Job.swb'
                if rows[1][1]=='PDP170-50':
                    # Legacy SWB may run from SolidWorks' temporary VBA project.
                    macro = ROOT / 'Pdp170Job.swb'
                    source = (ROOT/'Pdp170.swb').read_text('cp1251')
                    for key in ('sw.GetCurrentMacroPathFolder','Application.SldWorks.GetCurrentMacroPathFolder'):
                        source = source.replace(key, '"'+str(ROOT)+'"')
                    macro.write_text(source, 'cp1251')
                corners=[a[3] for l in (Path(record['folder'])/'components.tsv').read_text('cp1251').splitlines() if len(a:=l.split('\t'))>=4 and 'уголок' in a[1].lower() and 'PDP' in a[1].upper() and a[3] not in ('','00')]
                (ROOT/'corner14.txt').write_text(corners[0] if len(corners)==8 and len(set(corners))==1 else '',encoding='cp1251')
                command = ["cscript.exe", "//nologo", str(ROOT / ("draw_pdp170.vbs" if rows[1][1]=="PDP170-50" else "draw_in_solidworks.vbs")),
                           drawing, str(macro), str(status_file), assembly]
                if not spec.get("drawingFontMm"):
                    font_macro,font_out=prepare_font(record,spec)
                    command.append(str(font_macro))
                run = subprocess.run(command, capture_output=True, timeout=180,
                                     creationflags=0x08000000)
                status = (status_file.read_bytes().decode("cp1251", errors="replace").strip()
                          if status_file.exists() else "")
                if run.returncode and status.startswith("OK|"):
                    raise RuntimeError(run.stderr.decode("cp1251",errors="replace") or "Не завершено оформление таблицы.")
                if not status.startswith(("OK|", "ERROR|")):
                    detail = (run.stdout + run.stderr).decode("cp1251", errors="replace").strip()
                    raise RuntimeError(detail or "SolidWorks не сообщил результат построения.")
                if status.startswith("OK|") and not spec.get("drawingFontMm"):
                    try:
                        updated=font_result(font_out)
                        if updated['missed']:raise ValueError("Не найдены подписи: "+str(updated['missed']))
                    except Exception as exc:
                        raise ValueError('Лист создан. Повторите настройку шрифта кнопкой «Переподписать окна». '+str(exc))
            finally:
                try:
                    for name in ("geometry.csv", "source_assembly.txt", "source_drawing.txt", "drawing_input.tsv", "layout_r8.txt", "drawing_status.txt", "visibility.log", "depth15.tsv", "dimension_trace.log", "profile_specification.tsv"):
                        source = ROOT / name
                        if source.is_file():
                            shutil.move(str(source), str(Path(record["folder"]) / name))
                finally:DRAW_LOCK.release()
            result = {"ok": True, "status": status} if status.startswith("OK|") else {"ok": False, "error": status}
            self._json(200 if result.get("ok") else 500, result)
        except (ValueError, KeyError, TypeError, FileNotFoundError) as exc:
            self._json(400, {"ok": False, "error": str(exc)})
        except subprocess.TimeoutExpired:
            self._json(504, {"ok": False, "error": "SolidWorks не завершил построение за 3 минуты."})
        except Exception as exc:
            message=str(exc)
            if any(x in message.lower() for x in ('disconnected','800101','отсоедин','отключен','сервере')):
                message='Потеряна связь с SolidWorks. Проверьте, создан ли лист, прежде чем повторять. '+message
            self._json(500, {"ok": False, "error": message})


if __name__ == "__main__":
    lock = (ROOT / "bridge8772.lock").open("a+b")
    lock.write(b"\0")
    lock.flush()
    lock.seek(0)
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        raise SystemExit(0)
    print(f"SolidWorks bridge: http://{HOST}:{PORT}/", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
