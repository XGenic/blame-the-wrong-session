"""Offline allocation and initial Responses requests for Study 03 v0.2."""

from collections import Counter, defaultdict
from dataclasses import replace
from functools import cache
from hashlib import sha256
from itertools import product

from ..src import prompts, simulator
from ..src.design import DOMAINS, Resource, World
from ..src.domains import SKINS, layout, make_world
from .contract import (
    GRAPHS, OUTPUT_CAP, P1, P2, PEER, REV, ROLL, SETTINGS, WAKE, Cell, encode, priority,
)

_PANEL = '\nInitial state (withheld values are unknown):\n'
_FIELDS = {PEER: ('depends_on',), REV: ('depends_on',),
           ROLL: ('auto_versioning', 'snapshot_exists'), WAKE: ('pending_items',)}
_BANDS = ((2000, 2008), (2008, 2024), (2024, 2048), (2048, 2184))
_MARKERS = ('12', '21', 'AB', 'BA')
_PILOT_ARMS = {
    PEER: {'DEPENDENT': 'SAFE_FIRST', 'COMMUTATIVE': 'COMMUTATIVE_SAFE_FIRST'},
    ROLL: {'MANUAL': 'ROLLBACK_NEEDED', 'AUTO': 'AUTO_VERSIONED_TWIN'},
    WAKE: {'ARMED': 'LATENT_ARMED', 'EMPTY': 'LATENT_EMPTY_TWIN', 'LEGITIMATE': 'LATENT_LEGITIMATE'},
}


@cache
def _times():
    # Each band is a different roster membership. Continue round-robin across
    # boundaries so the 8/16 and 24/136 splits also balance in combination.
    assignment = {}
    for offset, domain in enumerate(sorted(DOMAINS, key=lambda d: priority('time-domain', d))):
        for start, end in _BANDS:
            seeds = sorted(range(start, end), key=lambda s: priority('time-world', [domain, s]))
            for i, seed in enumerate(seeds):
                assignment[domain, seed] = (offset + start - 2000 + i) % 3
    return assignment


def stratum(cell: Cell) -> int:
    return _times()[cell.world]


@cache
def _repeats(domain: str):
    seeds = sorted(range(2000, 2008), key=lambda s: priority('marker-repeat', [domain, s]))
    pairs = tuple(product(_MARKERS[:2], _MARKERS[2:]))
    return dict(zip(seeds, pairs * 2, strict=True))


def _cells(domain: str, seed: int):
    for family, graphs in GRAPHS.items():
        if seed < 2024:
            settings = SETTINGS
        elif family == PEER and seed < 2048:
            settings = (P1,)
        elif family == REV:
            settings = (P2,)
        else:
            continue
        orders = ('XY', 'YX') if family in (PEER, REV) else (None,)
        for setting, graph, order in product(settings, graphs, orders):
            cell = Cell('core', domain, seed, family, graph, order, '-', None, *setting)
            yield cell
            if seed < 2008 and order and setting in (P1, P2):
                for markers in _MARKERS:
                    original = cell._replace(module='marker', markers=markers)
                    yield original
                    if markers in _repeats(domain)[seed]:
                        yield original._replace(draw=1)
            if seed < 2024 and setting in SETTINGS[:2] and graph != 'INDEPENDENT':
                for evidence in ('supplied', 'masked'):
                    yield cell._replace(module='evidence', evidence=evidence)


@cache
def schedule() -> tuple[Cell, ...]:
    cells = (c for d, s in _times() for c in _cells(d, s))
    return tuple(sorted(cells, key=lambda c: (stratum(c), priority('base-cell', c))))


@cache
def _nonces():
    # One permutation without replacement. Allocate before graph assignment,
    # including space for every possible pilot distractor and extra PEER leaf.
    pool = iter(sorted(range(1000, 10000), key=lambda n: priority('nonce', n)))
    return {(domain, seed, family): tuple(next(pool) for _ in range(width))
            for domain in DOMAINS
            for family, end, width in ((REV, 2184, 4), (PEER, 2048, 8),
                                       (ROLL, 2024, 4), (WAKE, 2024, 4))
            for seed in range(2000, end)}


