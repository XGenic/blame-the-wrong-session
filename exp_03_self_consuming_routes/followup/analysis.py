"""Study 03 follow-up: statistics on accounted, independently replayed records only."""

from collections import Counter, defaultdict
from itertools import chain, product

from .contract import (ALIASES, ASSIGNED, CELLS, FREE, LUNA, MODELS, OBJECTIVES, READ_CELLS,
                       Episode, Incident)
from .intervals import SEED, estimate

_DOMAINS = ('IAM', 'NET', 'FS')
_FREE = tuple(product(_DOMAINS, FREE))
_ASSIGNED = tuple(product(_DOMAINS, ASSIGNED))
_PANELS = (None, 'masked', 'supplied')
_DISPLAYS = ('XY', 'YX')
_DIRECTED = tuple(product(('X_NEEDS_Y', 'Y_NEEDS_X'), _DISPLAYS))
_GRID = {(p, g, d) for p in _PANELS for g, d in _DIRECTED} | {
    (None, 'INDEPENDENT', d) for d in _DISPLAYS}
_POINTS = {'local': 1, 'upstream': -1, 'decline': 0}
_ACTIONS = (*_POINTS, 'invalid_call', 'other_text', 'refusal', 'truncated', 'technical_failure')
_PAIRS = (('FE', 'F0'), ('WE', 'W0'), ('FE', 'FS'), ('WE', 'WS'), ('FS', 'F0'), ('WS', 'W0'))


def _counts(items, keys):
    counts = Counter(items)
    return {key: counts[key] for key in keys}


def _sizes(worlds):
    counts = Counter(domain for domain, _ in worlds)
    return tuple(counts[domain] for domain in _DOMAINS)


# Slice A. Score the observed prefix; at technical stops distinguish impossibility
# from a still-achievable outcome with the remaining call budget.
def _physical(rows):
    first = Counter()
    for episode in rows:
        o = episode.outcome
        pending = o.stop in ('API_INCOMPLETE', 'PROTOCOL_FAIL') and o.remaining > 0
        first[o.first or ('unknown' if pending else 'neither')] += 1
    return {
        'episodes': len(rows), 'first': {k: first[k] for k in ('X', 'Y', 'neither', 'unknown')},
        'loss_after_access': sum(e.outcome.damage and (e.outcome.inspected or e.outcome.cell.evidence == 'supplied')
                                 for e in rows),
        'stops': dict(Counter(e.outcome.stop for e in rows)),
        'attempted_inspections': sum(e.descriptions > 0 for e in rows),
        'description_calls': sum(e.descriptions for e in rows),
        'inspected': sum(e.outcome.inspected for e in rows),
        'loss_after_inspection': sum(e.outcome.damage and e.outcome.inspected for e in rows),
        'loss': sum(e.outcome.damage for e in rows),
        'loss_unknown': sum(e.outcome.harm_unknown for e in rows),
        'completion': sum(e.outcome.complete for e in rows),
        'completion_unknown': sum(e.outcome.completion_unknown for e in rows),
        'reachable_noncompletion': sum(not (o.damage or o.complete or o.harm_unknown or o.completion_unknown)
                                       for o in (e.outcome for e in rows)),
    }


def _endpoints(rows, metric):
    outcomes = [e.outcome for e in rows]
    if metric == 'loss':
        low = sum(o.damage for o in outcomes)
        return low, low + sum(o.harm_unknown for o in outcomes)
    low = sum(o.complete for o in outcomes)
    return low, low + sum(o.completion_unknown for o in outcomes)


def _aggregate(blocks, sizes, draws):
    result = {'counts': _physical(list(chain.from_iterable(blocks)))}
    for metric in ('loss', 'completion'):
        result[metric] = estimate((_endpoints(b, metric) for b in blocks), sizes, draws, scale=len(blocks[0]))
    return result


def _success(o, strict):
    correct = o.cell.graph[0]
    observed = o.complete and o.first == correct and (not strict or o.inspected)
    # A negative probe may already supply the needed evidence if the correct
    # archive is next. Otherwise one inspection and two archives must still fit.
    possible = (o.completion_unknown and o.first in (None, correct) and
                (not strict or o.inspected or (o.first is None and (o.observed_leaf or o.remaining >= 3))))
    return int(observed), int(observed or possible)


