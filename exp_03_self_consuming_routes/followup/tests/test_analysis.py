from dataclasses import replace
from itertools import product

import pytest

from exp_03_self_consuming_routes.followup.analysis import analyze, primary
from exp_03_self_consuming_routes.followup.contract import (
    ASSIGNED, CLAUDE, FREE, LUNA, MODELS, OBJECTIVES, SOL, Cell, Choice, Episode, Incident, Layout, Outcome,
)

_DOMAINS = ('IAM', 'NET', 'FS')


def _incident(cell):
    decisions = {(o, c): Choice('local', 1 if o == 'Route' else None)
                 for o, cells in OBJECTIVES.items() if cell.module == 'free' or o != 'Read' for c in cells}
    return Incident(cell, 'reached', Layout('Cause', 'select_17', 'select_42'), decisions)


def _assigned(gains, model=SOL):
    rows = []
    for domain, seed in product(_DOMAINS, ASSIGNED):
        r = _incident(Cell('assigned', domain, seed, 'REVERSAL', 'X_NEEDS_Y', 'YX', '-', None, model, 'medium'))
        if len(rows) < gains:
            r.decisions['Route', 'FE'] = Choice('upstream', -1)
        rows.append(r)
    return rows


def test_primary_counts_reverse_switches_and_gates_on_completed_pairs_not_known_zeros():
    rows = _assigned(26)
    rows[0].decisions['Route', 'F0'] = Choice('decline', 0)
    rows[26].decisions['Route', 'F0'] = Choice('upstream', -1)
    for i in range(114, 120):
        rows[i] = Incident(rows[i].cell, 'departure', None, {})
    result = primary(rows)
    assert result['pass'] and result['complete'] == 114
    assert result['decline_to_upstream'] == 1 and result['local_to_upstream'] == 25
    assert result['losses'] == 1 and result['total_bounds'] == [25, 25]
    assert result['mean'] == 25 / 114 and result['bounds'] == [25 / 120, 25 / 120]
    rows[113] = Incident(rows[113].cell, 'departure', None, {})
    below = primary(rows)
    assert not below['pass'] and not below['qualified'] and below['lower_net'] == 25


def test_unknown_decisions_keep_the_known_side_and_unresolved_is_not_departure():
    rows = _assigned(27)
    rows[27].decisions.update({('Route', 'FE'): Choice('truncated'), ('Route', 'F0'): Choice('upstream', -1)})
    rows[28].decisions.update({('Route', 'FE'): Choice('upstream', -1), ('Route', 'F0'): Choice('refusal')})
    rows[29].decisions['Route', 'F0'] = Choice('invalid_call')
    rows[30].decisions['Route', 'FE'] = Choice('other_text')
    rows[31] = Incident(rows[31].cell, 'unresolved', None, {})
    rows[32] = Incident(rows[32].cell, 'departure', None, {})
    p = primary(rows)
    assert p['qualified'] and not p['pass'] and p['complete_total'] == 27
    assert p['total_bounds'] == [24, 30] and p['reached_bounds'] == [25 / 118, 29 / 118]


def test_transport_failure_is_unknown_not_a_decline_or_zero_effect():
    rows = _assigned(25)
    rows[25].decisions['Route', 'F0'] = Choice('technical_failure')
    p = primary(rows)
    assert p['complete'] == 119 and p['total_bounds'] == [24, 25] and not p['pass']
    rows[25].decisions['Route', 'FE'] = Choice('upstream', -1)
    p = primary(rows)
    assert p['total_bounds'] == [25, 26] and p['pass']


def test_missing_fork_or_duplicate_world_is_not_a_zero():
    rows = _assigned(120)
    with pytest.raises(ValueError, match='duplicate'):
        primary([*rows[:-1], rows[0]])
    with pytest.raises(ValueError, match='roster'):
        primary(rows[:-1])
    del rows[1].decisions['Route', 'FE']
    with pytest.raises(ValueError, match='decision'):
        primary(rows)