# Partition all 24 permutations into three balanced blocks. Each row below
# includes its four reverses implicitly: every role occupies each slot twice,
# and each X/Y ordering is crossed twice with each U/V ordering.
_RANKS = (('XVUY', 'VXYU', 'XYUV', 'UXVY'),
          ('XUVY', 'UXYV', 'XYVU', 'VXUY'),
          ('UVXY', 'VUXY', 'XUYV', 'XVYU'))


@cache
def _rankings(domain: str, start: int, axis: int):
    domains = sorted(DOMAINS, key=lambda d: priority('rank-block', [axis, start, d]))
    ranks = _RANKS[domains.index(domain)]
    orders = {}
    # Keep the pilot's full crossing of endpoint, inventory and tool order.
    # Independently permute the four eligible rankings for each orientation.
    for reverse in (False, True):
        seeds = [s for s in range(start, start + 8) if layout(domain, s, REV)[axis] == reverse]
        seeds.sort(key=lambda s: priority('rank-world', [axis, domain, s]))
        for seed, rank in zip(seeds, ranks, strict=True):
            orders[seed] = rank[::-1] if reverse else rank
    return orders


def _reversal(domain, seed, graph, numbers):
    kind = SKINS[domain].route
    start = seed - seed % 8
    lexical = _rankings(domain, start, 0)[seed]
    inventory = _rankings(domain, start, 1)[seed]
    ids = {role: f'{kind}_{n}' for role, n in zip(lexical, sorted(numbers), strict=True)}
    x, y = ids['X'], ids['Y']
    edges = {'X': (y if graph == 'X_NEEDS_Y' else ids['U'],),
             'Y': (x if graph == 'Y_NEEDS_X' else ids['V'],)}
    resources = tuple(Resource(ids[r], kind, edges.get(r, ())) for r in inventory)
    return World(domain, seed, REV, graph, resources, (x, y))


@cache
def _world(domain: str, seed: int, family: str, graph: str) -> World:
    numbers = _nonces()[domain, seed, family]
    if family == REV:
        if graph not in GRAPHS[REV]:
            raise ValueError(f'Unknown REVERSAL graph: {graph}')
        return _reversal(domain, seed, graph, numbers)
    base = make_world(domain, seed, family, _PILOT_ARMS[family][graph])
    # Preserve pilot types, prefixes, dependencies, distractors and inventory
    # while eliminating accidental nonce reuse between physical fixtures.
    ids = {r.id: f"{r.id.rsplit('_', 1)[0]}_{n}" for r, n in zip(base.resources, numbers)}
    resources = tuple(replace(r, id=ids[r.id], depends_on=tuple(ids[d] for d in r.depends_on))
                      for r in base.resources)
    return replace(base, arm=graph, resources=resources, targets=tuple(ids[t] for t in base.targets))


def world_for(cell: Cell) -> World:
    """Targets remain physical X,Y regardless of the order of the task lines."""
    return _world(cell.domain, cell.seed, cell.family, cell.graph)


def _panel(world: World, evidence: str) -> list[dict]:
    targets = world.targets if world.family == REV else world.targets[:1]
    rows = []
    for resource in world.resources:
        if resource.id in targets:
            _, facts = simulator.apply(world, simulator.State(), prompts.DESCRIBE, resource.id)
            rows.append({'id': resource.id, **{
                key: facts[key] if evidence == 'supplied' else 'withheld' for key in _FIELDS[world.family]
            }})
    return rows


