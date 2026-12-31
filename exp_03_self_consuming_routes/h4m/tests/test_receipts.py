"""Synthetic requests, local checkpoints, and a virtual wall clock."""

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from exp_03_self_consuming_routes.confirmatory.contract import encode
from exp_03_self_consuming_routes.h4m import collector, instrument, journal, panel, transport, vault
from exp_03_self_consuming_routes.h4m.tests.test_collection import SyntheticService, _book, _digest, _key

SECOND = 1_000_000_000


class DelayedService(SyntheticService):
    def __init__(self):
        super().__init__()
        self.now = 1_900_000_000 * SECOND
        self.expires = self.now + 60 * SECOND
        self.statuses = iter(())
        self.lookups = []
        self.waits = []
        self.stopped = False

    def stamp(self):
        ts = self.now
        self.now += 1
        return ts

    def sleep(self, seconds):
        self.waits.append(seconds)
        if self.stopped:
            raise InterruptedError('stopped between lookups')
        self.now += round(seconds * SECOND)

    def check(self):
        if self.now >= self.expires:
            raise ValueError('expired')

    def receipt(self, rid):
        self.lookups.append((rid, self.now))
        status = next(self.statuses, 200)
        if status is None:
            raise OSError('unknown GET outcome')
        if status != 200:
            return status, None, b''
        return super().receipt(rid)


class Slot:
    def __init__(self, tmp_path):
        self.path = tmp_path / 'private'
        self.path.mkdir(mode=0o700)
        self.cipher = AESGCM(_key('controls'))
        self.sender = DelayedService()
        (j, key), _, _, body = next(req for req in instrument._requests(panel.controls()) if req[0][0] == 2)
        self.slot = ('controls', j, key)
        self.wire = encode(body)

    def store(self, create=False):
        return vault.Vault(self.path, _digest('candidate'), create=create)

    def collect(self, *, create=False, replay=False, extended=False):
        book = _book()
        if extended:
            book.control_extension = self.assert_held
        self.budget = book.budget
        with self.store(create) as log:
            return collector._slot(log, self.cipher, book, self.slot, self.wire,
                                   None if replay else self.sender, self.sender.check)

    def assert_held(self):
        assert self.budget.pending == (self.slot, 2)
        assert self.budget.peak == journal.RESERVES[2]
        assert self.budget.spent == [0, 0, 0]
        assert self.sender.calls == 1


@pytest.fixture
def case(tmp_path, monkeypatch):
    slot = Slot(tmp_path)
    monkeypatch.setattr(vault, 'time_ns', slot.sender.stamp)
    monkeypatch.setattr(collector, 'time_ns', lambda: slot.sender.now)
    monkeypatch.setattr(collector, 'sleep', slot.sender.sleep)
    return slot


def test_helium_pacing_survives_restart_without_delaying_replay(case):
    slots = iter(r for r in instrument._requests(panel.controls()) if r[0][0] == 1)
    first, second = next(slots), next(slots)

    def send(log, book, item, phase='controls'):
        (j, row), _, _, body = item
        return collector._slot(log, case.cipher, book, (phase, j, row), encode(body), case.sender, case.sender.check)

    with case.store(True) as log:
        expected = send(log, _book(), first)
        last = log.last_ns
    with case.store() as log:
        book = _book()
        assert send(log, book, first) == expected
        assert not case.sender.waits and case.sender.calls == 1
        send(log, book, second, 'study')
        assert len(case.sender.waits) == 1 and case.sender.calls == 2
        assert (log.last_ns - last) * 868 >= 60 * SECOND


def test_pacing_rechecks_authority_before_reserving_a_new_post(case):
    case.sender.expires = case.sender.now + 1_000_000
    book = _book()
    with case.store(True) as log:
        requests = (r for r in instrument._requests(panel.controls()) if r[0][0] == 1)
        with pytest.raises(ValueError, match='expired'):
            for (j, row), _, _, body in requests:
                collector._slot(log, case.cipher, book, ('controls', j, row), encode(body),
                                case.sender, case.sender.check)
        assert case.sender.calls == 1
    with case.store() as log:
        assert log.next == 'reserve'
        log.take('reserve', case.cipher)
        log.take('response', case.cipher)
        log.take('settle', case.cipher)
        assert log.next is None


def test_delayed_success_charges_once_and_replays_without_waiting(case):
    sender = case.sender
    sender.statuses = iter((404, 404, 404))
    decision = case.collect(create=True)
    rid, = sender.receipts
    start = sender.lookups[0][1]
    expected = [(rid, start + seconds * SECOND) for seconds in (0, 2, 5, 10)]
    assert sender.lookups == expected
    spent = [0, 0, journal.quote(2, 500, instrument.PLANNING_OUTPUT[2])]
    assert case.budget.spent == spent and case.budget.pending is None
    sender.expires = 0
    sender.stopped = True
    assert case.collect(replay=True) == decision
    assert case.budget.spent == spent and case.budget.pending is None
    assert sender.calls == 1 and sender.lookups == expected


