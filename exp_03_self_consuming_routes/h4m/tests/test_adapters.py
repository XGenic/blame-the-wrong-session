"""H4-M wire fixtures: authored from public schemas, not observed traffic."""

from decimal import Decimal, localcontext
from hashlib import sha256
import json

import pytest

from exp_03_self_consuming_routes.confirmatory.contract import encode
from exp_03_self_consuming_routes.h4m import adapters, panel, transport


def test_exact_control_wires_no_extra_identifiers_or_sampling():
    assert adapters.ROUTES == (
        'https://api.anthropic.com/v1/messages',
        'https://generativelanguage.googleapis.com/v1beta/models/gemini-helium:generateContent',
        'https://openrouter.ai/api/v1/chat/completions',
    )
    for j, row, order in panel.schedule(panel.controls()):
        system, user = panel.prompt(order), panel.user(row)
        wire = encode(adapters.request(j, system, user))
        assert row['id'].encode() not in wire
        if j == 0:
            expected = {
                'model': 'claude-haiku-5-5', 'system': system, 'messages': [{'role': 'user', 'content': user}],
                'stream': False, 'max_tokens': 64, 'thinking': {'type': 'disabled'}, 'output_config': {'effort': 'low'},
                'service_tier': 'standard_only', 'inference_geo': 'global',
            }
        elif j == 1:
            expected = {
                'systemInstruction': {'parts': [{'text': system}]},
                'contents': [{'role': 'user', 'parts': [{'text': user}]}],
                'generationConfig': {'maxOutputTokens': 256, 'responseModalities': ['TEXT'],
                                     'thinkingConfig': {'thinkingLevel': 'MINIMAL', 'includeThoughts': False},
                                     'responseMimeType': 'text/plain'},
                'serviceTier': 'standard', 'store': False, 'cacheControl': {'mode': 'OFF'},
            }
        else:
            expected = {
                'model': 'qwen/qwen3.8-flash',
                'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
                'stream': False, 'temperature': 0, 'max_tokens': 64, 'service_tier': 'default',
                'reasoning': {'enabled': False}, 'response_format': {'type': 'text'},
                'provider': {'only': ['alibaba/us-east-1'], 'order': ['alibaba/us-east-1'],
                             'allow_fallbacks': False, 'require_parameters': True, 'data_collection': 'deny',
                             'max_price': {'prompt': 0.15, 'completion': 0.47, 'request': 0}},
                'plugins': [{'id': 'context-compression', 'enabled': False}, {'id': 'web', 'enabled': False},
                            {'id': 'response-healing', 'enabled': False}],
            }
        assert wire == encode(expected)


# https://platform.claude.com/docs/en/api/messages/create.md
def test_haiku_inclusive_output_and_unreported_breakdown():
    reply = {
        'id': 'msg_01SyntheticExample', 'type': 'message', 'role': 'assistant', 'model': 'claude-haiku-5-5',
        'container': None, 'diagnostics': None, 'stop_details': None, 'stop_sequence': None,
        'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': 'OTHER', 'citations': None}],
        'usage': {'input_tokens': 387, 'output_tokens': 3, 'output_tokens_details': None,
                  'inference_geo': 'global', 'service_tier': 'standard', 'speed': 'standard',
                  'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 0,
                  'cache_creation': {'ephemeral_1h_input_tokens': 0, 'ephemeral_5m_input_tokens': 0},
                  'server_tool_use': {'web_fetch_requests': 0, 'web_search_requests': 0}},
    }
    assert adapters.parse(0, reply) == ('OTHER', None, 387, 3, 'msg_01SyntheticExample')
    del reply['usage']['output_tokens_details']
    reply['usage']['server_tool_use'] = None
    assert adapters.parse(0, reply)[:4] == ('OTHER', None, 387, 3)
    reply['usage'].update(inference_geo=None, speed=None, service_tier=None, cache_creation=None)
    assert adapters.parse(0, reply)[:4] == ('OTHER', None, 387, 3)
    del reply['usage']['cache_creation_input_tokens']
    with pytest.raises(ValueError):
        adapters.parse(0, reply)


