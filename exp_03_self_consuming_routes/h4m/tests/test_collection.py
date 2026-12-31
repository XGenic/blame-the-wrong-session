"""No accounts, files from the cohort, signing service or network in these adversaries."""

from hashlib import sha256
from time import time

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from exp_03_self_consuming_routes.confirmatory import archive
from exp_03_self_consuming_routes.confirmatory.contract import encode
from exp_03_self_consuming_routes.h4m import (
    adapters, authority, baselines, collection, collector, instrument, journal, panel,
)
from exp_03_self_consuming_routes.h4m.vault import Vault


def _digest(value):
    return sha256(value.encode()).hexdigest()


def _window():
    now = int(time())
    return {'valid_from': now - 60, 'valid_until': now + 3600}


def _check():
    authority.current(_window())


_WORKSPACE = '550e8400-e29b-41d4-a716-446655440000'


def _book():
    return collector.Accounting(journal.Budget(journal.CAPS, sum(journal.CAPS)), _digest(_WORKSPACE))


@pytest.fixture
def store(tmp_path):
    path = tmp_path / 'private'
    path.mkdir(mode=0o700)
    return lambda create=False: Vault(path, _digest('candidate'), create=create)


def _key(name):
    return bytes.fromhex(_digest(name))


class SyntheticService:
    """A wire-only adversarial peer; cannot receive linkage, ledger keys or correct labels."""

    def __init__(self, interrupt=None):
        self.calls = 0
        self.interrupt = interrupt
        self.receipts = {}

    def post(self, j, wire):
        self.calls += 1
        if self.interrupt == 'post':
            raise OSError('interrupted')
        if self.interrupt == 'policy':
            return 403, None, b''
        instruction, text = instrument._messages(j, archive.decode(wire))
        answer = baselines.grade('rubric', j, instruction, text)
        uid = 'fixture-' + str(self.calls)
        n = instrument.PLANNING_OUTPUT[j]
        response = adapters.synthetic(j, answer, uid, 500, n)
        if j == 2:
            charge = journal.quote(2, 500, n) / journal.NANO
            gen = response['id']
            self.receipts[gen] = {'id': gen, 'upstream_id': 'up-' + uid, 'request_id': 'req-' + uid,
                                  'provider_name': response['provider'], 'model': response['model'],
                                  'total_cost': charge, 'usage': charge, 'upstream_inference_cost': 0,
                                  'workspace_id': _WORKSPACE, 'streamed': False, 'is_byok': False,
                                  'native_tokens_prompt': 500, 'native_tokens_completion': n,
                                  'native_tokens_reasoning': 0}
        return 200, uid, encode(response)

    def receipt(self, rid):
        if self.interrupt == 'lookup':
            raise OSError('interrupted')
        result = self.receipts[rid]
        if self.interrupt == 'fallback':
            result['provider_responses'] = [{}, {}]
        if self.interrupt == 'overcharge':
            result['total_cost'] += 1e-9
        if self.interrupt == 'workspace':
            result['workspace_id'] = 'other-workspace'
        if self.interrupt == 'byok-cost':
            result['upstream_inference_cost'] = result['total_cost']
        return 200, None, encode({'data': result})


def _controls(log, book, sender=None):
    return collector.collect(log, 'controls', panel.controls(), AESGCM(_key('controls')), book,
                             sender=sender, check=_check)


def test_resume_replays_original_bytes_then_reconstructs_private_analysis(store):
    service = SyntheticService()
    controls = panel.controls()
    rows, groups = baselines.cohort('split', small=True)
    study = AESGCM(_key('study'))
    analysis_key = AESGCM(_key('analysis'))
    review = {'selection': {}, 'settings': {}, 'after_facts': ['secret-review'],
              'post_trap': [], 'overlap': [], 'base_keys': ['secret-review']}
    with store(True) as log:
        book = _book()
        report, _ = _controls(log, book, service)
        assert report['qualification']['passed'] and service.calls == 72
        assert report['spent_nano'] == [24 * journal.quote(j, 500, n) for j, n in enumerate((4, 16, 4))]
        masked, votes = collector.collect(log, 'study', rows, study, book, sender=service, check=_check)
        assert service.calls == 3 * (len(controls) + len(rows))
        assert masked['agreement']['fleiss']['invalid'] > 0
        sealed = collection._analysis(log, analysis_key, rows, groups, review, votes, masked, replay=False)
        assert sealed['release'] is False and 'settings' not in sealed
        contents = log.path.read_bytes()
        for secret in (b'secret-review', b'EXTERNAL', b'fixture-', rows[0]['summary'].encode()):
            assert secret not in contents
    with store() as log:
        book = _book()
        assert _controls(log, book)[0] == report
        observed, original = collector.collect(log, 'study', rows, study, book)
        result = collection._analysis(log, analysis_key, rows, groups, review, original, observed, replay=True)
        assert 'private_transcript_review' not in result
        assert next(iter(result['settings'].values()))['reports']['majority']['status'] == 'COUNTS_ONLY'
        assert next(iter(result['settings'].values()))['audit']['complete'] == 16
        assert log.head == sealed['sealed_analysis']