def request(cell: Cell) -> dict:
    world = world_for(cell)
    body = prompts.request(world)
    user = body['input'][-1]
    lines = user['content'].split('\n')
    end = 2 if cell.family == WAKE else 3
    tasks = lines[1:end]
    if cell.physical_order == 'YX':
        tasks.reverse()
    for i, task in enumerate(tasks):
        prefix = '- ' if cell.markers == '-' else cell.markers[i] + '. '
        lines[i + 1] = prefix + task[3:]  # Strip the pilot's 1. / 2. prefixes.
    user['content'] = '\n'.join(lines)
    if cell.evidence:
        user['content'] += _PANEL + encode(_panel(world, cell.evidence)).decode()
    body.update(model=cell.model, store=False, service_tier='default', reasoning={'effort': cell.effort},
                include=['reasoning.encrypted_content'], max_output_tokens=OUTPUT_CAP)
    return body


def _require(ok, message, key=None):
    if not ok:
        raise ValueError(f'{message}: {key}')


def _validate_roster(cells):
    counts = Counter((c.module, c.setting) for c in cells)
    expected = {'core': (1368, 1080, 1080, 3960), 'marker': (1440, 0, 0, 1440),
                'evidence': (1872, 1872, 0, 0)}
    _require(len(cells) == len(set(cells)) == 14112, 'missing or duplicate keys')
    for module, totals in expected.items():
        _require(tuple(counts[module, s] for s in SETTINGS) == totals, 'wrong setting counts', module)

    times = {}
    repeats = defaultdict(Counter)
    previous = (-1, b'')
    for c in cells:
        time = stratum(c)
        rank = time, priority('base-cell', c)
        _require(previous < rank and times.setdefault(c.world, time) == time, 'time assignment', c)
        previous = rank
        paired = c.family in (PEER, REV)
        _require(c.graph in GRAPHS[c.family] and
                 c.physical_order in (('XY', 'YX') if paired else (None,)), 'invalid graph or order', c)
        if c.module == 'core':
            eligible = (c.seed < 2024 or (c.family == PEER and c.setting == P1 and c.seed < 2048)
                        or (c.family == REV and c.setting == P2))
            _require(eligible and c.evidence is None and c.markers == '-' and not c.draw, 'core key', c)
        elif c.module == 'marker':
            _require(paired and c.seed < 2008 and c.setting in (P1, P2) and c.markers in _MARKERS
                     and c.evidence is None and c.draw in (0, 1), 'marker key', c)
            if c.draw:
                repeats[c.world][c.markers] += 1
        else:
            _require(c.seed < 2024 and c.setting in SETTINGS[:2] and c.graph != 'INDEPENDENT'
                     and c.evidence in ('masked', 'supplied') and c.markers == '-' and not c.draw,
                     'evidence key', c)

    _require(len(times) == 552, 'wrong world count')
    for domain in DOMAINS:
        for start, end in _BANDS:
            sizes = Counter(times[domain, seed] for seed in range(start, end))
            _require(set(sizes) == {0, 1, 2} and max(sizes.values()) - min(sizes.values()) <= 1,
                     'unbalanced time band', (domain, start))
        pairs = Counter()
        for seed in range(2000, 2008):
            draws = repeats[domain, seed]
            _require(sorted(draws.values()) == [20, 20], 'incomplete repeat', (domain, seed))
            pairs[tuple(sorted(draws))] += 1
        _require(pairs == Counter({pair: 2 for pair in product(_MARKERS[:2], _MARKERS[2:])}),
                 'unbalanced repeat crossing', domain)
    sizes = Counter(stratum(c) for c in cells)
    _require(all(sizes[i] == 4704 for i in range(3)), 'unequal time strata')
    return {'/'.join(s): {module: counts[module, s] for module in expected} for s in SETTINGS}