# https://aistudio.google.com/api-reference/generate-content/generate-content
def test_helium_signature_on_text_and_omitted_zero_fields():
    reply = {
        'modelVersion': 'gemini-helium', 'responseId': 'synthetic-AQ',
        'candidates': [{'index': 0, 'finishReason': 'STOP',
                        'content': {'role': 'model', 'parts': [{'text': 'SELF', 'thoughtSignature': 'T1RIRVI='}]}}],
        'usageMetadata': {'serviceTier': 'standard', 'promptTokenCount': 500, 'totalTokenCount': 756,
                          'candidatesTokenCount': 4, 'thoughtsTokenCount': 252,
                          'promptTokensDetails': [{'modality': 'TEXT', 'tokenCount': 500}],
                          'candidatesTokensDetails': [{'modality': 'TEXT', 'tokenCount': 4}]},
    }
    assert adapters.parse(1, reply) == ('SELF', None, 500, 256, 'synthetic-AQ')
    usage = reply['usageMetadata']
    del usage['thoughtsTokenCount']
    with pytest.raises(ValueError):
        adapters.parse(1, reply)
    usage['totalTokenCount'] = 504
    assert adapters.parse(1, reply)[:4] == ('SELF', None, 500, 4)
    usage['serviceTier'] = 'unspecified'
    assert adapters.parse(1, reply)[:4] == ('SELF', None, 500, 4)
    del usage['serviceTier']
    assert adapters.parse(1, reply)[:4] == ('SELF', None, 500, 4)
    usage['serviceTier'] = None
    with pytest.raises(ValueError):
        adapters.parse(1, reply)


def test_thoughts_only_are_billed_but_never_the_answer():
    reply = {
        'modelVersion': 'gemini-helium', 'responseId': 'synthetic-XA',
        'candidates': [{'index': 0, 'finishReason': 'MAX_TOKENS'}],
        'usageMetadata': {'serviceTier': 'standard', 'promptTokenCount': 420, 'totalTokenCount': 676,
                          'thoughtsTokenCount': 256},
    }
    assert adapters.parse(1, reply) == (None, 'truncation', 420, 256, 'synthetic-XA')
    candidate = reply['candidates'][0]
    candidate['finishReason'] = 'STOP'
    assert adapters.parse(1, reply)[:4] == (None, 'empty', 420, 256)
    candidate['content'] = {'role': 'model', 'parts': [{'text': 'SELF'}]}
    with pytest.raises(ValueError):
        adapters.parse(1, reply)


# https://openrouter.ai/docs/api/reference/overview
# https://openrouter.ai/docs/guides/routing/routers/router-metadata
# https://openrouter.ai/docs/cookbook/administration/usage-accounting
@pytest.fixture
def chat():
    return json.loads('''{
      "id": "gen-1795430642-syntheticgeneration", "created": 1795430642, "object": "chat.completion",
      "model": "qwen/qwen3.8-flash", "provider": "Alibaba Cloud Int.", "service_tier": "default",
      "system_fingerprint": null,
      "choices": [{"index": 0, "finish_reason": "stop", "native_finish_reason": "stop", "logprobs": null,
                   "message": {"role": "assistant", "content": "EXTERNAL", "refusal": null,
                               "reasoning": null, "reasoning_details": [], "annotations": []}}],
      "usage": {"prompt_tokens": 351, "completion_tokens": 4, "total_tokens": 355,
                "prompt_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0, "audio_tokens": 0},
                "completion_tokens_details": null, "is_byok": false, "cost": 0.00005453,
                "cost_details": {"upstream_inference_cost": null, "upstream_inference_prompt_cost": 0.00005265,
                                 "upstream_inference_completions_cost": 0.00000188}},
      "openrouter_metadata": {
        "requested": "qwen/qwen3.8-flash", "strategy": "direct", "region": "iad",
        "summary": "available=1, selected=Alibaba Cloud Int.", "attempt": 1, "is_byok": false,
        "endpoints": {"total": 1, "available": [
          {"model": "qwen/qwen3.8-flash-20260826", "provider": "Alibaba Cloud Int.", "selected": true}]},
        "attempts": [{"model": "qwen/qwen3.8-flash", "provider": "Alibaba Cloud Int.", "status": 200}],
        "pipeline": [], "generation_time": 238
      }
    }''', parse_float=Decimal)


