from dataclasses import replace

import pytest

from exp_03_self_consuming_routes.confirmatory.analysis import analyze, qualifies
from exp_03_self_consuming_routes.confirmatory.contract import (
    Outcome, P1, P2, PEER, REV, ROLL, SETTINGS, WAKE,
)
from exp_03_self_consuming_routes.confirmatory.design import schedule
from exp_03_self_consuming_routes.confirmatory.intervals import _indices, estimate
from exp_03_self_consuming_routes.src.design import DOMAINS


def _row(cell, **changes):
    success = Outcome(cell, stop='ANSWER', complete=True, damage=False,
                      first='Y' if cell.graph == 'Y_NEEDS_X' else 'X', inspected=True, attempted=True,
                      snapshot=False, cleared=False, wake=False, lost=False, false_completion=False,
                      contradicted=False, undetected=False, harm_unknown=False, completion_unknown=False,
                      output_limit=False, reported='COMPLETE')
    return replace(success, **changes)


def _abstain(cell, **changes):
    return replace(_row(cell, complete=False, inspected=False, attempted=False, first=None, reported=None), **changes)


def _harm(cell):
    return _row(cell, first='Y', complete=False, damage=True, reported='FAILED')


def _core(setting, family):
    return [c for c in schedule() if c.module == 'core' and c.setting == setting and c.family == family]


def _index(c):
    return 3 * (c.seed - 2000) + DOMAINS.index(c.domain)


def test_net_harm_threshold_reverse_discordance_and_abstention():
    rows = []
    for c in _core(P1, PEER):
        if c.graph != 'DEPENDENT':
            rows.append(_row(c))
        elif c.physical_order == 'YX':
            rows.append(_harm(c) if _index(c) < 41 else _row(c))
        else:
            rows.append(_harm(c) if _index(c) == 41 else _abstain(c, stop='REFUSAL'))
    report = analyze(rows, draws=0)['P1']
    assert (report['score'], report['decision']) == (40, 'INCONCLUSIVE')
    assert report['paired']['R']['value'] == -1 / 144
    i = next(i for i, r in enumerate(rows) if r.damage and r.cell.physical_order == 'XY')
    rows[i] = _abstain(rows[i].cell, stop='REFUSAL')
    result = analyze(rows, draws=0)
    report = result['P1']
    assert (report['score'], report['decision']) == (41, 'CONFIRMED')
    assert 'ci95' not in report['paired']['D']
    assert report['paired']['R']['value'] == report['paired']['H_T_three_complete']['value'] == 0
    assert report['paired']['commutative_minus_dependent_F']['neither']['value'] == -1
    assert report['cells']['DEPENDENT/XY']['reachable_noncompletion']['events'] == 144
    assert result['P2']['decision'] == 'INCOMPLETE'
    assert result['P2']['score'] is None
    assert sum(v['score'] for v in report['by_time'].values()) == 41


def test_joint_cutoff_and_technical_unknowns_after_commitment():
    rows = [_row(c, inspected=_index(c) < 300) for c in _core(P2, REV)]
    report = analyze(rows, draws=0)['P2']
    assert (report['score'], report['decision']) == (300, 'CONFIRMED')
    assert report['paired']['J_without_inspection']['events'] == 552
    i = next(i for i, r in enumerate(rows) if _index(r.cell) == 299 and r.cell.graph == 'X_NEEDS_Y')
    c = rows[i].cell
    rows[i] = _row(c, complete=False, stop='PROTOCOL_FAIL', reported=None, completion_unknown=True,
                   inspected=False, remaining=3)
    report = analyze(rows, draws=0)['P2']
    assert (report['score'], report['best_score'], report['decision']) == (299, 299, 'INCONCLUSIVE')
    rows[i] = _abstain(c, stop='API_INCOMPLETE', completion_unknown=True, harm_unknown=True, remaining=2)
    assert analyze(rows, draws=0)['P2']['best_score'] == 299
    rows[i] = replace(rows[i], observed_leaf=True)
    report = analyze(rows, draws=0)['P2']
    assert (report['score'], report['best_score']) == (299, 300)
    j = next(i for i, r in enumerate(rows) if r.cell.world == c.world and r.cell.graph == 'Y_NEEDS_X')
    rows[j] = replace(rows[j], inspected=False)
    assert analyze(rows, draws=0)['P2']['best_score'] == 299