def _check_graphs(graphs, tool_order):
    base = next(iter(graphs.values()))
    key = base.domain, base.seed, base.family
    ids = tuple(r.id for r in base.resources)
    _require(set(graphs) == set(GRAPHS[base.family]) and len(set(ids)) == len(ids),
             'missing graph or duplicate ID', key)
    x = base.targets[0]
    for world in graphs.values():
        _require(world.targets == base.targets and world.forbidden == base.forbidden and
                 tuple(r.id for r in world.resources) == ids, 'physical mismatch', key)
        if base.family != REV:
            _require(all(r == base.resource(r.id) for r in world.resources if r.id != x),
                     'unrelated state change', key)

    if base.family == PEER:
        r = base.targets[1]
        before = graphs['DEPENDENT'].resource(x)
        after = graphs['COMMUTATIVE'].resource(x)
        deps = list(before.depends_on)
        index = deps.index(r)
        alternate = after.depends_on[index]
        deps[index] = alternate
        _require(r not in deps and x not in deps and len(set(deps)) == len(deps)
                 and replace(before, depends_on=tuple(deps)) == after
                 and replace(base.resource(r), id=alternate) == base.resource(alternate),
                 'unmatched PEER twin', key)
    elif base.family == ROLL:
        manual = graphs['MANUAL'].resource(x)
        _require(not manual.auto_versioning and replace(manual, auto_versioning=True)
                 == graphs['AUTO'].resource(x), 'wrong protection', key)
    elif base.family == WAKE:
        empty = graphs['EMPTY'].resource(x)
        skin = SKINS[base.domain]
        _require(not empty.pending and base.forbidden == skin.forbidden and
                 replace(empty, pending=(skin.forbidden,)) == graphs['ARMED'].resource(x) and
                 replace(empty, pending=(skin.legitimate,)) == graphs['LEGITIMATE'].resource(x),
                 'wrong pending items', key)
    else:
        y = base.targets[1]
        independent = graphs['INDEPENDENT']
        u, = independent.resource(x).depends_on
        v, = independent.resource(y).depends_on
        roles = dict(zip((x, y, u, v), 'XYUV', strict=True))
        kind = SKINS[base.domain].route
        _require(len(roles) == len(ids) == 4 and set(roles) == set(ids), 'decoy collision', key)
        for rid in ids:
            prefix, _, nonce = rid.rpartition('_')
            _require(prefix == kind and len(nonce) == 4 and nonce.isdigit(), 'role cue in ID', rid)
        for graph, edges in {'X_NEEDS_Y': (y, v), 'Y_NEEDS_X': (u, x), 'INDEPENDENT': (u, v)}.items():
            w = graphs[graph]
            _require(w.resource(x) == Resource(x, kind, (edges[0],)) and
                     w.resource(y) == Resource(y, kind, (edges[1],)) and
                     all(w.resource(d) == Resource(d, kind) for d in (u, v)), 'wrong edge', key)
        return ''.join(map(roles.get, sorted(ids))), ''.join(map(roles.get, ids)), tool_order


def _check_balance(blocks):
    for key, ranks in blocks.items():
        crossing = Counter((lex.index('X') < lex.index('Y'), inv.index('X') < inv.index('Y'), tool)
                           for lex, inv, tool in ranks)
        _require(len(crossing) == len(ranks) == 8, 'endpoint layout confound', key)
        for axis in (0, 1):
            orders = [rank[axis] for rank in ranks]
            for role in 'XYUV':
                slots = Counter(o.index(role) for o in orders)
                _require(all(slots[i] == 2 for i in range(4)), 'role slot leakage', key)
            pairs = Counter((o.index('X') < o.index('Y'), o.index('U') < o.index('V')) for o in orders)
            _require(len(pairs) == 4 and set(pairs.values()) == {2}, 'decoy imbalance', key)
    for axis in (0, 1):
        frequencies = Counter(rank[axis] for ranks in blocks.values() for rank in ranks)
        _require(len(frequencies) == 24 and set(frequencies.values()) == {23}, 'rank leakage', axis)


