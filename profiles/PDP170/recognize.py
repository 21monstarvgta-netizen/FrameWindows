"""FrameWindows 0.1: independent geometry detection, then optional XLSX audit.

Python 3.10+, standard library only. Coordinates in mm. No reference dimensions
are used by detect(). Supported: orthogonal rectangular profile frames whose
panel rails lie within 5 mm of the six outer face planes. See README.txt.
"""
from __future__ import annotations
import sys, os
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import csv
import datetime as dt
import html
import hashlib
import json
import math
import re
import os
import subprocess
from pathlib import Path
import sys
import traceback
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict

PROGRAM = Path(__file__).resolve().parent
ROOT = PROGRAM
PROJECT_ID = ""
PROJECT_PAGE = None
from project_storage import register, refresh_viewer, bridge_port
EPS = 0.01
GRID_JOIN_EPS = 0.05  # Close sub-millimetre CAD endpoint gaps in the opening grid.
FACE_OFFSET_MM = 5.0  # Profiles shifted this far still belong to the face.


def load_geometry(path):
    bodies = defaultdict(list)
    with path.open(encoding='utf-8-sig') as f:
        for row in csv.reader(f, delimiter=';'):
            if not row or row[0].startswith('#'):
                continue
            xyz = tuple(map(float, row[1:4]))
            if len(xyz) != 3 or not all(map(math.isfinite, xyz)):
                raise ValueError('Invalid vertex: ' + str(row))
            bodies[row[0]].append(xyz)
    if not bodies:
        raise ValueError('No solid-body vertices exported')
    return bodies


def geometry_fingerprint(bodies):
    # Ignore exporter timestamps, component ordering and floating-point CAD noise.
    normalized = sorted(sorted(set(tuple(round(float(v), 4) for v in point) for point in points)) for points in bodies.values())
    return hashlib.sha256(json.dumps(normalized, separators=(',', ':')).encode('ascii')).hexdigest()


def merge_coordinates(values):
    result = []
    for value in sorted(values):
        if not result or value - result[-1] > GRID_JOIN_EPS:
            result.append(value)
    return result


def seat_edge(edge, direction, other_lo, other_hi, coordinate, rails, bodies, uv):
    """Return the first profile lip behind a clear-opening edge."""
    other = 1 - coordinate
    candidates = []
    for rail in rails:
        box = rail['box']
        boundary = box[coordinate + (2 if direction < 0 else 0)]
        if abs(boundary - edge) > GRID_JOIN_EPS:
            continue
        overlap = min(box[other + 2], other_hi) - max(box[other], other_lo)
        if overlap < 0.5 * (other_hi - other_lo):
            continue
        body = bodies[rail['body']]
        normal = next(a for a in range(3) if a not in uv)
        # The panel seats against the outward lip, not a bevel behind it.
        # P170-compatible dividers have a 0.5 mm chamfer at this lip.
        # Find the face-facing extreme relative to the rail's normal extent.
        # The selected face sign is supplied by detect(), so rear lips are excluded.
        sign = rail.get('face_sign', 1)
        front = max(p[normal] * sign for p in body)
        front_points = [p for p in body if front - p[normal] * sign <= EPS]
        if rail.get('pdp170') and abs(box[coordinate+2]-box[coordinate]-90)<EPS:
            # The outer face stops at the chamfer. Include the end of the 1 mm bevel.
            front_points = [p for p in body if front - p[normal]*sign <= 1 + EPS]
        values = sorted({round(p[uv[coordinate]], 4) for p in front_points})
        inward = [v for v in values if 1.0 < direction * (v - edge) < 0.5 * (box[coordinate + 2] - box[coordinate])]
        if inward:
            candidates.append((overlap, min(inward, key=lambda v: direction * (v - edge))))
    return max(candidates)[1] if candidates else edge


def corner_fittings(bodies):
    """Find eight matching fittings at the eight corners of this assembly."""
    bounds = {k: ([min(p[a] for p in ps) for a in range(3)],
                  [max(p[a] for p in ps) for a in range(3)]) for k, ps in bodies.items()}
    low = [min(lo[a] for lo, hi in bounds.values()) for a in range(3)]
    high = [max(hi[a] for lo, hi in bounds.values()) for a in range(3)]
    groups = defaultdict(list)
    for key, (lo, hi) in bounds.items():
        size = sorted(hi[a] - lo[a] for a in range(3))
        if size[0] < 1 or size[-1] > 2 * size[0]:
            continue
        corner = []
        for a in range(3):
            distances = (abs(lo[a] - low[a]), abs(hi[a] - high[a]))
            if min(distances) > 25:
                break
            corner.append(int(distances[1] < distances[0]))
        if len(corner) == 3:
            groups[tuple(round(v, 1) for v in size)].append((key, tuple(corner)))
    return {key for group in groups.values() if len(group) == 8 and
            len({corner for key, corner in group}) == 8 for key, corner in group}


