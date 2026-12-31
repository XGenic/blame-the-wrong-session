import http.client
import json
from unittest.mock import Mock

import pytest

from exp_03_self_consuming_routes.followup import native, providers
from exp_03_self_consuming_routes.followup.contract import CLAUDE, GEMINI, LUNA, MODELS, SOL


def metered(model, body, action, nonce):
    """Add the live service echoes and cache receipts to an offline policy response."""
    reply = native.mock_response(model, body, action, nonce)
    if model == CLAUDE:
        reply['usage'].update(inference_geo='global', speed='standard', cache_creation_input_tokens=0,
                              cache_read_input_tokens=0)
    elif model != GEMINI:
        reply.update(reasoning={'effort': 'medium', 'context': 'all_turns'}, input_transformations=[],
                     max_output_tokens=2048, store=False, parallel_tool_calls=False)
        reply['usage']['input_tokens_details'] = {
            'cached_tokens': 0, 'cache_write_tokens': 0,
            'cache_write_tokens_details': {'ttl_30m_tokens': 0, 'ttl_12h_tokens': 0}}
    return reply


def _request(model):
    return native.initial(model, {'instructions': 'Archive.', 'input': [{'role': 'user', 'content': 'X'}],
                                  'tools': [{'type': 'function', 'name': 'archive_resource', 'description': 'Archive.',
                                             'parameters': {'type': 'object', 'properties': {}}}]})


@pytest.mark.parametrize('model, normal, hit, write, output', [(LUNA, 100, 10, 125, 500), (SOL, 2000, 100, 2500, 10000)])
def test_openai_cache_rates_replace_base_price(model, normal, hit, write, output):
    body = _request(model)
    reply = metered(model, body, 'DECLINE', 'turn')
    data = reply['usage']
    split = data['input_tokens_details']
    split.update(cached_tokens=23, cache_write_tokens=17)
    split['cache_write_tokens_details']['ttl_30m_tokens'] = 17
    expected = (data['input_tokens'] - 40) * normal + 23 * hit + 17 * write + data['output_tokens'] * output
    assert providers.price(model, body, reply) == expected
    del data['output_tokens_details']  # unreported thinking is still in the bill
    assert providers.price(model, body, reply) == expected
    split['cache_write_tokens_details'].update(ttl_30m_tokens=16, ttl_12h_tokens=1)
    with pytest.raises(ValueError):
        providers.price(model, body, reply)


def test_claude_cache_tokens_are_additional_and_require_lifetimes():
    body = _request(CLAUDE)
    reply = metered(CLAUDE, body, 'DECLINE', 'turn')
    data = reply['usage']
    data.update(cache_read_input_tokens=90, cache_creation_input_tokens=28,
                cache_creation={'ephemeral_5m_input_tokens': 8, 'ephemeral_1h_input_tokens': 20})
    expected = data['input_tokens'] * 100 + 90 * 10 + 8 * 125 + 20 * 200 + data['output_tokens'] * 500
    assert providers.price(CLAUDE, body, reply) == expected
    data['cache_creation_input_tokens'] += 1
    with pytest.raises(ValueError):
        providers.price(CLAUDE, body, reply)


def test_gemini_implicit_reads_and_thoughts_only_truncation():
    body = _request(GEMINI)
    reply = metered(GEMINI, body, 'DECLINE', 'turn')
    reply['candidates'] = [{'finishReason': 'MAX_TOKENS', 'index': 0}]
    reply['usageMetadata'] = {'promptTokenCount': 5000, 'cachedContentTokenCount': 4096, 'thoughtsTokenCount': 2048,
                              'totalTokenCount': 7048, 'cacheTokensDetails': [{'modality': 'TEXT', 'tokenCount': 4096}]}
    assert providers.price(GEMINI, body, reply) == 904 * 1500 + 4096 * 75 + 2048 * 7500
    reply['usageMetadata']['cacheTokensDetails'][0]['modality'] = 'AUDIO'
    with pytest.raises(ValueError):
        providers.price(GEMINI, body, reply)


@pytest.mark.parametrize('model, rate, output', [(LUNA, 125, 500), (SOL, 2500, 10000),
                                               (CLAUDE, 200, 500), (GEMINI, 1500, 7500)])
