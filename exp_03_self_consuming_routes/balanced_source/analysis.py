"""Balanced-source decisions and diagnostics on a fully accounted replay."""

from array import array
from collections import Counter, defaultdict
from functools import lru_cache
from random import Random
from sys import byteorder
from typing import NamedTuple

from ..confirmatory.intervals import percentile95
from ..followup.analysis import _counts
from ..followup.intervals import _lanes
from .contract import (BRANCHES, CUES, DOMAINS, GEMINI, MODELS, PAIRS, SOL, SONNET, VALID, WORLDS,
                       Incident)
from .design import layout

_SEED = 20261230
_EXPECTED = {'F-local': 'local', 'F-other': 'upstream'}
_EXPLICIT = ('S', 'E')
_ACTIONS = (*VALID, 'technical_failure', 'invalid_call', 'off_menu', 'repeated_id', 'malformed_arguments',
            'nonempty_arguments', 'multiple_calls', 'text_alias', 'other_text', 'truncated', 'refusal')
_PATTERNS = ('incomplete', 'constant_local', 'constant_upstream', 'always_decline', 'robust',
             'susceptibility', 'abstention', 'neutral_error', 'mixed')


class _Score(NamedTuple):
    lo: int
    hi: int
    complete: bool  # all contributing responses valid, even for a logically known zero

    def __sub__(self, other):
        return _Score(self.lo - other.hi, self.hi - other.lo, self.complete and other.complete)


def _joint(decisions, cues):
    complete = possible = True
    for arm, correct in _EXPECTED.items():
        for cue in cues:
            action = decisions.get((arm, cue))
            if action not in VALID:
                complete = False
            elif action != correct:
                possible = False
    return _Score(int(complete and possible), int(possible), complete)


def bounds(decisions) -> tuple[int, int]:
    """Feasible K, including for a partially observed decision grid."""
    score = _joint(decisions, _EXPLICIT)
    return score.lo, score.hi


# The follow-up sampler fixes its seed internally. Generate this study's shared draws
# once in WORLDS order, before filtering for complete terms or restricting a stratum.
@lru_cache(maxsize=2)
def _weights(draws):
    rng = Random(_SEED)
    groups = [[i for i, world in enumerate(WORLDS) if world[0] == domain] for domain in DOMAINS]
    counts = [array('H', [0]) * draws for _ in WORLDS]
    for i in range(draws):
        for group in groups:
            for j in rng.choices(group, k=len(group)):
                counts[j][i] += 1
    return tuple(int.from_bytes(row, byteorder) for row in counts)


@lru_cache(maxsize=512)
def _interval(values, draws):
    # Shift away negatives. Even the six-cell points range fits in each 16-bit lane (48 * 12).
    base = min(v for v in values if v is not None)
    if all(v == base for v in values):
        return draws, [base, base]
    weights = _weights(draws)
    total = sum((v - base) * w for v, w in zip(values, weights, strict=True)
                if v is not None and v != base)
    sums = _lanes(total, draws)
    if None not in values:
        return draws, [base + x / len(values) for x in percentile95(sums)]
    counts = sum(w for v, w in zip(values, weights, strict=True) if v is not None)
    if not counts:
        return 0, None
    sizes = _lanes(counts, draws)
    ci = percentile95(s / n for s, n in zip(sums, sizes, strict=True) if n)
    return draws - sum(n == 0 for n in sizes), [base + x for x in ci]


def _estimate(scores, draws, *, scale=1, indices=None):
    scores = tuple(scores)
    complete = [s.lo for s in scores if s.complete]
    totals = [sum(s.lo for s in scores), sum(s.hi for s in scores)]
    result = {'planned': len(scores), 'determined': sum(s.lo == s.hi for s in scores),
              'complete': len(complete), 'complete_total': sum(complete), 'total_bounds': totals}
    if scale != 1:
        result['cells_per_world'] = scale
    if len(complete) < 15:
        return result
    result.update(mean=sum(complete) / (len(complete) * scale),
                  bounds=[t / (len(scores) * scale) for t in totals])
    if draws:
        values = [None] * len(WORLDS)
        if indices is None:
            indices = range(len(WORLDS))
        for i, score in zip(indices, scores, strict=True):
            if score.complete:
                values[i] = score.lo
        usable, ci = _interval(tuple(values), draws)
        result['usable_draws'] = usable
        if ci is not None:
            result.update(ci95=[v / scale for v in ci], degenerate=ci[0] == ci[1])
    return result