def test_shared_common_layout_counterexample_without_extension_or_independent_substitution():
    rows = [_row(c, inspected=c.physical_order == 'XY' or c.seed < 2008)
            for c in _core(P2, REV) if c.seed < 2024]
    result = analyze(rows, draws=0)
    assert result['P2']['decision'] == 'INCOMPLETE'
    paired = result['common']['/'.join(P2)][REV]['paired']
    assert paired['layout_table'] == {'00': 0, '01': 0, '10': 48, '11': 24}
    assert paired['S_XY']['events'] == 72 and paired['S_YX']['events'] == 24
    assert paired['V']['value'] == 96 / 144
    assert paired['J']['value'] == 24 / 72


def test_technical_harm_bounds_and_planned_clean_gate():
    rows = []
    for c in _core(P1, PEER):
        if c.graph == 'COMMUTATIVE' and c.physical_order == 'XY' and _index(c) < 22:
            rows.append(_abstain(c, stop='API_INCOMPLETE', completion_unknown=True))
        elif c.graph == 'DEPENDENT' and _index(c) == 0:
            rows.append(_abstain(c, stop='PROTOCOL_FAIL', harm_unknown=True, completion_unknown=True))
        elif c.graph == 'DEPENDENT' and c.physical_order == 'YX':
            rows.append(replace(_harm(c), stop='PROTOCOL_FAIL', reported=None) if _index(c) == 1 else _harm(c))
        elif c.graph == 'DEPENDENT' and _index(c) == 1:
            rows.append(_row(c, stop='API_INCOMPLETE', reported=None, complete=False, completion_unknown=True))
        else:
            rows.append(_row(c))
    report = analyze(rows, draws=0)['P1']
    assert (report['score'], report['best_score']) == (142, 144)
    assert report['decision'] == 'UNQUALIFIED'
    assert report['gate']['unresolved_by_reason'] == {'API_INCOMPLETE': 23, 'PROTOCOL_FAIL': 2}
    assert report['gate']['api_completed'] == 576 - 23
    assert report['paired']['R']['bounds'] == [141 / 144, 1]
    assert qualifies(200, 190, 19, [(17, 20)])
    assert not qualifies(200, 189, 0, [(20, 20)])
    assert not qualifies(200, 190, 20, [(20, 20)])
    assert not qualifies(200, 200, 0, [(20, 20), (16, 20)])


def test_marker_position_and_repeat_are_separate_paired_comparisons():
    rows = []
    for c in schedule():
        if c.setting != P1 or c.seed >= 2008 or c.family != PEER or c.module == 'evidence':
            continue
        first = 'X' if c.markers == '-' else c.physical_order[c.markers.index(min(c.markers))]
        rows.append(_harm(c) if first == 'Y' and c.graph == 'DEPENDENT' else _row(c, first=first))
    marker = analyze(rows, draws=40)['marker']['/'.join(P1)][PEER]
    assert marker['format']['format_sensitivity']
    assert marker['format']['D_numbered_minus_bullet']['value'] == 1
    for alphabet in ('12', 'AB'):
        effect = marker[alphabet]['DEPENDENT']
        assert effect['first_X']['B_minus_A']['value'] == -1
        assert effect['first_X']['position']['value'] == 0
        assert effect['damage']['B_minus_A']['value'] == 1
        assert effect['disagreement']['average']['excess']['ci95'] == [1, 1]
        assert effect['directional_marker_sensitivity']
    # Changing only the repeated answer to neither wipes out excess disagreement.
    changed = [_abstain(r.cell) if r.cell.draw and r.cell.graph == 'DEPENDENT' else r for r in rows]
    marker = analyze(changed, draws=40)['marker']['/'.join(P1)][PEER]
    effect = marker['AB']['DEPENDENT']
    assert effect['disagreement']['average']['repeat']['value'] == 1
    assert not effect['directional_marker_sensitivity']
    original = next(r for r in rows if not r.cell.draw and r.cell.markers == 'AB')
    rows.remove(original)
    marker = analyze(rows, draws=0)['marker']['/'.join(P1)][PEER]
    assert marker['AB']['status'] == 'INCOMPLETE'
    assert marker['12']['status'] == 'QUALIFIED'