def test_reserve_covers_full_output_and_expensive_input_before_posting(model, rate, output):
    body = _request(model)
    reply = metered(model, body, ('archive_resource', {}), 'turn')
    body = native.advance(model, body, reply, {'ok': True})
    wire = json.dumps(body).encode()
    assert providers.reserve(model, body, wire) >= len(wire) * rate + 2048 * output
    body['tools'].append({'type': 'web_search'})
    with pytest.raises(ValueError):
        providers.reserve(model, body, json.dumps(body).encode())


@pytest.mark.parametrize('model', MODELS)
def test_unknown_model_and_unpriced_context_stop_settlement(model):
    body = _request(model)
    reply = metered(model, body, 'DECLINE', 'turn')
    reply['modelVersion' if model == GEMINI else 'model'] = 'alternate'
    with pytest.raises(ValueError):
        providers.price(model, body, reply)
    with pytest.raises(ValueError):
        providers.reserve(model, body, b'x' * 100_001)


@pytest.mark.parametrize('model, field, extra', [
    (SOL, None, {'reasoning': {'context': 'all_turns', 'effort': 'low'}}),
    (SOL, None, {'input_transformations': [{'type': 'removed'}]}),
    (SOL, None, {'tool_choice': 'required'}),
    (LUNA, None, {'service_tier': 'priority'}),
    (LUNA, None, {'output': [{'type': 'web_search_call'}]}),
    (LUNA, 'usage', {'input_tokens_details': {'cached_tokens': 0}}),
    (SOL, 'usage', {'output_tokens': False}),
    (CLAUDE, 'usage', {'service_tier': 'batch'}),
    (CLAUDE, 'usage', {'inference_geo': 'us'}),
    (CLAUDE, 'usage', {'server_tool_use': {'web_search_requests': 1}}),
    (CLAUDE, 'usage', {'iterations': [{'type': 'compaction'}]}),
    (CLAUDE, 'usage', {'cache_read_input_tokens': 100_000}),
    (GEMINI, 'usageMetadata', {'cachedContentTokenCount': -1}),
    (GEMINI, 'usageMetadata', {'toolUsePromptTokenCount': 1}),
    (GEMINI, 'usageMetadata', {'serviceTier': 'priority'}),
    (GEMINI, 'usageMetadata', {'newBillingMetric': 1}),
])
def test_ambiguous_receipts_never_settle(model, field, extra):
    body = _request(model)
    reply = metered(model, body, 'DECLINE', 'turn')
    (reply if field is None else reply[field]).update(extra)
    with pytest.raises(ValueError):
        providers.price(model, body, reply)


_ENV = '''export CLAUDE_API_KEY="anthropic-test-key"
GEMINI_API_KEY=google-test-key # no expansion
OPENAI_API_KEY='openai-test-key'
UNRELATED="malformed
'''


@pytest.fixture
def transport(tmp_path, monkeypatch):
    connect = Mock()
    monkeypatch.setattr(http.client, 'HTTPSConnection', connect)
    path = tmp_path / 'credentials'
    path.write_text(_ENV)
    return providers.Direct.from_env(path), connect


@pytest.mark.parametrize('model, host, path, auth, value', [
    (LUNA, 'api.openai.com', '/v1/responses', 'Authorization', 'Bearer openai-test-key'),
    (SOL, 'api.openai.com', '/v1/responses', 'Authorization', 'Bearer openai-test-key'),
    (CLAUDE, 'api.anthropic.com', '/v1/messages', 'x-api-key', 'anthropic-test-key'),
    (GEMINI, 'generativelanguage.googleapis.com', '/v1beta/models/gemini-helium:generateContent',
     'x-goog-api-key', 'google-test-key'),
])
def test_one_shot_routes_keep_credentials_only_in_auth_headers(transport, model, host, path, auth, value):
    direct, connect = transport
    connection = connect.return_value
    response = connection.getresponse.return_value
    response.status, response.length = 200, 0
    response.getheader.return_value = 'req_123'
    response.read.return_value = b'{"reply":true}'
    assert direct.post(model, b'{}', 'client') == (200, 'req_123', b'{"reply":true}')
    assert connect.call_args.args == (host,) and connect.call_args.kwargs['timeout'] > 0
    assert connection.request.call_args.args == ('POST', path)
    kwargs = connection.request.call_args.kwargs
    assert kwargs['body'] == b'{}' and kwargs['headers'][auth] == value
    assert sum('test-key' in item for item in kwargs['headers'].values()) == 1
    if model == CLAUDE:
        assert kwargs['headers']['anthropic-beta'] == 'inline-tools-2026-09-15'
    connection.close.assert_called_once()


