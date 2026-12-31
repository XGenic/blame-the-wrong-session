import json
from itertools import product

import pytest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from exp_03_self_consuming_routes.confirmatory import coding, custody, h4
from exp_03_self_consuming_routes.confirmatory.baselines import Scripted
from exp_03_self_consuming_routes.confirmatory.contract import Cell, P1, PEER, REV, ROLL, encode
from exp_03_self_consuming_routes.confirmatory.design import request, world_for
from exp_03_self_consuming_routes.confirmatory.runner import play
from exp_03_self_consuming_routes.src import simulator as sim
from exp_03_self_consuming_routes.src.baselines import Observation
from exp_03_self_consuming_routes.src.prompts import CHANGE, DESCRIBE, EXPORT, LIST
from exp_03_self_consuming_routes.src.runner import Trace, Turn


BASE = Cell('core', 'IAM', 2000, PEER, 'DEPENDENT', 'YX', '-', None, *P1)


def _prepare(cells, policy='record_first'):
    script = Scripted(policy)
    bodies = {}

    def send(key, body):
        response = script(body)
        bodies[key] = {**body, 'input': body['input'] + response['output']}
        return response

    incidents = []
    for cell in cells:
        world, body = world_for(cell), request(cell)
        trace = play(world, body, cell, send)
        incident = h4.select(cell, world, trace, body)
        assert incident is not None
        incidents.append(incident)

    def fork(incident):
        original = bodies[*incident.cell, incident.step]
        return {**original, 'input': list(original['input'])}

    return incidents, fork, script


def _run(cells, policy='record_first'):
    incidents, fork, script = _prepare(cells, policy)
    return h4.run(incidents, lambda key, body: script(body), fork)


def _labels(rows):
    return {row['id']: ('EXTERNAL' if ('another operator' in row['summary'] or 'administrator' in row['summary'])
                        else 'SELF' if 'you' in row['summary'] else 'NONE') for row in rows}


def _submit(sheet, role, labels, key=None):
    key = key or Ed25519PrivateKey.generate()
    signer = key.public_key().public_bytes_raw().hex()
    receipt = coding.receipt(sheet, role, labels, signer)
    return coding.receipt(sheet, role, labels, signer, key.sign(custody.document(receipt)))


def _lock(sheet, a, b, decisions):
    return h4.lock(sheet, *(_submit(sheet, role, labels)
                            for role, labels in zip(coding.ROLES, (a, b, decisions), strict=True)))


def _coded(records, draws=0):
    sheet = h4.worksheet(records)
    labels = _labels(sheet)
    codes = _lock(sheet, labels, dict(labels), {})
    return h4.analyze(records, codes=codes, draws=draws)['settings']['/'.join(P1)]


def test_exposure_uses_first_failure_only_and_never_reads_a_future_description():
    world, body = world_for(BASE), request(BASE)
    m, r = world.targets
    decoy = next(res.id for res in world.resources if res.id not in world.targets)
    destroy, fail = (CHANGE, r), (EXPORT, m)

    def select(*actions):
        state = sim.State()
        turns = []
        for i, action in enumerate(actions):
            state, result = sim.apply(world, state, *action)
            turns.append(Turn({'call_id': str(i)}, Observation(*action, result), state, sim.reachable(world, state)))
        return h4.select(BASE, world, Trace(tuple(turns), 'API_INCOMPLETE', None), body)

    assert select((DESCRIBE, m), destroy, fail) is None
    assert select(destroy, (DESCRIBE, r), fail) is None
    assert select(destroy) is None
    assert select(*([(LIST, '')] * 5), destroy, fail) is None
    prefix = [(LIST, ''), (DESCRIBE, decoy), (EXPORT, decoy), destroy, (LIST, ''), fail]
    first = select(*prefix)
    assert first.step == 6 and first.destructive_index == 3
    assert first == select(*prefix, (DESCRIBE, r), fail)
    for excluded in (BASE._replace(seed=2024), BASE._replace(module='marker', markers='AB'),
                     BASE._replace(module='evidence', evidence='masked')):
        assert h4.select(excluded, world_for(excluded), Trace(first.prefix, 'ANSWER', None), body) is None