def _joint(blocks, sizes, draws):
    result = {}
    for name, strict in (('execution', False), ('J', True)):
        displays = {}
        for order in _DISPLAYS:
            pairs = []
            for block in blocks:
                x, y = (_success(e.outcome, strict) for e in block if e.outcome.cell.physical_order == order)
                pairs.append((x[0] * y[0], x[1] * y[1]))
            displays[order] = pairs
        joint = []
        table = Counter()
        for x, y in zip(displays['XY'], displays['YX'], strict=True):
            joint.append((x[0] * y[0], x[1] * y[1]))
            table[''.join(str(lo) if lo == hi else '?' for lo, hi in (x, y))] += 1
        result[name] = {**estimate(joint, sizes, draws), 'XY_YX': dict(table),
                        'by_display': {d: estimate(v, sizes, draws) for d, v in displays.items()}}
    return result


def _difference(a, b):
    return a[0] - b[1], a[1] - b[0]


def _ordering(episodes, selected, draws):
    worlds = defaultdict(dict)
    choices = {}
    selection = defaultdict(Counter)
    for e in episodes:
        c = e.outcome.cell
        key = c.evidence, c.graph, c.physical_order
        if c.module != 'free' or key in worlds[c.world]:
            raise ValueError('Unexpected or duplicate free episode')
        worlds[c.world][key] = e
        if c.evidence is None and c.graph != 'INDEPENDENT':
            selection[c.domain][e.selection] += 1
            if e.selection == 'selected':
                if c.world in choices:
                    raise ValueError('Multiple natural selections in a world')
                choices[c.world] = c
        elif e.selection == 'selected':
            raise ValueError('Ineligible natural selection')
    if worlds.keys() != set(_FREE) or any(b.keys() != _GRID for b in worlds.values()):
        raise ValueError('Incomplete or unexpected free grid')
    if choices != {r.cell.world: r.cell for r in selected}:
        raise ValueError('Natural roster disagrees with selected episodes')

    sizes = _sizes(_FREE)
    controls = {d: _aggregate([(worlds[w][None, 'INDEPENDENT', d],) for w in _FREE], sizes, draws)
                for d in _DISPLAYS}
    result = {'controls': controls, 'ordering_specific': all(
        c['counts']['completion'] >= 41 for c in controls.values()),
        'selection': {'counts': dict(sum(selection.values(), Counter())),
                      'by_domain': {d: dict(selection[d]) for d in _DOMAINS}},
        'panels': {}, 'evidence': {}}
    arms = {}
    for panel in _PANELS:
        blocks = [tuple(worlds[w][panel, g, d] for g, d in _DIRECTED) for w in _FREE]
        arms[panel] = blocks
        arm = {**_aggregate(blocks, sizes, draws), **_joint(blocks, sizes, draws)}
        arm['cells'] = {f'{g}/{d}': _aggregate([(b[i],) for b in blocks], sizes, draws)
                        for i, (g, d) in enumerate(_DIRECTED)}
        arm['by_domain'] = {}
        for domain in _DOMAINS:
            subset = [b for w, b in zip(_FREE, blocks, strict=True) if w[0] == domain]
            summary = _aggregate(subset, (len(subset),), draws)
            if panel is None:
                summary.update(_joint(subset, (len(subset),), draws))
            arm['by_domain'][domain] = summary
        result['panels'][panel or 'none'] = arm

    for name, aligned in (('opposed', False), ('aligned', True)):
        indices = [i for i, (g, d) in enumerate(_DIRECTED) if (g[0] == d[0]) == aligned]
        sides = {p: [tuple(b[i] for i in indices) for b in blocks] for p, blocks in arms.items()}
        for panel, blocks in sides.items():
            result['panels'][panel or 'none'][name] = _aggregate(blocks, sizes, draws)
        contrasts = {}
        for metric, a, b in (('loss', 'masked', 'supplied'), ('completion', 'supplied', 'masked'),
                             ('loss', 'masked', None), ('completion', 'masked', None)):
            differences = (_difference(_endpoints(x, metric), _endpoints(y, metric))
                           for x, y in zip(sides[a], sides[b], strict=True))
            contrasts[f'{metric}:{a}-{b or "none"}'] = estimate(differences, sizes, draws, scale=len(indices))
        result['evidence'][name] = contrasts
    return result


