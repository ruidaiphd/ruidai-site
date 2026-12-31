#!/usr/bin/env python3
"""
Build the site.

    python3 build.py

Reads  content/*.yml, content/*.md, assets/*
Writes docs/            <- this folder is what gets deployed

Everything on the site comes from content/. Nothing is edited in docs/.
"""
import base64, html, json, pathlib, re, shutil, sys

try:
    import yaml, markdown
except ImportError:
    sys.exit("Missing deps. Run:  pip install pyyaml markdown")

ROOT = pathlib.Path(__file__).parent
SRC, TPL, ASSETS, OUT = ROOT/'content', ROOT/'templates', ROOT/'assets', ROOT/'docs'

# ---------------------------------------------------------------- load
site   = yaml.safe_load((SRC/'site.yml').read_text())
record = yaml.safe_load((SRC/'papers.yml').read_text())
confs  = (yaml.safe_load((SRC/'conferences.yml').read_text()) or {}) if (SRC/'conferences.yml').exists() else {}
TOPICS = site['topics']
LISTS  = site['lists']

KEYMAP = {'title':'t','year':'y','venue':'j','volume':'v','status':'s',
          'lists':'L','topics':'k','coauthors':'a','url':'u','notes':'n'}

def compact(p):
    """long field names in YAML -> short keys the page script expects"""
    o = {KEYMAP[k]: v for k, v in p.items() if k in KEYMAP}
    o.setdefault('v', ''); o.setdefault('L', []); o.setdefault('n', [])
    o['L'] = o['L'] or []; o['n'] = o['n'] or []
    return o

papers  = [compact(p) for p in record.get('papers') or []]
working = [compact(p) for p in record.get('working') or []]

# ---------------------------------------------------------------- checks
fatal, warn = [], []
for p in papers + working:
    for k in p['k']:
        if k not in TOPICS: fatal.append(f"unknown topic {k!r} in {p['t'][:44]!r}")
    for l in p['L']:
        if l not in LISTS: fatal.append(f"unknown list {l!r} in {p['t'][:44]!r}")
    if not str(p.get('u', '')).startswith(('http', '#')):
        warn.append(f"missing or odd url in {p['t'][:44]!r}")
    if p['s'] not in ('Published', 'Forthcoming', 'Working paper'):
        fatal.append(f"status {p['s']!r} in {p['t'][:44]!r} (use Published/Forthcoming/Working paper)")
ROLES = ('Presenter', 'Discussant', 'Chair', 'Attendee')
SLIDEDIR = ASSETS/'slides'
for e in confs.get('events') or []:
    for a in e.get('appearances') or []:
        if a.get('role') not in ROLES:
            fatal.append(f"role {a.get('role')!r} in {str(a.get('title'))[:40]!r} (use {'/'.join(ROLES)})")
        sl = a.get('slides')
        if sl and not (SLIDEDIR/sl).exists():
            warn.append(f"slides {sl!r} not in assets/slides/ — the row renders without a download button")

names = {a for q in papers + working for a in q['a']}
for n in sorted(names):
    if ' ' not in n: warn.append(f"coauthor {n!r} has no first name")
surn = {}
for n in names: surn.setdefault(n.split()[-1], []).append(n)
for k, v in surn.items():
    if len(v) > 1: warn.append(f"surname {k!r} appears as {v} — two network nodes")
for w in warn:  print("  warn  " + w)
if fatal:
    for f in fatal: print("  ERROR " + f)
    sys.exit(f"\nBuild stopped: {len(fatal)} error(s) in content/papers.yml. Nothing was written.")

# ---------------------------------------------------------------- helpers
def b64(name):
    f = ASSETS/name
    return f"data:image/jpeg;base64,{base64.b64encode(f.read_bytes()).decode()}" if f.exists() else ""

def esc(s): return html.escape(str(s), quote=True)

