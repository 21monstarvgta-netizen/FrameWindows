"""Frame-owned portable HTML projects and atomic settings persistence."""
from pathlib import Path
import hashlib
import json
import re
import shutil

PROGRAM = Path(__file__).resolve().parent

def bridge_port(program=None):
    location = str(Path(program or PROGRAM).resolve()).casefold()
    return 20000 + int(hashlib.sha256(location.encode('utf-8')).hexdigest()[:8], 16) % 30000


def atomic_write(path, text):
    path = Path(path)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(text, encoding='utf-8')
    temp.replace(path)

def register(assembly):
    assembly = Path(assembly).resolve()
    if not assembly.is_file() or assembly.suffix.lower() != '.sldasm':
        raise ValueError('Сначала сохраните сборку каркаса.')
    project = assembly.with_name(assembly.stem + '_окна.html')
    folder = assembly.with_name(assembly.stem + '_окна_данные')
    folder.mkdir(exist_ok=True)
    token = hashlib.sha256(str(assembly).casefold().encode('utf-8')).hexdigest()
    registry = PROGRAM / 'project_registry'
    registry.mkdir(exist_ok=True)
    atomic_write(registry / (token + '.json'), json.dumps(dict(assembly=str(assembly), page=str(project), folder=str(folder)), ensure_ascii=False))
    return token, project, folder

def resolve(token):
    if not isinstance(token, str) or not re.fullmatch('[a-f0-9]{64}', token):
        raise ValueError('Неизвестный проект каркаса.')
    record = json.loads((PROGRAM / 'project_registry' / (token + '.json')).read_text(encoding='utf-8'))
    assembly = Path(record['assembly']).resolve()
    if Path(record['page']).resolve() != assembly.with_name(assembly.stem + '_окна.html'):
        raise ValueError('Неверный путь проекта.')
    return record

def save_settings(token, settings, spec):
    record = resolve(token)
    if not isinstance(settings, dict):
        raise ValueError('Неверные настройки.')
    page = Path(record['page'])
    text = page.read_text(encoding='utf-8')
    current=json.loads(re.search(r'<script id="frame-settings" type="application/json">(.*?)</script>',text,re.S)[1])
    model=json.loads(re.search(r'const data=(.*?);const storageKey=',text,re.S)[1])
    if current.get('_revision','')!=spec.get('revision') or model['geometryHash']!=spec.get('hash') or model.get('profileProgram')!=PROGRAM.name:
        raise ValueError('Проект изменён в другой вкладке. Обновите страницу.')
    import uuid
    settings['_revision']=uuid.uuid4().hex
    encoded = json.dumps(settings, ensure_ascii=False).replace('<', chr(92) + 'u003c')
    pattern = r'(<script id="frame-settings" type="application/json">).*?(</script>)'
    updated, count = re.subn(pattern, lambda m: m[1] + encoded + m[2], text, count=1, flags=re.S)
    if count != 1:
        raise ValueError('Файл проекта не поддерживает сохранение настроек.')
    atomic_write(page, updated)
    return record


def refresh_viewer(page, template, token, new_geometry=None):
    """Update UI code while preserving the frame's embedded geometry and settings."""
    page = Path(page)
    current = page.read_text(encoding='utf-8')
    geometry = re.search(r'const data=(.*?);const storageKey=', current, re.S)
    state = re.search(r'<script id="frame-settings" type="application/json">(.*?)</script>', current, re.S)
    if not geometry or not state:
        raise ValueError('Не удалось прочитать сохранённый проект; исходный файл не изменён.')
    data = json.loads(geometry[1])
    settings = json.loads(state[1])
    if new_geometry is not None:
        if new_geometry.get('detectedProfile')=='PDP170-50' and not data.get('detectedProfile'):
            settings['frameProfile']='PDP170-50'
        old_windows = data.get('windows', [])
        remapped = {k: v for k, v in settings.items() if k not in {w['id'] for w in old_windows}}
        used = set()
        unmatched = []
        for old in old_windows:
            candidates = [w for w in new_geometry['windows'] if w['face'] == old['face'] and w['id'] not in used and max(abs(x-y) for x,y in zip(w['center']+w['size'], old['center']+old['size'])) <= (2.1 if new_geometry.get('detectedProfile')=='PDP170-50' else 1.1)]
            if len(candidates) == 1:
                target = candidates[0]['id']; used.add(target)
                if old['id'] in settings:
                    remapped[target] = settings[old['id']]
            elif old['id'] in settings:
                unmatched.append({'window': old, 'settings': settings[old['id']]})
        if unmatched:
            remapped.setdefault('unmatchedGeometrySettings', []).extend(unmatched)
        marked={}
        lost=[]
        for rail in data.get('rails',[]):
            if not settings.get('removableRails',{}).get(rail.get('id')):continue
            options=[x for x in new_geometry['rails'] if x.get('face')==rail.get('face')]
            same=[x for x in options if rail.get('instance') and x.get('instance')==rail['instance']]
            if not same:same=[x for x in options if x['id']==rail['id'] and not (rail.get('instance') and x.get('instance'))]
            if len(same)==1:marked[same[0]['id']]=True
            else:lost.append(rail)
        remapped['removableRails']=marked
        if lost:remapped.setdefault('unmatchedRails',[]).extend(lost)
        settings = remapped
        data = new_geometry
    import uuid
    settings['_revision']=uuid.uuid4().hex
    data['projectId'] = token
    encoded = lambda value: json.dumps(value, ensure_ascii=False).replace('<', chr(92) + 'u003c')
    updated = Path(template).read_text(encoding='utf-8').replace('__BRIDGE_PORT__', str(bridge_port(Path(template).parent))).replace('/*FRAME_DATA*/', encoded(data))
    updated = updated.replace('<script id="frame-settings" type="application/json">{}</script>', '<script id="frame-settings" type="application/json">' + encoded(settings) + '</script>')
    if updated != current:
        backup = page.with_name(page.stem + '_до_обновления.html')
        if not backup.exists():
            shutil.copy2(page, backup)
        atomic_write(page, updated)