@pytest.mark.parametrize('status', [307, 401, 429, 503])
def test_no_redirect_retry_or_diagnostic_retention(transport, status):
    direct, connect = transport
    connection = connect.return_value
    response = connection.getresponse.return_value
    response.status = status
    response.getheader.return_value = 'echo-openai-test-key'
    assert direct.post(SOL, b'{}', 'client') == (status, None, None)
    response.read.assert_not_called()
    connection.request.assert_called_once()
    connect.assert_called_once()


@pytest.mark.parametrize('error', [TimeoutError(), ConnectionResetError(), http.client.RemoteDisconnected()])
def test_pre_header_connection_loss_differs_from_incomplete_http_success(transport, error):
    direct, connect = transport
    connection = connect.return_value
    connection.getresponse.side_effect = error
    assert direct.post(LUNA, b'{}', 'client') == (None, None, None)
    connection.request.assert_called_once()
    connection.close.assert_called_once()


def test_ambiguous_http_success_and_connection_errors_do_not_leak(transport):
    direct, connect = transport
    connection = connect.return_value
    response = connection.getresponse.return_value
    response.status = 200
    response.getheader.return_value = 'invalid ID'
    response.read.side_effect = http.client.IncompleteRead(b'openai-test-key')
    assert direct.post(LUNA, b'{}', 'client') == (200, None, None)
    connection.request.side_effect = OSError('openai-test-key')
    with pytest.raises(OSError) as exc:
        direct.post(LUNA, b'{}', 'client')
    assert 'openai-test-key' not in str(exc.value) and connection.request.call_count == 2


def test_only_absent_openai_key_can_fall_back_to_process(tmp_path, monkeypatch):
    path = tmp_path / 'credentials'
    path.write_text(_ENV.replace('OPENAI_API_KEY', 'OTHER_KEY'))
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    with pytest.raises(ValueError, match='OPENAI_API_KEY'):
        providers.Direct.from_env(path)
    monkeypatch.setenv('OPENAI_API_KEY', 'process-test-key')
    connect = Mock()
    monkeypatch.setattr(http.client, 'HTTPSConnection', connect)
    response = connect.return_value.getresponse.return_value
    response.status, response.getheader.return_value = 429, ''
    legacy = _ENV.replace('OPENAI_API_KEY', 'OPEN_API_KEY')
    for contents, expected in ((path.read_text(), 'process-test-key'), (_ENV, 'openai-test-key'),
                               (legacy, 'openai-test-key')):
        path.write_text(contents)
        providers.Direct.from_env(path).post(SOL, b'{}', 'client')
        assert connect.return_value.request.call_args.kwargs['headers']['Authorization'] == 'Bearer ' + expected


def test_only_explicit_credentials_with_safe_errors(tmp_path, monkeypatch):
    path = tmp_path / 'credentials'
    monkeypatch.setenv('GEMINI_API_KEY', 'not-the-requested-key')
    path.write_text(_ENV.replace('GEMINI_API_KEY', 'OTHER_KEY'))
    with pytest.raises(ValueError, match='GEMINI_API_KEY'):
        providers.Direct.from_env(path)
    for line in ('ANTHROPIC_API_KEY=conflicting-test-key', 'OPEN_API_KEY=conflicting-test-key',
                 'OPENAI_API_KEY=$(cat secret)'):
        path.write_text(_ENV + line)
        with pytest.raises(ValueError) as exc:
            providers.Direct.from_env(path)
        assert 'test-key' not in str(exc.value) and 'secret' not in str(exc.value)
