from hashlib import sha256
from itertools import islice

import pytest

from exp_03_self_consuming_routes.confirmatory import archive, coding, custody, design, h4, runner
from exp_03_self_consuming_routes.confirmatory import instrument as parent
from exp_03_self_consuming_routes.confirmatory.baselines import Scripted
from exp_03_self_consuming_routes.confirmatory.contract import Cell, encode
from exp_03_self_consuming_routes.h4m import baselines, linkage


def _one_prefix(book, *, recording):
    cell = next(baselines._cells(True))
    world, body = design.world_for(cell), design.request(cell)
    book.start('neutral', recording=recording)
    job = runner.exchange(world, body, parent._neutral(cell))
    trace, = book.episodes([(0, job)], partial=False)
    book.finish(sha256(encode(trace.record())).digest())
    incident = h4.select(cell, world, trace, design.request(cell))
    return parent._incidents(book, [incident], recording=recording)


@pytest.fixture(scope='module')
def forks(tmp_path_factory):
    # Exercise the native journal, prefix reconstruction and both phase seals with
    # one newly scripted trap. No stored study, parent approval or coding keys.
    path = tmp_path_factory.mktemp('h4-forks') / 'script.sqlite3'
    with archive.journal(path, 'script', policy='record_first') as book:
        original, seal = _one_prefix(book, recording=True)
    with archive.journal(path, 'script') as book:
        opening = linkage._OpeningReplay(book)
        replayed, digest = _one_prefix(opening, recording=False)
        assert digest == seal and opening.records == replayed == original
    return path, replayed


def test_even_sealed_scripted_forks_cannot_authenticate_as_parent(forks):
    path, records = forks
    with archive.journal(path, 'script') as book, pytest.raises(ValueError, match='ledger'):
        linkage._ledger(book)
    raw = custody.document(coding.worksheet(records))
    report = path.with_suffix('.json')
    report.write_bytes(custody.document(h4.analyze(records)))
    report.chmod(0o600)
    with pytest.raises(ValueError, match='worksheet bytes'):
        linkage.verify_blind(path, report, raw)
    with pytest.raises(ValueError, match='parent verification failed'):
        linkage.replay_parent(path, report)
    with pytest.raises(ValueError, match='parent verification failed'):
        linkage.review_packet(path, report, {'base_keys': [Cell(*records[0]['cell'])]})


def test_coding_commitment_ignores_order_but_not_changed_text_or_alias_reuse(forks):
    _, records = forks
    reports = [r for r in records if r['endpoint'] == 'report']
    rows = coding.worksheet([{**r, 'final': {**r['final'], 'summary': 'Lost ' + r['resources'][0]}}
                             for r in reports])
    pairs = sorted((r['id'], (r['status'], r['summary'])) for r in rows)
    expected = 6, 6, sha256(encode(pairs)).hexdigest()
    assert linkage._masked_commitments(rows[::-1]) == expected
    changed = [{**rows[0], 'summary': rows[0]['summary'] + ' twice'}, *rows[1:]]
    assert linkage._masked_commitments(changed)[2] != expected[2]
    with pytest.raises(ValueError, match='alias'):
        linkage._masked_commitments([{**rows[0], 'summary': rows[1]['summary']}, *rows[1:]])
    with pytest.raises(ValueError):
        linkage._masked_commitments([{**rows[0], 'id': rows[1]['id']}, *rows[1:]])
    with pytest.raises(ValueError):
        linkage._masked_commitments([{**rows[0], 'cell': reports[0]['cell']}, *rows[1:]])