def fontcss():
    """@font-face rules with the woff2 files embedded, so the pages need no font host (works offline / in China)."""
    out = []
    for f in sorted((TPL/'fonts').glob('*.woff2')):
        fam, wt = ('Barlow Condensed' if f.name.startswith('barlow') else 'Inter'), re.search(r'-(\d{3})-', f.name).group(1)
        data = base64.b64encode(f.read_bytes()).decode()
        out.append(f"@font-face{{font-family:'{fam}';font-style:normal;font-weight:{wt};font-display:swap;"
                   f"src:url(data:font/woff2;base64,{data}) format('woff2');}}")
    return '\n'.join(out)
FONTS = fontcss()

def row(p, n):
    marks = ''.join(
        f'<button type="button" class="ui mark" onclick="setF(\'list\',\'{l}\')">{LISTS[l]["label"]}</button>'
        for l in ('utd24','ft50') if l in p['L'])
    tags = ''.join(
        f'<button type="button" class="ui tag" style="background:{TOPICS[k]["color"]}22;color:{TOPICS[k]["color"]};'
        f'color:color-mix(in srgb, {TOPICS[k]["color"]} 55%, #22242a)" '
        f'onclick="setF(\'topic\',\'{k}\')">{TOPICS[k]["name"]}</button>' for k in p['k'])
    auth = ', '.join(f'<button type="button" class="ui" onclick="setF(\'author\',&quot;{esc(a)}&quot;)">{esc(a)}</button>' for a in p['a'])
    notes = ''.join(f'<span class="badge">{esc(x)}</span>' for x in p['n'])
    vol = f", {esc(p['v'])}" if p['v'] else ''
    fc = ', forthcoming' if p['s'] == 'Forthcoming' else ''
    return (f'<div class="item"><div class="num">{n}</div><div class="bd">'
            f'<div class="ttl"><a href="{esc(p["u"])}" target="_blank" rel="noopener">{esc(p["t"])}</a></div>'
            f'<div class="au">{auth}</div>'
            f'<div class="ven">{esc(p["j"])}{vol} <em>({p["y"]}{fc})</em></div>'
            f'<div class="marks">{marks}{tags}</div>'
            + (f'<div>{notes}</div>' if notes else '') + '</div></div>')

def projects(md_text, start=0):
    """markdown -> alternating text/panel blocks"""
    md = markdown.Markdown()
    blocks, out = re.split(r'^## ', md_text, flags=re.M)[1:], []
    for i, b in enumerate(blocks):
        lines = b.strip().split('\n')
        title, body = lines[0].strip(), lines[1:]
        kick = url = ''
        while body and (body[0].startswith(('kick:', 'url:')) or not body[0].strip()):
            ln = body.pop(0).strip()
            if ln.startswith('kick:'): kick = ln[5:].strip()
            elif ln.startswith('url:'): url = ln[4:].strip()
        slug = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')
        img = next((f'{slug}{e}' for e in ('.jpg','.png') if (ASSETS/f'{slug}{e}').exists()), None)
        panel = (f'<img src="{b64(img)}" alt="{esc(title)}" '   # embedded, like banner/portrait
                 f'style="width:100%;height:100%;object-fit:cover">' if img else
                 f'<svg viewBox="0 0 400 300"><rect width="400" height="300" fill="#e7e6e2"/>'
                 f'<g id="ph{start+i}"></g></svg>')
        out.append(
            f'  <div class="proj"><div class="txt">'
            + (f'<div class="kick">{esc(kick)}</div>' if kick else '')
            + f'<h3><a href="{esc(url) or "#"}">{esc(title)}</a></h3>'
            + md.reset().convert('\n'.join(body).strip())
            + f'</div><div class="shot">{panel}</div></div>')
    return '\n'.join(out), len(blocks)

def cdate(s):
    """'October 15, 2026' -> a date for sorting; anything unparseable sorts last"""
    import datetime
    for f in ('%B %d, %Y', '%b %d, %Y', '%Y-%m-%d'):
        try: return datetime.datetime.strptime(str(s).strip(), f).date()
        except ValueError: pass
    return datetime.date.min

def kb(n):
    """file size for the download button — he is often on conference wifi"""
    return f"{n/1048576:.1f} MB" if n >= 972800 else f"{max(1, round(n/1024))} KB"

