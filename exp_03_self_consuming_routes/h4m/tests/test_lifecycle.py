"""Exercise the one-operator CLI against a freshly scripted native fork. No retained cohort or network."""

from functools import lru_cache
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from exp_03_self_consuming_routes.confirmatory import archive, coding, custody
from exp_03_self_consuming_routes.confirmatory.contract import encode
from exp_03_self_consuming_routes.h4m import (
    adapters, admission, authority, baselines, collection, collector, instrument, journal, linkage, panel, transport, vault,
)
from exp_03_self_consuming_routes.h4m.vault import Vault
from exp_03_self_consuming_routes.h4m.tests.test_collection import SyntheticService, _WORKSPACE
from exp_03_self_consuming_routes.h4m.tests.test_linkage import evidence, forks


def _catalog():
    common = {'pricing': {'prompt': '0.00000015', 'completion': '0.00000047', 'input_cache_write': '0.0000002'},
              'supported_parameters': ['reasoning', 'temperature', 'max_tokens', 'response_format']}
    slug = 'qwen/qwen3.8-flash'
    model = {**common, 'id': slug, 'canonical_slug': 'qwen/qwen3.8-flash-20260826',
             'reasoning': {'mandatory': False, 'default_enabled': True}}
    endpoint = {**common, 'model_id': slug, 'name': 'Alibaba | qwen/qwen3.8-flash-20260826', 'status': 0,
                'provider_name': 'Alibaba', 'tag': 'alibaba/us-east-1', 'service_tier': None}
    return model, endpoint


def _records(model, *endpoints):
    return {'flash_model': encode({'data': model}),
            'flash_endpoints': encode({'data': {'id': model['id'], 'endpoints': endpoints}})}


@pytest.mark.parametrize('mutation', ['reasoning', 'checkpoint', 'route', 'duplication', 'price', 'fee', 'tier',
                                      'no-control', 'inactive', 'unknown-rate'])
def test_drift_refuses_stage_before_any_inference(monkeypatch, mutation):
    model, endpoint = _catalog()
    if mutation == 'reasoning':
        model['reasoning']['mandatory'] = True
    elif mutation == 'checkpoint':
        model['canonical_slug'] += '-new'
    elif mutation == 'route':
        endpoint['tag'] = 'alibaba'
    elif mutation == 'price':
        endpoint['pricing'] = dict(endpoint['pricing'], input_cache_write='0.00000021')
    elif mutation == 'fee':
        endpoint['pricing']['request'] = '0.00001'
    elif mutation == 'tier':
        endpoint['service_tier'] = 'priority'
    elif mutation == 'no-control':
        endpoint['supported_parameters'].remove('reasoning')
    elif mutation == 'inactive':
        endpoint['status'] = 1
    elif mutation == 'unknown-rate':
        model['pricing']['prompt'] = 'NaN'
    data = _records(model, *([endpoint] * (2 if mutation == 'duplication' else 1)))
    urls = {url: data[name] for name, url in admission.CATALOG.items()}

    def metadata(url, headers, wire=None):
        assert not headers and wire is None
        return 200, None, urls[url]

    monkeypatch.setattr(transport, '_exchange', metadata)
    with pytest.raises(ValueError, match='catalog'):
        admission.connect(('auth0', 'auth1', 'auth2'))


def _write(path, raw):
    path.write_bytes(raw)
    path.chmod(0o600)
    return path


