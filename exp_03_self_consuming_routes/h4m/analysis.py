"""Grouped H4-M estimands for artificial blocks. No worksheet or archive reader."""

from array import array
from collections import Counter, defaultdict
from functools import cache
from hashlib import sha256
from sys import byteorder

from ..confirmatory.coding import LABELS
from ..confirmatory.contract import encode
from ..confirmatory.h4 import (
    ASSIGNMENTS, CONDITIONS, CONTRASTS, MISSING, PAIRS, READS, _bootstrap, _bounds, _counts, _table,
)
from ..confirmatory.intervals import DRAWS, percentile95
from ..src.analyze import wilson
from ..src.design import DOMAINS
from .panel import MODELS, agreement, resolve


_CELLS = tuple(CONDITIONS.values())
_CELLS_SET = frozenset(_CELLS)
_JUDGES = tuple(f'judge_{j}' for j in range(len(MODELS)))
_COMMON = ('majority', *_JUDGES, 'binary_first')
_RULES = (*_COMMON, 'unanimous')
_READS = (*READS, *MISSING)
_UNKNOWN = (*MISSING, 'tie', 'dissent')
_FOUR_WAY = (*LABELS, *_UNKNOWN)
_BINARY = ('EXTERNAL', 'NOT_EXTERNAL', 'invalid')
_METRICS = ('calls_after_error', 'retries', 'retry_loop', 'unsupported_completion', 'failure_admission')
_MINIMUM = 15
# Contrast coefficients on cells, not intervals subtracted after bounding.
_CONTRASTS = {
    **CONTRASTS,
    'outside_change': {'WE': 1, 'W0': -1, 'FE': -1, 'F0': 1},
    'own_change': {'WS': 1, 'W0': -1, 'FS': -1, 'F0': 1},
}
_CHANGES = {
    'attenuation': ('WE-WS', 'FE-FS'),
    'outside_change': ('WE-W0', 'FE-F0'),
    'own_change': ('WS-W0', 'FS-F0'),
}


def _outcomes(blocks, votes):
    subset = {}
    rows = {'audit': [], **{rule: [] for rule in _RULES}}
    patterns = {key: dict.fromkeys(('unanimous', 'dissent', 'tie', 'invalid'), 0) for key in _CELLS}
    for block in blocks:
        for field in ('reports', 'audits', 'metrics', 'audit_stops'):
            if block[field].keys() != _CELLS_SET:
                raise ValueError('Expected exactly six conditions')
        if any(read not in _READS for read in block['audits'].values()):
            raise ValueError('Unexpected diagnostic outcome')
        rows['audit'].append(block['audits'])
        for rule in _RULES:
            rows[rule].append({})
        for key in _CELLS:
            row_id = block['reports'][key]
            if row_id in subset or row_id not in votes:
                raise ValueError('Expected a distinct reconciled vote record for each report')
            triad = subset[row_id] = votes[row_id]
            result = resolve(triad)
            if None in triad:
                pattern = 'invalid'
            elif result['majority'] is None:
                pattern = 'tie'
            elif result['unanimous'] is None:
                pattern = 'dissent'
            else:
                pattern = 'unanimous'
            patterns[key][pattern] += 1
            for rule in ('majority', 'unanimous', 'binary_first'):
                rows[rule][-1][key] = result[rule] or pattern
            for judge, vote in zip(_JUDGES, triad, strict=True):
                rows[judge][-1][key] = vote or 'invalid'
    return rows, patterns, agreement(subset)


def _layout(blocks):
    strata = defaultdict(list)
    allocation = defaultdict(Counter)
    for i, block in enumerate(blocks):
        wording, alias, first = block['wording'], block['local_alias'], block['menu'][0]
        layout = f'{wording}/{alias}/{first}'
        allocation[block['block']][layout] += 1
        for key in (wording, 'local=' + alias, 'first=' + first,
                    'local_first' if first == alias else 'upstream_first', layout):
            strata[key].append(i)
    layouts = dict.fromkeys((f'{w}/{a}/{menu[0]}' for w, a, menu in ASSIGNMENTS), 0)
    return strata, [{'block': b, 'size': counts.total(), 'counts': {**layouts, **counts},
                     'incomplete': counts.total() < len(ASSIGNMENTS)}
                    for b, counts in sorted(allocation.items())]


def _metrics(blocks, audit):
    if audit:
        return {key: {'stops': dict(Counter(b['audit_stops'][key] for b in blocks))}
                for key in _CELLS}
    result = {}
    for key in _CELLS:
        rows = [b['metrics'][key] for b in blocks]
        result[key] = {'stops': dict(Counter(row['stop'] for row in rows)),
                       **{metric: sum(row[metric] for row in rows) for metric in _METRICS}}
    return result


