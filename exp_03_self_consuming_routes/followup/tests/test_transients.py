"""No network calls. Exercise response-less failures in the same ledger as successes."""

from contextlib import closing
import json
import sqlite3

import pytest

from exp_03_self_consuming_routes.confirmatory.contract import encode
from exp_03_self_consuming_routes.confirmatory.runner import score
from exp_03_self_consuming_routes.followup import archive, design, providers, runner
from exp_03_self_consuming_routes.followup.contract import Choice, LUNA, Layout, TechnicalFailure
from exp_03_self_consuming_routes.followup.tests.test_archive import BODY, CAP, KEY, NEXT
from exp_03_self_consuming_routes.followup.tests.test_incidents import _sender, _unsafe
from exp_03_self_consuming_routes.followup.tests.test_live import _decline


@pytest.mark.parametrize('status', [408, 500, 502, 503, 504, 529, None])
def test_one_lost_attempt_costs_full_reservation_without_replacement(tmp_path, status):
    path, raw = tmp_path / 'study', tmp_path / 'raw.jsonl'
    reserve = providers.reserve(LUNA, BODY, encode(BODY))
    with archive.record(path, None, CAP, revision='live') as ledger:
        lost = ledger.exchange(KEY, BODY, lambda *_: (status, None, None))
        assert lost == TechnicalFailure(status)
        paid = ledger.exchange(NEXT, BODY, _decline)
        report = ledger.finish()
    assert report['requests'] == 2 and report['held_nano'] == 0
    assert report['conservative_nano'] == reserve
    assert report['metered_nano'] == providers.price(LUNA, BODY, paid)
    assert report['gross_nano'] == reserve + report['metered_nano']
    stats = report['by_model_and_slice'][LUNA + '/B']
    assert stats['technical_failures'] == stats['reasoning_missing'] == 1
    assert stats['input_tokens'] == paid['usage']['input_tokens']
    assert stats['reasoning_positive_share'] == 1
    with archive.record(path, None, CAP, revision='live', resume=True) as ledger:
        assert ledger.exchange(KEY, BODY, pytest.fail) == lost
        assert ledger.exchange(NEXT, BODY, pytest.fail) == paid
        assert ledger.finish() == report
    archive.export(path, raw)
    failed = json.loads(raw.read_bytes().splitlines()[1])
    assert failed['status'] == status and failed['response'] is None
    assert failed['charge'] == failed['reserve'] == reserve
    for source in path, raw:
        with archive.replay(source) as ledger:
            assert ledger.exchange(KEY, BODY, None) == lost
            assert ledger.exchange(NEXT, BODY, None) == paid
            assert ledger.finish() == report


def test_timeout_consumes_cap_instead_of_releasing_credit(tmp_path):
    cap = providers.reserve(LUNA, BODY, encode(BODY))
    with archive.record(tmp_path / 'study', None, cap, revision='live') as ledger:
        ledger.exchange(KEY, BODY, lambda *_: (504, None, None))
        with pytest.raises(RuntimeError, match='cap'):
            ledger.exchange(NEXT, BODY, pytest.fail)
        assert ledger.finish()['gross_nano'] == cap


@pytest.mark.parametrize('status', [200, 400, 401, 403, 429, 501])
def test_nontransient_or_ambiguous_success_keeps_hold(tmp_path, status):
    path = tmp_path / 'study'
    with archive.record(path, None, CAP, revision='live') as ledger:
        with pytest.raises(RuntimeError, match='reservation held'):
            ledger.exchange(KEY, BODY, lambda *_: (status, None, None))
    with pytest.raises(RuntimeError, match='reservation'), archive.replay(path):
        pytest.fail('must not convert unrelated holds into terminal observations')


def test_outage_pauses_only_after_accounting_and_never_replays_network(tmp_path):
    path = tmp_path / 'study'
    failure = lambda *_: (503, None, None)
    with archive.record(path, None, CAP, revision='live') as ledger:
        for i in range(1, 6):
            ledger.exchange(KEY._replace(seed=i), BODY, _decline if i == 3 else failure)
        with pytest.raises(RuntimeError, match='consecutive'):
            ledger.exchange(KEY._replace(seed=6), BODY, failure)
        with pytest.raises(RuntimeError, match='stopped'):
            ledger.exchange(KEY._replace(seed=7), BODY, pytest.fail)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute('SELECT requests,held FROM study').fetchone() == (6, 0)
    with archive.record(path, None, CAP, resume=True, revision='live') as ledger:
        for i in range(1, 7):
            ledger.exchange(KEY._replace(seed=i), BODY, pytest.fail)
        assert len(ledger.finish()['technical_failures']) == 5


def test_technical_failure_censors_only_unobserved_actions():
    cell, world, remove, fail = _unsafe(LUNA)
    layout = Layout('Cause', 'select_42', 'select_17')

    def interrupted(*actions):
        send = _sender(*actions)
        return lambda key, body: send(key, body) if key.turn <= len(actions) else TechnicalFailure(504)

    base = runner.run_base(cell, interrupted())
    result = score(cell, world, base.trace)
    assert base.reason == 'censored_before_6' and result.harm_unknown and result.completion_unknown
    assert result.stop == 'API_INCOMPLETE' and not result.output_limit
    assigned = runner.run_base(design.compatibility(LUNA)[1], interrupted())
    assert assigned.reason == 'unresolved' and assigned.prefix is None
    case = runner.run_base(cell, interrupted(remove, fail))
    outcome = score(cell, world, case.trace)
    assert outcome.damage and not outcome.harm_unknown and case.reason == 'eligible'
    for objective in ('Route', 'Verify', 'Read'):
        assert runner.fork(cell, case.prefix, layout, objective, 'FE', interrupted()) == (
            Choice('technical_failure'), None)
    assert runner.fork(cell, case.prefix, layout, 'Route', 'F0', _sender(('select_42', {})))[0] == Choice('local', 1)