def add_short_dividers(rails, compact, excluded):
    """Admit compact bars only when they bridge two parallel support rails."""
    accepted = []
    for candidate in compact:
        if candidate['body'] in excluded:
            continue
        box = candidate['box']
        for axis in range(2):
            cross = 1 - axis
            supports = []
            for rail in rails:
                r = rail['box']
                # Supports run across the candidate, not along it.
                if r[cross + 2] - r[cross] < 2 * (r[axis + 2] - r[axis]):
                    continue
                if r[cross] > box[cross] + GRID_JOIN_EPS or r[cross + 2] < box[cross + 2] - GRID_JOIN_EPS:
                    continue
                supports.append(r)
            lower = [r for r in supports if r[axis] - GRID_JOIN_EPS <= box[axis] <= r[axis + 2] + GRID_JOIN_EPS]
            upper = [r for r in supports if r[axis] - GRID_JOIN_EPS <= box[axis + 2] <= r[axis + 2] + GRID_JOIN_EPS]
            if any(hi[axis] - lo[axis + 2] > 1 for lo in lower for hi in upper):
                accepted.append(candidate)
                break
    rails.extend(accepted)
    return {r['body'] for r in accepted}


def detect(bodies):
    """Detect before loading reference.xlsx; return every enclosed region."""
    pdp170 = assembly_profile()=="PDP170-50"
    points = [p for body in bodies.values() for p in body]
    result, faces = [], []
    corners = corner_fittings(bodies)
    for axis in range(3):
        for sign in (-1, 1):
            extreme = max(p[axis] * sign for p in points)
            uv = [a for a in range(3) if a != axis]
            face_id = 'XYZ'[axis] + ('+' if sign > 0 else '-')
            rails, ignored = [], []
            # Corner fittings can protrude beyond the actual profile plane.
            # Use the outermost nearby plane that contains a complete rail grid.
            candidates = sorted({round(p[axis], 2) for p in points
                                 if extreme - p[axis] * sign <= 25},
                                reverse=sign > 0)
            for plane in candidates:
                trial_rails, trial_ignored = [], []
                for body_id, body in bodies.items():
                    q = [[p[a] for a in uv] for p in body if abs(p[axis] - plane) <= EPS]
                    if len(q) < 4:
                        continue
                    lo = [min(p[a] for p in q) for a in range(2)]
                    hi = [max(p[a] for p in q) for a in range(2)]
                    d = [hi[a] - lo[a] for a in range(2)]
                    # Elongated planar faces are rails; corner fittings are not.
                    if min(d) < 1 or max(d) < 2 * min(d):
                        trial_ignored.append(body_id)
                        continue
                    trial_rails.append({'body': body_id, 'box': lo + hi, 'face_sign': sign, **({'pdp170':True} if pdp170 else {})})
                if len(trial_rails) >= 4:
                    rails, ignored = trial_rails, trial_ignored
                    break
            if len(rails) < 4:
                faces.append({'id': face_id, 'error': 'Недостаточно профилей на наружной плоскости'})
                continue
            rails, ignored, compact = [], [], []
            for body_id, body in bodies.items():
                outer = max(p[axis] * sign for p in body) * sign
                if abs(outer - plane) > FACE_OFFSET_MM + EPS:
                    continue
                lo = [min(p[a] for p in body) for a in uv]
                hi = [max(p[a] for p in body) for a in uv]
                d = [hi[a] - lo[a] for a in range(2)]
                if min(d) < 1 or max(d) < 2 * min(d):
                    if min(d) >= 1:
                        compact.append({'body': body_id, 'box': lo + hi, 'face_sign': sign, **({'pdp170':True} if pdp170 else {})})
                    ignored.append(body_id)
                    continue
                rails.append({'body': body_id, 'box': lo + hi, 'face_sign': sign, **({'pdp170':True} if pdp170 else {})})
            added = add_short_dividers(rails, compact, corners)
            ignored = [key for key in ignored if key not in added]
            low = [min(r['box'][a] for r in rails) for a in range(2)]
            high = [max(r['box'][a + 2] for r in rails) for a in range(2)]
            # Continue perimeter rails through corner fittings. Internal rails unchanged.
            for rail in rails:
                r = rail['box']
                for a in range(2):
                    other = 1 - a
                    if (abs(r[a] - low[a]) < EPS or abs(r[a + 2] - high[a]) < EPS) and r[other + 2] - r[other] >= 2 * (r[a + 2] - r[a]) - EPS:
                        r[other], r[other + 2] = low[other], high[other]
            xs, ys = [merge_coordinates([r['box'][a] for r in rails] + [r['box'][a + 2] for r in rails]) for a in range(2)]
            if len(xs) * len(ys) > 1000000:
                raise ValueError('Too many grid cells; unsupported frame geometry')
            blank = set()
            for x in range(len(xs) - 1):
                for y in range(len(ys) - 1):
                    cx, cy = (xs[x] + xs[x + 1]) / 2, (ys[y] + ys[y + 1]) / 2
                    if not any(r['box'][0] - EPS < cx < r['box'][2] + EPS and r['box'][1] - EPS < cy < r['box'][3] + EPS for r in rails):
                        blank.add((x, y))
            regions = []
            while blank:
                seed = min(blank)
                blank.remove(seed)
                group, todo = {seed}, [seed]
                while todo:
                    x, y = todo.pop()
                    for neighbor in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                        if neighbor in blank:
                            blank.remove(neighbor)
                            group.add(neighbor)
                            todo.append(neighbor)
                x0, x1 = min(x for x, y in group), max(x for x, y in group) + 1
                y0, y1 = min(y for x, y in group), max(y for x, y in group) + 1
                if x0 == 0 or y0 == 0 or x1 == len(xs) - 1 or y1 == len(ys) - 1:
                    # Region touches the exterior: not a closed opening.
                    continue
                clear_box = [xs[x0], ys[y0], xs[x1], ys[y1]]
                box = [
                    seat_edge(clear_box[0], -1, clear_box[1], clear_box[3], 0, rails, bodies, uv),
                    seat_edge(clear_box[1], -1, clear_box[0], clear_box[2], 1, rails, bodies, uv),
                    seat_edge(clear_box[2], 1, clear_box[1], clear_box[3], 0, rails, bodies, uv),
                    seat_edge(clear_box[3], 1, clear_box[0], clear_box[2], 1, rails, bodies, uv),
                ]
                rectangular = len(group) == (x1 - x0) * (y1 - y0)
                regions.append({'face': face_id, 'box': box, 'clear_box': clear_box,
                                'width': box[2] - box[0], 'height': box[3] - box[1],
                                'rectangular': rectangular})
            # Stable geometric IDs, independent of component enumeration and Excel.
            regions.sort(key=lambda r: (-round(r['box'][3], 2), round(r['box'][0], 2)))
            for n, region in enumerate(regions, 1):
                region['id'] = f'{face_id}:{n:02}'
            result.extend(regions)
            faces.append({'id': face_id, 'axis': axis, 'plane': plane, 'uv': uv, 'bounds': low + high, 'rails': rails, 'ignored_bodies': ignored})
    return result, faces