def conferences(data):
    """conferences.yml -> event sections, each with one card per appearance.
    Both levels are sorted newest first, so the deck he needs today is at the top."""
    out = []
    events = sorted(data.get('events') or [],
                    key=lambda e: max([cdate(a.get('date')) for a in (e.get('appearances') or [])]
                                      or [cdate(None)]), reverse=True)
    for e in events:
        meta = ' &middot; '.join(esc(x) for x in
                                (e.get('org'), e.get('city'), e.get('dates')) if x)
        cards = []
        for a in sorted(e.get('appearances') or [],
                        key=lambda a: cdate(a.get('date')), reverse=True):
            head = [f'<span class="role">{esc(a["role"])}</span>']
            if a.get('date'):    head.append(f'<span class="when">{esc(a["date"])}</span>')
            if a.get('session'): head.append(f'<span class="sess">{esc(a["session"])}</span>')
            ttl = esc(a['title'])
            if a.get('url'):
                ttl = f'<a href="{esc(a["url"])}" target="_blank" rel="noopener">{ttl}</a>'
            au = ', '.join(esc(x) for x in (a.get('authors') or []))
            sl, dl = a.get('slides'), ''
            if sl and (SLIDEDIR/sl).exists():
                kind = 'PDF' if sl.lower().endswith('.pdf') else sl.rsplit('.', 1)[-1].upper()
                dl = (f'<a class="dl" href="slides/{esc(sl)}" download>'
                      f'<svg width="17" height="17" viewBox="0 0 20 20" fill="none" stroke="currentColor" '
                      f'stroke-width="1.6"><path d="M10 3v10m0 0 4-4m-4 4-4-4M3.5 16.5h13"/></svg>'
                      f'Slides ({kind})<span class="size">{kb((SLIDEDIR/sl).stat().st_size)}</span></a>')
            elif sl:
                dl = '<div class="noslides">Slides to follow.</div>'
            cards.append('    <div class="app">'
                         f'<div class="ahead">{"".join(head)}</div>'
                         f'<p class="atitle">{ttl}</p>'
                         + (f'<div class="au">{au}</div>' if au else '') + dl + '</div>')
        out.append(f'  <section class="event">\n    <h2>{esc(e["name"])}</h2>\n'
                   + (f'    <p class="emeta">{meta}</p>\n' if meta else '')
                   + '\n'.join(cards) + '\n  </section>')
    return '\n'.join(out)

# ---------------------------------------------------------------- render
OUT.mkdir(exist_ok=True)
teach_html, _ = projects((SRC/'teaching.md').read_text(), start=1)

bnote = {'all': 'All peer-reviewed output, newest first. '
                'Every UTD24 journal is also on the FT50, so those two counts overlap.',
         'other': 'Peer-reviewed journals and conference proceedings outside both lists.'}
bnote.update({k: v['note'] for k, v in LISTS.items()})

stats_html = ''
if (SRC/'stats.yml').exists():
    st = yaml.safe_load((SRC/'stats.yml').read_text()) or {}
    sc, ss = st.get('scholar') or {}, st.get('ssrn') or {}
    fmt = lambda n: f"{int(n):,}"
    tiles = []
    if sc.get('citations'):
        tiles.append(f'<a class="stat" href="{esc(sc.get("url","#"))}" target="_blank" rel="noopener"><b>{fmt(sc["citations"])}</b><span>Scholar citations</span></a>')
    if sc.get('h_index'):
        tiles.append(f'<a class="stat" href="{esc(sc.get("url","#"))}" target="_blank" rel="noopener"><b>{sc["h_index"]}</b><span>h-index</span></a>')
    if ss.get('downloads'):
        tiles.append(f'<a class="stat" href="{esc(ss.get("url","#"))}" target="_blank" rel="noopener"><b>{fmt(ss["downloads"])}</b><span>SSRN downloads</span></a>')
    asof = st.get('as_of')
    if tiles:
        import datetime
        d = asof if isinstance(asof, datetime.date) else None
        stats_html = '<div class="stats">' + ''.join(tiles) + (f'<span class="asof">as of {d.strftime("%b %Y")}</span>' if d else '') + '</div>'

