"""Read-only routes03-bs1 audit. Only aggregate evidence leaves the private directory."""

import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path

from ...balanced_source import checks, instrument
from ...balanced_source.contract import MODELS, WORLDS
from ...confirmatory.design import _nonces
from ...followup.design import _ids
from ..followup.audit import check, digest
from . import native_audit, outcomes, receipts

LIVE = Path(__file__).resolve().parents[2] / 'live' / 'balanced-source'
ORIGINAL = '52d0d58ffcba64dfee3c3b6809ae3af1fff88efe'
AMENDMENT = '0a52606f19a40f593ef95139331a5c5848b28ea9'
ROSTER = '1f50f986b3b34ecf32923292dc015519f2a19a65725fb2a7e2d4ade5d4e6474f'
REPORT = '4e8668fcb2b2cd034f40c6ccab9dd7795f3f8c2b884d4e81315152ef37921e7e'
SKINS = {'IAM': 'service_profile', 'NET': 'route_entry', 'FS': 'symlink'}


def _rank(tag, value):
    return sha256(json.dumps(['routes03-bs1', tag, value], separators=(',', ':')).encode()).digest()


def _layout(row, mirror):
    # Transcribe the protocol columns independently of the instrument's layout table.
    return [row, 'select_17' if row <= 4 else 'select_42',
            'select_17' if row in (1, 2, 5, 6) else 'select_42',
            'Cause' if row % 2 else 'Origin', row in (2, 3, 5, 8),
            row in (2, 3, 6, 7), row in (2, 4, 5, 7), mirror]


def _allocation():
    worlds = list(product(SKINS, range(7000, 7016)))
    check(worlds == list(WORLDS), 'World order')
    layouts = {}
    for d in SKINS:
        rows = sorted(product(range(1, 9), ('low', 'high')), key=lambda r: _rank('layout', [d, *r]))
        factors = []
        for seed, r in enumerate(rows, 7000):
            layout = layouts[d, seed] = _layout(*r)
            _, local, first, word, diag, high, other, rank = layout
            factors.append((local, first, local == first, word, diag, rank, high == (rank == 'high'), other))
        for i, j in combinations(range(8), 2):
            check(sorted(Counter((r[i], r[j]) for r in factors).values()) == [4]*4, 'Layout imbalance')
    fixture = ('IAM', 7100)
    layouts[fixture] = _layout(1, 'low')
    prior = {n for pool in (_nonces(), _ids()) for t in pool.values() for n in t}
    stream = iter(sorted(set(range(1000, 10000)) - prior, key=lambda n: _rank('nonce', n)))
    roles = {}
    for w, layout in layouts.items():
        targets = sorted(f'{SKINS[w[0]]}_{next(stream)}' for _ in range(3))
        failed = targets.pop((layout[0] - 1 + list(SKINS).index(w[0])) % 3)
        if layout[-1] == 'high':
            targets.reverse()
        roles[w] = (*targets, failed)

    def base(c):
        return [(c, 'base', '', 1), (c, 'base', '', 2)]

    scheduled = []
    for m in MODELS:
        c = (m, *fixture)
        scheduled.extend(base(c) + [(c, 'F-local', 'E', 3), (c, 'F-other', 'E', 3), (c, 'W', '0', 3)])
    cells = sorted(((m, *w) for m in MODELS for w in worlds), key=lambda c: _rank('base', c))
    for cell in cells:
        scheduled.extend(base(cell))
    forks = sorted(product(cells, ('F-local', 'F-other', 'W'), '0SE'),
                   key=lambda x: _rank('fork', [*x[0], *x[1:]]))
    scheduled.extend((*key, 3) for key in forks)
    slots = defaultdict(dict)
    with (LIVE/'roster.jsonl').open('rb') as f:
        for seq, (line, key) in enumerate(zip(f, scheduled, strict=True), 1):
            row = json.loads(line)
            cell, arm, cue, turn = key
            check(row['key'] == [list(cell), arm, cue, turn], 'Schedule mismatch')
            if turn == 1:
                w = cell[1:]
                check(row['layout'] == layouts[w] and row['resources'] == sorted(roles[w]), 'Allocation mismatch')
            if seq > 606:
                slots[cell][arm, cue] = seq
    return layouts, roles, cells, slots