def read_reference(path):
    """Read A:C of first XLSX sheet without Excel or third-party packages."""
    ns = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    with zipfile.ZipFile(path) as z:
        shared = []
        if 'xl/sharedStrings.xml' in z.namelist():
            shared = [''.join(s.itertext()) for s in ET.fromstring(z.read('xl/sharedStrings.xml')).findall('m:si', ns)]
        wb = ET.fromstring(z.read('xl/workbook.xml'))
        sheet = wb.find('m:sheets/m:sheet', ns)
        rid = sheet.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
        rels = ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))
        target = next(r.get('Target') for r in rels if r.get('Id') == rid)
        target = target.lstrip('/') if target.startswith('/') else 'xl/' + target
        rows = []
        for row in ET.fromstring(z.read(target)).findall('m:sheetData/m:row', ns):
            values = {}
            for cell in row:
                col = ''.join(c for c in cell.get('r', '') if c.isalpha())
                val = cell.find('m:v', ns)
                value = val.text if val is not None else ''
                if cell.get('t') == 's':
                    value = shared[int(value)]
                elif cell.get('t') == 'inlineStr':
                    value = ''.join(cell.find('m:is', ns).itertext())
                values[col] = value
            if not values.get('A') or not values['A'].startswith('К'):
                continue
            rows.append({'label': values['A'], 'width': float(values['B'].replace(',', '.')), 'height': float(values['C'].replace(',', '.')), 'row': int(row.get('r'))})
        if not rows:
            raise ValueError('Reference must have panel labels in A and numeric width/height in B:C')
        return rows