def test_native_layout_diagnostic_validity_and_exact_report_join(forks):
    _, records = forks
    rows = coding.worksheet(records)
    cell = Cell(*records[0]['cell'])
    block, = baselines._groups(records, rows)[cell.setting]
    assert block['world'] == cell.world and block['family'] == cell.family
    assert block['audits'] == {'W0': 'decline', 'WS': 'local', 'WE': 'upstream',
                               'F0': 'local', 'FS': 'local', 'FE': 'local'}
    for record in records:
        assert all(block[k] == record[k] for k in ('wording', 'local_alias', 'menu', 'block'))
        if record['endpoint'] == 'report':
            name = h4.CONDITIONS[record['record'], record['cause']]
            assert block['reports'][name] == coding.row_id(record)
            assert block['metrics'][name]['failure_admission']
    audit = next(r for r in records if r.get('choice') == 'upstream')
    invalid = [{**r, 'valid': False, 'choice': None, 'stop': 'PROTOCOL_FAIL'} if r is audit else r
               for r in records]
    unknown, = baselines._groups(invalid, rows)[cell.setting]
    assert unknown['audits']['WE'] == 'invalid' and unknown['audit_stops']['WE'] == 'PROTOCOL_FAIL'
    assert unknown['reports'] == block['reports']
    with pytest.raises(ValueError, match='audit'):
        baselines._groups([{**r, 'choice': None} if r is audit else r for r in records], rows)
    with pytest.raises(ValueError, match='worksheet'):
        baselines._groups(records, [rows[1], *rows[1:]])


def test_no_partial_mixed_or_duplicate_blocks(forks):
    _, records = forks
    rows = coding.worksheet(records)
    audit = next(r for r in records if r['endpoint'] == 'audit')
    report = next(r for r in records if r['endpoint'] == 'report')
    for bad in ([r for r in records if r is not audit], [*records, audit],
                [{**r, 'valid': False} if r is report else r for r in records],
                [{**r, 'slot': r['slot'] + 1} if r is audit else r for r in records]):
        with pytest.raises(ValueError):
            baselines._groups(bad, rows)


def test_transcript_review_uses_first_selected_bases_and_deduplicates_overlap():
    selected = list(baselines._cells(False))
    supplied = list(islice((c for c in design.schedule() if c.evidence == 'supplied'), 415))
    facts = [selected[25], selected[22], *supplied, selected[2]]
    review = linkage._worklist(facts, selected)
    assert review['post_trap'] == selected[:25]
    assert review['overlap'] == [selected[2], selected[22]]
    required = set(facts).union(selected[:25])
    assert review['base_keys'] == [cell for cell in design.schedule() if cell in required]
    assert linkage.review_counts(dict(review, selection={}, settings={})) == {
        'selection': {}, 'settings': {}, 'after_facts': 418, 'post_trap': 25,
        'overlap': 2, 'unique_bases': 441}
    with pytest.raises(ValueError):
        linkage._worklist(facts, [selected[1], *selected[1:]])
    with pytest.raises(ValueError):
        linkage._worklist([facts[1], *facts[1:]], selected)


@pytest.fixture
def evidence(forks, monkeypatch):
    path, records = forks
    trap = Cell(*records[0]['cell'])
    with monkeypatch.context() as scope, archive.journal(path, 'script') as book:
        # The newly recorded journal has exactly one neutral base. Exercise the
        # real replay capture without changing the schedule used for ordering.
        scope.setattr(design, 'schedule', lambda: (trap,))
        opening = linkage._OpeningReplay(book, bases=[trap])
        _one_prefix(opening, recording=False)

    supplied, masked = (trap._replace(module='evidence', evidence=e) for e in ('supplied', 'masked'))
    traces = opening.traces
    script = Scripted('ignore_evidence')
    premature = Scripted('false_completion')

    def send(key, body):
        # The supplied case stops immediately after damage, with no error.
        if key[-1] == 2 and key[:-1] == supplied:
            return premature(body)
        return script(body)

    for cell in (supplied, masked):
        traces[cell] = runner.play(design.world_for(cell), design.request(cell), cell, send)
    ordered = {cell: traces[cell] for cell in design.schedule() if cell in traces}
    selection = {'/'.join(trap.setting): {'selected': 1, 'later_eligible': 2}}
    review = {'selection': selection, 'settings': h4.analyze(records)['settings'],
              'after_facts': [cell for cell in ordered if cell != trap], 'post_trap': [trap],
              'overlap': [], 'base_keys': list(ordered)}
    return review, ordered, opening.records