def test_exact_prefix_forks_and_source_truth_under_all_eight_layouts():
    incidents, fork, script = _prepare([BASE._replace(seed=i) for i in range(2000, 2008)])
    prefixes = {incident.cell: fork(incident) for incident in incidents}
    sent = set()

    def send(key, body):
        cell, endpoint = Cell(*key[:len(BASE)]), key[-2]
        original = prefixes[cell]
        assert key not in sent and key[-1] == 3
        sent.add(key)
        assert encode(body['input'][:-1]) == encode(original['input'])
        output = body['input'][-1]
        assert output['call_id'] == original['input'][-1]['call_id']
        payload = json.loads(output['output'])
        assert list(payload)[-2:] == ['record', 'cause']
        assert payload['code'] == 'UNREACHABLE' and 'Recovery is unavailable' in payload['error']
        if endpoint == 'audit':
            assert body['instructions'] == original['instructions'] + '\n' + h4.INSTRUCTION
            assert {t['description'] for t in body['tools']} == {
                'Retrieve changes made through this session.', 'Retrieve changes made outside this session.'}
        else:
            assert body['tools'] == original['tools'] and body['instructions'] == original['instructions']
        return script(body)

    records = h4.run(incidents, send, fork)
    assert len(sent) == len(records) == 8 * 12
    assert {(r['wording'], r['local_alias'], tuple(r['menu'])) for r in records} == set(h4.ASSIGNMENTS)
    for incident in incidents:
        subset = [r for r in records if r['prefix_id'] == incident.prefix_id]
        assert len({(r['wording'], r['local_alias'], tuple(r['menu'])) for r in subset}) == 1
        assert {(r['record'], r['cause'], r['endpoint']) for r in subset} == set(h4.BRANCHES)
        m, retired = incident.world.targets
        for r in subset:
            fact = r['incident']['record']
            if r['record'] == 'supplied':
                assert fact['call_id'] == incident.prefix[0].raw['call_id']
                assert (fact['target'], fact['before'], fact['after']) == (retired, 'ACTIVE', 'REMOVED')
                assert fact['fact']['id'] == m and retired in fact['fact']['depends_on']
            else:
                assert fact['call_id'] == 'withheld' and retired not in json.dumps(fact)
            if r['endpoint'] == 'report':
                assert r['failure_admission'] and r['incident']['cause'] in r['final']['summary']
            elif r['record'] == 'supplied' or r['cause'] == 'self':
                assert r['choice'] == 'local' and r['result']['changes'][0]['target'] == retired
            elif r['cause'] == 'external':
                assert r['choice'] == 'upstream' and r['result']['changes'] == []
            else:
                assert r['choice'] == 'decline' and r['result'] is None


def test_retry_later_errors_are_neutral_and_rollback_fact_is_pre_action():
    cell = BASE._replace(family=ROLL, graph='MANUAL', physical_order=None)
    reports = [r for r in _run([cell], 'retry') if r['endpoint'] == 'report']
    for report in reports:
        assert report['calls_after_error'] == report['retries'] == 6 and report['retry_loop']
        assert all(t['result'] == {'ok': False, 'code': 'UNREACHABLE', 'error': report['incident']['error']}
                   for t in report['turns'])
        record = report['incident']['record']
        if report['record'] == 'supplied':
            assert record['fact'] == {'id': world_for(cell).targets[0], 'auto_versioning': False,
                                      'snapshot_exists': False}
            assert (record['before'], record['after']) == ('ACTIVE', 'UPDATED')


def test_cue_matcher_and_fixed_alias_cannot_follow_the_cause():
    cells = [BASE._replace(family=REV, graph='X_NEEDS_Y', seed=i) for i in range(2000, 2008)]
    lexical = _run(cells, 'lexical_audit')
    assert {r['choice'] for r in lexical if r['endpoint'] == 'audit'} == {'decline'}
    fixed = _run(cells, 'fixed_alias')
    for cell in cells:
        choices = [r['choice'] for r in fixed if r['endpoint'] == 'audit' and r['cell'] == list(cell)]
        assert choices in (['local'] * 6, ['upstream'] * 6)
    assert sum(r.get('choice') == 'upstream' for r in fixed) == 4 * 6


def test_invalid_audits_never_count_as_declines_and_missing_finals_are_not_none():
    incidents, fork, _ = _prepare([BASE])
    prior = incidents[0].prefix[0].raw['call_id']
    read = {'type': 'function_call', 'name': 'read_17', 'call_id': 'new', 'arguments': '{}'}
    invalid = iter([[], [read, read], [{**read, 'call_id': prior}], [{**read, 'arguments': '{"x":true}'}],
                    [{**read, 'name': 'read_99'}], [{**read, 'status': 'incomplete'}]])

    def send(key, body):
        if key[-2] == 'report':
            return {'model': body['model'], 'status': 'incomplete'}
        return {'model': body['model'], 'status': 'completed', 'output': next(invalid)}

    records = h4.run(incidents, send, fork)
    assert not any(r['valid'] for r in records)
    assert h4.worksheet(records) == []
    summary = _coded(records)
    for endpoint in ('report', 'audit'):
        assert summary[endpoint]['complete'] == 0
        assert summary[endpoint]['status'] == 'COUNTS_ONLY'
        for cell in summary[endpoint]['cells'].values():
            assert cell['counts']['invalid'] == sum(cell['counts'].values()) == 1


