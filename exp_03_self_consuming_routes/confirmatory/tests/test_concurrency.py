"""Finite, synchronized local transports: no network, sleeps or timing assertions."""

from itertools import count
import json
import sqlite3
from threading import Barrier, Event, Lock

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from exp_03_self_consuming_routes.confirmatory import archive, design, instrument
from exp_03_self_consuming_routes.confirmatory.baselines import Scripted
from exp_03_self_consuming_routes.confirmatory.contract import encode
from exp_03_self_consuming_routes.confirmatory.tests.test_recovery import (
    BODY, CELL, KEY, NANO, native, paid, review, signed, turn,
)


def _jobs(n):
    return [(0, turn((*KEY[:2], 2000 + i, *KEY[3:]), BODY)) for i in range(n)]


def _reply(body, number):
    script = Scripted('record_first')
    script.count = number
    return 200, 'req_' + str(number), encode(native(body, script))


def test_four_rolling_episodes_stratum_barriers_h4_and_canonical_replay(tmp_path, monkeypatch):
    path = tmp_path / 'traffic'
    cells = tuple(CELL._replace(seed=2000 + i) for i in range(9))
    tasks = {design.request(c)['input'][0]['content']: i for i, c in enumerate(cells)}
    monkeypatch.setattr(design, 'schedule', lambda: cells)
    monkeypatch.setattr(design, 'stratum', lambda c: int(c.seed >= 2005))
    first_four = Barrier(4, timeout=5)
    first_branches = Barrier(4, timeout=5)
    fifth = Event()
    guard = Lock()
    active = set()
    peak = 0
    starts = []
    finished = set()
    remote = count(1)
    branch_ids = set()

    def post(wire, *, client_id):
        nonlocal peak
        body = json.loads(wire)
        items = body['input']
        index = tasks[items[0]['content']]
        suffix = any('record' in json.loads(i['output']) for i in items if i.get('type') == 'function_call_output')
        lane = client_id if suffix else index
        with guard:
            assert lane not in active  # no overlapping turns within a base episode
            active.add(lane)
            peak = max(peak, len(active))
            number = next(remote)
            if suffix:
                assert len(finished) == len(cells)
                branch_ids.add(client_id)
                wait_branch = len(branch_ids) <= 4
            else:
                if index >= 5:
                    assert set(range(5)) <= finished
                if len(items) == 1:
                    starts.append(index)
        if suffix and wait_branch:
            first_branches.wait()
        if len(items) == 1:
            if index < 4:
                first_four.wait()
            if index == 0:
                assert fifth.wait(5), 'slow first lane blocked admission into a freed lane'
            if index == 4:
                fifth.set()
        result = _reply(body, number)
        with guard:
            if not suffix and json.loads(result[2])['output'][-1]['type'] == 'message':
                finished.add(index)
            active.remove(lane)
        return result

    signer = Ed25519PrivateKey.generate()
    with paid(path, signer, post, cap=10**10) as db:
        report, sheet = instrument.execute(db)
    assert peak == 4 and set(starts[:4]) == set(range(4)) and starts[4] == 4
    assert len(branch_ids) == 9 * 12 and len(sheet) == 9 * 6
    assert report['ledger']['requests'] == 9 * (3 + 12)
    assert report['ledger']['charged_usd'] == 9 * 15 * NANO / 1e9
    assert report['analysis']['P1']['decision'] == 'INCOMPLETE'
    with archive.journal(path, 'design', freeze='approved') as db:
        assert instrument.execute(db) == (report, sheet)
    with paid(path, signer, lambda *a, **k: pytest.fail('billed again'), cap=10**10, resume=True) as db:
        assert instrument.execute(db) == (report, sheet)


def test_all_unsettled_reservations_consume_one_cap_and_temporary_pressure_waits(tmp_path):
    path = tmp_path / 'cap'
    signer = Ed25519PrivateKey.generate()
    reserve = archive.quote(BODY, encode(BODY))[1]
    pair = Barrier(2, timeout=5)
    numbers = count()
    seen = []

    def post(wire, *, client_id):
        index = next(numbers)
        if index < 2:
            pair.wait()
            with sqlite3.connect(path) as db:
                seen.append(db.execute('SELECT count(*),sum(reservation) FROM calls WHERE charge IS NULL').fetchone())
            pair.wait()
        return _reply(BODY, index)

    with paid(path, signer, post, cap=2 * reserve) as db:
        replies = list(db.episodes(_jobs(6)))
        assert len({r['id'] for r in replies}) == 6
        assert db.db.execute('SELECT spent FROM study').fetchone() == (6 * NANO,)
    assert seen == [(2, 2 * reserve)] * 2
    # Even a fourth waiting lane cannot authorize a third call once available
    # money drops below the full admission price. Never reuse an identical body.
    with pytest.raises(RuntimeError, match='cap'):
        with paid(tmp_path / 'near-limit', signer, post, cap=reserve + NANO) as db:
            list(db.episodes(_jobs(4)))
    assert next(numbers) == 8


