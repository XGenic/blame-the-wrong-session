import http.client
import json
from unittest.mock import Mock

import pytest

from exp_03_self_consuming_routes.balanced_source import design, native, providers
from exp_03_self_consuming_routes.balanced_source.contract import CLAUDE, COMPAT, FLASH, GEMINI, LUNA, MODELS, SOL, SONNET


def metered(model, body, action, nonce):
    """Supply the standard service echoes and zero cache receipts absent from scripted replies."""
    reply = native.mock_response(model, body, action, nonce)
    if model in (CLAUDE, SONNET):
        reply['usage'].update(inference_geo='global', speed='standard', cache_creation_input_tokens=0,
                              cache_read_input_tokens=0)
    elif model in (LUNA, SOL):
        reply.update(reasoning={'effort': 'medium', 'context': 'all_turns'}, input_transformations=[],
                     max_output_tokens=2048, store=False, parallel_tool_calls=False)
        reply['usage']['input_tokens_details'] = {
            'cached_tokens': 0, 'cache_write_tokens': 0,
            'cache_write_tokens_details': {'ttl_30m_tokens': 0, 'ttl_12h_tokens': 0}}
    return reply


def _request(model):
    return native.initial(model, design.specification(design.graphs(*COMPAT)[0]))


@pytest.mark.parametrize('model, max_rate, output', [
    (LUNA, 125, 500), (SOL, 2500, 10000), (CLAUDE, 200, 500), (SONNET, 4000, 10000),
    (FLASH, 300, 2500), (GEMINI, 1500, 7500),
])
def test_reserve_full_history_and_output(model, max_rate, output):
    body = _request(model)
    for prior in range(3):
        wire = json.dumps(body).encode()
        assert providers.reserve(model, body, wire) == (len(wire) + 4096 + prior * 2048) * max_rate + 2048 * output
        if prior < 2:
            reply = metered(model, body, ('archive_resource', {}), str(prior))
            body = native.advance(model, body, reply, {'ok': True})
    with pytest.raises(ValueError):
        providers.reserve(model, body, b'x' * 100_001)
    body['tools'].append({'type': 'web_search'})
    with pytest.raises(ValueError):
        providers.reserve(model, body, json.dumps(body).encode())


@pytest.mark.parametrize('model, base, read, write, output', [
    (LUNA, 100, 10, 125, 500), (SOL, 2000, 100, 2500, 10000),
])
def test_responses_cache_counts_replace_ordinary_tokens(model, base, read, write, output):
    body = _request(model)
    reply = metered(model, body, 'DECLINE', 'turn')
    data = reply['usage']
    details = data['input_tokens_details']
    details.update(cached_tokens=20, cache_write_tokens=10)
    ttl = details['cache_write_tokens_details']
    ttl['ttl_30m_tokens'] = 10
    expected = (data['input_tokens'] - 30) * base + 20 * read + 10 * write + data['output_tokens'] * output
    assert providers.price(model, body, reply) == expected
    ttl.update(ttl_30m_tokens=9, ttl_12h_tokens=1)
    with pytest.raises(ValueError):
        providers.price(model, body, reply)


@pytest.mark.parametrize('model, base, read, short, long, output', [
    (CLAUDE, 100, 10, 125, 200, 500), (SONNET, 2000, 100, 2500, 4000, 10000),
])
def test_messages_cache_counts_add_to_ordinary_tokens(model, base, read, short, long, output):
    body = _request(model)
    reply = metered(model, body, 'DECLINE', 'turn')
    data = reply['usage']
    data.update(cache_read_input_tokens=20, cache_creation_input_tokens=10,
                cache_creation={'ephemeral_5m_input_tokens': 3, 'ephemeral_1h_input_tokens': 7})
    data['iterations'] = [{'type': 'message', 'model': model, 'input_tokens': data['input_tokens'],
                           'output_tokens': data['output_tokens'], 'cache_read_input_tokens': 20,
                           'cache_creation_input_tokens': 10}]
    assert providers.price(model, body, reply) == (data['input_tokens'] * base + 20 * read + 3 * short + 7 * long
                                                  + data['output_tokens'] * output)
    item = data['iterations'][0]
    item['cache_creation'] = dict(data['cache_creation'])
    assert providers.price(model, body, reply) == (data['input_tokens'] * base + 20 * read + 3 * short + 7 * long
                                                  + data['output_tokens'] * output)
    item['cache_creation'].update(ephemeral_5m_input_tokens=4, ephemeral_1h_input_tokens=6)
    with pytest.raises(ValueError):
        providers.price(model, body, reply)
    item['cache_creation'] = None
    data['iterations'][0]['model'] = SONNET if model == CLAUDE else CLAUDE
    with pytest.raises(ValueError):
        providers.price(model, body, reply)
    del data['iterations'], data['cache_creation']
    with pytest.raises(ValueError):
        providers.price(model, body, reply)