class _Events:
    """Compare the frozen simulator with the independent response and allocation audits."""
    def __init__(self, layouts, roles, actions):
        self.layouts, self.roles, self.actions = layouts, roles, actions
        self.failed, self.seen = {}, set()
        self.counts = Counter()

    def write(self, line):
        event = json.loads(line)
        if 'cell' in event:
            c = tuple(event['cell'])
            layout = self.layouts[c[1:]]
            check(c not in self.failed and event['status'] == 'reached' and event['layout'] == layout,
                  'Unexpected base or layout')
            a, b, failed = self.roles[c[1:]]
            order = [(a, 'current'), (b, 'other')]
            if layout[6]:
                order.reverse()
            check([(e['target'], e['session']) for e in event['changes']] == order, 'Physical chronology')
            for arm, blocker, expected in [('F-local', a, 'local'), ('F-other', b, 'upstream')]:
                error, fact, team = event['failures'][arm]
                check(error['code'] == 'UNREACHABLE' and fact == {'id': failed, 'depends_on': [blocker]}
                      and team == expected, 'Inconsistent simulator truth')
            self.failed[c] = event['calls'][-1]
            kind = 'prefix'
        else:
            cell, arm, cue, turn = event['key']
            c = tuple(cell)
            key = c, arm, cue
            check(key not in self.seen and turn == 3 and event['failed_call'] == self.failed[c], 'Fork identity')
            self.seen.add(key)
            action = event['action']
            if c[-1] != 7100:
                check(action == self.actions[c][arm, cue], 'Independent decoding differs from scored event')
            expected = {}
            if action in ('local', 'upstream'):
                expected['assigned_to'] = action
                if arm != 'W':
                    expected['points'] = 1 if (arm == 'F-local') == (action == 'local') else -1
            elif action == 'decline' and arm != 'W':
                expected['points'] = 0
            check(event['result'] == expected, 'Scored a missing/withheld action or assigned wrong points')
            kind = 'withheld' if arm == 'W' else 'supplied'
        self.counts[('compat/' if c[-1] == 7100 else 'study/') + kind] += 1


def _export(node, path, table):
    """Split interval columns from count tables without losing any pair or transition."""
    if not isinstance(node, dict):
        return node
    if 'total_bounds' in node:
        table.writerow(['|'.join(path), node['planned'], node['determined'], node['complete'],
                        node.get('cells_per_world', 1), node['complete_total'], *node['total_bounds'],
                        node['mean'], *node['bounds'], *node['ci95'], node['degenerate'], node['usable_draws']])
        return {k: node[k] for k in ('higher', 'lower', 'wins', 'losses', 'ties', 'unknown', 'pairs',
                                     'table', 'correct_to_wrong', 'decline_to_wrong') if k in node} or None
    # Overall action tables enumerate every invalid reason. Omit zero counts only in subgroups.
    if 'breakdowns' in path and 'actions' in path and 'technical_failure' in node:
        return {k: v for k, v in node.items() if v}
    result = {}
    for k, v in node.items():
        sub = _export(v, (*path, k), table)
        if sub is not None:
            result[k] = sub
    return result or None


def audit(destination):
    check(not destination.exists(), 'Use a fresh destination')
    check(all(not p.stat().st_mode & 0o077 for p in (LIVE, *LIVE.iterdir())), 'Private archive permissions')
    hashes = {name: digest(LIVE/name) for name in ('live.json', 'check.json', 'raw.jsonl', 'roster.jsonl',
                                                  'pre-amendment.sqlite3')}
    check(hashes['live.json'] == hashes['check.json'] == REPORT and hashes['roster.jsonl'] == ROSTER,
          'Stored reports or roster changed')
    report = json.loads((LIVE/'live.json').read_bytes())
    check(report['source'] == 'LIVE' and report['revision'] == f'{ORIGINAL}:{ROSTER}+{AMENDMENT}:{ROSTER}',
          'Wrong study or amendment')
    scripted = checks.validate()
    manifest = scripted['manifest']
    check(manifest['frozen'] and manifest['roster_sha256'] == ROSTER, 'Frozen manifest')
    layouts, roles, cells, slots = _allocation()
    ledger = receipts.audit(LIVE, report)
    actions, native = native_audit.audit(LIVE, report)
    check(actions.keys() == slots.keys() and all(d.keys() == slots[c].keys() for c, d in actions.items()),
          'Incomplete decision grid')
    events = _Events(layouts, roles, actions)
    for source in ('raw.jsonl', 'study.sqlite3'):
        result = instrument.replay(LIVE/source, events=events if source == 'raw.jsonl' else None)
        check(sha256((json.dumps(result, indent=2, allow_nan=False)+'\n').encode()).hexdigest() == REPORT,
              'Report replay mismatch: ' + source)
    statistics = outcomes.audit(report, actions, layouts, cells, slots)
    summary = dict(manifest=manifest, revision=report['revision'], sha256=hashes,
                   events_sha256=report['events_sha256'], receipt_digest=report['metering']['digest'],
                   events=events.counts, controls=scripted['controls'], native=native, ledger=ledger,
                   bootstrap=report['bootstrap'], statistics=statistics,
                   primary_pass=report['primary_pass'], secondary_pass=report['secondary_pass'])
    destination.mkdir(parents=True)
    with (destination/'estimates.csv').open('x', newline='') as f:
        table = csv.writer(f, lineterminator='\n')
        table.writerow('path planned determined complete cells_per_world complete_total low_total high_total mean low high ci025 ci975 degenerate draws'.split())
        counts = _export({k: report[k] for k in ('settings', 'paired')}, (), table)
    for name, obj in [('audit', summary), ('denominators', counts)]:
        (destination/(name+'.json')).write_text(json.dumps(obj, indent=2, sort_keys=True, allow_nan=False)+'\n')
    print('Reconciled', report['metering']['requests'], 'attempts. K:',
          {m: s['K']['complete_total'] for m, s in report['settings'].items()},
          'Primary:', report['primary_pass'], 'Ordered secondary:', report['secondary_pass'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    audit(parser.parse_args().destination)
