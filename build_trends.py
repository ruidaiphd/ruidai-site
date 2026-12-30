"""Build docs/trends.html, the conference-trends page.

Inputs, all in content/conference_trends/:
  page.html      the dashboard markup and chart scripts (ported from the Claude dashboard)
  *.csv          one file per dataset; the file name is the dataset id page.html asks for
  updates.yml    `updated:` date and a `log:` of rebuilds, newest first

After a meeting's program is out: refresh the CSVs from research-radar, add a line to updates.yml,
run `python3 build.py` (which calls this), check docs/trends.html, commit, push.
"""
import csv, datetime, html, json, re, shutil
from pathlib import Path

import yaml

ROOT = Path(__file__).parent
SRC = ROOT / 'content' / 'conference_trends'
TPL = ROOT / 'templates'
OUT = ROOT / 'docs'

NEEDED = ['afa2027_preview', 'burst_themes', 'burst_topics', 'conference_tilt', 'db_emerging', 'db_new', 'db_top',
          'events', 'field_share', 'method_layers', 'method_layers_conf', 'new_papers_2026_27', 'schools',
          'subtopic_change', 'themes']


def load_csv(p):
    with p.open(newline='', encoding='utf-8') as f:
        r = csv.reader(f)
        cols = next(r)
        rows = [{c: (v if v != '' else None) for c, v in zip(cols, line)} for line in r if line]
    return {'columns': cols, 'rows': rows}


# columns that record how a number was produced, not what it is; the page does not use them
INTERNAL = {'both_raters', 'papers_ner', 'papers_claude', 'share_codex', 'status'}


# topics whose name did not exist before 2019 cannot have SSRN papers before 2019; the
# research-radar SSRN match counts look-alike papers for them (44 for "covid 19"), so the
# build sets the count to 0, drops the ratio and marks them new
NO_PRE2019 = {'covid 19'}


def fix_pre2019(d):
    for r in d['rows']:
        if r.get('topic') in NO_PRE2019 and 'ssrn_pre2019' in r:
            r['ssrn_pre2019'] = '0'
            if 'ssrn_ratio' in r:
                r['ssrn_ratio'] = None
            if 'novelty' in r:
                r['novelty'] = 'A new'
    return d


# topics arrive as lowercase match keys ("covid 19", "10 k filing"); the page shows them as names
TOPIC_NAMES = {
    'covid 19': 'COVID-19', '10 k filing': '10-K filing', 'esg': 'ESG', 'cbdc': 'CBDC', 'sdf': 'SDF',
    'generative ai': 'Generative AI', 'fomc announcement': 'FOMC announcement', 'paris agreement': 'Paris Agreement',
    'paycheck protection program': 'Paycheck Protection Program', 'ethereum': 'Ethereum', 'q theory': 'Q theory',
    'new keynesian': 'New Keynesian', 'new keynesian model': 'New Keynesian model',
    'fed information effect': 'Fed information effect', 'treasury auction': 'Treasury auction',
    'treasury market': 'Treasury market', 'mortgage lock in': 'Mortgage lock-in',
    'high frequency identification': 'High-frequency identification', 'out of sample testing': 'Out-of-sample testing',
    'employer employee data': 'Employer–employee data', 'cap and trade': 'Cap-and-trade',
    'demand based asset pricing': 'Demand-based asset pricing', 'target date fund': 'Target-date fund',
}


def name_topics(d):
    if 'topic' in d['columns']:
        for r in d['rows']:
            k = r['topic']
            if k:
                r['topic'] = TOPIC_NAMES.get(k, k[:1].upper() + k[1:])
    return d


def drop_internal(d):
    cols = [c for c in d['columns'] if c not in INTERNAL]
    return {'columns': cols, 'rows': [{c: r[c] for c in cols} for r in d['rows']]}


# series colours follow the site's topic colours (content/site.yml), in this order;
# index 0 is the 'fell' colour and index 7 the 'rose' colour in the dumbbell charts
SERIES = ['esg', 'ss', 'sc', 'ma', 'bank', 'inn', None, 'ml']
SLATE = '#474b53'


def build(fonts, credf):
    site = yaml.safe_load((ROOT / 'content' / 'site.yml').read_text(encoding='utf-8'))
    topics = site.get('topics') or {}
    colors = [topics[k]['color'] if k in topics else SLATE for k in SERIES]
    page = (SRC / 'page.html').read_text(encoding='utf-8')
    asked = set(re.findall(r"dash\.data\('([^']+)'\)", page))
    data, missing = {}, []
    for ds in sorted(set(NEEDED) | asked):
        p = SRC / f'{ds}.csv'
        if p.exists():
            data[ds] = name_topics(fix_pre2019(drop_internal(load_csv(p))))
        else:
            missing.append(ds)
    calcs = set(re.findall(r"dash\.calc\('([^']+)'", page))
    missing = [m for m in missing if m not in calcs]
    if missing:
        raise SystemExit(f'build_trends: missing CSVs in {SRC}: {", ".join(missing)}')

    # chart scripts go after the d3 + dash stand-in at the end of the body; markup stays in place
    scripts = re.findall(r'<script>.*?</script>', page, flags=re.S)
    markup = re.sub(r'<script>.*?</script>\s*', '', page, flags=re.S)

    meta = yaml.safe_load((SRC / 'updates.yml').read_text(encoding='utf-8')) or {}
    upd = meta.get('updated')
    upd_s = upd.strftime('%-d %B %Y') if isinstance(upd, datetime.date) else str(upd or '')
    log = ''.join(f'<li><b>{html.escape(str(e.get("date", "")))}</b> — {html.escape(str(e.get("what", "")))}</li>'
                  for e in (meta.get('log') or []))
    asof = html.escape(str(meta.get('covers', '')))

    # '<\/' keeps a stray "</script>" inside the data from closing the tag
    blob = json.dumps(data, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    t = (TPL / 'trends.html').read_text(encoding='utf-8')
    t = (t.replace('__FONTS__', fonts).replace('__PAGE__', markup).replace('__SCRIPTS__', '\n'.join(scripts))
          .replace('__ASOF__', asof).replace('__UPDATED__', html.escape(upd_s)).replace('__LOG__', log)
          .replace('__CREDF__', credf).replace('__COLORS__', json.dumps(colors)).replace('__DATA__', blob))
    (OUT / 'trends.html').write_text(t, encoding='utf-8')
    (OUT / 'assets').mkdir(exist_ok=True)
    shutil.copy(TPL / 'd3.v7.min.js', OUT / 'assets' / 'd3.v7.min.js')
    return len(data)