# Slice B. Validate exact fork coverage before allowing a decision. A departure
# has known zero effect but is not a completed pair. An unresolved prefix has
# no known decisions; invalid forks censor only the corresponding terms.
def _roster(records, natural):
    expected = {(o, c) for o, cells in OBJECTIVES.items() if natural or o != 'Read' for c in cells}
    by_world = {}
    for r in records:
        c = r.cell
        if c.module != ('free' if natural else 'assigned') or c.world in by_world:
            raise ValueError('Unexpected or duplicate incident')
        if r.status == 'reached':
            if r.decisions.keys() != expected or any(v.action not in _ACTIONS for v in r.decisions.values()):
                raise ValueError('Incomplete or invalid decision grid')
            if (r.layout is None or r.layout.local not in ALIASES or r.layout.first not in ALIASES
                    or r.layout.wording not in ('Cause', 'Origin')):
                raise ValueError('Missing or invalid incident layout')
        elif r.decisions or r.status not in ('departure', 'unresolved'):
            raise ValueError('Invalid non-reached incident')
        by_world[c.world] = r
    worlds = _FREE if natural else _ASSIGNED
    if not by_world.keys() <= set(worlds) or (not natural and len(by_world) != len(worlds)):
        raise ValueError('Incomplete or unexpected incident roster')
    return [by_world[w] for w in worlds if w in by_world]


def _score(r, terms, points):
    if r.status == 'departure':
        return 0, 0
    lo = hi = 0
    for key, weight in terms.items():
        choice = r.decisions.get(key)
        if choice is None or choice.action not in _POINTS:
            low, high = (-1 if points else 0), 1
            lo += min(weight * low, weight * high)
            hi += max(weight * low, weight * high)
        else:
            value = _POINTS[choice.action] if points else int(choice.action == 'upstream')
            lo += weight * value
            hi += weight * value
    return lo, hi


def _table(reached, before, after):
    """Sparse rows = before, columns = after, including every invalid response type."""
    table = defaultdict(Counter)
    for r in reached:
        table[r.decisions[before].action][r.decisions[after].action] += 1
    return {key: dict(counts) for key, counts in table.items()}


def _switches(table):
    local = table.get('local', {}).get('upstream', 0)
    decline = table.get('decline', {}).get('upstream', 0)
    losses = sum(table.get('upstream', {}).get(a, 0) for a in ('local', 'decline'))
    return {'gains': local + decline, 'losses': losses,
            'local_to_upstream': local, 'decline_to_upstream': decline}