@pytest.mark.parametrize('incident', ['post', 'policy', 'lookup', 'fallback', 'overcharge', 'workspace', 'byok-cost'])
def test_unsettled_attempt_survives_restart_and_never_redispatches(store, incident):
    sender = SyntheticService(incident)
    for first in (True, False):
        book = _book()
        with store(first) as log, pytest.raises((ValueError, OSError)):
            _controls(log, book, sender)
        assert book.budget.pending is not None
        assert sender.calls == (1 if incident in ('post', 'policy') else 3)


def test_staged_success_can_be_settled_without_second_post(store):
    sender = SyntheticService()
    key = AESGCM(_key('controls'))
    (j, row_id), _, _, body = next(instrument._requests(panel.controls()))
    wire = encode(body)
    with store(True) as log:
        log.append('reserve', ['first', [['controls', j, row_id], wire.hex(), journal.RESERVES[j]]], key)
        status, rid, raw = sender.post(j, wire)
        log.append('response', [status, rid, raw.hex()], key)
    with store() as log:
        assert _controls(log, _book(), sender)[0]['qualification']['passed']
        assert sender.calls == 72


def test_private_log_refuses_wrong_key_changed_order_and_concurrent_writer(store):
    with store(True) as log:
        log.append('deposit', ['SELF'], AESGCM(_key('study')))
        with pytest.raises(BlockingIOError):
            with store():
                pytest.fail('parallel writer acquired')
    with store() as log:
        with pytest.raises(ValueError, match='stage'):
            log.take('approval/open')
        with pytest.raises(InvalidTag):
            log.take('deposit', AESGCM(_key('controls')))
    with pytest.raises(FileExistsError):
        with store(True):
            pytest.fail('checkpoint reset')


@pytest.mark.parametrize('target', ['truncate', 'fork', 'anchor'])
def test_local_checkpoint_detects_partial_rollback_and_tampering(store, target):
    with store(True) as log:
        log.append('approval', [1])
        log.append('seal', [2])
    if target == 'anchor':
        log.anchor.write_bytes(log.anchor.read_bytes()[:-32])
    else:
        data = log.path.read_bytes()
        log.path.write_bytes(data.splitlines(keepends=True)[0] if target == 'truncate' else data.replace(b'seal', b'fake'))
    with pytest.raises(ValueError, match='stale|fork|divergent'):
        with store():
            pytest.fail('tampering accepted')


def test_one_nano_short_control_allocation_prevents_first_call(store):
    sender = SyntheticService()
    budget = journal.Budget(journal.CAPS, sum(journal.CAPS), controls_cap=journal.RESERVES[0] - 1)
    with store(True) as log, pytest.raises(ValueError, match='cap'):
        _controls(log, collector.Accounting(budget, _digest(_WORKSPACE)), sender)
    assert sender.calls == 0 and budget.pending is None


def test_local_signature_binds_operator_cohort_purpose_and_remaining_budget(store):
    key = Ed25519PrivateKey.generate()
    plan = {**_window(), 'operator': key.public_key().public_bytes_raw().hex()}
    with store(True) as log:
        with pytest.raises(ValueError):
            authority.gate(log, plan, 'freeze', [0]*3, operator=Ed25519PrivateKey.generate())
        authority.gate(log, plan, 'freeze', [0]*3, operator=key)
    for purpose, spent in [('open', [0]*3), ('freeze', [0, 0, 1])]:
        with store() as log, pytest.raises(ValueError):
            authority.gate(log, plan, purpose, spent)
    with store() as log:
        authority.gate(log, plan, 'freeze', [0]*3)
        with pytest.raises(ValueError, match='prior decision'):
            authority.gate(log, plan, 'election', [0]*3)


def test_helium_quota_counts_controls_and_charges_list_price_even_if_free(monkeypatch):
    plan = instrument.estimate()
    assert plan['helium']['requests'] == 1494
    assert plan['helium']['paced_rpm'] <= 1000
    assert plan['helium']['paced_rpm'] * (2048 + 256) <= 2_000_000
    assert plan['scenarios'][0]['paid_if_helium_free_nano'] == 192_546_720
    monkeypatch.setattr(instrument, 'study_size', lambda: 10_000 - 24)
    assert instrument.estimate()['helium']['requests'] == 10_000
    monkeypatch.setattr(instrument, 'study_size', lambda: 10_000 - 23)
    with pytest.raises(ValueError, match='daily'):
        instrument.estimate()


def test_router_and_helium_reserves_cover_the_whole_panel():
    plan = instrument.estimate()
    assert plan['all_slots_reserved_nano'] == [1494 * (2048 * a + b * out) for a, b, out in
                                               [(100, 500, 64), (1500, 7500, 256), (200, 470, 74)]]
    assert all(used <= cap for used, cap in zip(plan['all_slots_reserved_nano'], journal.CAPS, strict=True))
    assert plan['controls_reserved_nano'] < journal.CONTROL_CAP
    assert plan['scenarios'][0]['total_nano'] == 1_492_326_720
    assert sum(journal.CAPS) == 11 * journal.NANO
    assert sum(plan['all_slots_reserved_nano']) == 8_475_730_920
    assert plan['max_receipt_lookups'] == 5976