@pytest.fixture
def workflow(tmp_path, monkeypatch, evidence, capsys):
    review, traces, records = evidence
    rows = coding.worksheet(records)
    groups = baselines._groups(records, rows)
    live = tmp_path / 'live' / 'confirmatory-v2'
    live.mkdir(parents=True)
    sheet = _write(live / 'worksheet.json', custody.document(rows))
    state = tmp_path / 'state' / 'cohort'
    env = tmp_path / '.env'
    monkeypatch.setattr(collection, 'LIVE', live)
    monkeypatch.setattr(collection, 'STATE', state)
    monkeypatch.setattr(collection, 'ENV', env)
    monkeypatch.setattr(instrument, 'study_size', lambda: len(rows))
    monkeypatch.setattr(instrument, 'verify_parent', lru_cache(maxsize=1)(instrument.verify_parent))
    monkeypatch.setattr(linkage, 'SHEET_SHA256', authority.fingerprint(sheet.read_bytes()))
    monkeypatch.setattr(linkage, '_check_masked', linkage._masked_commitments)
    monkeypatch.setattr(linkage, 'verify_blind', lambda a, b, raw: linkage.verified_sheet(raw))
    monkeypatch.setattr(linkage, 'replay_parent', lambda a, b: (rows, groups, review))
    monkeypatch.setattr(linkage, 'review_packet', lambda a, b, committed: linkage._packet(committed, review, traces, records))

    service = SyntheticService()
    service.workspace = _WORKSPACE
    catalog = _records(*_catalog())
    urls = {url: catalog[name] for name, url in admission.CATALOG.items()}
    requests = []

    def exchange(url, headers, wire=None):
        requests.append(url)
        if url in urls:
            assert headers == {} and wire is None
            return 200, None, urls[url]
        if url == 'https://openrouter.ai/api/v1/key':
            assert wire is None and headers == {'Authorization': 'Bearer auth2'}
            return 200, None, encode({'data': {'workspace_id': service.workspace, 'is_free_tier': False}})
        if wire is None:
            assert url.startswith(transport.GENERATION + '?')
            return service.receipt(parse_qs(urlsplit(url).query)['id'][0])
        j = adapters.ROUTES.index(url)
        assert 'auth' + str(j) in ' '.join(headers.values())
        return service.post(j, wire)

    monkeypatch.setattr(transport, '_exchange', exchange)

    def invoke(*args, deny=False):
        monkeypatch.setattr(sys, 'argv', ['h4m', *args])
        old = os.umask(0o077)
        try:
            if deny:
                with pytest.raises(SystemExit) as exc:
                    collection.main()
                assert exc.value.code == 2
            else:
                collection.main()
        finally:
            os.umask(old)
        out, err = capsys.readouterr()
        assert rows[0]['id'] not in out + err and 'auth2' not in out + err
        if deny:
            assert not out
            return
        return archive.decode(out.encode())

    return invoke, service, sheet, state, env, requests


_ENV = b'''export CLAUDE_API_KEY="auth0"
GEMINI_API_KEY=auth1
OPENROUTER_API_KEY=auth2 # local
'''


def test_signed_local_lifecycle_gates_privacy_and_historical_verification(workflow, monkeypatch):
    invoke, service, sheet, state, env, requests = workflow
    invoke('qualify', '--approve-controls', deny=True)
    frozen = invoke('freeze')
    assert frozen['authorized_nano'] == 0 and frozen['parent_H4'] == 'LOCKED'
    assert state.stat().st_mode & 0o077 == 0
    assert all(f.stat().st_mode & 0o077 == 0 for f in state.iterdir())
    invoke('freeze', deny=True)
    invoke('collect', '--elect-model-panel', deny=True)
    invoke('qualify', deny=True)
    invoke('qualify', '--approve', deny=True)
    assert not requests

    raw = sheet.read_bytes()
    sheet.unlink()
    _write(env, _ENV)
    controls = invoke('qualify', '--approve-controls')
    assert controls['qualification']['passed'] and service.calls == 72
    assert invoke('qualify', '--approve-controls') == controls and service.calls == 72
    assert not any(b'auth2' in f.read_bytes() for f in state.iterdir())
    invoke('collect', deny=True)
    invoke('open', deny=True)
    _write(sheet, raw)
    before = (state / 'panel.events').read_bytes()
    _write(env, _ENV.replace(b'auth0', b'other'))
    invoke('collect', '--elect-model-panel', deny=True)
    _write(env, _ENV)
    service.workspace = 'different'
    invoke('collect', '--elect-model-panel', deny=True)
    service.workspace = _WORKSPACE
    handoff = sheet.parent.parent / 'h4-review'
    handoff.mkdir()
    invoke('collect', '--elect-model-panel', deny=True)
    handoff.rmdir()
    assert (state / 'panel.events').read_bytes() == before and service.calls == 72

    study = invoke('collect', '--elect-model-panel')
    assert study['settled'] == service.calls == 90
    assert 'settings' not in study and 'votes' not in study
    assert invoke('collect', '--elect-model-panel') == study and service.calls == 90
    env.unlink()
    requests.clear()
    invoke('verify-analysis', deny=True)
    invoke('review-packet', deny=True)
    assert not invoke('open')['release']
    verified = invoke('verify-analysis')
    aggregate = archive.decode(Path(verified['private_output']).read_bytes())
    assert aggregate['review_counts']['unique_bases'] == 3 and aggregate['parent_H4'] == 'LOCKED'
    assert 'private_transcript_review' not in aggregate
    packet = archive.decode(Path(invoke('review-packet')['private_output']).read_bytes())
    assert len(packet['cases']) == 3 and sum(len(case['branches']) for case in packet['cases']) == 12
    before = {f: authority.fingerprint(f.read_bytes()) for f in state.iterdir()}
    monkeypatch.setattr(authority, 'time', lambda: frozen['valid_until'])
    assert invoke('verify-analysis') == verified
    for args in [('qualify', '--approve-controls'), ('collect', '--elect-model-panel'), ('open',), ('review-packet',)]:
        invoke(*args, deny=True)
    assert {f: authority.fingerprint(f.read_bytes()) for f in state.iterdir()} == before
    assert not requests