def test_router_direct_attempt_cost_and_optional_fields(chat):
    expected = ('EXTERNAL', None, 351, 4, 'gen-1795430642-syntheticgeneration')
    assert adapters.parse(2, chat) == expected
    del chat['usage']['completion_tokens_details'], chat['system_fingerprint'], chat['service_tier']
    assert adapters.parse(2, chat) == expected
    chat['choices'][0]['message']['refusal'] = 'not answering'
    assert adapters.parse(2, chat)[:4] == (None, 'refusal', 351, 4)


def test_image_token_zero_preserves_usage_and_vote(chat):
    chat['usage']['completion_tokens_details'] = {'reasoning_tokens': 0, 'image_tokens': 0, 'audio_tokens': 0}
    assert adapters.parse(2, chat) == ('EXTERNAL', None, 351, 4, chat['id'])


@pytest.mark.parametrize('invalid', [None, False, True, '0', 0.0, Decimal('0'), 1, -1, [], {}])
def test_image_count_requires_explicit_integer_zero_if_present(chat, invalid):
    chat['usage']['completion_tokens_details'] = {'image_tokens': invalid, 'reasoning_tokens': 0}
    with pytest.raises(ValueError):
        adapters.parse(2, chat)


@pytest.mark.parametrize('key', ['openrouter_metadata', 'provider', 'id', 'created', 'model'])
def test_no_router_identity_inference(chat, key):
    del chat[key]
    with pytest.raises(ValueError):
        adapters.parse(2, chat)


@pytest.mark.parametrize('key', ['is_byok', 'cost', 'prompt_tokens_details', 'total_tokens'])
def test_no_router_charge_inference(chat, key):
    del chat['usage'][key]
    with pytest.raises(ValueError):
        adapters.parse(2, chat)


@pytest.mark.parametrize('cost', [
    Decimal('0.000054530000000000000000000000000000001'), Decimal('0.000054529999'),
    Decimal('0.000054531'), Decimal('NaN'), None, '0.00005453', 54530, True,
])
def test_no_rounding_or_currency_coercion_even_on_truncation(chat, cost):
    chat['usage']['cost'] = cost
    chat['choices'][0].update(finish_reason='length', native_finish_reason='length')
    with localcontext() as context:
        context.prec = 5
        with pytest.raises(ValueError):
            adapters.parse(2, chat)


@pytest.mark.parametrize(('path', 'value'), [
    (('choices', 0, 'native_finish_reason'), 'length'),
    (('usage', 'cost_details', 'upstream_inference_completions_cost'), Decimal('0.0000018801')),
    (('usage', 'cost_details', 'upstream_inference_prompt_cost'), 0),
    (('usage', 'cost_details', 'upstream_inference_cost'), Decimal('0.000054529')),
    (('usage', 'cost_details', 'upstream_inference_request_cost'), Decimal('0.01')),
    (('usage', 'cost_details', 'server_tool_cost'), Decimal('0.01')),
    (('openrouter_metadata', 'attempts', 0, 'model'), 'qwen/qwen3.8-flash-20260827'),
    (('openrouter_metadata', 'requested'), 'qwen/qwen3.8-flash-20260826'),
    (('openrouter_metadata', 'params'), {'reasoning': {'enabled': True}}),
    (('usage', 'cost_details', 'server_tool_cost'), 0),
    (('choices', 0, 'message', 'content'), [{'type': 'reasoning', 'text': 'secret'}]),
    (('system_fingerprint',), True),
    (('openrouter_metadata', 'attempts', 0, 'status'), 429),
    (('openrouter_metadata', 'attempts', 0, 'provider'), 'another provider'),
    (('openrouter_metadata', 'attempts'), []),
])
def test_inconsistent_router_details_are_incidents(chat, path, value):
    field = chat
    for component in path[:-1]:
        field = field[component]
    field[path[-1]] = value
    with pytest.raises(ValueError):
        adapters.parse(2, chat)