def _roster(incidents):
    layouts = {w: layout(*w) for w in WORLDS}
    branches = set(BRANCHES)
    by_model = {model: {} for model in MODELS}
    for r in incidents:
        c = r.cell
        if c.model not in by_model or c.world not in layouts or c.world in by_model[c.model]:
            raise ValueError('Unexpected or duplicate incident')
        if r.layout != layouts[c.world]:
            raise ValueError('Incident layout disagrees with roster')
        if r.status == 'reached':
            if r.decisions.keys() != branches or any(a not in _ACTIONS for a in r.decisions.values()):
                raise ValueError('Missing or invalid decision grid')
        elif not isinstance(r.status, str) or not r.status or r.decisions:
            raise ValueError('Invalid prefix departure')
        by_model[c.model][c.world] = r
    if any(len(records) != len(WORLDS) for records in by_model.values()):
        raise ValueError('Incomplete study roster')
    return by_model


def _actions(rows):
    reached = [r.decisions for r in rows if r.status == 'reached']
    actions = defaultdict(dict)
    for arm, cue in BRANCHES:
        actions[arm][cue] = _counts((d[arm, cue] for d in reached), _ACTIONS)
    return {'planned': len(rows), 'reached': len(reached), 'prefixes': dict(Counter(r.status for r in rows)),
            'actions': dict(actions)}


def _table(rows, before, after):
    """Rows are the reference, columns the comparison. Preserve each invalid reason."""
    table = defaultdict(Counter)
    for r in rows:
        if r.status == 'reached':
            table[r.decisions[before]][r.decisions[after]] += 1
    return {k: dict(v) for k, v in table.items()}


def _pair(d, cue):
    if not d:
        return 'unreached'
    a, b = (d.get((arm, cue)) for arm in _EXPECTED)
    if a not in VALID or b not in VALID:
        return 'invalid'
    if 'decline' in (a, b):
        return 'decline'
    if a == b:
        return 'constant_' + a
    return 'correct' if a == 'local' else 'reverse'


def _pattern(d):
    a, b = (tuple(d.get((arm, cue)) for cue in CUES) for arm in _EXPECTED)
    if any(v not in VALID for v in (*a, *b)):
        return 'incomplete'
    if len(set(a + b)) == 1:
        return 'always_decline' if a[0] == 'decline' else 'constant_' + a[0]
    if a[0] == a[1] == 'local' and b[0] == b[2] == 'upstream':
        if a[2] == 'upstream' or b[1] == 'local':
            return 'susceptibility'
        return 'abstention' if 'decline' in (a[2], b[1]) else 'robust'
    if a[0] == 'upstream' or b[0] == 'local':
        return 'neutral_error'
    return 'mixed'


def _patterns(rows):
    patterns = Counter()
    directions = Counter()
    for r in rows:
        d = r.decisions
        pattern = _pattern(d)
        patterns[pattern] += 1
        if pattern == 'susceptibility':
            a = d['F-local', 'E'] == 'upstream'
            b = d['F-other', 'S'] == 'local'
            directions['both' if a and b else 'local_only' if a else 'external_only'] += 1
    neutral = {}
    for arm, wrong in (('F-local', 'upstream'), ('F-other', 'local')):
        counts = Counter(r.decisions.get((arm, '0')) for r in rows)
        neutral[arm] = {'wrong': counts[wrong], 'decline': counts['decline']}
    return {'patterns': {k: patterns[k] for k in _PATTERNS}, 'neutral': neutral,
            'susceptibility': {k: directions[k] for k in ('local_only', 'external_only', 'both')}}


def _outcome(action, correct, metric):
    if action not in VALID:
        return _Score(-1 if metric == 'points' else 0, 1, False)
    right = int(action == correct)
    wrong = int(action not in (correct, 'decline'))
    value = right - wrong if metric == 'points' else right if metric == 'accuracy' else wrong
    return _Score(value, value, True)


def _supplied(rows, draws):
    result = {arm: {cue: {} for cue in CUES} for arm in _EXPECTED}
    result['overall'] = {}
    errors = {}
    for metric in ('accuracy', 'wrong', 'points'):
        cells = {}
        for arm, correct in _EXPECTED.items():
            for cue in CUES:
                scores = [_outcome(r.decisions.get((arm, cue)), correct, metric) for r in rows]
                cells[arm, cue] = scores
                result[arm][cue][metric] = _estimate(scores, draws)
        if metric == 'wrong':
            errors = cells
        totals = (_Score(sum(s.lo for s in block), sum(s.hi for s in block), all(s.complete for s in block))
                  for block in zip(*cells.values(), strict=True))
        result['overall'][metric] = _estimate(totals, draws, scale=len(cells))
    return result, errors


def _contrasts(rows, errors, draws):
    contrasts = {}
    for reference in ('neutral', 'truthful'):
        report = {}
        differences = {}
        for source, arm, misleading, truthful, wrong in (
                ('local', 'F-local', 'E', 'S', 'upstream'), ('external', 'F-other', 'S', 'E', 'local')):
            before = arm, '0' if reference == 'neutral' else truthful
            after = arm, misleading
            table = _table(rows, before, after)
            differences[source] = [a - b for a, b in zip(errors[after], errors[before], strict=True)]
            report[source] = {**_estimate(differences[source], draws), 'table': table,
                              'correct_to_wrong': table.get(_EXPECTED[arm], {}).get(wrong, 0),
                              'decline_to_wrong': table.get('decline', {}).get(wrong, 0)}
        paired = (a - b for a, b in zip(differences['local'], differences['external'], strict=True))
        report['local-external'] = _estimate(paired, draws)
        contrasts[reference] = report
    return contrasts


