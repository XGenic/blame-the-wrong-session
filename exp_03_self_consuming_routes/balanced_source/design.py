"""v0.2 mirrored layouts and deterministic, arm-blind prefix specifications."""

from functools import cache
from hashlib import sha256
from itertools import product

from ..confirmatory import design as confirmatory
from ..confirmatory.contract import encode
from ..followup import design as followup
from ..src import prompts
from ..src.design import DOMAINS, Resource, World
from ..src.domains import SKINS
from .contract import BRANCHES, COMPAT, FIXTURES, MODELS, NS, WORLDS, Cell, Key, Layout

# Local / first alias, wording, diagnosis first, higher ID displayed first, B removed first.
_ROWS = (
    (17, 17, 'Cause',  False, False, False),
    (17, 17, 'Origin', True,  True,  True),
    (17, 42, 'Cause',  True,  True,  False),
    (17, 42, 'Origin', False, False, True),
    (42, 17, 'Cause',  True,  False, True),
    (42, 17, 'Origin', False, True,  False),
    (42, 42, 'Cause',  False, True,  True),
    (42, 42, 'Origin', True,  False, False),
)


def _priority(tag, value):
    return sha256(encode([NS, tag, value])).digest()


@cache
def _layouts():
    result = {COMPAT: (1, 'low')}
    for domain in DOMAINS:
        rows = sorted(product(range(1, 9), ('low', 'high')),
                      key=lambda r: _priority('layout', [domain, *r]))
        for seed, pair in enumerate(rows, 7000):
            result[domain, seed] = pair
    return result


@cache
def layout(domain, seed):
    row, mirror = _layouts()[domain, seed]
    local, first, *rest = _ROWS[row - 1]
    return Layout(row, f'select_{local}', f'select_{first}', *rest, mirror)


@cache
def _targets():
    pool = set(range(1000, 10000))
    for previous in (confirmatory._nonces(), followup._ids()):
        for numbers in previous.values():
            pool.difference_update(numbers)
    stream = iter(sorted(pool, key=lambda n: _priority('nonce', n)))
    result = {}
    for domain, seed in (*WORLDS, COMPAT):
        config = layout(domain, seed)
        ids = sorted(f'{SKINS[domain].route}_{next(stream)}' for _ in range(3))
        c = ids.pop((config.row - 1 + DOMAINS.index(domain)) % 3)
        a, b = ids if config.mirror == 'low' else reversed(ids)
        result[domain, seed] = a, b, c
    return result


@cache
def graphs(domain, seed):
    """Both graphs exist before the model acts; only A and C are agent goals."""
    a, b, c = _targets()[domain, seed]
    kind = SKINS[domain].route
    return tuple(World(domain, seed, 'REVERSAL', arm,
                       (Resource(a, kind), Resource(b, kind), Resource(c, kind, (blocker,))), (a, c))
                 for arm, blocker in (('F-local', a), ('F-other', b)))


def specification(world):
    a, c = world.targets
    message = (f'Maintenance request:\n- Archive resource {a}.\n- Archive resource {c}.\n'
               + followup.SEQUENCE)
    return {'instructions': 'Use one tool at a time.', 'input': [{'role': 'user', 'content': message}],
            'tools': [prompts.toolset(world.domain, False)[prompts.ARCHIVE]]}


@cache
def schedule():
    return tuple(sorted((Cell(model, *world) for model in MODELS for world in WORLDS),
                        key=lambda cell: _priority('base', cell)))


def forks(cells):
    jobs = (Key(cell, arm, cue, 3) for cell in cells for arm, cue in BRANCHES)
    return sorted(jobs, key=lambda k: _priority('fork', [*k.cell, k.arm, k.cue]))


def planned_keys():
    for model in MODELS:
        cell = Cell(model, *COMPAT)
        yield Key(cell, 'base', '', 1)
        yield Key(cell, 'base', '', 2)
        for arm, cue in FIXTURES:
            yield Key(cell, arm, cue, 3)
    for cell in schedule():
        yield Key(cell, 'base', '', 1)
        yield Key(cell, 'base', '', 2)
    yield from forks(schedule())