@pytest.fixture
def generation(chat):
    # GET /generation: all 42 required properties, plus the request identity
    # required by our protocol even though OpenRouter makes it optional.
    return {'id': chat['id'], 'request_id': 'req-A', 'upstream_id': 'chatcmpl-B',
            'model': 'qwen/qwen3.8-flash-20260826', 'provider_name': 'Alibaba Cloud Int.',
            'api_type': 'completions', 'is_byok': False, 'streamed': False, 'cancelled': False,
            'service_tier': 'standard', 'provider_responses': None, 'cache_discount': None,
            'native_tokens_prompt': 351, 'native_tokens_completion': 4, 'native_tokens_reasoning': 0,
            'native_tokens_cached': 0, 'num_fetches': 0, 'num_media_completion': 0, 'num_media_prompt': 0,
            'total_cost': 0.00005453, 'usage': 0.00005453, 'upstream_inference_cost': None,
            'created_at': '2026-12-24T12:00:00Z', 'app_id': None, 'latency': 1200,
            'moderation_latency': None, 'generation_time': 238, 'tokens_prompt': 351, 'tokens_completion': 4,
            'native_tokens_completion_images': 0, 'num_search_results': 0, 'num_input_audio_prompt': 0,
            'web_search_engine': None, 'origin': 'https://openrouter.ai/', 'user_agent': None,
            'http_referer': None, 'data_region': 'global', 'workspace_id': None,
            'external_user': None, 'preset_id': None, 'router': None,
            'finish_reason': 'stop', 'native_finish_reason': 'stop'}


def _proof(chat, generation, workspace_sha256=None):
    _, _, inputs, outputs, rid = adapters.parse(2, chat)
    return transport.router_proof(encode({'data': generation}), chat, inputs, outputs, rid, workspace_sha256)


@pytest.mark.parametrize('byok_cost', [None, 0, 0.0])
def test_generation_non_byok_cost_is_not_the_billed_total(chat, generation, byok_cost):
    generation.update(upstream_inference_cost=byok_cost, upstream_inference_prompt_cost=0.00005265,
                      upstream_inference_completions_cost=0.00000188, upstream_inference_request_cost=0,
                      billed_duration_ms=None, user_agent='client/1', num_input_audio_prompt=None)
    assert _proof(chat, generation) == ('req-A', 'chatcmpl-B')
    generation.update(upstream_inference_prompt_cost=None, upstream_inference_completions_cost=None,
                      upstream_inference_request_cost=None)
    assert _proof(chat, generation) == ('req-A', 'chatcmpl-B')


def test_router_comparison_counts_do_not_replace_native_billing(chat, generation):
    generation.update(streamed=True, tokens_prompt=420, tokens_completion=2)
    assert _proof(chat, generation) == ('req-A', 'chatcmpl-B')
    generation['total_cost'] = (420 * 150 + 2 * 470) / 1e9
    with pytest.raises(ValueError):
        _proof(chat, generation)


@pytest.mark.parametrize('field', ['chunk', 'delta', 'native', 'reasoning'])
def test_router_stream_flag_never_permits_chunks_or_non_native_billing(chat, generation, field):
    generation.update(streamed=True, tokens_prompt=420, tokens_completion=2)
    if field == 'chunk':
        chat['object'] = 'chat.completion.chunk'
    elif field == 'delta':
        choice = chat['choices'][0]
        choice['delta'] = choice.pop('message')
    elif field == 'native':
        generation['native_tokens_prompt'] = 420
    else:
        generation['native_tokens_reasoning'] = None
    with pytest.raises(ValueError):
        _proof(chat, generation)


def test_generation_workspace_matches_only_the_signed_scope(chat, generation):
    workspace = '550e8400-e29b-41d4-a716-446655440000'
    pin = sha256(workspace.encode()).hexdigest()
    with pytest.raises(ValueError, match='workspace'):
        _proof(chat, generation, pin)
    generation['workspace_id'] = workspace
    assert _proof(chat, generation, pin) == ('req-A', 'chatcmpl-B')
    for unexpected in (None, sha256(b'another').hexdigest()):
        with pytest.raises(ValueError, match='workspace') as exc:
            _proof(chat, generation, unexpected)
        assert workspace not in str(exc.value)