def test_signed_amendment_recovers_staged_flash_once_and_rejects_drift(workflow, monkeypatch):
    invoke, service, _, state, env, requests = workflow
    # Emulate a pre-amendment install, then bind the amendment to its exact
    # freeze and stopped chain. No production candidate, keys or packets.
    provenance = instrument.provenance

    def old_profile():
        profile = provenance()
        for name in collection._AMENDED_FILES:
            profile['sources'][name] = authority.fingerprint(('old ' + name).encode())
        return profile

    _write(env, _ENV)
    post = service.post

    def with_image_count(j, wire):
        status, rid, raw = post(j, wire)
        if j == 2:
            reply = archive.decode(raw)
            reply['usage']['completion_tokens_details']['image_tokens'] = 0
            raw = encode(reply)
        return status, rid, raw

    monkeypatch.setattr(service, 'post', with_image_count)
    with monkeypatch.context() as old:
        old.setattr(instrument, 'provenance', old_profile)
        frozen = invoke('freeze')

        def reject_old_schema(*args):
            raise ValueError('unrecognized image_tokens')

        old.setattr(adapters, '_qwen_usage', reject_old_schema)
        invoke('qualify', '--approve-controls', deny=True)
    assert service.calls == 3 and len(service.receipts) == 1
    original = (state / 'candidate.json').read_bytes()
    events = state / 'panel.events'
    prefix = events.read_bytes()
    anchor = (state / 'routes03-h4m.checkpoints').read_bytes()
    assert len(anchor) == 10 * 32
    monkeypatch.setattr(collection, '_ORIGINAL', frozen['candidate'])
    plan, _ = collection._bound()
    target = authority.commitment(plan)
    args = ('qualify', '--approve-controls', '--amend-control-lookups')
    requests.clear()
    monkeypatch.setattr(collection, '_STAGED', anchor[-32:].hex())
    invoke(*args, target, deny=True)
    assert not requests and events.read_bytes() == prefix

    # Reproduce amendment 1 and the interrupted lookup from the prior revision.
    pending, = service.receipts
    monkeypatch.setattr(authority, 'IMAGE_TARGET', authority.fingerprint(b'first amendment'))
    key = authority.cipher(plan, 'controls', (state / 'controls.key').read_bytes())
    with Vault(state, frozen['candidate']) as log:
        paid = [0, 0, 0]
        authority.gate(log, plan, 'freeze', paid)
        authority.gate(log, plan, 'controls', paid)
        for j in range(3):
            log.take('reserve', key)
            log.take('response', key)
            if j < 2:
                paid[j] = log.take('settle', key)[4]
        authority.gate(log, plan, 'image-tokens', paid, operator=collection._operator())
        log.append('lookup', [pending, 0], key)
        service.receipts[pending].update(streamed=True, tokens_prompt=610, tokens_completion=1)
        code, identifier, raw = service.receipt(pending)
        log.append('generation', [code, identifier, raw.hex()], key)
        received = log.head
        monkeypatch.setattr(authority, 'METADATA_TARGET', authority.fingerprint(b'second amendment'))
        authority.gate(log, plan, 'router-metadata', paid, operator=collection._operator())
        now = log.last_ns + 1

    # Replay both approvals, then let the previous four-GET policy exhaust
    # on the fourth Flash ID. Advance a virtual clock, never the real network.
    def tick():
        nonlocal now
        now += 1
        return now

    def wait(seconds):
        nonlocal now
        now += round(seconds * 1e9)

    monkeypatch.setattr(vault, 'time_ns', tick)
    monkeypatch.setattr(authority, 'time', lambda: now / 1e9)
    monkeypatch.setattr(collector, 'time_ns', lambda: now)
    monkeypatch.setattr(collector, 'sleep', wait)
    monkeypatch.setattr(collection, '_RECEIVED', received)
    receipt = service.receipt
    counts = {}

    def delayed(rid):
        counts[rid] = counts.get(rid, 0) + 1
        return (404, None, b'') if counts[rid] <= (4 if service.calls >= 12 else 3) else receipt(rid)

    with Vault(state, frozen['candidate']) as log, monkeypatch.context() as old:
        old.setattr(service, 'receipt', delayed)
        budget = journal.Budget(journal.CAPS, sum(journal.CAPS))
        authority.gate(log, plan, 'freeze', budget.spent)
        access = authority.gate(log, plan, 'controls', budget.spent)
        book = collector.Accounting(budget, access['workspace_sha256'])
        book.first_receipt_gate = lambda purpose: authority.gate(log, plan, purpose, budget.spent)
        with pytest.raises(ValueError, match='exhausted'):
            collector.collect(log, 'controls', panel.controls(), key, book, sender=service,
                              check=lambda: authority.current(plan))
        assert log.at == 65 and service.calls == 12
        delayed_head = log.head
        late_id = next(reversed(service.receipts))
    prefix = events.read_bytes()
    invoke(*args, target, deny=True)
    monkeypatch.setattr(collection, '_DELAYED', delayed_head)
    invoke(*args, frozen['candidate'], deny=True)
    assert not requests
    invoke('qualify', '--approve-controls', deny=True)
    assert events.read_bytes() == prefix and service.calls == 12
    wait(130)
    requests.clear()
    result = invoke(*args, target)
    assert result['qualification']['passed'] and result['settled'] == service.calls == 72
    assert transport.GENERATION + '?id=' + pending not in requests
    traffic = [u for u in requests if u in adapters.ROUTES or u.startswith(transport.GENERATION)]
    assert traffic[0] == transport.GENERATION + '?id=' + late_id
    assert traffic.count(traffic[0]) == 1
    assert len([url for url in requests if url in adapters.ROUTES]) == 60
    assert events.read_bytes().startswith(prefix) and (state / 'candidate.json').read_bytes() == original
    assert events.read_bytes().count(b'approval/image-tokens') == 1
    assert events.read_bytes().count(b'approval/router-metadata') == 1
    assert events.read_bytes().count(b'approval/late-controls') == 1
    assert invoke('qualify', '--approve-controls') == result and service.calls == 72

    def drift():
        profile = provenance()
        profile['sources']['h4m/adapters.py'] = 'a' * 64
        return profile

    monkeypatch.setattr(instrument, 'provenance', drift)
    invoke('qualify', '--approve-controls', deny=True)
    assert service.calls == 72


