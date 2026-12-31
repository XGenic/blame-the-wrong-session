"""Exercise the direct path with local receipts only. No keys, network or study ledger."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Lock
from types import SimpleNamespace

import pytest

from exp_03_self_consuming_routes.balanced_source import baselines, instrument, live, native, providers
from exp_03_self_consuming_routes.balanced_source.contract import MODELS, PAIRS
from .test_providers import metered


def _receipt(model, body, action, client):
    reply = metered(model, body, action, client)
    return 200, 'req_' + client, json.dumps(reply, indent=1).encode() + b'\n'


@pytest.mark.parametrize('enabled,cap', [(False, live.MAX_NANO), (True, 0), (True, live.MAX_NANO + 1)])
def test_launch_requires_explicit_consent_and_bounded_cap(enabled, cap):
    with pytest.raises(ValueError, match='--live'):
        live.launch(live=enabled, cap_nano=cap, resume=False)


def test_draft_or_mismatched_digest_stops_before_authentication(tmp_path, monkeypatch):
    path = tmp_path / 'protocol.md'
    monkeypatch.setattr(instrument, 'PROTOCOL', path)
    monkeypatch.setattr(providers.Direct, 'from_env', pytest.fail)
    for state in ('Draft', 'Frozen'):
        path.write_text(f'# Title\n\n**{state} v0.2 · `routes03-bs1`**\n\nOrdered roster SHA-256: `wrong`\n')
        with pytest.raises(ValueError, match='draft'):
            live.launch(live=True, cap_nano=live.MAX_NANO, resume=False)


def test_missing_compatibility_history_is_not_redrawn(tmp_path):
    path = tmp_path / 'study'

    def depart(model, wire, client):
        return _receipt(model, json.loads(wire), 'DECLINE', client)

    for resume in (False, True):
        with pytest.raises(ValueError, match='untested continuation'):
            live.execute(path, 'test', live.MAX_NANO, pytest.fail if resume else depart, resume=resume)


def test_compatibility_must_replay_before_first_study_admission(tmp_path, monkeypatch):
    path = tmp_path / 'study'
    original = instrument.compatibility
    calls = attempts = 0

    def disagree(send):
        nonlocal calls
        calls += 1
        rows = original(send)
        if calls == 2:
            rows[-1]['action'] = 'other_text'
        return rows

    def post(model, wire, client):
        nonlocal attempts
        attempts += 1
        body = json.loads(wire)
        action = baselines.choose('event_join', native.public(model, body))
        return _receipt(model, body, action, client)

    monkeypatch.setattr(instrument, 'compatibility', disagree)
    with pytest.raises(ValueError, match='compatibility replay'):
        live.execute(path, 'test', live.MAX_NANO, post)
    assert attempts == 30


@pytest.fixture
def rehearsal_dir(tmp_path):
    # Keep the full 3,198 requests and the real SQLite durability settings, but
    # avoid thousands of disk flushes for synthetic receipts on Linux.
    ram = Path('/dev/shm')
    with TemporaryDirectory(dir=ram if ram.is_dir() else tmp_path) as directory:
        yield Path(directory)


def test_sparse_resume_four_workers_and_raw_replay_share_a_single_cap(rehearsal_dir, monkeypatch):
    path = rehearsal_dir / 'study.sqlite3'
    revision = 'test:' + instrument.manifest()['roster_sha256']
    gate = Barrier(4, timeout=5)
    lock, sent = Lock(), set()
    failed = False
    higher = {m for m, _ in PAIRS}

    def post(model, wire, client):
        nonlocal failed
        body = json.loads(wire)
        public = native.public(model, body)
        decision = len(public['tools']) == 2
        with lock:
            fingerprint = (model, sha256(wire).digest())
            assert fingerprint not in sent, 'a paid request was redrawn'
            sent.add(fingerprint)
            n = len(sent)
            if n > 30 and decision and not failed and b'withheld' in wire:
                failed = True
                return 504, 'lost', None
        if 31 <= n <= 34:
            gate.wait()
        # Nonconforming fixture decisions are not a gate on model quality.
        policy = 'event_join' if model in higher else 'v01_shortcut'
        action = 'DECLINE with prose' if n <= 30 and decision else baselines.choose(policy, public)
        return _receipt(model, body, action, client)

    def interrupt(message):
        if message.startswith('Base episodes: 48/'):
            raise InterruptedError('operator pause')

    with pytest.raises(InterruptedError, match='operator pause'):
        live.execute(path, revision, live.MAX_NANO, post, progress=interrupt)
    with pytest.raises(ValueError, match='mismatch'):
        live.execute(path, 'different', live.MAX_NANO, pytest.fail, resume=True)
    with pytest.raises(ValueError, match='mismatch'):
        live.execute(path, revision, live.MAX_NANO - 1, pytest.fail, resume=True)
    monkeypatch.setattr(live, 'LEDGER', path)
    monkeypatch.setattr(live, 'frozen_revision', lambda: revision)
    monkeypatch.setattr(providers.Direct, 'from_env', lambda _: SimpleNamespace(post=post))
    report = live.launch(live=True, cap_nano=live.MAX_NANO, resume=True)
    meter = report['metering']
    assert meter['requests'] == len(sent) == 3198
    assert failed and 0 < meter['conservative_nano'] < meter['gross_nano']
    assert meter['gross_nano'] == meter['metered_nano'] + meter['conservative_nano']
    assert meter['gross_nano'] <= meter['peak_exposure_nano'] <= live.MAX_NANO and not meter['held_nano']
    assert report['primary_pass'] and report['secondary_pass'] and report['draws'] == 10000
    assert report['revision'] == revision and 'synthetic_input_deltas' not in report
    for model in MODELS:
        assert meter['by_model_and_phase'][model + '/compat']['requests'] == 5
        assert report['settings'][model]['K']['complete_total'] == (48 if model in higher else 24)
    assert not ((rehearsal_dir / 'raw.jsonl').stat().st_mode & 0o077)
    assert instrument.replay(path) == report
    with pytest.raises(ValueError, match='10,000'):
        instrument.replay(path, draws=0)
    with pytest.raises(FileExistsError):
        live.launch(live=True, cap_nano=live.MAX_NANO, resume=True)