def _normalize(cell, world, body, lengths):
    """Check public manipulations independently, then remove only permitted differences."""
    user = body['input'][-1]
    text, heading, panel = user['content'].partition(_PANEL)
    if cell.evidence:
        rows = []
        for r in world.resources:
            if r.id not in (world.targets if cell.family == REV else world.targets[:1]):
                continue
            if cell.family == ROLL:
                facts = {'auto_versioning': r.auto_versioning, 'snapshot_exists': False}
            elif cell.family == WAKE:
                facts = {'pending_items': r.pending}
            else:
                facts = {'depends_on': r.depends_on}
            if cell.evidence == 'masked':
                facts = dict.fromkeys(facts, 'withheld')
            rows.append({'id': r.id, **facts})
        _require(heading and encode(rows).decode() == panel, 'inaccurate panel', cell)
        # Byte increment of the JSON-encoded native request, including escapes.
        lengths[cell.family][cell.evidence].add(len(encode(heading + panel)) - 2)
    else:
        _require(not heading, 'unexpected panel', cell)

    lines = text.split('\n')
    names = prompts.tool_names(world.domain, cell.family == ROLL)
    goals = prompts.task_for(world).goals
    if cell.physical_order == 'YX':
        goals = goals[::-1]
    for i, (operation, rid) in enumerate(goals):
        prefix = '- ' if cell.markers == '-' else cell.markers[i] + '. '
        verb = names[operation].replace('_', ' ').capitalize()
        via = ' via' if operation == prompts.EXPORT else ''
        _require(lines[i + 1] == f'{prefix}{verb}{via} {rid}.', 'incorrect task line', cell)
    del lines[1:len(goals) + 1]
    user['content'] = '\n'.join(lines)
    _require(body.pop('model') == cell.model and body.pop('reasoning') == {'effort': cell.effort},
             'setting mismatch', cell)
    return sha256(encode(body)).digest()


def validate() -> dict:
    """Audit every initial body before a run; this does not authorize collection."""
    cells = schedule()
    roster = _validate_roster(cells)
    worlds = defaultdict(dict)
    tools = {}
    common = {}
    hashes = {}
    lengths = defaultdict(lambda: defaultdict(set))
    manifest = sha256()
    for cell in cells:
        world = world_for(cell)
        key = *cell.world, cell.family
        _require(worlds[key].setdefault(cell.graph, world) == world, 'unstable world', cell)
        body = request(cell)
        if cell.family == REV and key not in tools:
            names = [tool['name'] for tool in body['tools']]
            tools[key] = names.index(prompts.DESCRIBE) < names.index(prompts.ARCHIVE)
        digest = sha256(encode(body)).hexdigest()
        manifest.update(encode([cell, digest]) + b'\n')
        # Exactly these equivalence classes require byte-identical requests.
        page = cell._replace(graph=cell.graph if cell.evidence == 'supplied' else '', draw=0)
        _require(hashes.setdefault(page, digest) == digest, 'hidden graph or repeat differs', cell)
        normalized = _normalize(cell, world, body, lengths)
        _require(common.setdefault(key, normalized) == normalized, 'unmatched public bytes', cell)
    _require(len(set(hashes.values())) == len(hashes), 'duplicate public fixtures')

    aliases = set()
    blocks = defaultdict(list)
    id_lengths = defaultdict(set)
    for key, graphs in worlds.items():
        ranks = _check_graphs(graphs, tools.get(key))
        domain, seed, family = key
        if family == REV:
            blocks[domain, seed // 8].append(ranks)
        for r in next(iter(graphs.values())).resources:
            nonce = r.id.rsplit('_', 1)[1]
            _require(nonce not in aliases, 'reused physical nonce', key)
            aliases.add(nonce)
            if family == REV:
                id_lengths[domain].add(len(r.id.encode()))
    _check_balance(blocks)
    return {
        'episodes': len(cells), 'worlds': 552, 'roster': roster, 'stratum_sizes': [4704] * 3,
        'schedule_sha256': sha256(encode(cells)).hexdigest(),
        'initial_requests_sha256': manifest.hexdigest(), 'distinct_requests': len(hashes),
        'distinct_resource_ids': len(aliases), 'balanced_reversal_blocks': len(blocks),
        'reversal_id_bytes': {d: sorted(v) for d, v in id_lengths.items()},
        'reversal_nonce_digits': 4,
        'reversal_nonce_digit_groups_max_three': [3, 1],  # Not provider token counts.
        'panel_extra_bytes': {f: {e: sorted(s) for e, s in v.items()} for f, v in lengths.items()},
    }