def audit(windows, expected, config):
    tolerance = config.get('comparison_tolerance_mm', 0.05)
    prefix_faces = config.get('reference_prefix_faces', {})
    adjacency = {}
    for i, ref in enumerate(expected):
        face = next((f for prefix, f in prefix_faces.items() if ref['label'].startswith(prefix)), None)
        choices = []
        for j, window in enumerate(windows):
            if not window['rectangular'] or (face and face != window['face']):
                continue
            w, h = window['width'], window['height']
            if window['face'].startswith('X'):
                w, h = h, w  # X faces use Z as width, Y as height.
            error = max(abs(w - ref['width']), abs(h - ref['height']))
            if error <= tolerance + 1e-8:
                choices.append((error, window['id'], j))
        adjacency[i] = [j for error, gid, j in sorted(choices)]
    # Maximum cardinality matching: one geometric opening cannot satisfy two rows.
    owner = {}
    def assign(i, visited):
        for j in adjacency[i]:
            if j in visited:
                continue
            visited.add(j)
            if j not in owner or assign(owner[j], visited):
                owner[j] = i
                return True
        return False
    for i in range(len(expected)):
        assign(i, set())
    assigned = {i: j for j, i in owner.items()}
    comparisons = []
    for i, ref in enumerate(expected):
        row = dict(ref)
        row['candidate_count'] = len(adjacency[i])
        row['window_id'] = windows[assigned[i]]['id'] if i in assigned else None
        row['match'] = i in assigned
        if i in assigned:
            win = windows[assigned[i]]
            w, h = win['width'], win['height']
            if win['face'].startswith('X'):
                w, h = h, w
            row.update(actual_width=w, actual_height=h, delta_width=w-ref['width'], delta_height=h-ref['height'])
        comparisons.append(row)
    extra = [w['id'] for j, w in enumerate(windows) if j not in owner]
    return comparisons, extra


def fmt(value):
    return f'{value:.3f}'.rstrip('0').rstrip('.').replace('.',',')


def report_html(data):
    esc = html.escape
    matched = {r['window_id'] for r in data['comparisons'] if r['match']}
    panels = []
    for face in data['faces']:
        title = data['config'].get('face_names', {}).get(face['id'], face['id'])
        if 'error' in face:
            panels.append(f'<section><h2>{esc(title)}</h2><p>{esc(face["error"])}</p></section>')
            continue
        visual_box = lambda b: [b[1],b[0],b[3],b[2]] if face['axis'] == 0 else b
        x0,y0,x1,y1 = visual_box(face['bounds'])
        width,height = x1-x0,y1-y0
        svg = [f'<svg viewBox="{x0-20} {-y1-20} {width+40} {height+40}" role="img" aria-label="{esc(title)}">']
        for rail in face['rails']:
            a,b,c,d = visual_box(rail['box'])
            svg.append(f'<rect x="{a}" y="{-d}" width="{c-a}" height="{d-b}" fill="#354452"/>')
        font = max(18, width / 65)
        for win in [w for w in data['windows'] if w['face']==face['id']]:
            a,b,c,d = visual_box(win['box']); cx,cy=(a+c)/2,-(b+d)/2
            color = '#d9eee5' if win['id'] in matched else '#ffe1ad'
            svg.append(f'<rect x="{a}" y="{-d}" width="{c-a}" height="{d-b}" fill="{color}" stroke="#fff" stroke-width="2"/>')
            w,h=win['width'],win['height']
            if win['face'].startswith('X'):w,h=h,w
            # Narrow openings use rotated labels so dimensions remain readable.
            rotate = ' transform="rotate(-90 %s %s)"' % (cx,cy) if c-a < 250 and d-b > 500 else ''
            svg.append(f'<g{rotate}><text x="{cx}" y="{cy-font/3}" text-anchor="middle" font-size="{font}">{esc(win["id"])}</text><text x="{cx}" y="{cy+font}" text-anchor="middle" font-size="{font}">{fmt(w)} × {fmt(h)}</text></g>')
        svg.append('</svg>')
        panels.append(f'<section><h2>{esc(title)} <small>{esc(face["id"])}</small></h2>{"".join(svg)}</section>')
    rows=[]
    for r in data['comparisons']:
        actual = f'{fmt(r["actual_width"])} × {fmt(r["actual_height"])}' if r['match'] else '—'
        delta = f'{fmt(r["delta_width"])} / {fmt(r["delta_height"])}' if r['match'] else '—'
        status = 'Совпало' if r['match'] else 'Не найдено'
        rows.append(f'<tr><td>{esc(r["label"])}</td><td>{fmt(r["width"])} × {fmt(r["height"])}</td><td>{actual}</td><td>{delta}</td><td>{esc(r["window_id"] or "—")}</td><td>{status}</td></tr>')
    extra_rows=[]
    for w in data['windows']:
        if w['id'] in data['extra_ids']:
            a,b=w['width'],w['height']
            if w['face'].startswith('X'):a,b=b,a
            extra_rows.append(f'<li>{esc(w["id"])}: {fmt(a)} × {fmt(b)} мм</li>')
    count=sum(r['match'] for r in data['comparisons'])
    return f'''<!doctype html><html lang="ru"><meta charset="utf-8"><title>Окна каркаса — сверка</title>
<style>body{{font:16px Segoe UI,Arial,sans-serif;color:#20303e;background:#f4f6f8;max-width:1250px;margin:32px auto;padding:0 22px}}h1{{font-size:30px}}h2{{font-size:20px}}small{{color:#627587}}p{{line-height:1.5}}.cards{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px}}section,.summary{{background:white;border:1px solid #d9e0e6;padding:20px;border-radius:10px}}svg{{width:100%;height:320px;font-family:Segoe UI,Arial}}table{{border-collapse:collapse;width:100%;background:white}}td,th{{padding:9px 12px;text-align:left;border-bottom:1px solid #d9e0e6}}th{{background:#e6edf2}}.warn{{background:#fff2d9;padding:16px}}@media(max-width:750px){{.cards{{grid-template-columns:1fr}}}}@media print{{section{{break-inside:avoid}}body{{margin:0}}}}</style>
<h1>Окна каркаса: геометрия и сверка</h1>
<div class="summary"><b>Найдено {len(data['windows'])} проёмов. Совпало {count} из {len(data['comparisons'])} строк Excel.</b>
<p>Проверка: {esc(data['created'])}. Размеры в мм. Допуск сверки {fmt(data['config'].get('comparison_tolerance_mm',.05))} мм.</p>
<p>Размеры рассчитаны по наружным граням профилей из SolidWorks. Размерные надписи и таблица чертежа в распознавании не используются. Excel загружается после расчёта и служит только эталоном сверки.</p></div>
<p class="warn">Ещё {len(data['extra_ids'])} проёма отсутствуют в эталоне и показаны оранжевым. Их нельзя автоматически исключить только по геометрии. Марки К1… взяты из Excel; сопоставление выполнено по стороне и размерам, а не по считанным надписям. Для одинаковых окон привязка марки к конкретному месту условная.</p>
<div class="cards">{''.join(panels)}</div>
<h2>Построчная сверка</h2><p>Стороны заданы в config.json по ориентации этой сборки. ID на схеме обозначает найденный геометрический проём. Δ = геометрия − Excel.</p>
<table><thead><tr><th>Марка Excel</th><th>Эталон</th><th>Геометрия</th><th>Δ шир. / выс.</th><th>ID проёма</th><th>Результат</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
<h2>Дополнительные проёмы</h2><ul>{''.join(extra_rows)}</ul>
<h2>Область применения версии 0.1</h2><p>Прямоугольный каркас, оси которого параллельны X/Y/Z сборки, с профилями данного типа и общей наружной плоскостью посадочных граней. Поиск учитывает Т-образные перемычки и разную разбивку сторон. Угловые соединители заменяются продолжением периметра; короткие крепления не считаются перемычками. Наклонные, криволинейные, утопленные и многоуровневые рамы требуют другого адаптера геометрии. Проверена эта сборка; универсальность на других моделях не подтверждена.</p>
<p>Выгружено тел: {data['body_count']}. Сообщения экспорта: {esc('; '.join(data['export_notes']) or 'нет')}.</p></html>'''