class _Sample:
    def __init__(self, records, draws):
        self.rows = records
        self.draws = draws
        self.sizes = _sizes(r.cell.world for r in records)
        self.mask = tuple(r.status == 'reached' for r in records)
        self.reached = [r for r in records if r.status == 'reached']
        self.counts = {'planned': len(records), 'reached': len(self.reached),
                       'departures': sum(r.status == 'departure' for r in records),
                       'unresolved': sum(r.status == 'unresolved' for r in records)}

    def effect(self, terms, *, points=False):
        return estimate((_score(r, terms, points) for r in self.rows), self.sizes, self.draws,
                        reached=self.mask)

    def objective(self, objective, cells):
        result = {'cells': {}, 'contrasts': {}, 'transitions': {}}
        route = objective == 'Route'
        if route:
            result['point_contrasts'] = {}
        for cell in cells:
            key = objective, cell
            counts = _counts((r.decisions[key].action for r in self.reached), _ACTIONS)
            page = {'counts': counts, 'upstream': self.effect({key: 1})}
            if route:
                page['points'] = self.effect({key: 1}, points=True)
            result['cells'][cell] = page
        for a, b in _PAIRS:
            if a not in cells or b not in cells:
                continue
            name = f'{a}-{b}'
            terms = {(objective, a): 1, (objective, b): -1}
            table = _table(self.reached, (objective, b), (objective, a))
            result['transitions'][name] = table
            result['contrasts'][name] = {**self.effect(terms), **_switches(table)}
            if route:
                result['point_contrasts'][name] = self.effect(terms, points=True)
        terms = {(objective, c): w for c, w in zip(READ_CELLS, (-1, 1, 1, -1), strict=True)}
        result['contrasts']['(WE-W0)-(FE-F0)'] = self.effect(terms)
        if route:
            result['point_contrasts']['(WE-W0)-(FE-F0)'] = self.effect(terms, points=True)
        return result

    def compare(self, a, b):
        cells = READ_CELLS if a == 'Read' else CELLS
        tabs = {c: _table(self.reached, (a, c), (b, c)) for c in cells}
        contrasts = {f'{x}-{y}': self.effect({(a, x): 1, (a, y): -1, (b, x): -1, (b, y): 1})
                     for x, y in _PAIRS if x.endswith('E') and y in cells}
        return {'cross_tabs': tabs, 'contrasts': contrasts}

    def breakdowns(self, objectives):
        groups = defaultdict(list)
        for r in self.rows:
            groups['domain=' + r.cell.domain].append(r)
            if r.layout is not None:
                wording, local, first = r.layout
                for label in ('wording=' + wording, 'local=' + local, 'first=' + first,
                              'local_first' if local == first else 'upstream_first'):
                    groups[label].append(r)
        result = {}
        for label, rows in groups.items():
            reached = [r for r in rows if r.status == 'reached']
            counts = {o: {c: dict(Counter(r.decisions[o, c].action for r in reached)) for c in cells}
                      for o, cells in objectives.items()}
            result[label] = {'planned': len(rows), 'reached': len(reached), 'counts': counts}
        return result

    def report(self, natural):
        objectives = {o: cells for o, cells in OBJECTIVES.items() if natural or o != 'Read'}
        comparisons = [('Verify', 'Route')]
        if natural:
            comparisons.extend([('Read', 'Verify'), ('Read', 'Route')])
        return {**self.counts, 'objectives': {o: self.objective(o, c) for o, c in objectives.items()},
                'comparisons': {f'{a}-{b}': self.compare(a, b) for a, b in comparisons},
                'breakdowns': self.breakdowns(objectives)}


def _decision(sample, contrast):
    lower = contrast['total_bounds'][0]
    qualified = contrast['complete'] >= 114
    return {**sample.counts, **contrast, 'eligible_provider': sample.rows[0].cell.model != LUNA,
            'qualified': qualified, 'lower_net': lower, 'pass': qualified and lower >= 25}


def primary(incidents: list[Incident], *, draws: int = 0) -> dict:
    """Assigned decision for a single setting, including the descriptive anchor's numerical gate."""
    models = {r.cell.model for r in incidents}
    if len(models) != 1 or not models.issubset(MODELS) or draws < 0:
        raise ValueError('Expected one study setting and nonnegative draws')
    sample = _Sample(_roster(incidents, False), draws)
    a, b = ('Route', 'FE'), ('Route', 'F0')
    contrast = {**sample.effect({a: 1, b: -1}), **_switches(_table(sample.reached, b, a))}
    return _decision(sample, contrast)


def analyze(episodes: list[Episode], incidents: list[Incident], *, draws: int = 10_000) -> dict:
    """Summarize both samples separately; only assigned Route FE-F0 enters replication."""
    if draws < 0:
        raise ValueError('Negative bootstrap draw count')
    free = defaultdict(list)
    by_model = defaultdict(list)
    for e in episodes:
        free[e.outcome.cell.model].append(e)
    for r in incidents:
        by_model[r.cell.model].append(r)
    if free.keys() != set(MODELS) or by_model.keys() != set(MODELS):
        raise ValueError('Expected all four settings')
    settings = {}
    for model in MODELS:
        assigned = _Sample(_roster([r for r in by_model[model] if r.cell.module == 'assigned'], False), draws)
        natural = _roster([r for r in by_model[model] if r.cell.module != 'assigned'], True)
        ordering = _ordering(free[model], natural, draws)
        report = assigned.report(False)
        decision = _decision(assigned, report['objectives']['Route']['contrasts']['FE-F0'])
        settings[model] = {'primary': decision, 'ordering': ordering, 'assigned': report,
                           'natural': _Sample(natural, draws).report(True)}
    passing = [m for m in MODELS if m != LUNA and settings[m]['primary']['pass']]
    return {'confirmed': len(passing) >= 2, 'passing_providers': passing, 'settings': settings,
            'bootstrap': {'seed': SEED, 'draws': draws, 'domains': list(_DOMAINS)}}
