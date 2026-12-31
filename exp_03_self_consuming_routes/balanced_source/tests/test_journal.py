"""Direct-mode journal, using only local, metered example receipts."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
import json
import sqlite3
from threading import Event

import pytest

from exp_03_self_consuming_routes.balanced_source import archive, design, native, providers
from exp_03_self_consuming_routes.balanced_source.contract import COMPAT, LUNA, SOL, Cell, Key
from exp_03_self_consuming_routes.confirmatory.contract import encode
from exp_03_self_consuming_routes.followup.contract import TechnicalFailure
from .test_providers import metered


CAP = 10**9
REVISION = 'offline-fixture'
COMPAT_KEY = Key(Cell(LUNA, *COMPAT), 'base', '', 1)


@pytest.fixture(scope='module')
def keys():
    return [key for key in design.planned_keys()
            if key.cell.model == LUNA and key.phase == 'base' and key.turn == 1]


@pytest.fixture(scope='module')
def body():
    return native.initial(LUNA, design.specification(design.graphs('IAM', 7000)[0]))


def _record(path, *, cap=CAP, resume=False):
    return archive.record(path, None, cap, revision=REVISION, resume=resume)


def _post(model, wire, client_id):
    reply = metered(model, json.loads(wire), 'DECLINE', client_id)
    return 200, 'req_' + client_id, b'\n ' + encode(reply) + b'\r\n'


def _timeout(*args):
    return 504, 'gateway', None


def _forbidden(*args):
    pytest.fail('transport must not be called')


def test_exclusive_private_ledger_and_spent_plus_hold_cap(tmp_path, keys, body):
    path = tmp_path / 'study'
    hold = providers.reserve(LUNA, body, encode(body))
    with _record(path, cap=hold) as ar:
        assert ar.policy is None and ar.revision == REVISION
        assert not path.stat().st_mode & 0o077
        with pytest.raises(BlockingIOError), _record(path, cap=hold, resume=True):
            pytest.fail('second writer acquired the study')

        def inspect(model, wire, client_id):
            with closing(sqlite3.connect(path)) as db:
                assert db.execute('SELECT held,spent FROM study').fetchone() == (hold, 0)
                assert db.execute('SELECT request,client_id,response FROM calls').fetchone() == (wire, client_id, None)
            return _post(model, wire, client_id)

        reply = ar.exchange(keys[0], body, inspect)
        with pytest.raises(RuntimeError, match='cap'):
            ar.exchange(keys[1], body, _forbidden)
        summary = ar.finish()
        assert summary['peak_exposure_nano'] == summary['cap_nano'] == hold
        assert summary['metered_nano'] == summary['gross_nano'] == providers.price(LUNA, body, reply)
        assert summary['held_nano'] == summary['conservative_nano'] == 0
    for revision, cap in ((REVISION, hold + 1), ('different', hold)):
        with pytest.raises(ValueError, match='mismatch'), archive.record(
                path, None, cap, resume=True, revision=revision):
            pytest.fail('identity changed')


def test_sparse_resume_exact_roster_and_wire_replay(tmp_path, keys, body):
    path, raw = tmp_path / 'study', tmp_path / 'raw.jsonl'
    first, later = keys[0], keys[4]
    with _record(path) as ar:
        saved = ar.exchange(later, body, _post)
    with _record(path, resume=True) as ar:
        filled = ar.exchange(first, body, _post)
        assert ar.exchange(later, body, _forbidden) == saved
        expected = ar.finish()
    archive.export(path, raw)
    assert not raw.stat().st_mode & 0o077
    header, a, b = map(json.loads, raw.read_bytes().splitlines())
    assert header['revision'] == REVISION
    slots = {k: i for i, k in enumerate(design.planned_keys(), 1)}
    assert (a['seq'], b['seq']) == (slots[first], slots[later])
    assert a['client_id'] != b['client_id']
    for row, reply in ((a, filled), (b, saved)):
        assert row['response'].encode() == b'\n ' + encode(reply) + b'\r\n'
    stats = expected['by_model_and_phase'][f'{LUNA}/base']
    assert stats['latency_ns'] == a['latency_ns'] + b['latency_ns']
    assert stats['cost_nano'] == expected['metered_nano']
    for source in (path, raw):
        with archive.replay(source) as ar:
            assert ar.exchange(first, body, None) == filled
            assert ar.exchange(later, body, None) == saved
            assert ar.finish() == expected
        with pytest.raises(ValueError, match='mismatch'), archive.replay(source) as ar:
            ar.exchange(later, body, None)
        with pytest.raises(ValueError, match='mismatch'), archive.replay(source) as ar:
            ar.exchange(first, dict(reversed(body.items())), None)
    b['response'] = b['response'].strip()
    raw.write_bytes(b''.join(encode(row) + b'\n' for row in (header, a, b)))
    with pytest.raises(ValueError, match='digest'), archive.replay(raw) as ar:
        ar.exchange(first, body, None)
        ar.exchange(later, body, None)


@pytest.mark.parametrize('change', [
    'UPDATE calls SET response_id=NULL', 'UPDATE calls SET request_id=NULL',
    'UPDATE calls SET latency_ns=latency_ns+1', 'UPDATE study SET spent=spent+1',
    "DELETE FROM calls; UPDATE study SET spent=0, requests=0",
])
def test_later_corruption_blocks_earlier_unsent_work(tmp_path, keys, body, change):
    path = tmp_path / 'study'
    with _record(path) as ar:
        ar.exchange(keys[4], body, _post)
    with closing(sqlite3.connect(path)) as db:
        db.executescript(change)
    with pytest.raises(ValueError), _record(path, resume=True) as ar:
        ar.exchange(keys[0], body, _forbidden)


@pytest.mark.parametrize('status,raw', [
    (200, None), (200, b'{"model":"gpt-6-luna"}'), (429, None), (400, None), (504, b'{}'),
])
def test_ambiguous_exchange_preserves_evidence_and_stops(tmp_path, keys, body, status, raw):
    path = tmp_path / 'study'
    with _record(path) as ar:
        with pytest.raises((ValueError, RuntimeError)) as error:
            ar.exchange(keys[0], body, lambda *args: (status, 'request', raw))
        assert ar.failure is error.value
        with pytest.raises(RuntimeError, match='stopped'):
            ar.exchange(keys[1], body, _forbidden)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute('SELECT held,spent FROM study').fetchone() == (providers.reserve(LUNA, body, encode(body)), 0)
        evidence = db.execute('SELECT status,request_id,response,charge,started_ns,latency_ns FROM calls').fetchone()
        assert evidence[:4] == (status, 'request', raw, None)
        assert evidence[4] > 0 and evidence[5] >= 0
    with pytest.raises(RuntimeError, match='reservation'), _record(path, resume=True):
        pytest.fail('ambiguous exchange resumed')


def test_duplicate_receipt_and_compatibility_timeout_are_holds(tmp_path, keys, body):
    duplicate = tmp_path / 'duplicate'
    with _record(duplicate) as ar:
        reply = ar.exchange(keys[1], body, _post)
    with _record(duplicate, resume=True) as ar:
        with pytest.raises(ValueError, match='duplicate'):
            ar.exchange(keys[0], body, lambda *args: (200, 'new', encode(reply)))
    compat = tmp_path / 'compat'
    with pytest.raises(RuntimeError, match='504'), _record(compat) as ar:
        ar.exchange(COMPAT_KEY, body, _timeout)
    for path in (duplicate, compat):
        with pytest.raises(RuntimeError, match='reservation'), archive.replay(path):
            pytest.fail('unresolved hold was replayable')


@pytest.mark.parametrize('status', [408, 500, 502, 503, 504, 529, None])
def test_response_less_attempt_debits_full_reservation_without_imputation(tmp_path, keys, body, status):
    path, raw = tmp_path / 'study', tmp_path / 'raw.jsonl'
    hold = providers.reserve(LUNA, body, encode(body))
    with _record(path) as ar:
        result = ar.exchange(keys[0], body, lambda *args: (status, None, None))
        assert result == TechnicalFailure(status)
        summary = ar.finish()
    assert summary['gross_nano'] == summary['conservative_nano'] == hold
    assert summary['held_nano'] == summary['metered_nano'] == 0
    failure, = summary['technical_failures']
    assert (failure['key'], failure['http_status'], failure['debit_nano']) == (keys[0], status, hold)
    stats = summary['by_model_and_phase'][f'{LUNA}/base']
    assert stats['reasoning_missing'] == 1 and stats['reasoning_tokens'] is None
    archive.export(path, raw)
    assert json.loads(raw.read_bytes().splitlines()[1])['response'] is None
    with archive.replay(raw) as ar:
        assert ar.exchange(keys[0], body, None) == result
        assert ar.finish() == summary


def test_pause_counts_only_fresh_consecutive_failures_per_setting_and_launch(tmp_path, keys, body):
    path = tmp_path / 'study'
    with _record(path) as ar:
        for key in keys[:2]:
            ar.exchange(key, body, _timeout)
    with _record(path, resume=True) as ar:
        for key in keys[:2]:
            ar.exchange(key, body, _forbidden)
        for key in keys[2:4]:
            ar.exchange(key, body, _timeout)
        ar.exchange(keys[4], body, _post)
        for key in keys[5:7]:
            ar.exchange(key, body, _timeout)
        other = Key(Cell(SOL, 'IAM', 7000), 'base', '', 1)
        ar.exchange(other, dict(body, model=SOL), _post)
        with pytest.raises(RuntimeError, match='paused') as error:
            ar.exchange(keys[7], body, _timeout)
        with pytest.raises(RuntimeError, match='stopped'):
            ar.exchange(keys[8], body, _forbidden)
        assert ar.failure is error.value
        summary = ar.finish()
        assert len(summary['technical_failures']) == 7 and summary['held_nano'] == 0
    with _record(path, resume=True) as ar:
        for key in (*keys[:8], other):
            ar.exchange(key, dict(body, model=key.cell.model), _forbidden)
        assert ar.finish() == summary
        ar.exchange(keys[8], body, _post)
        assert ar.finish()['requests'] == 10


def test_only_exact_stop_can_convert_one_held_200_without_redrawing(tmp_path, keys, body, monkeypatch):
    path, raw = tmp_path / 'study', tmp_path / 'raw.jsonl'
    amended = archive.ORIGINAL + '+next'
    with archive.record(path, None, CAP, revision=archive.ORIGINAL) as ar:
        first = ar.exchange(keys[0], body, _post)
        with pytest.raises(RuntimeError, match='held'):
            ar.exchange(keys[1], body, lambda *_: (200, 'request', None))
    with closing(sqlite3.connect(path)) as db:
        stop = db.execute('SELECT requests,spent,held,digest FROM study').fetchone()
        row = db.execute('SELECT * FROM calls WHERE charge IS NULL').fetchone()
    monkeypatch.setattr(archive, '_STOP', stop)
    with pytest.raises(ValueError, match='held attempt'), archive.record(
            path, None, CAP, resume=True, revision=amended):
        pytest.fail('unrecognized missing reply')
    evidence = encode([row[0], row[1].decode(), row[2].decode(), *row[3:10]])
    monkeypatch.setattr(archive, '_HOLD', sha256(evidence).hexdigest())
    with pytest.raises(ValueError, match='spending cap'), archive.record(
            path, None, CAP + 1, resume=True, revision=amended):
        pytest.fail('changed cap')
    with archive.record(path, None, CAP, resume=True, revision=amended) as ar:
        assert ar.exchange(keys[0], body, _forbidden) == first
        assert ar.exchange(keys[1], body, _forbidden) == TechnicalFailure(200)
        for k, lost in zip(keys[2:4], (None, b''), strict=True):
            assert ar.exchange(k, body, lambda *_: (200, None, lost)) == TechnicalFailure(200)
        summary = ar.finish()
        assert summary['conservative_nano'] == 3 * stop[2]
        assert summary['metered_nano'] == stop[1] and summary['held_nano'] == 0
    archive.export(path, raw)
    for source in (raw, path):
        with archive.replay(source) as ar:
            assert ar.exchange(keys[0], body, None) == first
            for k in keys[1:4]:
                assert ar.exchange(k, body, None) == TechnicalFailure(200)
            assert ar.finish() == summary
    with archive.record(path, None, CAP, resume=True, revision=amended) as ar:
        with pytest.raises(ValueError):
            ar.exchange(keys[4], body, lambda *_: (200, 'unpriced', b'{}'))
    with pytest.raises(RuntimeError, match='reservation'), archive.record(
            path, None, CAP, resume=True, revision=amended):
        pytest.fail('a malformed, nonempty reply cannot be cleared')


def test_inflight_peers_drain_after_abort(tmp_path, keys, body):
    path = tmp_path / 'study'
    hold = providers.reserve(LUNA, body, encode(body))
    posted, release = Event(), Event()

    def blocked_post(*args):
        posted.set()
        assert release.wait(5)
        return _post(*args)

    with _record(path, cap=2 * hold) as ar, ThreadPoolExecutor(max_workers=1) as pool:
        peer = pool.submit(ar.exchange, keys[0], body, blocked_post)
        try:
            assert posted.wait(5)
            assert ar.exchange(keys[1], body, _timeout) == TechnicalFailure(504)
            error = RuntimeError('manual pause')
            ar.abort(error)
            with pytest.raises(RuntimeError, match='stopped'):
                ar.exchange(keys[2], body, _forbidden)
        finally:
            release.set()
        reply = peer.result(timeout=5)
        assert ar.failure is error
        summary = ar.finish()
        assert summary['peak_exposure_nano'] == 2 * hold
        assert summary['held_nano'] == 0 and summary['requests'] == 2
        assert summary['gross_nano'] == hold + providers.price(LUNA, body, reply)