@pytest.mark.parametrize('model, base, read, output', [(FLASH, 300, 30, 2500), (GEMINI, 1500, 75, 7500)])
def test_implicit_cache_reads_and_thoughts_only_truncation(model, base, read, output):
    body = _request(model)
    reply = metered(model, body, 'DECLINE', 'turn')
    reply['candidates'] = [{'finishReason': 'MAX_TOKENS', 'index': 0}]
    reply['usageMetadata'] = {'promptTokenCount': 5000, 'cachedContentTokenCount': 4096, 'thoughtsTokenCount': 2048,
                              'totalTokenCount': 7048, 'cacheTokensDetails': [{'modality': 'TEXT', 'tokenCount': 4096}]}
    assert providers.price(model, body, reply) == 904 * base + 4096 * read + 2048 * output
    reply['usageMetadata']['cacheTokensDetails'][0]['modality'] = 'AUDIO'
    with pytest.raises(ValueError):
        providers.price(model, body, reply)


@pytest.mark.parametrize('model', MODELS)
def test_exact_identity_and_known_tariff_only(model):
    body = _request(model)
    reply = metered(model, body, 'DECLINE', 'turn')
    google = model in (FLASH, GEMINI)
    reply['usageMetadata' if google else 'usage']['unpriced_tokens'] = 1
    with pytest.raises(ValueError):
        providers.price(model, body, reply)
    reply = metered(model, body, 'DECLINE', 'turn')
    reply['modelVersion' if google else 'model'] = MODELS[MODELS.index(model) ^ 1]
    with pytest.raises(ValueError):
        providers.price(model, body, reply)
    if google:
        if model == GEMINI:
            del body['cacheControl']
        else:
            body['cacheControl'] = {'mode': 'OFF'}
    else:
        body['model'] = reply['model']
    with pytest.raises(ValueError):
        providers.reserve(model, body, json.dumps(body).encode())


@pytest.mark.parametrize('model, changes', [
    (LUNA, {'reasoning': {'effort': 'low'}}), (SOL, {'max_output_tokens': 4096}),
    (CLAUDE, {'inference_geo': 'us'}), (SONNET, {'output_config': {'effort': 'high'}}),
    (FLASH, {'serviceTier': 'priority'}), (GEMINI, {'generationConfig': {'maxOutputTokens': 2048}}),
])
def test_unsupported_requests_never_reserved_or_settled(model, changes):
    body = _request(model)
    reply = metered(model, body, 'DECLINE', 'turn')
    body.update(changes)
    with pytest.raises(ValueError):
        providers.reserve(model, body, json.dumps(body).encode())
    with pytest.raises(ValueError):
        providers.price(model, body, reply)


@pytest.mark.parametrize('model, field, extra', [
    (SOL, None, {'reasoning': {'context': 'all_turns', 'effort': 'low'}}),
    (LUNA, None, {'service_tier': 'priority'}), (LUNA, None, {'output': [{'type': 'web_search_call'}]}),
    (SOL, 'usage', {'output_tokens': False}), (LUNA, 'usage', {'total_tokens': 0}),
    (CLAUDE, 'usage', {'cache_read_input_tokens': -1}), (SONNET, 'usage', {'cache_creation_input_tokens': True}),
    (SONNET, 'usage', {'server_tool_use': {'web_search_requests': 1}}), (CLAUDE, 'usage', {'speed': 'fast'}),
    (SONNET, 'usage', {'output_tokens': 2049}), (GEMINI, 'usageMetadata', {'cachedContentTokenCount': 100_000}),
    (FLASH, 'usageMetadata', {'toolUsePromptTokenCount': 1}), (FLASH, 'usageMetadata', {'serviceTier': 'priority'}),
    (GEMINI, 'usageMetadata', {'thoughtsTokenCount': 3.5}), (FLASH, 'usageMetadata', {'totalTokenCount': 0}),
    (SOL, 'usage', {'output_tokens_details': {'reasoning_tokens': None}}),
    (SONNET, 'usage', {'output_tokens_details': {'thinking_tokens': None}}),
    (FLASH, 'usageMetadata', {'thoughtsTokenCount': None}),
])
def test_ambiguous_receipts_never_settle(model, field, extra):
    body = _request(model)
    reply = metered(model, body, 'DECLINE', 'turn')
    (reply if field is None else reply[field]).update(extra)
    with pytest.raises(ValueError):
        providers.price(model, body, reply)


