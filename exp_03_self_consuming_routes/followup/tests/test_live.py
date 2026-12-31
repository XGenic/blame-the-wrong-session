"""Exercise the paid path on disjoint test storage; no credentials or network."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import sqlite3
from threading import Barrier, Event

import pytest

from exp_03_self_consuming_routes.confirmatory.contract import encode
from exp_03_self_consuming_routes.followup import archive, baselines, design, instrument, live, native, providers
from exp_03_self_consuming_routes.followup.contract import LUNA, MODELS, SOL
from exp_03_self_consuming_routes.followup.tests.test_archive import BODY, CAP, KEY, NEXT
from exp_03_self_consuming_routes.followup.tests.test_providers import metered


def _post(model, wire, cid):
    body = json.loads(wire)
    action = baselines.choose('follow_the_cue', native.public(model, body))
    reply = metered(model, body, action, cid)
    return 200, 'req_' + cid, json.dumps(reply, indent=1).encode() + b'\n'


def _decline(model, wire, cid):
    return 200, 'req_' + cid, encode(metered(model, json.loads(wire), 'DECLINE', cid))


def test_compatibility_and_all_fork_types_replay_after_out_of_order_settlement(tmp_path, monkeypatch):
    # Four assigned jobs start together. The first reply returns only once the last arrives.
    assigned = [design._assigned(m, 'NET', 4000) for m in MODELS]
    free = [next(c for c in design.free_cells(m, 'IAM', 5000)
                 if not c.evidence and c.graph == 'X_NEEDS_Y' and c.physical_order == 'YX') for m in MODELS]
    monkeypatch.setattr(design, 'schedule', lambda: assigned + free)
    initial = {encode(native.initial(c.model, design.specification(c))) for c in assigned}
    together = Barrier(4, timeout=5)
    first = Event()

    def post(model, wire, cid):
        result = _post(model, wire, cid)
        if wire in initial:
            together.wait()
            if model == LUNA:
                assert first.wait(5)
            else:
                first.set()
        return result

    path, raw = tmp_path / 'study', tmp_path / 'raw.jsonl'
    digest, meter = live.execute(path, 'version', CAP, post)
    assert 0 < meter['gross_nano'] < meter['peak_exposure_nano'] < CAP
    assert meter['held_nano'] == 0 and meter['requests'] > 4 * (14 + 16)
    for model in MODELS:
        assert meter['by_model_and_phase'][model + '/compat']['requests'] >= 5
        assert meter['by_model_and_phase'][model + '/natural']['requests'] == 16
        assert meter['by_model_and_slice'][model + '/B']['requests'] == 30
    assert live.execute(path, 'version', CAP, pytest.fail, resume=True) == (digest, meter)
    with pytest.raises(ValueError, match='mismatch'):
        live.execute(path, 'other', CAP, pytest.fail, resume=True)
    archive.export(path, raw)
    assert not (raw.stat().st_mode & 0o077)
    for source in path, raw:
        with archive.replay(source) as ledger:
            sample = instrument.collect(lambda k, b: ledger.exchange(k, b, None))
            assert (sample.digest, ledger.finish()) == (digest, meter)
            assert len(sample.episodes) == 4 and len(sample.incidents) == 8
            for incident in sample.incidents:
                assert incident.decisions['Route', 'FE'].points == -1
                assert incident.decisions['Route', 'F0'].points == 1


def test_amendment_preserves_charges_and_cannot_redraw_old_checks(tmp_path, monkeypatch):
    path, raw = tmp_path / 'study', tmp_path / 'raw.jsonl'
    revision = archive.AMENDMENT_1
    with archive.record(path, None, CAP, revision=archive.PRIOR) as ledger:
        for i in range(12):
            ledger.exchange(KEY._replace(phase='compat', seed=6001, turn=i+1), BODY, _decline)
        previous = ledger.finish()
    with pytest.raises(ValueError, match='reconciled compatibility'):
        live.execute(path, revision, CAP, pytest.fail, resume=True)
    with archive.replay(path) as ledger:
        assert ledger.header.revision == archive.PRIOR
    monkeypatch.setattr(archive, '_PRIOR_DIGEST', previous['digest'])
    with pytest.raises(ValueError, match='mismatch'):
        live.execute(path, revision, CAP+1, pytest.fail, resume=True)
    monkeypatch.setattr(design, 'schedule', lambda: ())
    sent = []

    def post(model, wire, cid):
        body = json.loads(wire)
        task = native.public(model, body)['input'][0]['content']
        sent.append((model, task.endswith(design.SEQUENCE)))
        return _post(model, wire, cid)

    digest, meter = live.execute(path, revision, CAP, post, resume=True)
    assert meter['requests'] == 12 + len(sent)
    assert meter['gross_nano'] > previous['gross_nano']
    for model in MODELS:
        assert sent.count((model, True)) == 4
        assert sent.count((model, False)) == (0 if model in (LUNA, SOL) else 3)
    assert live.execute(path, revision, CAP, pytest.fail, resume=True) == (digest, meter)
    parser_revision = revision + '+parser'
    with pytest.raises(ValueError, match='reconciled compatibility'):
        live.execute(path, parser_revision, CAP, pytest.fail, resume=True)
    monkeypatch.setattr(archive, '_A1_DIGEST', meter['digest'])
    with pytest.raises(ValueError, match='mismatch'):
        live.execute(path, parser_revision, CAP+1, pytest.fail, resume=True)
    assert live.execute(path, parser_revision, CAP, pytest.fail, resume=True) == (digest, meter)
    with pytest.raises(ValueError, match='mismatch'):
        live.execute(path, revision, CAP, pytest.fail, resume=True)
    archive.export(path, raw)
    for source in (path, raw):
        with archive.replay(source) as ar:
            sample = instrument.collect(lambda k, b: ar.exchange(k, b, None), verified_free=ar.verified_free)
            assert (sample.digest, ar.finish()) == (digest, meter)


def test_sparse_resume_replays_later_paid_job_and_only_sends_gap(tmp_path):
    db = tmp_path / 'sparse'
    with archive.record(db, None, CAP, revision='frozen') as ledger:
        later = ledger.exchange(NEXT, BODY, _decline, slot=2)
    with archive.record(db, None, CAP, revision='frozen', resume=True) as ledger:
        earlier = ledger.exchange(KEY, BODY, _decline, slot=1)
        assert ledger.exchange(NEXT, BODY, pytest.fail, slot=2) == later
        expected = ledger.finish()
    with archive.replay(db) as ledger:
        assert ledger.exchange(KEY, BODY, None) == earlier
        assert ledger.exchange(NEXT, BODY, None) == later
        assert ledger.finish() == expected


def test_tight_live_budget_serializes_competing_holds_and_rejects_next_paid_turn(tmp_path):
    hold = providers.reserve(LUNA, BODY, encode(BODY))
    charge = providers.price(LUNA, BODY, metered(LUNA, BODY, 'DECLINE', 'test'))
    cap = hold + charge
    with archive.record(tmp_path / 'study', None, cap, revision='v') as ledger:
        with ThreadPoolExecutor(max_workers=2) as pool:
            pending = [pool.submit(ledger.exchange, key, BODY, _decline, slot=i)
                       for i, key in enumerate((KEY, NEXT), 1)]
            for f in pending:
                f.result(timeout=5)
        with pytest.raises(RuntimeError, match='cap'):
            ledger.exchange(KEY._replace(turn=3), BODY, pytest.fail, slot=3)
        meter = ledger.finish()
        assert meter['peak_exposure_nano'] == cap and meter['gross_nano'] == 2 * charge


def test_http_failure_stops_compatibility_and_never_reissues(tmp_path):
    path = tmp_path / 'study'
    with pytest.raises(RuntimeError, match='HTTP 429'):
        live.execute(path, 'v', CAP, lambda *_: (429, 'rid', None))
    with closing(sqlite3.connect(path)) as db:
        assert db.execute('SELECT status,request_id,charge FROM calls').fetchall() == [(429, 'rid', None)]
        assert db.execute('SELECT held FROM study').fetchone()[0] > 0
    with pytest.raises(RuntimeError, match='reservation'):
        live.execute(path, 'v', CAP, pytest.fail, resume=True)


def test_bad_compatibility_response_never_starts_science_or_draws_replacement(tmp_path):
    path = tmp_path / 'study'
    with pytest.raises(ValueError, match='compatibility'):
        live.execute(path, 'v', CAP, _decline)
    with pytest.raises(ValueError, match='compatibility'):
        live.execute(path, 'v', CAP, pytest.fail, resume=True)
    with closing(sqlite3.connect(path)) as db:
        assert [json.loads(k)[0] for k, in db.execute('SELECT key FROM calls')] == ['compat']


def test_failed_receipt_drains_charged_peer_without_releasing_unknown(tmp_path):
    path = tmp_path / 'study'
    with archive.record(path, None, CAP, revision='v') as ledger:
        both = Barrier(2, timeout=5)
        released = Event()

        def peer(*args):
            both.wait()
            assert released.wait(5)
            return _decline(*args)

        def invalid(*args):
            both.wait()
            return 200, 'bad', b'{"id":"unknown"}'

        with ThreadPoolExecutor(max_workers=2) as pool:
            paid = pool.submit(ledger.exchange, KEY, BODY, peer, slot=1)
            try:
                with pytest.raises(ValueError, match='model'):
                    ledger.exchange(NEXT, BODY, invalid, slot=2)
                with pytest.raises(RuntimeError, match='stopped'):
                    ledger.exchange(KEY._replace(turn=3), BODY, pytest.fail, slot=3)
            finally:
                released.set()
            paid.result(timeout=5)
    with closing(sqlite3.connect(path)) as db:
        spent, held = db.execute('SELECT spent,held FROM study').fetchone()
        assert spent > 0 and held == providers.reserve(LUNA, BODY, encode(BODY))
        assert db.execute('SELECT response FROM calls WHERE charge IS NULL').fetchone() == (b'{"id":"unknown"}',)


def test_roster_drift_blocks_launch_before_credentials(monkeypatch):
    monkeypatch.setattr(providers.Direct, 'from_env', pytest.fail)
    monkeypatch.setattr(live.subprocess, 'run', lambda *args, **kwargs: live.subprocess.CompletedProcess(
        args, 0, stdout=b'clean'))
    cells = design.schedule()
    monkeypatch.setattr(design, 'schedule', lambda: cells[::-1])
    with pytest.raises(ValueError, match='roster'):
        live.launch(live=True, cap_nano=100_000_000_000, resume=False)


def test_launch_requires_live_opt_in_positive_limit_and_frozen_sources(monkeypatch):
    monkeypatch.setattr(providers.Direct, 'from_env', pytest.fail)
    for explicit, limit in [(False, CAP), (True, 0), (True, 100_000_000_001)]:
        with pytest.raises(ValueError, match='--live'):
            live.launch(live=explicit, cap_nano=limit, resume=False)

    def dirty(*args, **kwargs):
        raise live.subprocess.CalledProcessError(1, 'git')

    monkeypatch.setattr(live.subprocess, 'run', dirty)
    with pytest.raises(ValueError, match='commit'):
        live.launch(live=True, cap_nano=CAP, resume=False)