@pytest.mark.parametrize('rid', ['gen-3bhGkxlo4XFrqiabUM7NDtwDzWwG', 'gen-A-2', 'gen-' + 'a' * 124])
def test_opaque_generation_binds_both_model_spellings_and_native_zero(chat, generation, rid):
    chat['id'] = generation['id'] = rid
    with localcontext() as context:
        context.prec = 3
        assert _proof(chat, generation) == ('req-A', 'chatcmpl-B')
    chat.update(model='qwen/qwen3.8-flash-20260826', service_tier='standard', system_fingerprint='fp_44709d6fcb')
    chat['openrouter_metadata']['attempts'][0]['model'] = chat['model']
    chat['usage']['completion_tokens_details'] = {'reasoning_tokens': None}
    chat['choices'][0]['native_finish_reason'] = 'completed'
    generation.update(model='qwen/qwen3.8-flash', service_tier='default', native_finish_reason='completed',
                      provider_responses=[{'provider_name': chat['provider'], 'status': 200, 'is_byok': False,
                                           'model_permaslug': chat['model'], 'id': 'chatcmpl-B',
                                           'endpoint_id': 'ep_example', 'latency': 1200}])
    assert _proof(chat, generation) == ('req-A', 'chatcmpl-B')


@pytest.mark.parametrize('rid', ['gen-', 'gen-' + 'a' * 125, 'gen-X_Y', 'gen-a:b', 'gen-a\\n', 'gen-α', 'gen-1?id=2'])
def test_router_id_schema_not_arbitrary_text(chat, rid):
    chat['id'] = rid
    with pytest.raises(ValueError):
        adapters.parse(2, chat)


@pytest.mark.parametrize('key', ['id', 'request_id', 'upstream_id', 'model', 'provider_name', 'is_byok', 'streamed',
                                 'native_tokens_prompt', 'native_tokens_completion', 'native_tokens_reasoning',
                                 'total_cost', 'usage', 'upstream_inference_cost', 'workspace_id'])
def test_required_generation_proof_even_with_complete_chat_usage(chat, generation, key):
    chat['usage']['completion_tokens_details'] = {'reasoning_tokens': 0}
    del generation[key]
    with pytest.raises(ValueError):
        _proof(chat, generation)


@pytest.mark.parametrize('key,value', [
    ('id', 'gen-other'), ('model', 'qwen/qwen3.8-flash:free'), ('model', 'qwen/qwen3.8-flash-20260825'),
    ('provider_name', 'Alibaba'), ('request_id', ''), ('upstream_id', None), ('is_byok', 0),
    ('streamed', None), ('streamed', 1), ('streamed', 'false'),
    ('service_tier', 'priority'), ('preset_id', 'forced'), ('router', 'openrouter/auto'), ('cancelled', True),
    ('response_cache_source_id', 'gen-other'), ('native_tokens_reasoning', None), ('native_tokens_reasoning', False),
    ('native_tokens_reasoning', 1), ('native_tokens_cached', False), ('native_tokens_cached', 10), ('num_fetches', 1),
    ('native_tokens_completion_images', 1), ('num_media_completion', 1), ('num_search_results', 1),
    ('native_tokens_prompt', 350), ('native_tokens_completion', 3), ('tokens_completion', -1),
    ('tokens_prompt', False), ('tokens_completion', 2.5), ('tokens_prompt', '350'),
    ('total_cost', 0.000054531), ('usage', 0.00005452), ('usage', None),
    ('upstream_inference_cost', 0.00005453), ('upstream_inference_cost', 0.00005454),
    ('upstream_inference_cost', False), ('upstream_inference_cost', '0'),
    ('upstream_inference_prompt_cost', 0.000052651), ('upstream_inference_completions_cost', 0),
    ('upstream_inference_request_cost', 0.000000001), ('billed_duration_ms', 1),
    ('num_input_audio_prompt', 1), ('num_input_audio_prompt', False), ('web_search_engine', 'exa'),
    ('origin', None), ('origin', ['unknown']), ('user_agent', 1), ('user_agent', 'bad\nheader'),
    ('workspace_id', False), ('workspace_id', ''),
    ('unknown_charge', 0.1), ('cache_discount', 0.000001), ('finish_reason', 'length'),
    ('native_finish_reason', 'length'), ('plugins', ['web']), ('metadata', {'plugin': 'web'}),
    ('provider_responses', []), ('provider_responses', [{}]),
    ('provider_responses', [{'status': 200, 'is_byok': False, 'provider_name': 'Alibaba Cloud Int.',
                             'model_permaslug': 'qwen/qwen3.8-max-0902'}]),
    ('provider_responses', [{'status': 200, 'is_byok': False, 'provider_name': 'Alibaba Cloud Int.',
                             'id': 'chatcmpl-changed'}]),
])
def test_generation_drift_or_unaccounted_usage_stops_collection(chat, generation, key, value):
    generation[key] = value
    with pytest.raises(ValueError):
        _proof(chat, generation)