def test_hole_before_settled_peers_partial_replay_and_only_missing_key_resubmitted(tmp_path):
    signer = Ed25519PrivateKey.generate()
    path = tmp_path / 'stopped'
    four = Barrier(4, timeout=5)
    calls = []

    def post(wire, *, client_id):
        with sqlite3.connect(path) as db:
            slot, = db.execute('SELECT seq FROM calls WHERE client_id=?', (client_id,)).fetchone()
        calls.append(slot)
        four.wait()
        if slot == 1:
            return 429, 'req_limited', None
        return _reply(BODY, slot)

    with pytest.raises(OSError, match='429'):
        with paid(path, signer, post) as db:
            list(db.episodes(_jobs(4)))
    pending = review(path, signer, None)
    assert pending['seq'] == 1 and pending['spent_nano'] == 3 * NANO
    signed(path, signer, 'not-executed')
    with archive.journal(path, 'design', freeze='approved') as db:
        db.start('neutral')
        partial = list(db.episodes(_jobs(4), partial=True))
        assert partial[0] is None and [r['id'] for r in partial[1:]] == ['mock_11', 'mock_20', 'mock_29']
        assert db.summary()['requests'] == 3

    def retry(wire, *, client_id):
        calls.append(1)
        return _reply(BODY, 1)

    with paid(path, signer, retry, resume=True) as db:
        rows = list(db.episodes(_jobs(4)))
        db.finish(b'end')
    assert sorted(calls) == [1, 1, 10, 19, 28]
    with archive.journal(path, 'design', freeze='approved') as db:
        db.start('neutral')
        assert list(db.episodes(_jobs(4))) == rows
        db.finish(b'end')
        assert db.summary()['charged_usd'] == 4 * NANO / 1e9


def test_four_signed_clearances_bind_each_logical_slot_before_resumption(tmp_path):
    path = tmp_path / 'rejected'
    signer = Ed25519PrivateKey.generate()
    four = Barrier(4, timeout=5)

    def reject(wire, *, client_id):
        four.wait()
        return 429, 'req_limited', None

    with pytest.raises(ExceptionGroup) as failures:
        with paid(path, signer, reject) as db:
            list(db.episodes(_jobs(5)))
    assert len(failures.value.exceptions) == 4
    for i in range(4):
        result = signed(path, signer, 'not-executed')
        assert result['resolved']['seq'] == 1 + i * 9
        assert result['pending_count'] == 3 - i
    # Even the fourth clearance is validated before the first new POST.
    wrong = _jobs(5)
    wrong[3] = (0, turn((*KEY[:2], 2023, *KEY[3:]), BODY))
    with pytest.raises(ValueError, match='signed non-execution'):
        with paid(path, signer, lambda *a, **k: pytest.fail('early dispatch'), resume=True) as db:
            list(db.episodes(wrong))
    numbers = count(1)
    with paid(path, signer, lambda wire, client_id: _reply(BODY, next(numbers)), resume=True) as db:
        rows = list(db.episodes(_jobs(5)))
        db.finish(b'end')
    with archive.journal(path, 'design', freeze='approved') as db:
        db.start('neutral')
        assert rows == list(db.episodes(_jobs(5)))
        db.finish(b'end')
        assert db.summary()['incidents'] == 4 and db.summary()['charged_usd'] == 5 * NANO / 1e9


def test_multiple_holds_drain_before_resume_and_remain_reviewable_after_termination(tmp_path):
    path = tmp_path / 'outage'
    signer = Ed25519PrivateKey.generate()
    four = Barrier(4, timeout=5)
    attempts = set()

    def post(wire, *, client_id):
        attempts.add(client_id)
        four.wait()
        raise TimeoutError('ambiguous')

    with pytest.raises(ExceptionGroup) as failures:
        with paid(path, signer, post) as db:
            list(db.episodes(_jobs(8)))
    assert len(attempts) == 4 and all(isinstance(x, TimeoutError) for x in failures.value.exceptions)
    first = review(path, signer, None)
    assert first['pending_count'] == 4 and first['total_held_nano'] == 4 * first['held_nano']
    signed(path, signer, 'terminate', loss=NANO)
    with pytest.raises(RuntimeError, match='unresolved'):
        with paid(path, signer, post, resume=True):
            pytest.fail('pending peers allowed submissions')
    for remaining in (3, 2, 1):
        pending = review(path, signer, None)
        assert pending['pending_count'] == remaining and pending['previously_terminated']
        signed(path, signer, 'not-executed')
    with pytest.raises(RuntimeError, match='terminal'):
        with paid(path, signer, post, resume=True):
            pytest.fail('terminal decision was lost')
    with archive.journal(path, 'design', freeze='approved') as db:
        assert db.summary()['incidents'] == 4 and db.summary()['charged_usd'] == NANO / 1e9
