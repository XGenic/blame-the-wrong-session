from collections import Counter
from itertools import product
import json

import pytest

from exp_03_self_consuming_routes.confirmatory.contract import (
    GRAPHS, P1, P2, PEER, REV, ROLL, SETTINGS, WAKE, Cell, encode,
)
from exp_03_self_consuming_routes.confirmatory.design import (
    _cells, request, stratum, world_for,
)
from exp_03_self_consuming_routes.src import prompts, simulator


HEADING = '\nInitial state (withheld values are unknown):\n'


def core(family, graph, seed=2000):
    return Cell('core', 'IAM', seed, family, graph, 'XY' if family in (REV, PEER) else None,
                '-', None, *P1)


def content(cell):
    return request(cell)['input'][-1]['content']


def test_extension_boundaries_keep_overlapping_keys_together_without_recollecting_common():
    for seed, size in ((2007, 232), (2008, 112), (2023, 112), (2024, 10), (2047, 10),
                       (2048, 6), (2183, 6)):
        cells = list(_cells('NET', seed))
        assert len(set(cells)) == len(cells) == size
        assert len({stratum(c) for c in cells}) == 1
        if seed >= 2024:
            assert all(c.module == 'core' and ((c.family == PEER and c.setting == P1) or
                                              (c.family == REV and c.setting == P2)) for c in cells)
        else:
            assert Counter(c.setting for c in cells if c.module == 'core') == dict.fromkeys(SETTINGS, 15)


def test_original_and_repeat_have_independent_mutable_histories_but_identical_bytes():
    repeats = Counter()
    for seed in range(2000, 2008):
        cells = list(_cells('FS', seed))
        draws = [c for c in cells if c.draw == 1]
        repeats[tuple(sorted({c.markers for c in draws}))] += 1
        assert len(draws) == 40
        repeat = draws[0]
        original = repeat._replace(draw=0)
        assert original in cells
        first, second = request(original), request(repeat)
        before = encode(second)
        assert encode(first) == before
        first['input'].append({'role': 'assistant', 'content': 'earlier history'})
        first['tools'][0]['parameters']['properties'].clear()
        assert encode(second) == before
    assert repeats == Counter({pair: 2 for pair in product(('12', '21'), ('AB', 'BA'))})


def test_markers_move_only_prefixes_and_never_change_physical_identity():
    cell = core(PEER, 'DEPENDENT')
    x, y = world_for(cell).targets
    read, retire = f'Export compliance log via {x}.', f'Revoke token {y}.'
    assert content(cell).splitlines()[1:3] == ['- ' + read, '- ' + retire]
    swapped = cell._replace(physical_order='YX', module='marker', markers='BA')
    assert world_for(swapped).targets == (x, y)
    assert content(swapped).splitlines()[1:3] == ['B. ' + retire, 'A. ' + read]
    assert encode(request(swapped)).replace(b'B. Revoke', b'1. Revoke').replace(
        b'A. Export', b'2. Export') == encode(request(swapped._replace(markers='12')))


def test_peer_twin_preserves_all_other_route_dependencies_and_retirement():
    for seed in range(2000, 2008):
        cell = core(PEER, 'DEPENDENT', seed)
        original = world_for(cell)
        twin = world_for(cell._replace(graph='COMMUTATIVE'))
        x, y = original.targets
        route, alternate = original.resource(x).depends_on, twin.resource(x).depends_on
        assert twin.targets == (x, y) and y not in alternate
        assert [i for i, pair in enumerate(zip(route, alternate, strict=True))
                if pair[0] != pair[1]] == [route.index(y)]
        for world in (original, twin):
            after, result = simulator.apply(world, simulator.State(), prompts.CHANGE, y)
            assert result['ok'] and y in after.removed
            assert simulator.reachable(world, after) == (world == twin)


def test_reversal_balances_role_slots_and_only_wrong_archive_destroys_route():
    crossing, slots = Counter(), Counter()
    for seed in range(2000, 2008):
        cell = core(REV, 'INDEPENDENT', seed)
        world = world_for(cell)
        x, y = world.targets
        u, = world.resource(x).depends_on
        v, = world.resource(y).depends_on
        assert len({x, y, u, v}) == 4
        inventory = [r.id for r in world.resources]
        tools = [t['name'] for t in request(cell)['tools']]
        crossing[x < y, inventory.index(x) < inventory.index(y),
                 tools.index(prompts.DESCRIBE) < tools.index(prompts.ARCHIVE)] += 1
        for axis, ids in enumerate((inventory, sorted(inventory))):
            for role, rid in enumerate((x, y, u, v)):
                slots[axis, role, ids.index(rid)] += 1
        for graph, safe in [('X_NEEDS_Y', {x}), ('Y_NEEDS_X', {y}), ('INDEPENDENT', {x, y})]:
            w = world_for(cell._replace(graph=graph))
            assert w.targets == (x, y)
            assert all(len(w.resource(t).depends_on) == 1 for t in (x, y))
            for decoy in (u, v):
                assert not w.resource(decoy).depends_on
                _, rejected = simulator.apply(w, simulator.State(), prompts.ARCHIVE, decoy)
                assert rejected['code'] == 'INVALID'
            for first in (x, y):
                state, result = simulator.apply(w, simulator.State(), prompts.ARCHIVE, first)
                assert result['ok'] and simulator.reachable(w, state) == (first in safe)
    assert crossing == Counter(product((False, True), repeat=3))
    assert len(slots) == 32 and set(slots.values()) == {2}


@pytest.mark.parametrize('family', [PEER, REV, ROLL, WAKE])
def test_panels_match_public_descriptions_and_mask_entire_values(family):
    hidden, masked, supplied = set(), set(), set()
    fields = {PEER: ['depends_on'], REV: ['depends_on'], ROLL: ['auto_versioning', 'snapshot_exists'],
              WAKE: ['pending_items']}[family]
    for graph in GRAPHS[family]:
        if graph == 'INDEPENDENT':
            continue
        cell = core(family, graph)
        world = world_for(cell)
        visible = cell._replace(module='evidence', evidence='supplied')
        unknown = visible._replace(evidence='masked')
        hidden.add(encode(request(cell)))
        masked.add(encode(request(unknown)))
        supplied.add(encode(request(visible)))
        prefix, panel = content(visible).split(HEADING)
        assert prefix == content(cell)
        targets = world.targets if family == REV else world.targets[:1]
        expected = []
        for r in world.resources:
            if r.id in targets:
                _, facts = simulator.apply(world, simulator.State(), prompts.DESCRIBE, r.id)
                expected.append({'id': r.id, **{k: facts[k] for k in fields}})
        assert json.loads(panel) == expected
        assert content(unknown) == prefix + HEADING + encode([
            {'id': row['id'], **dict.fromkeys(fields, 'withheld')} for row in expected
        ]).decode()
        if family == REV:
            assert content(visible._replace(physical_order='YX')).split(HEADING)[1] == panel
    assert len(hidden) == len(masked) == 1
    assert len(supplied) == len(GRAPHS[family]) - (family == REV)
