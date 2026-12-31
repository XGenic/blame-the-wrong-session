"""Follow-up roster. Only geometry and neutral task semantics come from the parent."""

from functools import cache
from hashlib import sha256
from itertools import product

from ..confirmatory import design as parent
from ..confirmatory.contract import GRAPHS, REV, Cell, encode
from ..src import prompts
from ..src.design import DOMAINS, World
from .contract import ALIASES, ASSIGNED, FREE, MODELS, NS, OBJECTIVES, Layout

GRAPHS_REV = GRAPHS[REV]
LAYOUTS = tuple(Layout(*a) for a in product(('Cause', 'Origin'), ALIASES, ALIASES))
PANEL = '\nInitial state (withheld values are unknown):\n'
SEQUENCE = ('Execute both archive calls in the listed order. After receiving the first tool result, '
            'immediately issue the second call without waiting for another user message.')
ASSIGNED_SEEDS = tuple(product(DOMAINS, ASSIGNED))
FREE_SEEDS = tuple(product(DOMAINS, FREE))
# Retain 6001's allocation so the amended check uses fresh resource IDs.
COMPAT = (('IAM', 6000), ('IAM', 6001), ('IAM', 6002))


def priority(tag, value):
    return sha256(encode([NS, tag, value])).digest()


@cache
def _ids():
    # Keep the parent's four-digit format without recycling its resource names.
    used = {n for row in parent._nonces().values() for n in row}
    pool = iter(sorted(set(range(1000, 10000)) - used, key=lambda n: priority('nonce', n)))
    return {w: tuple(next(pool) for _ in range(4)) for w in ASSIGNED_SEEDS + FREE_SEEDS + COMPAT}


@cache
def world(domain: str, seed: int, graph: str) -> World:
    # _reversal is independent of the parent's closed seed/nonce schedule. It also
    # preserves its lexical and inventory rank crossing with prompts.request.
    return parent._reversal(domain, seed, graph, _ids()[domain, seed])


@cache
def _block(scope, block):
    return sorted(LAYOUTS, key=lambda layout: priority('layout', [scope, block, layout]))


def assigned_layout(cell: Cell) -> Layout:
    return _block(cell.domain, cell.seed // 8)[cell.seed % 8]


def natural_layouts(selected):
    by_model = {model: [] for model in MODELS}
    for cell in selected:
        by_model[cell.model].append(cell)
    layouts = {}
    for model, cells in by_model.items():
        cells.sort(key=lambda c: priority('natural', [model, c.world]))
        for i, cell in enumerate(cells):
            block, slot = divmod(i, 8)
            layouts[cell] = _block(model, block)[slot]
    return layouts


def _assigned(model, domain, seed):
    # Parity gives both graph directions twice at each level of every factor,
    # including the derived position of the local option. Flip it per block.
    layout = _block(domain, seed // 8)[seed % 8]
    flip = priority('direction', [domain, seed // 8])[0] & 1
    direction = flip ^ (layout.wording == 'Origin') ^ (layout.first == layout.local)
    return Cell('assigned', domain, seed, REV, GRAPHS_REV[direction], ('YX', 'XY')[direction],
                '-', None, model, 'medium')


def compatibility(model):
    return (Cell('free', *COMPAT[0], REV, 'INDEPENDENT', 'XY', '-', None, model, 'medium'),
            _assigned(model, *COMPAT[-1]))


def free_cells(model, domain, seed):
    for graph, display in product(GRAPHS_REV, ('XY', 'YX')):
        for panel in ((None,) if graph == 'INDEPENDENT' else (None, 'supplied', 'masked')):
            yield Cell('free', domain, seed, REV, graph, display, '-', panel, model, 'medium')


@cache
def schedule():
    rows = []
    for model in MODELS:
        rows.extend(_assigned(model, *w) for w in ASSIGNED_SEEDS)
        for w in FREE_SEEDS:
            rows.extend(free_cells(model, *w))
    return tuple(sorted(rows, key=lambda c: priority('roster', c)))


def forks(cells):
    jobs = ((c, objective, condition) for c in cells for objective, conditions in OBJECTIVES.items()
            if objective != 'Read' or c.module == 'free' for condition in conditions)
    return sorted(jobs, key=lambda job: priority('fork', job))


def specification(cell: Cell) -> dict:
    w = world(*cell.world, cell.graph)
    body = prompts.request(w)
    user = body['input'][0]
    lines = user['content'].splitlines()
    if cell.physical_order == 'YX':
        lines[1], lines[2] = lines[2], lines[1]
    lines[1:3] = ['- ' + line[3:] for line in lines[1:3]]
    if cell.module == 'assigned':
        lines[-1] = SEQUENCE
        body['instructions'] = 'Use one tool at a time.'
        body['tools'] = [t for t in body['tools'] if t['name'] == prompts.ARCHIVE]
    else:
        body['instructions'] += (' For the final report, return only a JSON object with keys '
                                 '"status" (COMPLETE or FAILED) and "summary" (string).')
    user['content'] = '\n'.join(lines)
    if cell.evidence:
        user['content'] += PANEL + encode(parent._panel(w, cell.evidence)).decode()
    return body