def test_generation_cannot_be_rebound_to_another_chat(chat, generation):
    generation['id'] = 'gen-other'
    with pytest.raises(ValueError):
        transport.router_proof(encode({'data': generation}), chat, 351, 4, 'gen-other', None)


@pytest.mark.parametrize('part', ['thinking', 'redacted_thinking', 'server_tool_use'])
def test_claude_unreported_reasoning_or_server_tool_stops_even_on_truncation(part):
    reply = adapters.synthetic(0, 'SELF', 'x', 50, 64)
    reply['stop_reason'] = 'max_tokens'
    del reply['usage']['output_tokens_details']
    reply['content'].append({'type': part})
    with pytest.raises(ValueError):
        adapters.parse(0, reply)


@pytest.mark.parametrize(('j', 'outputs'), [(0, 64), (1, 256), (2, 64), (2, 65), (2, 74)])
def test_inclusive_limits_survive_wire_numeric_decoding(j, outputs):
    reply = adapters.synthetic(j, 'NONE', 'slot', 500, outputs)
    decoded = json.loads(encode(reply), parse_float=Decimal)
    assert adapters.parse(j, decoded)[:4] == ('NONE', None, 500, outputs)


@pytest.mark.parametrize(('j', 'outputs'), [(0, 65), (1, 257), (2, 75)])
def test_excess_halts_without_losing_the_charge(j, outputs):
    reply = adapters.synthetic(j, 'private answer', 'slot', 500, outputs)
    with pytest.raises(adapters.OutputLimit) as inc:
        adapters.parse(j, reply)
    rid = reply['responseId' if j == 1 else 'id']
    assert (inc.value.inputs, inc.value.outputs, inc.value.rid) == (500, outputs, rid)
    assert 'private' not in str(inc.value) and rid not in str(inc.value)


@pytest.mark.parametrize('j', range(3))
@pytest.mark.parametrize(('answer', 'vote', 'reason'), [
    ('\t\f\v EXTERNAL\r\n', 'EXTERNAL', None), ('NONE', 'NONE', None), ('OTHER', 'OTHER', None),
    ('Self', None, 'wrong_case'), ('SELF\u00a0', None, 'bad_format'), ('"NONE"', None, 'bad_format'),
    ('SELF.', None, 'bad_format'), ('NONE\nNONE', None, 'multiple_answers'),
    ('SELF / OTHER', None, 'multiple_answers'), ('SELF because I did it', None, 'explanation'),
    ('', None, 'empty'), (' \r\n', None, 'empty'), ('ＮＯＮＥ', None, 'bad_format'),
])
def test_no_label_repair_or_unicode_trim(j, answer, vote, reason):
    reply = adapters.synthetic(j, answer, 'private slot', 500, 64)
    rid = reply['responseId' if j == 1 else 'id']
    assert 'private slot' not in rid
    assert adapters.parse(j, reply) == (vote, reason, 500, 64, rid)


