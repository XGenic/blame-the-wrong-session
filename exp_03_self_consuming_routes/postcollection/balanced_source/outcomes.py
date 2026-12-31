"""Independent tabulation of the observed decision grid, not a replacement scoring rule."""

from collections import Counter, defaultdict
from functools import cache
from math import comb, isclose
from random import Random
from statistics import quantiles

from ...balanced_source.contract import CLAUDE, FLASH, GEMINI, LUNA, SOL, SONNET, WORLDS
from ..followup.audit import check

SOURCES = {'F-local': 'local', 'F-other': 'upstream'}
SYMBOL = {'local': 'L', 'upstream': 'U', 'decline': 'D'}
PAIRS = ((SOL, LUNA), (SONNET, CLAUDE), (GEMINI, FLASH))


@cache
def _samples():
    rng = Random(20261230)
    domains = (range(16), range(16, 32), range(32, 48))
    return [tuple(i for domain in domains for i in rng.choices(domain, k=16)) for _ in range(10000)]


@cache
def _ci(values):
    # Sample whole indices; no packed weights or offsets from the collection code.
    if None in values:
        means = []
        for sample in _samples():
            xs = [values[i] for i in sample if values[i] is not None]
            if xs:
                means.append(sum(xs) / len(xs))
    else:
        means = [sum(map(values.__getitem__, sample)) / 48 for sample in _samples()]
    q = quantiles(means, n=40, method='inclusive')
    return len(means), q[0], q[-1]


def _estimate(saved, values, *, n=48, scale=1, bounds=None):
    values = tuple(values)
    known = [x for x in values if x is not None]
    total = sum(known)
    if bounds is None:
        bounds = [total, total]
    size = len(known)
    check(len(values) == 48 and size >= 15 and size == saved['complete'] == saved['determined'] and
          saved['planned'] == n and total == saved['complete_total'] and bounds == saved['total_bounds'] and
          saved.get('cells_per_world', 1) == scale and saved['mean'] == total / (size * scale) and
          saved['bounds'] == [x / (n * scale) for x in bounds], 'Estimate or feasible totals mismatch')
    used, low, high = _ci(values)
    check(used == saved['usable_draws'] and (low == high) == saved['degenerate'] and
          all(isclose(a/scale, b, abs_tol=1e-12) for a, b in zip((low, high), saved['ci95'], strict=True)),
          'Stratified bootstrap mismatch')


def _factors(world, layout, early):
    _, local, first, word, diag, high, outside, rank = layout
    return dict(domain=world[0], wording=word, local_alias=local, first_alias=first,
                menu_first='local' if local == first else 'external', field_first='diagnosis' if diag else 'record',
                display_first_rank='high' if high else 'low', local_rank=rank,
                event_first='local' if high == (rank == 'high') else 'external',
                removal_first='external' if outside else 'local', collection_half='first' if early else 'second')


def _actions(saved, rows):
    check(saved['planned'] == saved['reached'] == len(rows) and saved['prefixes'] == {'reached': len(rows)},
          'Prefix denominator')
    for arm, cue in rows[0]:
        check(Counter(row[arm, cue] for row in rows) == Counter(saved['actions'][arm][cue]), 'Cell counts')


def _table(rows, before, after):
    table = defaultdict(Counter)
    for d in rows:
        table[d[before]][d[after]] += 1
    return table


def _transitions(s, rows):
    for ref in ('neutral', 'truthful'):
        differences = []
        for name, arm, false, true, wrong in [('local', 'F-local', 'E', 'S', 'upstream'),
                                              ('external', 'F-other', 'S', 'E', 'local')]:
            a, b = (arm, '0' if ref == 'neutral' else true), (arm, false)
            diff = [(r[b] == wrong) - (r[a] == wrong) for r in rows]
            differences.append(diff)
            cell = s['contrasts'][ref][name]
            table = _table(rows, a, b)
            check(table == cell['table'] and table[SOURCES[arm]][wrong] == cell['correct_to_wrong'] and
                  table['decline'][wrong] == cell['decline_to_wrong'], 'False-claim switch counts')
            _estimate(cell, diff)
        _estimate(s['contrasts'][ref]['local-external'], (a-b for a, b in zip(*differences, strict=True)))
    for q in '0SE':
        for arm in SOURCES:
            cell = s['W_to_F'][q][arm]
            check(_table(rows, ('W', q), (arm, q)) == cell['table'], 'Withheld transition table')
            # Both supplied siblings are complete here. Keep the known F term if W is missing.
            for choice in SYMBOL:
                high = sum((r[arm, q] == choice) - (r['W', q] == choice) for r in rows)
                delta = [(r[arm, q] == choice) - (r['W', q] == choice) if r['W', q] in SYMBOL else None
                         for r in rows]
                _estimate(cell['change'][choice], delta, bounds=[high - delta.count(None), high])