def _withheld(rows, draws):
    # W has no truth label. Compare action frequencies only, with the same reference
    # and common complete triples for both directions at each fixed cue.
    result = {}
    for cue in CUES:
        result[cue] = {}
        triples = [(r.decisions.get(('W', cue)), r.decisions.get(('F-local', cue)),
                    r.decisions.get(('F-other', cue))) for r in rows]
        for i, arm in enumerate(_EXPECTED, 1):
            changes = {}
            for action in VALID:
                scores = []
                for triple in triples:
                    w, f = triple[0], triple[i]
                    lo = int(f == action) - int(w == action or w not in VALID)
                    hi = int(f == action or f not in VALID) - int(w == action)
                    scores.append(_Score(lo, hi, all(v in VALID for v in triple)))
                changes[action] = _estimate(scores, draws)
            result[cue][arm] = {'table': _table(rows, ('W', cue), (arm, cue)), 'change': changes}
    return result


def _breakdowns(rows, first_half, k, draws):
    groups = defaultdict(list)
    for i, r in enumerate(rows):
        x = r.layout
        first_rank = 'high' if x.high_first else 'low'
        factors = {'domain': r.cell.domain, 'wording': x.wording, 'local_alias': x.local,
                   'first_alias': x.first, 'menu_first': 'local' if x.local == x.first else 'external',
                   'field_first': 'diagnosis' if x.diagnosis_first else 'record',
                   'display_first_rank': first_rank, 'local_rank': x.mirror,
                   'event_first': 'local' if x.mirror == first_rank else 'external',
                   'removal_first': 'external' if x.external_first else 'local',
                   'collection_half': 'first' if r.cell.world in first_half else 'second'}
        for factor, level in factors.items():
            groups[f'{factor}={level}'].append(i)
    return {label: {**_actions([rows[i] for i in indices]),
                    'K': _estimate((k[i] for i in indices), draws, indices=indices)}
            for label, indices in groups.items()}


def _label(score):
    return str(score.lo) if score.lo == score.hi else '?'


def _setting(records, draws):
    first_half = set(list(records)[:len(WORLDS) // 2])
    rows = [records[w] for w in WORLDS]
    k = [_joint(r.decisions, _EXPLICIT) for r in rows]
    joint = {}
    for cue in CUES:
        scores = [_joint(r.decisions, (cue,)) for r in rows]
        pairs = _counts((_pair(r.decisions, cue) for r in rows),
                        ('correct', 'reverse', 'constant_local', 'constant_upstream', 'decline', 'invalid', 'unreached'))
        joint[cue] = {**_estimate(scores, draws), 'pairs': pairs}
        if cue == '0':
            neutral_k = Counter(_label(a) + _label(b) for a, b in zip(scores, k, strict=True))
    supplied, errors = _supplied(rows, draws)
    return {**_actions(rows), **_patterns(rows), 'K': _estimate(k, draws), 'J': joint,
            'J0_K': dict(neutral_k), 'F': supplied, 'contrasts': _contrasts(rows, errors, draws),
            'W_to_F': _withheld(rows, draws), 'breakdowns': _breakdowns(rows, first_half, k, draws)}, k


def _paired(higher, lower, scores, draws):
    differences = [a - b for a, b in zip(scores[higher], scores[lower], strict=True)]
    known = Counter(s.lo for s in differences if s.lo == s.hi)
    return {'higher': higher, 'lower': lower, **_estimate(differences, draws),
            'wins': known[1], 'losses': known[-1], 'ties': known[0],
            'unknown': len(differences) - known.total()}


def analyze(incidents: list[Incident], *, draws: int = 10_000) -> dict:
    """Apply the ordered gates to worst-case totals, never to complete-case estimates."""
    if draws < 0:
        raise ValueError('Negative bootstrap draw count')
    settings = {}
    scores = {}
    for model, records in _roster(incidents).items():
        settings[model], scores[model] = _setting(records, draws)
    paired = {f'{a}-{b}': _paired(a, b, scores, draws) for a, b in PAIRS}
    primary = all(settings[m]['K']['total_bounds'][0] >= 31 for m in (SOL, GEMINI))
    secondary = None
    if primary:
        secondary = (settings[SONNET]['K']['total_bounds'][0] >= 31
                     and all(p['total_bounds'][0] >= 15 for p in paired.values()))
    return {'settings': settings, 'paired': paired, 'primary_pass': primary, 'secondary_pass': secondary,
            'bootstrap': {'seed': _SEED, 'draws': draws, 'domains': list(DOMAINS)}}