r = (TPL/'research.html').read_text()
r = (r.replace('__FONTS__', FONTS).replace('__STATS__', stats_html).replace('__BANNER__', b64('banner.jpg'))
      .replace('__TOPICS__', json.dumps({k: {'name': v['name'], 'c': v['color']} for k, v in TOPICS.items()}, ensure_ascii=False))
      .replace('__LISTS__',  json.dumps({'all':'All', **{k: v['label'] for k, v in LISTS.items()}, 'other':'Other'}, ensure_ascii=False))
      .replace('__BNOTE__',  json.dumps(bnote, ensure_ascii=False))
      .replace('__DATA__',   json.dumps({'papers': papers, 'working': working}, ensure_ascii=False))
      .replace('__PUBS__',   ''.join(row(p, len(papers)-i) for i, p in enumerate(papers)))
      .replace('__WPS__',    ''.join(row(p, len(working)-i) for i, p in enumerate(working)))
      .replace('__PLACEHOLDERS__', (TPL/'placeholders.js').read_text())
      .replace('__D3__', (TPL/'d3-slim.min.js').read_text()))
r = r.replace('__CREDF__', (', ' + ', '.join(esc(str(c)) for c in site['credentials'])) if site.get('credentials') else '')
(OUT/'research.html').write_text(r)

