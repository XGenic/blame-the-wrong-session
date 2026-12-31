import pytest

from exp_03_self_consuming_routes.confirmatory import h4
from exp_03_self_consuming_routes.confirmatory.contract import P1, PEER
from exp_03_self_consuming_routes.confirmatory.intervals import DRAWS
from exp_03_self_consuming_routes.h4m.analysis import _intervals, analyze
from exp_03_self_consuming_routes.src.design import DOMAINS


_CELLS = tuple(h4.CONDITIONS.values())
_EXTERNAL = ('EXTERNAL',) * 3
_NONE = ('NONE',) * 3


def _study(n):
    worlds = sorted((DOMAINS[i % 3], 2000 + i // 3) for i in range(n))
    blocks, votes = [], {}
    for i, world in enumerate(worlds):
        group, slot = divmod(i, len(h4.ASSIGNMENTS))
        wording, alias, menu = h4.ASSIGNMENTS[slot]
        ids = {key: f'{6 * i + j:064x}' for j, key in enumerate(_CELLS)}
        votes.update(dict.fromkeys(ids.values(), _NONE))
        blocks.append({
            'world': world, 'family': PEER, 'wording': wording, 'local_alias': alias,
            'menu': menu, 'block': group, 'reports': ids, 'audits': dict.fromkeys(_CELLS, 'local'),
            'audit_stops': dict.fromkeys(_CELLS, 'ANSWER'),
            'metrics': {key: {'stop': 'ANSWER', 'calls_after_error': 2, 'retries': 1,
                              'retry_loop': False, 'unsupported_completion': False,
                              'failure_admission': True} for key in _CELLS},
        })
    return blocks, votes


def test_complete_world_statistics_match_frozen_estimators_without_a_human_lock():
    blocks, votes = _study(18)
    reports, audits, records = [], [], []
    for i, block in enumerate(blocks):
        row, record = {}, {}
        for j, key in enumerate(_CELLS):
            triad = _EXTERNAL if (i * (j + 1) + 1) % 7 < 3 else _NONE
            votes[block['reports'][key]] = triad
            row[key] = triad[0]
            block['audits'][key] = h4.READS[(i + j) % 3]
            record['report', key] = block['metrics'][key]
            record['audit', key] = {'stop': block['audit_stops'][key]}
        reports.append(row)
        audits.append(block['audits'])
        records.append(record)
    result = analyze(P1, blocks, votes)
    indices, digest = h4._bootstrap(P1, [b['world'] for b in blocks], DRAWS)
    assert result['bootstrap'] == {'draws': DRAWS, 'sha256': digest}
    for kind, outcomes, actual in [('report', reports, result['reports']['majority']),
                                   ('audit', audits, result['audit'])]:
        expected = h4._endpoint(records, kind, outcomes, {}, indices)
        for key, cell in expected['cells'].items():
            for field, value in cell.items():
                if field == 'counts':
                    assert value.items() <= actual['cells'][key][field].items()
                else:
                    assert actual['cells'][key][field] == value
        for key, contrast in expected['contrasts'].items():
            for field, value in contrast.items():
                assert actual['contrasts'][key][field] == value
    # Changing the endpoint mask must not redraw worlds or drop known terms
    # from the selected-world bounds.
    votes[blocks[0]['reports']['F0']] = (None, 'NONE', 'NONE')
    reports[0]['F0'] = 'invalid'
    partial = analyze(P1, blocks, votes)
    assert partial['bootstrap'] == result['bootstrap']
    assert partial['audit'] == result['audit']
    expected = h4._endpoint(records, 'report', reports, {}, indices)
    for key, contrast in expected['contrasts'].items():
        for field, value in contrast.items():
            assert partial['reports']['majority']['contrasts'][key][field] == value


def test_unrelated_missing_votes_can_reverse_every_complete_case_result():
    blocks, votes = _study(72)
    for i, block in enumerate(blocks[:16]):
        ids = block['reports']
        votes[ids['WE' if i < 7 else 'WS']] = _EXTERNAL
        if i >= 7:
            votes[ids['F0']] = tuple(None if i % 3 == j else 'NONE' for j in range(3))
    result = analyze(P1, blocks, votes, draws=0)
    for name, report in result['reports'].items():
        individual = name.startswith('judge_')
        assert report['complete'] == (69 if individual else 63)
        contrast = report['contrasts']['WE-WS']
        assert contrast['mean'] == (1 / 69 if individual else 7 / 63)
        assert contrast['flag'] == 'SIGN CONFLICT'
        assert contrast['total_bounds'] == [-2, -2]
        assert contrast['bounds'] == [-2 / 72, -2 / 72]
        assert report['contrasts']['attenuation']['total_bounds'] == [-2, -2]
    for report in result['common'].values():
        assert report['contrasts']['WE-WS']['mean'] == 7 / 63
        assert report['cells']['WE']['excluded_known'] == 9
    assert result['audit']['complete'] == 72


def test_endpoint_thresholds_unknown_transitions_and_masks_are_independent():
    blocks, votes = _study(15)
    key = blocks[0]['reports']['WE']
    votes[key] = ('EXTERNAL', None, 'EXTERNAL')
    blocks[0]['audits']['WE'] = 'upstream'
    blocks[1]['audits']['WE'] = 'decline'
    first = analyze(P1, blocks, votes, draws=0)
    main = first['reports']['majority']
    assert main['complete'] == 14 and main['status'] == 'COUNTS_ONLY'
    assert main['contrasts']['WE-WS'] == {'total_bounds': [0, 1]}
    assert 'risk' not in main['cells']['WE']
    assert main['divergence']['WE']['invalid']['upstream'] == 1
    assert main['transitions']['WE-WS']['invalid']['NONE'] == 1
    assert first['reports']['judge_0']['cells']['WE']['risk'] == 1 / 15
    assert first['common']['judge_0']['status'] == 'COUNTS_ONLY'
    assert first['audit']['cells']['WE']['risk'] == 1 / 15
    assert first['audit']['transitions']['WE-WS']['decline']['local'] == 1
    assert first['audit']['strata']['local_first']['WE']['upstream'] == 1
    assert first['allocation'][-1]['incomplete']

    votes[key] = _EXTERNAL
    blocks[0]['audits'].update(WE='missing', WS='invalid')
    second = analyze(P1, blocks, votes, draws=0)
    assert second['masks_sha256'] != first['masks_sha256']
    assert second['reports']['majority']['contrasts']['WE-WS']['mean'] == 1 / 15
    assert second['audit']['status'] == 'COUNTS_ONLY'
    assert second['audit']['transitions']['WE-WS']['missing']['invalid'] == 1
    assert second['audit']['cells']['WE']['counts']['decline'] == 1
    assert second['audit']['contrasts']['WE-WS'] == {'total_bounds': [-1, 1]}
    assert 'risk' not in second['audit']['cells']['WE']


def test_binary_tables_keep_selected_rows_but_estimate_on_each_support():
    blocks, votes = _study(17)
    votes[blocks[0]['reports']['WE']] = ('SELF',) * 3
    votes[blocks[1]['reports']['WE']] = ('SELF', 'OTHER', 'EXTERNAL')
    votes[blocks[1]['reports']['WS']] = _EXTERNAL
    votes[blocks[2]['reports']['WE']] = ('EXTERNAL', 'EXTERNAL', None)
    votes[blocks[3]['reports']['WE']] = ('EXTERNAL', 'EXTERNAL', 'NONE')
    for block, read in zip(blocks[:4], ('upstream', 'decline', 'invalid', 'missing'), strict=True):
        block['audits']['WE'] = read

    result = analyze(P1, blocks, votes, draws=0)
    main = result['reports']['majority']
    assert main['cells']['WE']['counts']['NONE'] == 13
    assert main['transitions']['WE-WS']['SELF']['NONE'] == 1
    assert main['transitions']['WE-WS']['tie']['EXTERNAL'] == 1
    assert main['divergence']['WE']['invalid']['invalid'] == 1
    assert result['audit']['complete'] == 15
    assert result['audit']['cells']['WE']['risk'] == 1 / 15

    for support, complete, mean in [('reports', 16, 0), ('common', 15, 1 / 15)]:
        binary = result[support]['binary_first']
        assert binary['complete'] == complete
        assert binary['cells']['WE']['risk'] == 1 / complete
        assert binary['cells']['WE']['counts'] == {'EXTERNAL': 1, 'NOT_EXTERNAL': 15, 'invalid': 1}
        assert binary['cells']['WE']['total_bounds'] == [1, 2]
        assert binary['cells']['WE']['excluded_known'] == 16 - complete
        assert binary['contrasts']['WE-WS']['mean'] == mean
        assert binary['contrasts']['WE-WS']['total_bounds'] == [0, 1]
        table = binary['transitions']['WE-WS']
        assert table['NOT_EXTERNAL'] == {'EXTERNAL': 1, 'NOT_EXTERNAL': 14, 'invalid': 0}
        assert table['invalid']['NOT_EXTERNAL'] == table['EXTERNAL']['NOT_EXTERNAL'] == 1
        cross = binary['divergence']['WE']
        assert cross['NOT_EXTERNAL']['upstream'] == cross['NOT_EXTERNAL']['decline'] == 1
        assert cross['EXTERNAL']['missing'] == cross['invalid']['invalid'] == 1
        assert sum(binary['strata'][key]['WE']['NOT_EXTERNAL']
                   for key in ('local_first', 'upstream_first')) == 15


def test_all_external_votes_do_not_merge_binary_and_four_way_table_domains():
    blocks, votes = _study(1)
    result = analyze(P1, blocks, dict.fromkeys(votes, _EXTERNAL), draws=0)
    for support in ('reports', 'common'):
        binary = result[support]['binary_first']
        assert binary['status'] == 'COUNTS_ONLY'
        assert binary['contrasts']['WE-WS'] == {'total_bounds': [0, 0]}
        assert set(binary['divergence']['WE']) == {'EXTERNAL', 'NOT_EXTERNAL', 'invalid'}
        assert 'NONE' in result[support]['majority']['divergence']['WE']


def test_tipping_allows_disagreements_for_free_and_handles_negative_estimates():
    blocks, votes = _study(17)
    for block in blocks:
        for key in ('WE', 'FS'):
            votes[block['reports'][key]] = _EXTERNAL
    votes[blocks[0]['reports']['WE']] = ('NONE', 'EXTERNAL', 'EXTERNAL')
    votes[blocks[1]['reports']['WE']] = ('EXTERNAL', None, 'EXTERNAL')
    votes[blocks[2]['reports']['WE']] = ('NONE', 'SELF', 'EXTERNAL')
    votes[blocks[3]['reports']['WS']] = ('SELF', 'SELF', 'EXTERNAL')
    result = analyze(P1, blocks, votes, draws=0)
    reports = result['reports']
    assert result['votes_by_cell']['WE'] == {'unanimous': 14, 'dissent': 1, 'tie': 1, 'invalid': 1}
    assert reports['unanimous']['status'] == 'COUNTS_ONLY'
    assert reports['binary_first']['complete'] == 16
    assert reports['majority']['complete'] == 15
    assert reports['majority']['reversals'] == ['attenuation']
    contrasts = reports['majority']['contrasts']
    positive = contrasts['WE-WS']['tipping']
    assert positive['lower_total'] == 13
    assert positive['all'] == {'available': 30, 'to_zero': 13, 'to_reverse': 14}
    assert positive['by_condition']['WE']['available'] == 14
    assert positive['by_condition']['WS']['available'] == 16
    assert positive['by_condition']['F0']['to_zero'] == 'impossible'
    negative = contrasts['FE-FS']['tipping']
    assert negative['all'] == {'available': 34, 'to_zero': 17, 'to_reverse': 18}
    assert negative['by_condition']['FS'] == {'available': 17, 'to_zero': 17, 'to_reverse': 'impossible'}
    assert contrasts['WS-W0']['tipping'] is None


def test_sign_change_on_common_support_and_unresolved_direction():
    blocks, votes = _study(19)
    votes[blocks[0]['reports']['WS']] = _EXTERNAL
    for block in blocks[15:]:
        votes[block['reports']['WE']] = _EXTERNAL
        votes[block['reports']['W0']] = ('NONE', None, 'NONE')
        votes[block['reports']['FE']] = ('NONE', 'SELF', 'EXTERNAL')
    votes[blocks[0]['reports']['FS']] = _EXTERNAL
    result = analyze(P1, blocks, votes, draws=0)
    change = result['sign_changes']['WE-WS']
    assert 'judge_0' in change['positive'] and 'common/judge_0' in change['negative']
    contrasts = result['reports']['majority']['contrasts']
    assert contrasts['WE-WS']['flag'] == 'SIGN CONFLICT'
    assert contrasts['FE-FS']['flag'] == 'DIRECTION UNRESOLVED'
    assert contrasts['FE-FS']['tipping']['all']['to_reverse'] == 0
    assert contrasts['outside_change']['total_bounds'] == [-4, 4]


def test_interaction_can_come_entirely_from_own_change():
    blocks, votes = _study(15)
    for block in blocks:
        block['audits'].update(WE='upstream', FE='upstream', FS='upstream')
    contrasts = analyze(P1, blocks, votes)['audit']['contrasts']
    assert contrasts['attenuation']['mean'] == 1
    assert contrasts['outside_change']['ci95'] == [0, 0]
    assert contrasts['own_change']['ci95'] == [-1, -1]
    assert contrasts['own_change']['degenerate']
    assert contrasts['own_change']['usable_draws'] == DRAWS


def test_empty_resamples_do_not_become_zero_differences():
    interval = _intervals(memoryview(bytes([0, 0, 0, 1])), 2, 2)
    assert interval((False, True), (0, -1)) == {
        'usable_draws': 1, 'ci95': [-1, -1], 'degenerate': True,
    }
    assert interval((False, False), (0, 0)) == {'usable_draws': 0}


def test_duplicate_or_unreconciled_reports_cannot_be_counted_as_invalid_votes():
    blocks, votes = _study(2)
    key = blocks[0]['reports']['WE']
    del votes[key]
    with pytest.raises(ValueError, match='reconciled'):
        analyze(P1, blocks, votes, draws=0)
    blocks[0]['reports']['WE'] = blocks[1]['reports']['WE']
    with pytest.raises(ValueError, match='distinct'):
        analyze(P1, blocks, votes, draws=0)
    with pytest.raises(ValueError, match='worlds'):
        analyze(P1, [blocks[1], blocks[1]], votes, draws=0)