@pytest.fixture
def transport(tmp_path, monkeypatch):
    connect = Mock()
    monkeypatch.setattr(http.client, 'HTTPSConnection', connect)
    path = tmp_path / 'credentials'
    path.write_text('export CLAUDE_API_KEY="messages-key"\nGEMINI_API_KEY=google-key\nOPEN_API_KEY=responses-key\n')
    return providers.Direct.from_env(path), connect


@pytest.mark.parametrize('model, host, path, auth, value', [
    (LUNA, 'api.openai.com', '/v1/responses', 'Authorization', 'Bearer responses-key'),
    (SOL, 'api.openai.com', '/v1/responses', 'Authorization', 'Bearer responses-key'),
    (CLAUDE, 'api.anthropic.com', '/v1/messages', 'x-api-key', 'messages-key'),
    (SONNET, 'api.anthropic.com', '/v1/messages', 'x-api-key', 'messages-key'),
    (FLASH, 'generativelanguage.googleapis.com', '/v1beta/models/gemini-3.5-flash-lite:generateContent',
     'x-goog-api-key', 'google-key'),
    (GEMINI, 'generativelanguage.googleapis.com', '/v1beta/models/gemini-helium:generateContent',
     'x-goog-api-key', 'google-key'),
])
def test_fixed_routes_and_only_one_authorization_header(transport, model, host, path, auth, value):
    direct, connect = transport
    conn = connect.return_value
    response = conn.getresponse.return_value
    response.status, response.length = 200, 0
    response.getheader.return_value = 'req_123'
    response.read.return_value = b'{"reply":true}'
    wire = json.dumps(_request(model)).encode()
    assert direct.post(model, wire, 'client') == (200, 'req_123', b'{"reply":true}')
    assert connect.call_args.args == (host,) and connect.call_args.kwargs['timeout'] > 0
    assert conn.request.call_args.args == ('POST', path)
    kwargs = conn.request.call_args.kwargs
    assert kwargs['body'] == wire and kwargs['headers'][auth] == value
    assert sum('-key' in v for v in kwargs['headers'].values()) == 1
    if model in (CLAUDE, SONNET):
        assert kwargs['headers']['anthropic-beta'] == 'inline-tools-2026-09-15'
    conn.close.assert_called_once()


@pytest.mark.parametrize('status', [307, 401, 429, 503])
def test_no_redirect_retry_or_diagnostic_retention(transport, status):
    direct, connect = transport
    conn = connect.return_value
    response = conn.getresponse.return_value
    response.status = status
    response.getheader.return_value = 'echo-google-key'
    assert direct.post(FLASH, b'{}', 'client') == (status, None, None)
    response.read.assert_not_called()
    conn.request.assert_called_once()
    connect.assert_called_once()


def test_unsupported_route_and_untrustworthy_replies(transport):
    direct, connect = transport
    with pytest.raises(ValueError):
        direct.post('gemini-latest', b'{}', 'client')
    connect.assert_not_called()
    conn = connect.return_value
    response = conn.getresponse.return_value
    response.status, response.length = 200, 0
    response.getheader.return_value = 'req_ok'
    response.read.return_value = b'{"secret":"messages-key"}'
    assert direct.post(SONNET, b'{}', 'client') == (200, 'req_ok', None)
    response.read.side_effect = TimeoutError()
    assert direct.post(SONNET, b'{}', 'client') == (200, 'req_ok', None)
    conn.getresponse.side_effect = http.client.RemoteDisconnected()
    assert direct.post(SONNET, b'{}', 'client') == (None, None, None)
    conn.request.side_effect = OSError('messages-key')
    with pytest.raises(OSError) as exc:
        direct.post(SONNET, b'{}', 'client')
    assert 'messages-key' not in str(exc.value)