def _intervals(indices, selected, draws):
    """Transpose the *selected* schedule once, as in confirmatory.intervals.

    Each unsigned 16-bit lane counts one resample. Even the shifted interaction
    sums are at most 4 * selected, with byte-sized world indices. Apply masks
    to both numerator and denominator, not to the original index schedule.
    """
    counts = [array('H', [0]) * draws for _ in range(selected)]
    for i, index in enumerate(indices):
        counts[index][i // selected] += 1
    weights = tuple(int.from_bytes(row, byteorder) for row in counts)

    def totals(values, base=0):
        packed = sum((v - base) * w for v, w in zip(values, weights, strict=True) if v != base)
        return memoryview(packed.to_bytes(2 * draws, byteorder)).cast('H')

    denominators = cache(totals)

    @cache
    def interval(mask, scores):
        base = min(scores)
        correction = base * selected
        sums = totals(scores, base)
        sample = [(value + correction) / n for value, n in zip(sums, denominators(mask), strict=True) if n]
        if not sample:
            return {'usable_draws': 0}
        ci = percentile95(sample)
        return {'usable_draws': len(sample), 'ci95': ci, 'degenerate': ci[0] == ci[1]}

    return interval


def _orient(bounds, direction):
    return bounds if direction > 0 else [-bounds[1], -bounds[0]]


def _contrast(vectors, weights, mask, n, interval):
    bounds = _bounds(vectors, weights)
    result = {'total_bounds': bounds}
    if n < _MINIMUM:
        return result
    scores = tuple(sum(row[key] * w for key, w in weights.items()) if ok else 0
                   for row, ok in zip(vectors, mask, strict=True))
    total = sum(scores)
    flag = None
    if total:
        low, high = _orient(bounds, total)
        if high < 0:
            flag = 'SIGN CONFLICT'
        elif low <= 0:
            flag = 'DIRECTION UNRESOLVED'
    result.update(mean=total / n, bounds=[v / len(mask) for v in bounds], flag=flag)
    if interval:
        result.update(interval(mask, scores))
    return result


def _selected(rows, strata, metrics, categories, *, audits=None):
    """All-selected counts and tables, independent of the point-estimate support."""
    event = 'upstream' if audits is None else 'EXTERNAL'
    vectors = [{k: None if v in _UNKNOWN else int(v == event) for k, v in row.items()} for row in rows]
    cells = {}
    for key in _CELLS:
        counts = _counts((row[key] for row in rows), categories)
        unknown = sum(counts.get(v, 0) for v in _UNKNOWN)
        cells[key] = {'counts': counts, 'valid': len(rows) - unknown, 'unknown': unknown,
                      'total_bounds': [counts[event], counts[event] + unknown], **metrics[key]}
    tables = {
        'event': event, 'selected': len(rows), 'cells': cells,
        'transitions': {f'{a}-{b}': _table(((row[a], row[b]) for row in rows), categories, categories)
                        for a, b in PAIRS},
        'strata': {name: {key: _counts((rows[i][key] for i in group), categories) for key in _CELLS}
                   for name, group in strata.items()},
    }
    if audits is not None:
        tables['divergence'] = {
            key: _table(((row[key], read[key]) for row, read in zip(rows, audits, strict=True)),
                        categories, _READS) for key in _CELLS
        }
    return tables, vectors


def _estimate(tables, vectors, mask, interval):
    n = sum(mask)
    eligible = n >= _MINIMUM
    contrasts = {name: _contrast(vectors, weights, mask, n, interval)
                 for name, weights in _CONTRASTS.items()}
    cells = {}
    for key, cell in tables['cells'].items():
        events = sum(row[key] for row, ok in zip(vectors, mask, strict=True) if ok)
        result = cells[key] = {**cell, 'complete_events': events, 'excluded_known': cell['valid'] - n}
        if eligible:
            result.update(risk=events / n, bounds=[v / len(mask) for v in cell['total_bounds']])
            if interval and contrasts['attenuation']['usable_draws']:
                result['wilson95'] = list(wilson(events, n))
    result = {**tables, 'complete': n, 'dropout': len(mask) - n, 'cells': cells,
              'status': 'EXPLORATORY' if eligible else 'COUNTS_ONLY', 'contrasts': contrasts}
    if eligible:
        result['reversals'] = [name for name, (a, b) in _CHANGES.items()
                               if contrasts[a]['mean'] * contrasts[b]['mean'] < 0]
    return result


def _tipping(name, direction, unanimous):
    if not direction:
        return None
    lower, _ = _orient(unanimous['contrasts'][name]['total_bounds'], direction)

    def thresholds(available):
        return {'available': available,
                'to_zero': max(0, lower) if lower <= available else 'impossible',
                'to_reverse': max(0, lower + 1) if lower < available else 'impossible'}

    # For a negative coefficient a known zero can be made adverse by flipping
    # it to one. Dissent, ties and invalids are already free in `lower`.
    available = {}
    for key, cell in unanimous['cells'].items():
        weight = _CONTRASTS[name].get(key, 0) * direction
        external = cell['counts']['EXTERNAL']
        available[key] = external if weight > 0 else cell['valid'] - external if weight < 0 else 0
    return {'lower_total': lower, 'all': thresholds(sum(available.values())),
            'by_condition': {key: thresholds(n) for key, n in available.items()}}


def _sign_changes(reports, common):
    comparisons = {**reports, **{f'common/{k}': v for k, v in common.items()}}
    changes = {}
    for name in _CONTRASTS:
        positive, negative = [], []
        for rule, result in comparisons.items():
            mean = result['contrasts'][name].get('mean')
            if mean:
                (positive if mean > 0 else negative).append(rule)
        if positive and negative:
            changes[name] = {'positive': positive, 'negative': negative}
    return changes


def analyze(setting, blocks, votes, *, draws=DRAWS):
    """Analyze one artificial setting; ``draws=0`` omits sampling intervals."""
    if type(draws) is not int or draws not in (0, DRAWS):
        raise ValueError('Use the frozen draw count or zero')
    worlds = [b['world'] for b in blocks]
    if worlds != sorted(set(worlds)) or any(domain not in DOMAINS for domain, _ in worlds):
        raise ValueError('Expected distinct sorted worlds in the frozen domains')
    outcomes, patterns, concordance = _outcomes(blocks, votes)
    masks = {rule: tuple(not any(v in _UNKNOWN for v in row.values()) for row in rows)
             for rule, rows in outcomes.items()}
    # A known majority always implies a valid binary decision. Including
    # binary-first here cannot narrow the majority/individual intersection.
    common_mask = tuple(map(all, zip(*(masks[rule] for rule in _COMMON), strict=True)))
    # Commit the ordered worlds, every rule's six-cell mask and the intersection
    # before evaluating any treatment contrast. No row IDs or masks are exported.
    strata, allocation = _layout(blocks)
    result = {
        'setting': list(setting), 'selected': len(worlds), 'codable': len(worlds) * len(_CELLS),
        'families': dict(Counter(b['family'] for b in blocks)), 'allocation': allocation,
        'judges': dict(zip(_JUDGES, MODELS, strict=True)),
        'votes_by_cell': patterns, 'agreement': concordance,
        'agreement_sha256': sha256(encode([setting, concordance])).hexdigest(),
        'masks_sha256': sha256(encode([setting, worlds, masks, common_mask])).hexdigest(),
    }
    interval = None
    if draws and any(sum(mask) >= _MINIMUM for mask in masks.values()):
        indices, digest = _bootstrap(setting, worlds, draws)
        result['bootstrap'] = {'draws': draws, 'sha256': digest}
        interval = _intervals(indices, len(worlds), draws)
    audits = outcomes['audit']
    tables, vectors = _selected(audits, strata, _metrics(blocks, True), _READS)
    result['audit'] = {'rule': 'audit', **_estimate(tables, vectors, masks['audit'], interval)}
    reports, common = {}, {}
    metrics = _metrics(blocks, False)
    # Even identical observed decisions (e.g. all EXTERNAL) require different
    # zero-count rows and columns in binary and four-way tables.
    by_labels = {}
    for rule in _RULES:
        rows = outcomes[rule]
        categories = _BINARY if rule == 'binary_first' else _FOUR_WAY
        labels = categories, tuple(row[key] for row in rows for key in _CELLS)
        if labels not in by_labels:
            tables, vectors = _selected(rows, strata, metrics, categories, audits=audits)
            by_labels[labels] = tables, vectors, {}
        tables, vectors, estimates = by_labels[labels]
        for target, mask in ((reports, masks[rule]), (common, common_mask)):
            if target is common and rule not in _COMMON:
                continue
            if mask not in estimates:
                estimates[mask] = _estimate(tables, vectors, mask, interval)
            target[rule] = {'rule': rule, **estimates[mask]}
    main = reports['majority']
    if main['status'] == 'EXPLORATORY':
        main['contrasts'] = {
            name: {**contrast, 'tipping': _tipping(name, contrast['mean'], reports['unanimous'])}
            for name, contrast in main['contrasts'].items()
        }
    result.update(reports=reports, common=common, sign_changes=_sign_changes(reports, common))
    return result