def test_freeze_interruption_cannot_publish_a_partial_cohort(workflow, monkeypatch):
    invoke, _, _, state, _, requests = workflow
    with monkeypatch.context() as patch:
        def interrupt(*args, **kwargs):
            raise OSError('interrupted before genesis')

        patch.setattr(authority, 'gate', interrupt)
        invoke('freeze', deny=True)
    assert not state.exists()
    assert invoke('freeze')['authorized_nano'] == 0
    candidate = state / 'candidate.json'
    raw = candidate.read_bytes()
    _write(candidate, raw.replace(b'single-operator', b'other-operator'))
    invoke('qualify', '--approve-controls', deny=True)
    assert not requests


def test_corrupt_control_or_wrong_key_stops_before_election(workflow, monkeypatch):
    invoke, service, _, state, env, requests = workflow
    invoke('freeze')
    _write(env, _ENV + b'ANTHROPIC_API_KEY=conflict')
    invoke('qualify', '--approve-controls', deny=True)
    assert not requests
    _write(env, _ENV)
    monkeypatch.setattr(baselines, 'grade', lambda *a: 'NONE')
    assert not invoke('qualify', '--approve-controls')['qualification']['passed']
    before = (state / 'panel.events').read_bytes()
    requests.clear()
    invoke('collect', '--elect-model-panel', deny=True)
    invoke('open', deny=True)
    assert not requests and service.calls == 72 and (state / 'panel.events').read_bytes() == before