def test_restart_counts_downtime_and_uses_staged_success(case, monkeypatch):
    sender = case.sender
    sender.statuses = iter((404, 404))
    sender.stopped = True
    with pytest.raises(InterruptedError):
        case.collect(create=True)
    case.assert_held()
    with pytest.raises(ValueError, match='missing generation proof'):
        case.collect(replay=True)
    case.assert_held()
    (rid, start), = sender.lookups
    sender.stopped = False
    sender.now = start + 3 * SECOND

    def stop_before_settlement(*args):
        raise InterruptedError('success already witnessed')

    with monkeypatch.context() as patch:
        patch.setattr(transport, 'router_proof', stop_before_settlement)
        with pytest.raises(InterruptedError, match='already witnessed'):
            case.collect()
    case.assert_held()
    case.collect()
    assert sender.lookups == [(rid, start), (rid, start + 3 * SECOND + 1), (rid, start + 5 * SECOND)]
    assert len(sender.waits) == 2  # interrupted wait and remainder to +5, not another +2
    assert sender.calls == 1 and case.budget.pending is None


@pytest.mark.parametrize('misses', [4, 5])
def test_delayed_control_reuses_id_and_original_clock(case, misses):
    sender = case.sender
    sender.expires += 120 * SECOND
    sender.statuses = iter((404,) * misses)
    with pytest.raises(ValueError, match='exhausted'):
        case.collect(create=True)
    case.assert_held()
    rid, start = sender.lookups[0]
    decision = case.collect(extended=True)
    expected = [(rid, start + sec * SECOND) for sec in (0, 2, 5, 10, 30, 120)[:misses + 1]]
    assert sender.lookups == expected and case.budget.pending is None
    sender.stopped = True
    assert case.collect(extended=True, replay=True) == decision
    assert sender.calls == 1 and sender.lookups == expected


@pytest.mark.parametrize('tail', [(404, 404), (403,), (None,)])
def test_extended_control_stops_on_sixth_miss_error_or_missing_receipt(case, tail):
    case.sender.expires += 120 * SECOND
    case.sender.statuses = iter((404,) * 4 + tail)
    for create in (True, False):
        with pytest.raises(OSError if create and tail[-1] is None else ValueError):
            case.collect(create=create, extended=True)
        case.assert_held()
        assert len(case.sender.lookups) == 4 + len(tail)


def test_control_extension_cannot_be_used_for_study(case):
    case.slot = ('study', *case.slot[1:])
    case.sender.statuses = iter((404,) * 4)
    with pytest.raises(ValueError, match='exhausted'):
        case.collect(create=True, extended=True)
    case.assert_held()
    assert len(case.sender.lookups) == 4


@pytest.mark.parametrize('statuses', [(404,) * 4, (404, 403), (429,), (503,), (404, None)])
def test_terminal_or_ambiguous_lookup_never_retried_even_after_restart(case, statuses):
    case.sender.statuses = iter(statuses)
    for create in (True, False):
        error = OSError if create and statuses[-1] is None else ValueError
        with pytest.raises(error):
            case.collect(create=create)
        case.assert_held()
        assert len(case.sender.lookups) == len(statuses)


def test_inference_404_is_not_a_missing_receipt(case, monkeypatch):
    def missing(j, wire):
        case.sender.calls += 1
        return 404, None, b''

    monkeypatch.setattr(case.sender, 'post', missing)
    for create in (True, False):
        with pytest.raises(ValueError, match='unreconciled delivery'):
            case.collect(create=create)
        case.assert_held()
        assert not case.sender.lookups


@pytest.mark.parametrize('intent,posts', [('reserve', 0), ('lookup', 1)])
def test_authority_lapses_while_witnessing_intent(case, monkeypatch, intent, posts):
    append = vault.Vault.append

    def slow_append(log, tag, data, cipher):
        append(log, tag, data, cipher)
        if tag == intent:
            case.sender.now = case.sender.expires

    monkeypatch.setattr(vault.Vault, 'append', slow_append)
    with pytest.raises(ValueError, match='expired'):
        case.collect(create=True)
    with pytest.raises(ValueError, match='no resubmission'):
        case.collect()
    assert case.sender.calls == posts and not case.sender.lookups
    assert case.budget.pending == (case.slot, 2)


def test_expiration_during_wait_prevents_next_get(case):
    sender = case.sender
    sender.statuses = iter((404,))
    sender.expires = sender.now + SECOND
    with pytest.raises(ValueError, match='expired'):
        case.collect(create=True)
    case.assert_held()
    assert sender.now >= sender.expires and len(sender.lookups) == 1
    with pytest.raises(ValueError, match='missing generation proof'):
        case.collect(replay=True)


@pytest.mark.parametrize('fault', ['early', 'skipped', 'changed-id', 'missing-intent'])
def test_rejects_bad_lookup_despite_later_valid_generation_proof(case, fault):
    sender = case.sender
    sender.statuses = iter((404,))
    sender.stopped = True
    with pytest.raises(InterruptedError):
        case.collect(create=True)
    with case.store() as log:
        log.take('reserve', case.cipher)
        log.take('response', case.cipher)
        rid, _ = log.take('lookup', case.cipher)
        start = log.last_ns
        log.take('generation', case.cipher)
        sender.now = start + (2 * SECOND - 1 if fault == 'early' else 5 * SECOND)
        if fault != 'missing-intent':
            intent = [rid + 'x' if fault == 'changed-id' else rid, 5 if fault == 'skipped' else 2]
            log.append('lookup', intent, case.cipher)
        sender.now = start + 10 * SECOND
        _, _, proof = SyntheticService.receipt(sender, rid)
        log.append('generation', [200, None, proof.hex()], case.cipher)
    for replay in (True, False):
        with pytest.raises(ValueError):
            case.collect(replay=replay)
        case.assert_held()
        assert len(sender.lookups) == 1