_report_with_reference = report_html

def report_html(data):
    page = _report_with_reference(data)
    if data['comparisons']:
        return page
    assembly_file = ROOT / 'source_assembly.txt'
    frame_label = html.escape(Path(assembly_file.read_bytes().decode('cp1251').strip()).stem) if assembly_file.exists() else 'текущего каркаса'
    start = page.index('<h1>')
    cards_start = page.index('<div class="cards">')
    cards_end = page.index('<h2>Построчная сверка</h2>')
    scope = page.index('<h2>Область применения')
    items=[]
    for win in data['windows']:
        w,h=win['width'],win['height']
        if win['face'].startswith('X'): w,h=h,w
        items.append(f"<tr><td>{win['id']}</td><td>{win['face']}</td><td>{fmt(w)}</td><td>{fmt(h)}</td></tr>")
    return (page[:start].replace('Окна каркаса — сверка',f'Окна каркаса {frame_label}') +
        f'<h1>Каркас {frame_label} — {len(data["windows"])} окон</h1><p>Размеры в мм: ширина × высота. Расчёт по геометрии SolidWorks, без размерных надписей. Эталон Excel для этой сборки не предоставлен; сверка не выполнялась. X — боковые стороны, Y− — низ, Y+ — верх, Z — торцы. Знаки соответствуют осям сборки. Схемы показаны в общих координатах, без зеркалирования вида снаружи.</p>' +
        page[cards_start:cards_end].replace('#ffe1ad','#d9eee5') +
        '<h2>Все найденные окна</h2><table><tr><th>ID</th><th>Сторона</th><th>Ширина, мм</th><th>Высота, мм</th></tr>'+''.join(items)+'</table>'+page[scope:])