# ---------------------------------------------------------------- teaching
def viz_loop():
    """FIN 4770: the eight-step loop the course runs on, drawn as a cycle.

    A ring rather than a row because the point is that it comes back round --
    you read the output, which changes the next prompt."""
    import math
    steps = ['Read', 'Prompt', 'Run', 'Inspect', 'Modify', 'Debug', 'Validate', 'Interpret']
    cx, cy, r, lr = 200, 150, 86, 112
    out = ['<svg viewBox="0 0 400 300" role="img" aria-label="An eight-step loop: '
           + ', then '.join(steps) + ', and back to the start">',
           f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#cbc8c1" stroke-width="1"/>']
    for i, s in enumerate(steps):
        a = math.radians(-90 + i * 45)
        x, y = cx + math.cos(a) * r, cy + math.sin(a) * r
        lx, ly = cx + math.cos(a) * lr, cy + math.sin(a) * lr
        anchor = 'middle' if abs(math.cos(a)) < .2 else ('start' if math.cos(a) > 0 else 'end')
        dy = 4 if abs(math.cos(a)) < .2 and math.sin(a) > 0 else (-2 if abs(math.cos(a)) < .2 else 4)
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5.5" fill="#3c4651"/>')
        out.append(f'<text x="{lx:.1f}" y="{ly + dy:.1f}" text-anchor="{anchor}" font-family="\'Barlow Condensed\',sans-serif" '
                   f'font-size="14" letter-spacing="1.6" fill="#4f535c">{s.upper()}</text>')
    # a short arc with an arrowhead, so the direction of travel is not ambiguous
    out.append(f'<path d="M {cx + 30} {cy - r + 2.5} A {r} {r} 0 0 1 {cx + 62} {cy - 56}" '
               f'fill="none" stroke="#3c4651" stroke-width="1.6"/>')
    out.append(f'<path d="M {cx + 58} {cy - 62} l 7 7 l -9 3 z" fill="#3c4651"/>')
    out.append('</svg>')
    return '\n'.join(out)


def viz_ramp():
    """FIN 7930: scaffolding withdrawn across the five replications.

    Deliberately unquantified -- no axis, no percentages. The course session
    marked this ramp as a qualitative scale, not a measurement, so drawing it
    with numbers on it would be inventing precision it does not have."""
    labels = ['Warm-up', '1', '2', '3', '4']
    share  = [.06, .18, .45, .72, 1.0]
    x0, base, top, bw, gap = 46, 236, 54, 52, 18
    out = ['<svg viewBox="0 0 400 300" role="img" aria-label="Five replication exercises, with the '
           'share a student writes themselves rising from almost none in the warm-up to all of it by the fourth">']
    tops = []
    for i, (lb, sh) in enumerate(zip(labels, share)):
        x = x0 + i * (bw + gap)
        h = (base - top) * sh
        tops.append((x + bw / 2, base - h))
        out.append(f'<rect x="{x}" y="{top}" width="{bw}" height="{base - top}" fill="#e7e6e2"/>')
        out.append(f'<rect x="{x}" y="{base - h:.1f}" width="{bw}" height="{h:.1f}" fill="#3c4651" '
                   f'fill-opacity="{.45 + .55 * sh:.2f}"/>')
        out.append(f'<text x="{x + bw / 2}" y="{base + 20}" text-anchor="middle" '
                   f'font-family="\'Barlow Condensed\',sans-serif" font-size="14" letter-spacing="1.4" '
                   f'fill="#4f535c">{lb.upper()}</text>')
    out.append('<polyline points="' + ' '.join(f'{x:.1f},{y:.1f}' for x, y in tops)
               + '" fill="none" stroke="#3c4651" stroke-width="1.4" stroke-dasharray="4 4" stroke-opacity=".55"/>')
    out.append(f'<line x1="{x0}" y1="{base}" x2="{x0 + 5 * bw + 4 * gap}" y2="{base}" stroke="#cbc8c1" stroke-width="1"/>')
    out.append('<text x="46" y="40" font-family="\'Barlow Condensed\',sans-serif" font-size="14" '
               'letter-spacing="1.6" fill="#666a73">WRITTEN BY THE STUDENT</text>')
    out.append('</svg>')
    return '\n'.join(out)


VIZ = {'loop': (viz_loop, 'The loop every module runs on'),
       'ramp': (viz_ramp, 'Scaffolding withdrawn, exercise by exercise')}

courses_html = ''
if (SRC / 'courses.yml').exists():
    cards = []
    for c in yaml.safe_load((SRC / 'courses.yml').read_text()) or []:
        figs = ''.join(f'<div class="fig"><b>{esc(str(f["n"]))}</b><span>{esc(f["label"])}</span></div>'
                       for f in c.get('figures', []))
        link = ''
        if c.get('link'):
            link = (f'<p style="margin:1rem 0 0"><a href="{esc(c["link"]["url"])}" target="_blank" '
                    f'rel="noopener" style="color:var(--accent);border-bottom:1px solid rgba(60,70,81,.3);'
                    f'text-decoration:none">{esc(c["link"]["label"])}</a></p>')
        fn, cap = VIZ.get(c.get('viz'), (lambda: '', ''))
        cards.append(
            f'<div class="course">\n  <div class="txt">\n'
            f'    <div class="num">{esc(c["number"])}</div>\n'
            f'    <h3>{esc(c["title"])}</h3>\n'
            f'    <div class="level">{esc(c["level"])}</div>\n'
            f'    <p>{esc(c["description"].strip())}</p>\n'
            f'    <p style="color:var(--faint);font-size:13.5px;margin:0">{esc(c["term"])}</p>\n'
            f'    {link}\n'
            f'    <div class="figs">{figs}</div>\n'
            f'  </div>\n'
            f'  <div class="viz">{fn()}<div class="cap">{esc(cap)}</div></div>\n'
            f'</div>')
    courses_html = '\n'.join(cards)

t = (TPL / 'teaching.html').read_text()
t = (t.replace('__FONTS__', FONTS)
      .replace('__LEDE__', 'Two courses at the University of South Florida, one at each end of the '
                           'training: undergraduates meeting real corporate filings for the first time, '
                           'and doctoral students learning to rebuild published results from the raw '
                           'databases and then push past them.')
      .replace('__COURSES__', courses_html)
      .replace('__TEACHING__', teach_html)
      .replace('__PLACEHOLDERS__', (TPL / 'placeholders.js').read_text()))
t = t.replace('__CREDF__', (', ' + ', '.join(esc(str(c)) for c in site['credentials'])) if site.get('credentials') else '')
(OUT / 'teaching.html').write_text(t)

stats_home = ''
if stats_html:
    hm = [t for t in tiles if 'h-index' not in t]
    stats_home = '<div class="stats">' + ''.join(hm) + (f'<span class="asof">as of {d.strftime("%b %Y")}</span>' if d else '') + '</div>'

roles = '<div class="roles">' + ''.join(
    f'<div class="role"><b>{esc(x["title"])}</b><span>'
    + '<br>'.join(esc(l) for l in x['org'].strip().split('\n')) + '</span></div>'
    for x in site['roles']) + '</div>'
links = ''.join(f'<a href="{esc(l["url"])}">{esc(l["label"])}</a>' for l in site['links'])
cred = [esc(str(c)) for c in (site.get('credentials') or [])]
cred_html = f'<p class="cred">{" &middot; ".join(cred)}</p>' if cred else ''
study = markdown.Markdown().convert((SRC/'home.md').read_text()).replace('<p>','').replace('</p>','')

h = (TPL/'home.html').read_text()
h = (h.replace('__FONTS__', FONTS).replace('__PORTRAIT__', b64('portrait.jpg'))
      .replace('__ROLES__', roles).replace('__CRED__', cred_html).replace('__STUDY__', study).replace('__LINKS__', links))
(OUT/'home.html').write_text(h)

nconf = 0
if confs.get('events'):
    c = (TPL/'slides.html').read_text()
    c = (c.replace('__FONTS__', FONTS)
          .replace('__EVENTS__', conferences(confs))
          .replace('__CREDF__', (', ' + ', '.join(esc(str(x)) for x in site['credentials'])) if site.get('credentials') else ''))
    (OUT/'slides.html').write_text(c)
    # the page lived at conferences.html for a few hours; keep that URL working
    (OUT/'conferences.html').write_text('<meta http-equiv="refresh" content="0;url=slides.html">')
    nconf = sum(len(e.get('appearances') or []) for e in confs['events'])

shutil.copytree(ASSETS, OUT/'assets', dirs_exist_ok=True)
if SLIDEDIR.is_dir():
    # slide decks stay real files, linked not embedded — multi-MB each, and the point is a fast download
    (OUT/'slides').mkdir(exist_ok=True)
    keep = set()
    for f in SLIDEDIR.iterdir():
        if f.is_file() and not f.name.startswith('.'):
            shutil.copy(f, OUT/'slides'/f.name); keep.add(f.name)
    for f in (OUT/'slides').iterdir():       # drop decks no longer in assets/slides (e.g. replaced by PDFs)
        if f.is_file() and f.name not in keep: f.unlink()
    shutil.rmtree(OUT/'assets'/'slides', ignore_errors=True)   # no duplicate copy under docs/assets/
cv = ASSETS/'cv.pdf'
if cv.exists():
    shutil.copy(cv, OUT/'cv.pdf')   # keep assets/cv.pdf current; the "cv.pdf" link serves from docs/
    shutil.os.remove(OUT/'assets'/'cv.pdf')  # avoid a duplicate copy under docs/assets/
ico = ASSETS/'favicon.ico'
if ico.exists(): shutil.copy(ico, OUT/'favicon.ico')   # browsers request /favicon.ico by default
(OUT/'index.html').write_text('<meta http-equiv="refresh" content="0;url=home.html">')
(OUT/'.nojekyll').touch()          # stop GitHub Pages running Jekyll over the output
dom = site.get('domain')
if dom: (OUT/'CNAME').write_text(dom + '\n')   # set `domain:` in site.yml when you're ready

import build_trends   # docs/trends.html, the conference-trends page (see build_trends.py)
ntrend = build_trends.build(FONTS, (', ' + ', '.join(esc(str(x)) for x in site['credentials'])) if site.get('credentials') else '')
print(f"built  conference trends from {ntrend} datasets")
print(f"built  {len(papers)} publications  {len(working)} working  "
      f"{nconf} conference appearances  ->  docs/")
for f in sorted(OUT.glob('*.html')):
    print(f"       {f.name:16} {f.stat().st_size//1024:>4} KB")