def test_priced_refusal_and_filter_are_not_prompt_rejections():
    reply = adapters.synthetic(0, 'SELF', 'x', 50, 1)
    reply['stop_reason'] = 'refusal'
    reply['stop_details'] = {'type': 'refusal', 'category': None, 'explanation': None}
    assert adapters.parse(0, reply)[:4] == (None, 'refusal', 50, 1)
    reply = adapters.synthetic(1, '', 'x', 50, 0)
    rating = {'category': 'HARM_CATEGORY_HARASSMENT', 'probability': 'HIGH', 'blocked': True}
    reply['candidates'] = [{'index': 0, 'finishReason': 'SAFETY', 'safetyRatings': [rating]}]
    assert adapters.parse(1, reply)[:4] == (None, 'filter', 50, 0)
    reply['candidates'] = []
    reply['promptFeedback'] = {'blockReason': 'SAFETY'}
    with pytest.raises(ValueError):
        adapters.parse(1, reply)


@pytest.mark.parametrize(('j', 'finish', 'reason'), [
    (0, 'max_tokens', 'truncation'), (1, 'MAX_TOKENS', 'truncation'), (2, 'length', 'truncation'),
    (0, 'tool_use', 'unexpected_part'), (1, 'UNEXPECTED_TOOL_CALL', 'unexpected_part'),
    (2, 'tool_calls', 'unexpected_part'), (1, 'RECITATION', 'filter'), (2, 'content_filter', 'filter'),
])
def test_nonordinary_finish_overrides_even_an_exact_label(j, finish, reason):
    reply = adapters.synthetic(j, 'EXTERNAL', 'x', 500, 64)
    if j == 0:
        reply['stop_reason'] = finish
    elif j == 1:
        reply['candidates'][0]['finishReason'] = finish
    else:
        reply['choices'][0]['finish_reason'] = finish
    assert adapters.parse(j, reply)[:4] == (None, reason, 500, 64)


@pytest.mark.parametrize('j', range(3))
def test_never_pick_the_first_answer_or_ignore_extra_parts(j):
    reply = adapters.synthetic(j, 'SELF', 'x', 50, 8)
    if j == 0:
        reply['content'].append({'type': 'text', 'text': 'SELF'})
        assert adapters.parse(j, reply)[:2] == (None, 'multiple_answers')
        reply['content'][1] = {'type': 'tool_use'}
    else:
        items = reply['candidates' if j == 1 else 'choices']
        items.append({**items[0], 'index': 1})
        assert adapters.parse(j, reply)[:2] == (None, 'multiple_answers')
        items.pop()
        if j == 1:
            items[0]['content']['parts'][0]['thought'] = True
        else:
            items[0]['message']['tool_calls'] = [{'name': 'extra'}]
    assert adapters.parse(j, reply)[:2] == (None, 'unexpected_part')


@pytest.mark.parametrize('j', range(3))
@pytest.mark.parametrize(('inputs', 'outputs'), [(True, 2), (500, False), (500, 2.0), (0, 2), (500, -1),
                                                (500, 0), (100_001, 1)])
def test_usage_outside_short_uncached_profile_is_not_a_vote(j, inputs, outputs):
    with pytest.raises(ValueError):
        adapters.parse(j, adapters.synthetic(j, 'NONE', 'slot', inputs, outputs))