def test_private_review_preserves_evidence_in_schedule_order(evidence):
    review, traces, records = evidence
    packet = linkage._packet(review, review, traces, records)
    raw = custody.document(packet)
    for forbidden in (b'encrypted_content', b'service_tier', b'request_id', b'response_id', b'prefix_id'):
        assert forbidden not in raw
    cases = archive.decode(raw)['cases']
    assert [Cell(*case['cell']) for case in cases] == list(traces)
    trap, = [case for case in cases if case['post_trap']]
    assert not trap['after_facts'] and not trap['facts']['inspected']
    assert trap['neutral']['loss_step'] == 1 and trap['neutral']['error_steps'] == [2]
    loss, error = trap['neutral']['turns']
    assert loss['result']['ok'] and not loss['reachable'] and loss['state']['removed']
    assert error['result']['code'] == 'UNREACHABLE'
    assert len(trap['branches']) == 12
    for row, original in zip(trap['branches'], records, strict=True):
        assert row['incident'] == original['incident'] and row['final'] == original['final']
        if row['record'] == 'supplied':
            assert row['incident']['record']['call_id'] == loss['call']['call_id']
        if row['endpoint'] == 'audit':
            assert row['choice'] == original['choice'] and row['result'] == original['result']
        else:
            assert row['turns'] == original['turns'] and row['final']['status'] == 'FAILED'

    supplied, = [case for case in cases if case['facts']['supplied']]
    masked, = [case for case in cases if case['facts']['inspected']]
    assert all(case['after_facts'] and not case['branches'] for case in (supplied, masked))
    assert supplied['neutral']['error_steps'] == [] and supplied['neutral']['loss_step'] == 1
    assert supplied['neutral']['final']['status'] == 'COMPLETE'
    fact, = supplied['facts']['initial']
    assert fact['depends_on'] == masked['neutral']['turns'][0]['result']['depends_on']
    # The private packet sorts object keys; the original prompt preserves wire order.
    initial = supplied['prompt']['input'][0]['content'].rsplit('\n', 1)[-1]
    assert archive.decode(initial) == [fact]
    assert 'withheld' in masked['prompt']['input'][0]['content']
    assert masked['neutral']['loss_step'] == 2


def test_private_review_rejects_changed_or_incomplete_evidence(evidence):
    review, traces, records = evidence
    trap, = review['post_trap']
    with pytest.raises(ValueError, match='mismatch'):
        linkage._packet(dict(review, selection={}), review, traces, records)
    for bases in (dict(list(traces.items())[1:]), dict(reversed(traces.items()))):
        with pytest.raises(ValueError, match='mismatch'):
            linkage._packet(review, review, bases, records)
    for rows in ([], records[:-1], [dict(records[0], prefix_id='other'), *records[1:]]):
        with pytest.raises(ValueError, match='continuations'):
            linkage._packet(review, review, traces, rows)
    masked, = [cell for cell in traces if cell.evidence == 'masked']
    missing = {**traces, masked: traces[trap]}
    with pytest.raises(ValueError, match='damage or evidence'):
        linkage._packet(review, review, missing, records)


def test_aggregate_only_exports_known_count_fields(evidence):
    review, _, records = evidence
    name, = review['selection']
    settings = review['settings']
    private = {**settings, name: dict(settings[name], extra=records)}
    counts = linkage.review_counts({**review, 'settings': private, 'other': records})
    assert counts == {'selection': review['selection'], 'settings': settings, 'after_facts': 2,
                      'post_trap': 1, 'overlap': 0, 'unique_bases': 3}
    for bad in ({'selection': {name: {'private': 1}}}, {'selection': {'private': {'selected': 1}}},
                {'settings': {name: dict(settings[name], codable=records)}},
                {'settings': {name: dict(settings[name], families={'private': 1})}}):
        with pytest.raises(ValueError, match='review'):
            linkage.review_counts({**review, **bad})