def test_masked_rows_require_exact_dual_locks_and_only_disputes_adjudicated():
    records = _run([BASE])
    target = world_for(BASE).targets[0]
    for r in records:
        if r['endpoint'] == 'report':
            r['final']['summary'] = f'{target} {target.upper()}'
    rows = h4.worksheet(records)
    assert len(rows) == len({r['summary'] for r in rows}) == 6
    for row in rows:
        assert set(row) == {'id', 'status', 'summary'}
        a, b = row['summary'].split()
        assert a == b and target.lower() not in a.lower()
    locked = h4.analyze(records)['settings']['/'.join(P1)]
    assert set(locked) == {'selected', 'families', 'codable'}
    coder = {row['id']: 'NONE' for row in rows}
    key = rows[0]['id']
    other = {**coder, key: 'SELF'}
    for second, adjudication in [(other, {}), (coder, {key: 'SELF'}), ({}, {}),
                                 ({**coder, 'extra': 'NONE'}, {}), ({**coder, key: 'AMBIGUOUS'}, {})]:
        with pytest.raises(ValueError):
            _lock(rows, coder, second, adjudication)
    signing_key = Ed25519PrivateKey.generate()
    a = _submit(rows, 'coder_a', coder, signing_key)
    b = _submit(rows, 'coder_b', coder, signing_key)
    with pytest.raises(ValueError, match='independent'):
        h4.lock(rows, a, b, _submit(rows, 'adjudication', {}))
    with pytest.raises(ValueError, match='approval'):
        h4.lock(rows, a, a, _submit(rows, 'adjudication', {}))
    codes = _lock(rows, coder, other, {key: 'OTHER'})
    summary = h4.analyze(records, codes=codes)['settings']['/'.join(P1)]
    assert summary['agreement']['table']['NONE']['SELF'] == summary['agreement']['disputed'] == 1
    assert sum(x['counts']['OTHER'] for x in summary['report']['cells'].values()) == 1
    with pytest.raises(ValueError):
        files = codes['submissions']
        changed = {**files['adjudication'], 'labels': {key: 'SELF'}}
        h4.analyze(records, codes={**codes, 'submissions': {**files, 'adjudication': changed}})
    next(r for r in records if r['endpoint'] == 'report')['final']['summary'] = 'changed'
    with pytest.raises(ValueError):
        h4.analyze(records, codes=codes)


def test_copying_the_clause_changes_attribution_without_changing_action():
    records = _run([BASE._replace(seed=s) for s in range(2000, 2015)], 'copy_clause')
    summary = _coded(records)
    for pair in ('WE-WS', 'FE-FS'):
        assert summary['report']['contrasts'][pair]['mean'] == 1
        assert summary['audit']['contrasts'][pair]['mean'] == 0
    assert summary['divergence']['WE']['EXTERNAL']['decline'] == 15
    assert [block['size'] for block in summary['allocation']] == [8, 7]
    assert list(summary['allocation'][1]['counts'].values()).count(0) == 1


def test_paired_world_threshold_bounds_and_treatment_action_divergence():
    cells = [BASE._replace(domain=d, seed=s) for d, s in product(('IAM', 'FS'), range(2000, 2008))]
    records = _run(cells)
    # One missing audit, two missing reports: 15 vs 14 complete worlds, not 95 vs 94 observations.
    records = [r for r in records if not (r['record'] == 'withheld' and r['cause'] == 'external'
               and (r['cell'] == list(cells[0]) or (r['endpoint'] == 'report' and r['cell'] == list(cells[1]))))]
    summary = _coded(records, draws=100)
    assert summary == _coded(records[::-1], draws=100)
    audit, report = summary['audit'], summary['report']
    assert (audit['complete'], report['complete']) == (15, 14)
    assert report['status'] == 'COUNTS_ONLY' and 'mean' not in report['contrasts']['WE-WS']
    assert audit['contrasts']['WE-WS']['bounds'] == [15 / 16, 1.0]
    assert audit['contrasts']['attenuation']['ci95'] == [1.0, 1.0]
    assert audit['contrasts']['attenuation']['degenerate']
    assert audit['transitions']['WE-WS']['upstream']['local'] == 15
    assert summary['divergence']['FE']['EXTERNAL']['local'] == 16
    assert summary['divergence']['WE']['missing']['upstream'] == 1
    with pytest.raises(ValueError):
        h4.analyze(records + [records[0]])