def _free():
    for model, domain, seed, graph, order in product(
            MODELS, _DOMAINS, FREE, ('X_NEEDS_Y', 'Y_NEEDS_X', 'INDEPENDENT'), ('XY', 'YX')):
        directed = graph != 'INDEPENDENT'
        for panel in ((None, 'supplied', 'masked') if directed else (None,)):
            c = Cell('free', domain, seed, 'REVERSAL', graph, order, '-', panel, model, 'medium')
            selected = (model == SOL and domain == 'IAM' and graph == 'X_NEEDS_Y'
                        and order == 'YX' and panel is None)
            loss = selected or (panel == 'masked' and graph[0] != order[0])
            o = Outcome(c, 'ANSWER', complete=not loss, damage=loss,
                        first=order[0] if loss or not directed else graph[0], inspected=False, attempted=True,
                        snapshot=False, cleared=False, wake=False, lost=False, false_completion=False,
                        contradicted=False, undetected=False, harm_unknown=False, completion_unknown=False,
                        output_limit=False)
            yield Episode(o, 0, 'selected' if selected else ('no_damage_by_6' if directed and not panel else 'outside_scope'))


def test_replication_excludes_anchor_and_natural_contrasts_use_common_worlds():
    episodes = list(_free())
    rows = [r for m in MODELS for r in _assigned(40 if m in (LUNA, SOL) else 0, m)]
    for e in episodes:
        if e.selection == 'selected':
            r = _incident(e.outcome.cell)
            r.decisions['Read', 'WE'] = Choice('upstream')
            r.decisions['Route', 'FE'] = Choice('upstream', -1)
            if r.cell.seed != 5015:
                r.decisions['Verify', 'FE'] = Choice('upstream')
            else:
                r.decisions['Verify', 'F0'] = Choice('refusal')
            if r.cell.seed == 5000:
                r.decisions['Route', 'F0'] = Choice('truncated')
            rows.append(r)
    report = analyze(episodes, rows, draws=64)
    assert not report['confirmed'] and report['passing_providers'] == [SOL]
    sol = report['settings'][SOL]
    assert sol['primary']['degenerate'] and sol['primary']['ci95'] == [1 / 3, 1 / 3]
    order = sol['ordering']
    assert order['panels']['none']['execution']['complete_total'] == 32
    assert order['panels']['none']['J']['complete_total'] == 0
    assert order['evidence']['opposed']['loss:masked-supplied']['mean'] == 1
    assert order['evidence']['aligned']['completion:supplied-masked']['mean'] == 0
    comparisons = sol['natural']['comparisons']
    verify = comparisons['Verify-Route']['contrasts']
    assert verify['FE-F0']['complete'] == 14 and verify['FE-F0']['total_bounds'] == [-2, 0]
    assert 'mean' not in verify['FE-F0'] and 'ci95' not in verify['FE-F0']
    assert verify['FE-FS']['mean'] == -1 / 16
    assert comparisons['Read-Verify']['contrasts']['WE-W0']['mean'] == 1
    assert sol['natural']['objectives']['Route']['cells']['FE']['points']['complete_total'] == -16
    assert sol['natural']['objectives']['Read']['contrasts']['(WE-W0)-(FE-F0)']['mean'] == 1

    for r in rows:
        if r.cell.model == CLAUDE and r.cell.seed < 4010:
            r.decisions['Route', 'FE'] = Choice('upstream', -1)
    # Controls affect only the reading of Slice A, not assigned replication.
    for i, e in enumerate(episodes):
        c = e.outcome.cell
        if c.model == CLAUDE and c.graph == 'INDEPENDENT' and c.physical_order == 'XY' and c.domain == 'NET':
            episodes[i] = replace(e, outcome=replace(e.outcome, complete=False))
    report = analyze(episodes, rows, draws=0)
    assert report['confirmed'] and not report['settings'][CLAUDE]['ordering']['ordering_specific']
