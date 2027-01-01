"""Compare every released dashboard value with verified portfolio exports."""
import csv
import hashlib
import json
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

root = Path(__file__).resolve().parents[1]
source = Path(sys.argv[1])
kit = root / 'powerbi'


def check(ok, label):
    if not ok:
        raise ValueError(label)


def read_json(path):
    return json.loads(path.read_text(), parse_float=Decimal)


def records(path):
    with path.open(newline='', encoding='utf-8') as stream:
        return list(csv.DictReader(stream))


def cell(v):
    if v is None or v == '':
        return None
    try:
        return Decimal(str(v))
    except InvalidOperation:
        return v


def rows(table):
    return Counter(tuple(sorted((k, cell(v)) for k, v in r.items())) for r in table)


manifest = read_json(source / 'analysis_execution_manifest.json')
check(manifest['status'] == 'PASS_PENDING_MILESTONE_REVIEW', 'analysis gate')
for path, digest in manifest['outputs_sha256'].items():
    check(hashlib.sha256((source / path).read_bytes()).hexdigest() == digest, path)
data = read_json(kit / 'dashboard_data.json')
html = (root / 'dashboard/index.html').read_text()
embedded = html.split('<script id="data" type="application/json">')[1].split('</script>')[0]
check(json.loads(embedded, parse_float=Decimal) == data, 'embedded values')
gap = read_json(source / 'recorded_gap_summary.json')
check(gap == data.pop('gap') == read_json(kit / 'recorded_gap_summary.json'), 'gaps')
data['gap_thresholds'] = [dict(t, recorded_port_key=p['recorded_port_key'],
                               coverage_pct=p['coverage_pct'])
                          for p in gap['ports'] for t in p['thresholds']]
expected = {'annual': 'annual_site', 'monthly': 'monthly_site', 'fees': 'annual_fees',
            'hourly': 'hourly_2019', 'daily': 'daily_2019', 'weekday': 'weekday_2019'}
check(set(data) == set(expected) | {'quality', 'gap_thresholds'}, 'unexpected tables')
for name, values in data.items():
    release = records(kit / (name + '.csv'))
    check(rows(release) == rows(values), name + ' CSV vs dashboard')
    if name in expected:
        check(rows(release) == rows(records(source / (expected[name]+'.csv'))), name)
    if name == 'quality':
        baseline = records(root / 'evidence/pa04/metric_exclusion_counts.csv')
        check(rows(release) == rows([{k: r[k] for k in release[0]} for r in baseline]), name)
    print(name, len(release), 'PASS')