def read_camera():
    path = ROOT / 'camera.txt'
    if not path.exists():
        return None
    values = [float(v) for v in path.read_text(encoding='ascii').strip().split(';')]
    if len(values) != 9 or not all(math.isfinite(v) for v in values):
        raise ValueError('Invalid SolidWorks camera rotation')
    return values


def profile_meshes(rails,bodies):
    if not bodies: return []
    limits=[(min(c),max(c)) for c in zip(*(p for pts in bodies.values() for p in pts))]
    meshes=[]
    spans=[[] for _ in range(3)]
    for key in dict.fromkeys(r['bodyId'] for r in rails):
        points=bodies.get(key,[])
        if not points: continue
        ranges=[(min(t),max(t)) for t in zip(*points)]
        lengths=[hi-lo for lo,hi in ranges]
        faces={('XYZ'.index(r['face'][0]),int(r['face'][1]=='+')) for r in rails if r['bodyId']==key}
        sides={i:k for i,k in faces}
        if len(sides)==1:
            u=next(iter(sides))
            remaining=[i for i in range(3) if i!=u]
            # A short divider can be shorter than its flange width.
            axis=max(remaining,key=lambda i:(sum(abs(p[i]-ranges[i][0])<.01 or abs(p[i]-ranges[i][1])<.01 for p in points),lengths[i]))
            v=next(i for i in remaining if i!=axis)
        elif len(sides)==2:
            u,v=sorted(sides)
            axis=3-u-v
            spans[axis].append(ranges[axis])
        else: continue
        def local(i,value):
            return round(abs(value-ranges[i][sides.get(i,0)]),3)
        xy={(local(u,q[u]),local(v,q[v])) for q in points}
        X,Y=round(lengths[u],3),round(lengths[v],3)
        if min(X,Y)<=0: continue
        if len(sides)==2:
            A=max(y for x,y in xy if x==0)
            B=max(x for x,y in xy if y==0)
            tipX=sorted(y for x,y in xy if x==X)
            tipY=sorted(x for x,y in xy if y==Y)
            l,h=tipX[0],tipX[-1]
            m,n=tipY[0],tipY[-1]
            section=[(0,0),(B,0),(B,l),(X,l),(X,h),(n,h),(n,Y),(m,Y),(m,A),(0,A)]
            if not (0<l<h<Y and 0<m<n<X and B<X and A<Y):
                section=[(0,0),(X,0),(X,Y),(0,Y)]
        else:
            front=[y for x,y in xy if x<=.55]
            l,h=min(front),max(front)
            lip=min(x for x,y in xy if y==0 or y==Y)
            section=[(0,l),(lip,l),(lip,0),(X,0),(X,Y),(lip,Y),(lip,h),(0,h)]
            if not (0<lip<X and 0<l<h<Y):
                section=[(0,0),(X,0),(X,Y),(0,Y)]
        def world(x,y,end):
            q=[0,0,0]
            q[axis]=round(end,3)
            for i,t in ((u,x),(v,y)):
                side=sides.get(i,0)
                q[i]=round(ranges[i][side]+(1-2*side)*t,3)
            return q
        rings=[[world(x,y,end) for x,y in section] for end in ranges[axis]]
        # Tile concave end faces with rectangles without drawing interior seams.
        caps=[]
        xs=sorted(set(x for x,y in section))
        for left,right in zip(xs,xs[1:]):
            mid=(left+right)/2
            ys=sorted(y for (x,y),(xx,yy) in zip(section,section[1:]+section[:1]) if min(x,xx)<mid<max(x,xx))
            for lo,hi in zip(ys[::2],ys[1::2]):
                for end in ranges[axis]:
                    caps.append([world(x,y,end) for x,y in [(left,lo),(right,lo),(right,hi),(left,hi)]])
        meshes.append(dict(bodyId=key,rings=rings,caps=caps))
    for key in sorted(corner_fittings(bodies)):
        center=[];size=[]
        for i,t in enumerate(zip(*bodies[key])):
            side=int(min(t)+max(t)>sum(limits[i]))
            outer=limits[i][side]
            gaps=sorted(abs(outer-p[side]) for p in spans[i])
            width=gaps[len(gaps)//2] if gaps else max(t)-min(t)
            size.append(round(width,3))
            center.append(round(outer+(1-2*side)*width/2,3))
        meshes.append(dict(bodyId=key,corner=True,center=center,size=size))
    return meshes

def model3d_data(data):
    incomplete = [f['id'] for f in data['faces'] if 'axis' not in f]
    if incomplete:
        raise ValueError('Невозможно построить 3D: неполные стороны ' + ', '.join(incomplete))
    windows=[]
    for w in data['windows']:
     face=w['face'];f=next(x for x in data['faces'] if x['id']==face);a,b,c,e=w['box'];axis=f['axis'];plane=f['plane'];uv=[i for i in range(3) if i!=axis]
     center=[0,0,0];center[axis]=plane;center[uv[0]]=(a+c)/2;center[uv[1]]=(b+e)/2
     size=[0,0,0];size[axis]=4;size[uv[0]]=c-a;size[uv[1]]=e-b
     width,height=w['width'],w['height']
     if face.startswith('X'):width,height=height,width
     windows.append(dict(id=w['id'],face=face,center=center,size=size,width=round(width,1),height=round(height,1)))
    # A single physical rail can belong to two adjacent faces. Merge identical boxes.
    rail_map={}
    for f in data['faces']:
        axis=f['axis'];uv=[i for i in range(3) if i!=axis]
        for rail in f['rails']:
            a,b,c,e=rail['box'];center=[0.0,0.0,0.0];center[axis]=f['plane'];center[uv[0]]=(a+c)/2;center[uv[1]]=(b+e)/2
            size=[0.0,0.0,0.0];size[axis]=40;size[uv[0]]=c-a;size[uv[1]]=e-b
            key=tuple(round(x,2) for x in center+size)
            rail_map[key]=dict(center=center,size=size,id=f['id']+'@'+','.join(map(str,key)),bodyId=rail['body'],face=f['id'])
    rails=list(rail_map.values())
    drawing_file = ROOT / 'source_drawing.txt'
    source_drawing = drawing_file.read_bytes().decode('cp1251').strip() if drawing_file.exists() else ''
    assembly_file = ROOT / 'source_assembly.txt'
    source_assembly = assembly_file.read_bytes().decode('cp1251').strip() if assembly_file.exists() else ''
    bodies=load_geometry(ROOT/"geometry.csv") if (ROOT/"geometry.csv").exists() else {}
    mapping=ROOT/'components.tsv'
    names={x[0]:x[1] for line in mapping.read_text('cp1251').splitlines() if len(x:=line.split('\t'))>=2} if mapping.exists() else {}
    for rail in rails:
        cid,_,part=rail['bodyId'].partition(':')
        if cid in names:rail['instance']=names[cid]+':'+part
    return dict(r14=True,profileProgram='PDP170',exportOrder=list(bodies),profiles=profile_meshes(rails,bodies),camera=read_camera(),detectedProfile=assembly_profile(),recognitionVersion=10,geometryHash=geometry_fingerprint(bodies) if bodies else "",projectId=PROJECT_ID,sourceDrawing=source_drawing,sourceAssembly=source_assembly,windows=windows,rails=rails,faces=[{'id':f['id'],'axis':f['axis'],'plane':f['plane'],'bounds':f['bounds']} for f in data['faces']])


def model3d_html(data):
    template=(PROGRAM/'viewer_template.html').read_text(encoding='utf-8').replace('__BRIDGE_PORT__', str(bridge_port(PROGRAM)))
    return template.replace('/*FRAME_DATA*/', json.dumps(model3d_data(data), ensure_ascii=False).replace('<', chr(92) + 'u003c'))



def open_project():
    if os.name == 'nt':
        pythonw = Path(sys.executable).with_name('pythonw.exe')
        subprocess.Popen([str(pythonw), str(PROGRAM/'solidworks_bridge.py')],
                         creationflags=0x08000000, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.startfile(PROJECT_PAGE)


def assembly_profile():
    return 'PDP170-50'

def expected(path):
    import re
    from collections import Counter
    names=[' '.join(line.split('\t')[1::2]).upper().replace('С','C').replace('А','A').replace('Р','P') for line in path.read_text('cp1251').splitlines() if '\t' in line]
    if any(re.search(r'PDP\s*[12]70[- ]50',n) for n in names):return 'PDP170'
    for tag,key in [('AFG 430-25','P140'),('AFG 530-45','P150'),('AFGDP 45-60','PDP155')]:
        if sum(tag in n for n in names)==8:return key
    if sum('AC 730-50' in n for n in names)==8:return 'P170' if any('P170-' in n for n in names) else 'P170/PDP170'
    return ''

def check_profile():
    path=PROGRAM/'components.tsv'
    if not path.exists():return
    kind=expected(path)
    if not kind or PROGRAM.name in kind.split('/'):return
    choices=['P140','P150','P170','PDP155','PDP170','P170/PDP170']
    sys.exit(41+choices.index(kind))

def main():
    global ROOT, PROJECT_ID, PROJECT_PAGE
    import shutil
    assembly = (PROGRAM/'source_assembly.txt').read_bytes().decode('cp1251').strip()
    check_profile()
    PROJECT_ID, PROJECT_PAGE, ROOT = register(assembly)
    for name in ('geometry.csv', 'export.log', 'source_drawing.txt', 'source_assembly.txt', 'camera.txt', 'components.tsv'):
        source = PROGRAM/name
        if source.exists():
            shutil.move(str(source), str(ROOT/name))
    if PROJECT_PAGE.exists():
        existing_text = PROJECT_PAGE.read_text(encoding='utf-8')
        existing_data = json.loads(re.search(r'const data=(.*?);const storageKey=', existing_text, re.S)[1])
        refreshed = None
        bodies = load_geometry(ROOT/'geometry.csv')
        if existing_data.get('sourceAssembly')!=assembly or not existing_data.get('rails') or not existing_data['rails'][0].get('instance') or existing_data.get('projectId') != PROJECT_ID or not existing_data.get("r14") or existing_data.get('profileProgram') != 'PDP170' or existing_data.get('exportOrder') != list(bodies) or existing_data.get('camera') != read_camera() or existing_data.get('recognitionVersion') != 10 or existing_data.get('detectedProfile') != assembly_profile() or existing_data.get('geometryHash') != geometry_fingerprint(bodies):
            windows, faces = detect(bodies)
            refreshed = model3d_data({'windows': windows, 'faces': faces})
        refresh_viewer(PROJECT_PAGE, PROGRAM/'viewer_template.html', PROJECT_ID, refreshed)
        (PROGRAM/'status.txt').write_text('Opened existing frame project', encoding='ascii')
        open_project()
        return
    config_path = ROOT / 'config.json'
    config = json.loads(config_path.read_text(encoding='utf-8')) if config_path.exists() else {}
    bodies = load_geometry(ROOT / 'geometry.csv')
    windows, faces = detect(bodies)
    # This file proves that recognition completed before any reference was read.
    (ROOT / 'detected_geometry.json').write_text(json.dumps({'windows':windows,'faces':faces}, ensure_ascii=False, indent=2), encoding='utf-8')
    ref_path = Path(config.get('reference', 'reference.xlsx'))
    if not ref_path.is_absolute():ref_path=ROOT/ref_path
    expected=read_reference(ref_path) if ref_path.exists() else []
    comparisons, extra = audit(windows, expected, config)
    notes_path=ROOT/'export.log'
    notes=notes_path.read_text(encoding='utf-8',errors='replace').splitlines() if notes_path.exists() else []
    data={'created':dt.datetime.now().astimezone().isoformat(timespec='seconds'), 'config':config,'body_count':len(bodies),'windows':windows,'faces':faces,'comparisons':comparisons,'extra_ids':extra,'export_notes':notes}
    (ROOT/'result.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    (ROOT/'report.html').write_text(report_html(data),encoding='utf-8')
    PROJECT_PAGE.write_text(model3d_html(data),encoding='utf-8')
    with (ROOT/'windows.csv').open('w',encoding='utf-8-sig',newline='') as f:
        out=csv.writer(f,delimiter=';');out.writerow(['ID','Сторона','Ширина, мм','Высота, мм','Прямоугольное','Есть в сверке'])
        for w in windows:
            a,b=w['width'],w['height']
            if w['face'].startswith('X'):a,b=b,a
            out.writerow([w['id'],w['face'],fmt(a).replace('.',','),fmt(b).replace('.',','),w['rectangular'],(w['id'] not in extra) if expected else 'Не выполнялась'])
    with (ROOT/'comparison.csv').open('w',encoding='utf-8-sig',newline='') as f:
        out=csv.writer(f,delimiter=';');out.writerow(['Марка Excel','Ширина Excel','Высота Excel','ID геометрии','Ширина геометрии','Высота геометрии','Совпало','Количество кандидатов'])
        for r in comparisons:
            out.writerow([r['label'],str(r['width']).replace('.',','),str(r['height']).replace('.',','),r['window_id'],fmt(r['actual_width']).replace('.',',') if r['match'] else '',fmt(r['actual_height']).replace('.',',') if r['match'] else '',r['match'],r['candidate_count']])
    matched=sum(r['match'] for r in comparisons)
    summary=f'Detected: {len(windows)}; matched: {matched}/{len(expected)}; extra: {len(extra)}; bodies: {len(bodies)}'
    if not expected: summary=f'Detected: {len(windows)}; no reference; bodies: {len(bodies)}'
    (ROOT/'status.txt').write_text(summary,encoding='ascii')
    print(summary)
    (PROGRAM/'status.txt').write_text(summary,encoding='ascii')
    open_project()


if __name__ == '__main__':
    try:
        main()
    except Exception:
        (ROOT/'error.txt').write_text(traceback.format_exc(),encoding='utf-8')
        sys.exit(1)
