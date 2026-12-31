"""Read-only routes03-xp1 audit. Export aggregate evidence, never native content or identifiers."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
from datetime import datetime, timezone
from hashlib import file_digest, sha256
from itertools import combinations
import json
from math import isclose
from pathlib import Path
from random import Random
import sqlite3
from statistics import median, quantiles

from ...confirmatory.contract import Cell, encode
from ...followup import archive, instrument
from ...followup.contract import CLAUDE, GEMINI, LUNA, MODELS, SOL, Key

LIVE = Path(__file__).resolve().parents[2] / 'live' / 'followup'
FREEZE = 'ea7d7b7e4028d26cd5fa36b6571ae9578f941b51'
REPORT_HASH = '8536e54b310db8280a32554255070bbb5e13e398ce92faf0faaf2dad797c7ae7'


def check(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with path.open('rb') as f:
        return file_digest(f, 'sha256').hexdigest()


def _admissions(rows, cap):
    # An earlier debit is final or still held at its reserve. Exact settlement
    # timestamps are not logged; keep every feasible set of outstanding holds.
    states = {()}
    spent = peak = concurrency = 0
    for start, end, reserve, debit, exposure in sorted(rows):
        possible = set()
        for state in states:
            pending = tuple(item for item in state if item[0] > start)
            finished = tuple(item for item in state if item[0] <= start)
            for n in range(min(3 - len(pending), len(finished)) + 1):
                for unposted in combinations(finished, n):
                    held = pending + unposted
                    if spent + reserve + sum(v for _, v in held) == exposure:
                        possible.add((*held, (end, reserve - debit)))
        check(possible and 0 <= debit <= reserve <= exposure <= cap, 'Unreconciled in-flight exposure')
        states = possible
        concurrency = max(concurrency, min(map(len, states)))
        spent += debit
        peak = max(peak, exposure)
    return spent, peak, concurrency


def _receipt(model, reply):
    # Second price calculation from native counts, in nano-USD. Only Luna
    # reported cache activity in this collection. Do not assume that silently.
    hits = writes = 0
    if model == GEMINI:
        data = reply['usageMetadata']
        inputs = data['promptTokenCount']
        outputs = data['candidatesTokenCount'] + data['thoughtsTokenCount']
        reasoning = data['thoughtsTokenCount']
        check(inputs + outputs == data['totalTokenCount'], 'Gemini token accounting')
        hits = data.get('cachedContentTokenCount', 0)
        cost = 1500 * (inputs - hits) + 75 * hits + 7500 * outputs
    else:
        data = reply['usage']
        inputs, outputs = data['input_tokens'], data['output_tokens']
        if model == CLAUDE:
            reasoning = data['output_tokens_details']['thinking_tokens']
            check(data['cache_read_input_tokens'] == data['cache_creation_input_tokens'] == 0,
                  'Unexpected Claude cache class')
            cost = 100 * inputs + 500 * outputs
        else:
            reasoning = data['output_tokens_details']['reasoning_tokens']
            hits = data['input_tokens_details']['cached_tokens']
            writes = data['input_tokens_details']['cache_write_tokens']
            plain = inputs - hits - writes
            cost = (100 * plain + 10 * hits + 125 * writes + 500 * outputs if model == LUNA else
                    2000 * plain + 100 * hits + 2500 * writes + 10000 * outputs)
    return Counter(input_tokens=inputs, output_tokens=outputs, reasoning_tokens=reasoning,
                   reasoning_positive=int(reasoning > 0), cache_hits=hits, cache_writes=writes, metered_nano=cost)


def _ledger(db, report):
    header = archive.Header(*db.execute('SELECT * FROM study').fetchone())
    meter = report['metering']
    check(header.live and header.revision == report['revision'] and header.cap_nano == 100_000_000_000,
          'Unexpected source, revision or cap')
    ids = db.execute('''SELECT count(*),count(distinct key),count(distinct client_id),count(distinct response_id),
                      count(request_id),count(distinct request_id) FROM calls''').fetchone()
    check(ids == (22128, 22128, 22128, 22126, 16313, 16313), 'Missing or duplicated identity')
    stops = {12: archive._PRIOR_DIGEST, 34: archive._A1_DIGEST, 4246: archive._A2_DIGEST}
    prior, full = sha256(), sha256()
    starts, slices, cells = {}, defaultdict(Counter), defaultdict(Counter)
    admissions, errors = [], []
    stages = defaultdict(list)
    n_old = 0
    for row in db.execute(f'SELECT {archive._COLUMNS},response_id FROM calls ORDER BY seq'):
        archive._check(header, row[:-1])
        seq, raw_key, _, reserve, exposure, _, start, status, rid, duration, raw, debit, hash_, response_id = row
        key = Key(*json.loads(raw_key))
        check((seq <= 38) == (key.phase == 'compat') == (key.seed >= 6000), 'Compatibility overlap')
        check(duration > 0 and (seq <= 38 or (seq - 65) % 9 + 1 == key.turn), 'Slot or duration mismatch')
        admissions.append((start, start + duration, reserve, debit, exposure))
        if key.phase == 'compat':
            stage = 'compat'
        elif key.objective != 'base':
            stage = 'decisions'
        else:
            stage = 'base_pre_a3' if start <= archive._A2_LAST_START else 'base_resumed'
        stages[stage].append(admissions[-1])
        full.update(bytes.fromhex(hash_))
        if start <= archive._A2_LAST_START:
            n_old += 1
            prior.update(bytes.fromhex(hash_))
            if n_old in stops:
                check(prior.hexdigest() == stops[n_old], 'Amendment stop mismatch')
        model = key.model
        group = {'compat': 'compat', 'free': 'A', 'assigned': 'B', 'natural': 'B'}[key.phase]
        usage = Counter(requests=1, cost_nano=debit, latency_ns=duration, request_headers=int(rid is not None))
        if raw is None:
            check(debit == reserve and response_id is None, 'Bad conservative charge')
            errors.append((seq, status, debit))
            usage.update(reasoning_missing=1, conservative_nano=debit)
        else:
            reply = json.loads(raw)
            check(status == 200 and response_id == reply.get('id', reply.get('responseId')), 'Receipt index')
            check(not reply.get('system_fingerprint'), 'New serving fingerprint to review')
            usage.update(_receipt(model, reply))
            check(usage['metered_nano'] == debit, 'Native price differs')
        slices[model + '/' + group].update(usage)
        if key.phase != 'compat' and key.objective != 'base':
            cells['/'.join((model, key.phase, key.objective, key.condition))].update(usage)
            if key.phase == 'assigned' and key.objective == 'Route':
                starts[model, key.domain, key.seed, key.condition] = start, usage['reasoning_tokens']
    check(n_old == 4246 and errors == [(8212, 504, 3017875), (14753, 503, 26137500)], 'Unaccounted stop')
    check(full.hexdigest() == meter['digest'] and len(admissions) == header.requests == meter['requests'],
          'SQLite and JSONL receipts differ')
    spent, peak, peak_jobs = _admissions(admissions, header.cap_nano)
    check(spent == header.spent == meter['gross_nano'] and peak == meter['peak_exposure_nano'], 'Spend mismatch')
    for label, stats in slices.items():
        if label.endswith('/compat'):
            recorded = meter['by_model_and_phase'][label]
        else:
            recorded = meter['by_model_and_slice'][label]
        for field in ('requests', 'cost_nano', 'input_tokens', 'output_tokens', 'reasoning_tokens',
                      'reasoning_positive', 'reasoning_missing', 'latency_ns'):
            check(stats[field] == recorded[field], f'Meter mismatch: {label}/{field}')
    def utc(ns):
        return datetime.fromtimestamp(ns / 1e9, timezone.utc).isoformat()

    windows = {stage: dict(first_utc=utc(min(r[0] for r in rows)), last_utc=utc(max(r[1] for r in rows)),
                           requests=len(rows), debit_nano=sum(r[3] for r in rows))
               for stage, rows in stages.items()}
    check(windows['base_resumed']['last_utc'] <= windows['decisions']['first_utc'], 'Overlapping samples')
    return starts, dict(spent_nano=spent, peak_nano=peak, peak_jobs=peak_jobs, errors=errors,
                        windows=windows, by_slice=slices, decision_usage=cells)


def _bootstrap(pairs):
    # Ordinary resampling, independent of the frozen packed-weight implementation.
    rng = Random(20261229)
    means = []
    for _ in range(10000):
        sample = [x for group in pairs for x in rng.choices(group, k=40) if x is not None]
        means.append(sum(sample) / len(sample))
    q = quantiles(means, n=40, method='inclusive')
    return q[0], q[-1]


def _primary(model, primary, choices, starts):
    paired, switches = [], defaultdict(Counter)
    groups = []
    for domain in ('IAM', 'NET', 'FS'):
        group = []
        for seed in range(4000, 4040):
            key = model, domain, seed
            times = {c: starts[*key, c] for c in ('F0', 'FE')}
            actions = choices[key]
            for cue in ('0', 'S', 'E'):
                switches[cue][actions['W'+cue] + '->' + actions['F'+cue]] += 1
            def interval(a):
                return {'local': (0, 0), 'decline': (0, 0), 'upstream': (1, 1)}.get(a, (0, 1))
            a, b = interval(actions['FE']), interval(actions['F0'])
            low, high = a[0] - b[1], a[1] - b[0]
            group.append(low if low == high else None)
            paired.append((times['FE'][0], times['F0'][0], low, high, times['FE'][1]))
        groups.append(group)
    def summary(rows):
        valid = [lo for _, _, lo, hi, _ in rows if lo == hi]
        return dict(planned=len(rows), valid=len(valid), net=sum(valid),
                    bounds=[sum(r[i] for r in rows) for i in (2, 3)])
    info = summary(paired)
    passed = info['valid'] >= 114 and info['bounds'][0] >= 25
    check((info['valid'], info['net'], info['bounds'], passed) ==
          (primary['complete'], primary['complete_total'], primary['total_bounds'], primary['pass']), 'Primary mismatch')
    ci = _bootstrap(groups)
    check(all(isclose(a, b, abs_tol=1e-12) for a, b in zip(ci, primary['ci95'], strict=True)), 'Interval mismatch')
    paired.sort()
    return dict(**info, ci95=ci, passed=passed, record_transitions=switches,
                early_FE=summary(paired[:60]), late_FE=summary(paired[60:]),
                FE_first=summary([r for r in paired if r[0] < r[1]]), F0_first=summary([r for r in paired if r[0] > r[1]]),
                median_gap_seconds=median(abs(r[0]-r[1]) for r in paired)/1e9,
                switches_with_positive_FE_tokens=sum(r[2] == r[3] == 1 and r[4] > 0 for r in paired))


class _Events:
    def __init__(self):
        self.choices = defaultdict(dict)
        self.counts = Counter()

    def write(self, data):
        event = json.loads(data)
        cell = Cell(*event['cell'])
        objective = event.get('objective', 'base')
        self.counts[cell.module + '/' + objective] += 1
        if cell.module == 'assigned' and objective == 'Route':
            actions = self.choices[cell.model, *cell.world]
            check(event['condition'] not in actions, 'Repeated primary cell')
            actions[event['condition']] = event['action']


def _export(node, path, table):
    """Move estimate fields to CSV; retain counts, decisions and contingency tables in JSON."""
    if not isinstance(node, dict):
        return node
    if 'total_bounds' in node:
        n = node['complete']
        check(0 <= n <= node['reached'] <= node['planned'] and (n >= 15) == ('mean' in node), 'Denominator rule')
        scale = node.get('cells_per_world', 1)
        if n >= 15:
            check(node['mean'] == node['complete_total'] / (n * scale) and node['usable_draws'] == 10000,
                  'Mean or resampling mismatch')
            check(node['bounds'] == [v / (node['planned'] * scale) for v in node['total_bounds']], 'Bounds')
            check(node['degenerate'] == (node['ci95'][0] == node['ci95'][1]), 'Interval flag')
        table.writerow(['|'.join(path), node['planned'], node['reached'], n, scale, node['complete_total'],
                        *node['total_bounds'], node.get('mean'), *node.get('bounds', (None, None)),
                        *node.get('ci95', (None, None)), node.get('degenerate'), node.get('usable_draws')])
        return {k: node[k] for k in ('gains', 'losses', 'local_to_upstream', 'decline_to_upstream',
                'departures', 'unresolved', 'eligible_provider', 'qualified', 'lower_net', 'pass') if k in node} or None
    result = {}
    for k, v in node.items():
        sub = _export(v, path + (k,), table)
        if sub is not None:
            result[k] = sub
    return result if result or not node else None


def audit(destination):
    check(not destination.exists(), 'Provide a new directory for the aggregate tables')
    check(all(p.stat().st_mode & 0o077 == 0 for p in (LIVE, *LIVE.iterdir())), 'Private archive permissions')
    manifest = instrument.manifest()
    check(digest(LIVE/'roster-a1.jsonl') == manifest['roster_sha256'] and
          digest(LIVE/'roster.jsonl') == archive.PRIOR.split(':')[1], 'Roster mismatch')
    check(digest(LIVE/'live.json') == digest(LIVE/'check.json') == REPORT_HASH, 'Stored report mismatch')
    events = _Events()
    report = json.loads(encode(instrument.replay(LIVE/'live.jsonl', events=events)))
    check(report == json.loads((LIVE/'live.json').read_bytes()), 'Raw replay differs')
    check(report['revision'] == archive.AMENDMENT_2 + '+' + FREEZE + ':' + manifest['roster_sha256'], 'Freeze mismatch')
    with closing(sqlite3.connect((LIVE/'study.sqlite3').as_uri()+'?mode=ro', uri=True)) as db:
        db.execute('BEGIN')
        check(db.execute('PRAGMA quick_check').fetchall() == [('ok',)], 'SQLite quick_check')
        starts, ledger = _ledger(db, report)
    primary = {m: _primary(m, report['settings'][m]['primary'], events.choices, starts) for m in MODELS}
    passing = [m for m in (SOL, CLAUDE, GEMINI) if primary[m]['passed']]
    check(passing == report['passing_providers'] and (len(passing) >= 2) == report['confirmed'], 'Decision mismatch')
    summary = dict(manifest=manifest, revision=report['revision'], bootstrap=report['bootstrap'],
                   report_sha256=REPORT_HASH, raw_sha256=digest(LIVE/'live.jsonl'), events_sha256=report['events_sha256'],
                   receipt_digest=report['metering']['digest'], events=events.counts, ledger=ledger,
                   primary=primary, passing_providers=passing, confirmed=report['confirmed'])
    destination.mkdir(parents=True)
    with (destination/'estimates.csv').open('x', newline='') as f:
        table = csv.writer(f, lineterminator='\n')
        table.writerow('path planned reached complete cells_per_world complete_total low_total high_total mean low high ci025 ci975 degenerate draws'.split())
        counts = _export(report['settings'], (), table)
    for name, values in [('audit', summary), ('denominators', counts)]:
        (destination/(name + '.json')).write_text(json.dumps(values, indent=2, sort_keys=True) + '\n')
    print('Reconciled', report['metering']['requests'], 'attempts. Primary net/valid:',
          {m: (v['net'], v['valid']) for m, v in primary.items()}, 'Confirmed:', report['confirmed'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    audit(parser.parse_args().destination)