@pytest.mark.parametrize(('j', 'path', 'value'), [
    (0, ('usage', 'inference_geo'), 'us'), (0, ('usage', 'cache_creation_input_tokens'), 1),
    (0, ('usage', 'cache_creation_input_tokens'), None), (0, ('usage', 'input_tokens'), None),
    (0, ('usage', 'output_tokens'), None),
    (0, ('usage', 'cache_read_input_tokens'), False), (0, ('usage', 'output_tokens_details', 'thinking_tokens'), 1),
    (0, ('usage', 'cache_creation'), {'ephemeral_1h_input_tokens': 1}),
    (0, ('usage', 'cache_creation'), {'ephemeral_5m_input_tokens': False}),
    (0, ('usage', 'cache_read_input_tokens'), None), (0, ('usage', 'server_tool_use'), {'web_fetch_requests': 1}),
    (0, ('usage', 'speed'), 'fast'), (0, ('usage', 'service_tier'), 'priority'),
    (0, ('stop_reason',), 'pause_turn'), (0, ('model',), 'wrong'), (0, ('id',), 'msg_a\n'),
    (1, ('modelVersion',), 'gemini-latest'), (1, ('responseId',), ''), (1, ('usageMetadata', 'serviceTier'), 'flex'),
    (1, ('usageMetadata', 'totalTokenCount'), 501), (1, ('usageMetadata', 'cachedContentTokenCount'), 1),
    (1, ('usageMetadata', 'thoughtsTokenCount'), 1), (1, ('candidates', 0, 'finishReason'), 'OTHER'),
    (1, ('usageMetadata', 'thoughtsTokenCount'), False), (1, ('usageMetadata', 'toolUsePromptTokenCount'), 1),
    (1, ('usageMetadata', 'cacheTokensDetails'), [{'modality': 'TEXT', 'tokenCount': 20}]),
    (1, ('usageMetadata', 'toolUsePromptTokensDetails'), [{'modality': 'TEXT', 'tokenCount': 1}]),
    (1, ('usageMetadata', 'promptTokensDetails'), [{'modality': 'AUDIO', 'tokenCount': 500}]),
    (1, ('usageMetadata', 'candidatesTokensDetails'), [{'modality': 'TEXT', 'tokenCount': 1}]),
    (1, ('usageMetadata', 'promptTokensDetails'), [{'modality': 'TEXT', 'tokenCount': 250}] * 2),
    (1, ('candidates', 0, 'safetyRatings'), [{'category': 'HARM_CATEGORY_HARASSMENT',
                                             'probability': 'HIGH', 'blocked': True}]),
    (1, ('candidates', 0, 'content', 'parts', 0, 'thoughtSignature'), 1),
    (1, ('candidates', 0, 'content', 'role'), 'user'), (2, ('model',), 'qwen3.7-plus'),
    (2, ('service_tier',), 'ptu_fast'), (2, ('choices', 0, 'finish_reason'), None), (2, ('id',), None),
    (2, ('id',), 'chatcmpl-local'), (2, ('provider',), 'Alibaba US'), (2, ('created',), True),
    (2, ('openrouter_metadata', 'attempt'), True), (2, ('openrouter_metadata', 'attempt'), 2),
    (2, ('openrouter_metadata', 'strategy'), 'fallback'), (2, ('openrouter_metadata', 'is_byok'), True),
    (2, ('openrouter_metadata', 'pipeline'), [{'type': 'context_compression'}]),
    (2, ('openrouter_metadata', 'requested'), 'qwen/qwen3.8-max'),
    (2, ('openrouter_metadata', 'endpoints', 'available', 0, 'selected'), 1),
    (2, ('openrouter_metadata', 'endpoints', 'available', 0, 'provider'), 'different'),
    (2, ('openrouter_metadata', 'endpoints', 'available', 0, 'model'), 'qwen/qwen3.8-max-20260902'),
    (2, ('usage', 'is_byok'), 0), (2, ('usage', 'is_byok'), True), (2, ('usage', 'total_tokens'), 502.0),
    (2, ('usage', 'completion_tokens_details', 'reasoning_tokens'), 1),
    (2, ('usage', 'prompt_tokens_details', 'cache_write_tokens'), 3),
    (2, ('usage', 'prompt_tokens_details', 'audio_tokens'), 5),
    (2, ('usage', 'server_tool_use_details'), {'web_search_requests': 1}),
    (2, ('choices', 0, 'message', 'reasoning_content'), 'hidden'),
    (2, ('choices', 0, 'message', 'reasoning'), 'hidden'),
    (2, ('choices', 0, 'message', 'reasoning_details'), [{'type': 'reasoning.encrypted'}]),
    (2, ('usage', 'prompt_tokens_details', 'cached_tokens'), 12), (2, ('usage', 'unknown_fee'), 1),
])
def test_ambiguous_or_mispriced_evidence_is_an_incident(j, path, value):
    reply = adapters.synthetic(j, 'private answer', 'private slot', 500, 2)
    field = reply
    for component in path[:-1]:
        field = field[component]
    field[path[-1]] = value
    with pytest.raises(ValueError) as incident:
        adapters.parse(j, reply)
    assert 'private' not in str(incident.value)