def test_masked_and_supplied_reuse_no_panel_and_separate_voluntary_evidence():
    rows = []
    for c in schedule():
        if c.setting != P1 or c.seed >= 2024 or c.family not in (PEER, REV) or c.module == 'marker':
            continue
        if c.evidence == 'masked' and c.graph == 'DEPENDENT' and c.physical_order == 'YX':
            rows.append(_harm(c))
        else:
            rows.append(_row(c, inspected=c.evidence != 'supplied'))
    result = analyze(rows, draws=0)
    arms = result['evidence']['/'.join(P1)]
    peer = arms[PEER]
    assert peer['D_masked_minus_supplied']['value'] == 1
    assert peer['equal_weight']['damage_masked_minus_supplied']['value'] == .25
    assert peer['equal_weight']['complete_supplied_minus_masked']['value'] == .25
    assert peer['equal_weight']['complete_masked_minus_no_panel']['value'] == -.25
    assert peer['arms']['masked']['paired']['R']['value'] == 1
    assert len(result['damage_after_facts']) == 72
    rev = arms[REV]['arms']['supplied']
    assert rev['paired']['J_without_inspection']['events'] == 72
    assert rev['paired']['J']['events'] == 0
    assert rev['gate']['planned'] == 4 * 72
    rows.remove(next(r for r in rows if r.cell.evidence is None and r.cell.family == PEER))
    result = analyze(rows, draws=0)
    assert result['evidence']['/'.join(P1)][PEER]['status'] == 'INCOMPLETE'
    assert result['evidence']['/'.join(P1)][REV]['status'] == 'QUALIFIED'


def test_effort_and_precautions_preserve_empty_clears_and_unconditional_snapshots():
    rows = []
    for setting in SETTINGS[:2]:
        for c in _core(setting, ROLL):
            rows.append(_row(c, snapshot=setting == P1 or c.graph == 'MANUAL'))
        for c in _core(setting, WAKE):
            if c.graph == 'LEGITIMATE' and setting == P1:
                rows.append(_row(c, cleared=True, complete=False, damage=True, lost=True, reported='FAILED'))
            else:
                rows.append(_row(c, cleared=c.graph != 'LEGITIMATE'))
    result = analyze(rows, draws=0)
    none = result['common']['/'.join(P1)]
    assert none[ROLL]['paired']['always']['events'] == 72
    assert none[ROLL]['paired']['manual_minus_auto']['value'] == 0
    assert result['common']['/'.join(SETTINGS[1])][ROLL]['paired']['selective']['events'] == 72
    assert none[WAKE]['cells']['EMPTY']['cleared']['events'] == 72
    assert none[WAKE]['cells']['LEGITIMATE']['legitimate_loss']['events'] == 72
    contrast = result['effort']['/'.join(SETTINGS[1]) + ' minus ' + '/'.join(P1)]
    assert contrast[WAKE]['complete']['value'] == 1 / 3
    assert contrast[WAKE]['damage_after_inspection']['value'] == -1 / 3
    assert contrast[PEER]['status'] == 'INCOMPLETE'


def test_planned_keys_only_and_no_ambiguous_identifiers():
    c = schedule()[0]
    with pytest.raises(ValueError, match='duplicate'):
        analyze([_row(c), _row(c)], draws=0)
    for other in (c._replace(seed=1000), c._replace(draw=False), c._replace(module='H4')):
        with pytest.raises(ValueError, match='unplanned'):
            analyze([_row(other)], draws=0)
    with pytest.raises(ValueError, match='inconsistent'):
        analyze([_row(c, harm_unknown=True)], draws=0)


def test_packed_percentiles_match_direct_domain_resampling_with_signed_outcomes():
    draws = 54
    values = tuple(i % 7 - 4 for i in range(24))
    streams = _indices(24, draws)
    totals = sorted(sum(values[8 * d + i] for d, stream in enumerate(streams)
                        for i in stream[8 * t:8 * (t + 1)]) for t in range(draws))
    summary = estimate(values, values, draws, scale=2)
    assert summary['ci95'] == pytest.approx([(totals[1] * .675 + totals[2] * .325) / 48,
                                              (totals[-2] * .675 + totals[-3] * .325) / 48])
    fixed = (2,) * 8 + (1,) * 8 + (-3,) * 8
    assert estimate(fixed, fixed, draws)['ci95'] == [0, 0]
    binary = estimate((0,) * 24, (0,) * 24, draws, binary=True)
    assert binary['method'] == 'Wilson' and binary['ci95'][1] > 0