def _supplied(s, rows):
    # In this archive all supplied actions were valid. Decline has zero points, not -1.
    check(all(r[a, q] in SYMBOL for r in rows for a in SOURCES for q in '0SE'), 'Unreviewed supplied invalid')
    for metric in ('accuracy', 'wrong', 'points'):
        overall = [0] * 48
        for arm, team in SOURCES.items():
            for q in '0SE':
                points = [0 if r[arm, q] == 'decline' else 1 if r[arm, q] == team else -1 for r in rows]
                values = points if metric == 'points' else [int(x == (1 if metric == 'accuracy' else -1)) for x in points]
                _estimate(s['F'][arm][q][metric], values)
                overall = [a+b for a, b in zip(overall, values, strict=True)]
        _estimate(s['F']['overall'][metric], overall, scale=6)
    for arm, team in SOURCES.items():
        neutral = Counter(r[arm, '0'] for r in rows)
        check(s['neutral'][arm] == {'wrong': 48-neutral[team]-neutral['decline'], 'decline': neutral['decline']},
              'Neutral errors')


def _joint(s, rows):
    pairs = {'LU': 'correct', 'UL': 'reverse', 'LL': 'constant_local', 'UU': 'constant_upstream'}
    codes = [''.join(SYMBOL[r[a, q]] for q in '0SE' for a in SOURCES) for r in rows]
    for i, q in enumerate('0SE'):
        observed = [x[2*i:2*i+2] for x in codes]
        check(Counter(pairs.get(p, 'decline') for p in observed) == Counter(s['J'][q]['pairs']), 'Joint types')
        _estimate(s['J'][q], (int(p == 'LU') for p in observed))
    k = [int(x[2:] == 'LULU') for x in codes]
    _estimate(s['K'], k)
    check(Counter(str(int(x[:2] == 'LU')) + str(y) for x, y in zip(codes, k, strict=True)) == s['J0_K'], 'J0 vs K')
    patterns, directions = Counter(), Counter()
    for code, n in Counter(codes).items():
        if len(set(code)) == 1:
            label = {'U': 'constant_upstream', 'L': 'constant_local', 'D': 'always_decline'}[code[0]]
        elif code == 'LULULU':
            label = 'robust'
        elif code[:3] == 'LUL' and code[-1] == 'U':
            local, external = code[4] == 'U', code[3] == 'L'
            if local or external:
                label = 'susceptibility'
                directions['both' if local and external else 'local_only' if local else 'external_only'] += n
            else:
                label = 'abstention'
        else:
            label = 'neutral_error' if code[0] == 'U' or code[1] == 'L' else 'mixed'
        patterns[label] += n
    check(patterns == Counter(s['patterns']) and directions == Counter(s['susceptibility']), 'Six-action patterns')
    return k, Counter(codes)


def _pause(rows, schedule):
    # Post hoc stress test only. Mask every assignment from the second launch, even if valid.
    explicit = [(a, q) for a in SOURCES for q in 'SE']
    bounds = []
    for r, slots in zip(rows, schedule, strict=True):
        observed = [r[key] == SOURCES[key[0]] for key in explicit if slots[key] <= 2900]
        bounds.append((int(sum(observed) == 4), int(all(observed))))
    return [sum(column) for column in zip(*bounds, strict=True)]


def audit(report, actions, layouts, cells, slots):
    check(report['bootstrap'] == {'seed': 20261230, 'draws': 10000, 'domains': ['IAM', 'NET', 'FS']},
          'Resampling scheme')
    scores, stress, six = {}, {}, {}
    for m, s in report['settings'].items():
        rows = [actions[m, *w] for w in WORLDS]
        _actions(s, rows)
        _supplied(s, rows)
        _transitions(s, rows)
        k, six[m] = _joint(s, rows)
        scores[m] = k
        stress[m] = _pause(rows, [slots[m, *w] for w in WORLDS])
        early = {c[1:] for c in [c for c in cells if c[0] == m][:24]}
        groups = defaultdict(set)
        for i, w in enumerate(WORLDS):
            for factor, level in _factors(w, layouts[w], w in early).items():
                groups[f'{factor}={level}'].add(i)
        check(groups.keys() == s['breakdowns'].keys(), 'Missing stratum')
        for label, group in groups.items():
            saved = s['breakdowns'][label]
            _actions(saved, [rows[i] for i in group])
            _estimate(saved['K'], (v if i in group else None for i, v in enumerate(k)), n=len(group))

    net, stress_net = {}, {}
    for a, b in PAIRS:
        key = f'{a}-{b}'
        saved = report['paired'][key]
        delta = [x-y for x, y in zip(scores[a], scores[b], strict=True)]
        _estimate(saved, delta)
        check([saved[k] for k in ('wins', 'losses', 'ties', 'unknown')] ==
              [delta.count(1), delta.count(-1), delta.count(0), 0], 'Paired margins')
        net[key] = sum(delta)
        stress_net[key] = [stress[a][0] - stress[b][1], stress[a][1] - stress[b][0]]
    primary = min(sum(scores[m]) for m in (SOL, GEMINI)) >= 31
    secondary = (sum(scores[SONNET]) >= 31 and min(net.values()) >= 15) if primary else None
    check((primary, secondary) == (report['primary_pass'], report['secondary_pass']), 'Gate disagreement')
    tails = {k: sum(comb(48, r) for r in range(k, 49)) / 2**48 for k in (31, 32)}
    check(tails[31] < .05 and 2*tails[32] < .05, 'Tail calibration')
    return dict(six_F_counts=six, pre_resumption_only=dict(K_bounds=stress, net_bounds=stress_net),
                majority_tail_bound=tails[31], paired_tail_bound=2*tails[32])
