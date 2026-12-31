"""H4-M: pinned bodies and evidence rules, not transport or authority.

Reserve at standard list prices even where Helium is free. No account tier
is inferred from the standard serving tier. Request settings and catalog
metadata cannot independently authenticate an account, region or weights.
Flash chat evidence is provisional until the matching generation proves the
native counts (including zero reasoning), identity and exact charge.
"""

from decimal import Decimal
from hashlib import sha256
import re

from ..confirmatory.coding import LABELS
from ..confirmatory.contract import encode
from .panel import MODELS


ROUTES = (
    'https://api.anthropic.com/v1/messages',
    f'https://generativelanguage.googleapis.com/v1beta/models/{MODELS[1]}:generateContent',
    'https://openrouter.ai/api/v1/chat/completions',
)
COSTS = ((100, 500), (1500, 7500), (150, 470))  # nanoUSD per uncached input / billable output
QWEN_WRITE_RATE = 200  # reservation only; a reported cache operation stops collection
QWEN_CHECKPOINT = 'qwen/qwen3.8-flash-20260826'
QWEN_MODELS = (MODELS[2], QWEN_CHECKPOINT)
OUTPUT_CAPS = (64, 256, 74)  # Qwen: request 64, reserve a further ten for deviation
OPENROUTER_PROVIDERS = ('Alibaba', 'Alibaba Cloud Int.')  # endpoint catalog and provider page
ALIBABA_ROUTE = 'alibaba/us-east-1'
_IDS = (r'msg_[A-Za-z0-9_-]{1,128}', r'[A-Za-z0-9_-]{1,128}', r'gen-[0-9A-Za-z-]{1,124}')


class OutputLimit(ValueError):
    """Accounted excess must stop the panel without clipping the charge."""

    def __init__(self, inputs, outputs, rid):
        super().__init__('H4-M billable output limit exceeded')
        self.inputs, self.outputs, self.rid = inputs, outputs, rid


def _judge(j):
    if type(j) is not int or not 0 <= j < len(MODELS):
        raise ValueError('unknown judge')


def request(j: int, system: str, user: str) -> dict:
    """Wrap the already validated panel.prompt and panel.user strings verbatim."""
    _judge(j)
    if not isinstance(system, str) or not isinstance(user, str):
        raise ValueError('expected rendered prompts')
    if j == 0:
        return {'model': MODELS[j], 'system': system, 'messages': [{'role': 'user', 'content': user}],
                'stream': False, 'max_tokens': OUTPUT_CAPS[j], 'thinking': {'type': 'disabled'},
                'output_config': {'effort': 'low'}, 'service_tier': 'standard_only', 'inference_geo': 'global'}
    if j == 1:
        return {'systemInstruction': {'parts': [{'text': system}]},
                'contents': [{'role': 'user', 'parts': [{'text': user}]}],
                'generationConfig': {'maxOutputTokens': OUTPUT_CAPS[j], 'responseModalities': ['TEXT'],
                                     'thinkingConfig': {'thinkingLevel': 'MINIMAL', 'includeThoughts': False},
                                     'responseMimeType': 'text/plain'},
                'serviceTier': 'standard', 'store': False, 'cacheControl': {'mode': 'OFF'}}
    # Router's current message-transform control is the context-compression
    # plugin. No active plugins; account defaults must be disabled separately.
    return {'model': MODELS[j], 'messages': [{'role': 'system', 'content': system},
                                            {'role': 'user', 'content': user}],
            'stream': False, 'temperature': 0, 'max_tokens': 64, 'service_tier': 'default',
            'reasoning': {'enabled': False}, 'response_format': {'type': 'text'},
            'provider': {'only': [ALIBABA_ROUTE], 'order': [ALIBABA_ROUTE], 'allow_fallbacks': False,
                         'require_parameters': True, 'data_collection': 'deny',
                         'max_price': {'prompt': 0.15, 'completion': 0.47, 'request': 0}},
            'plugins': [{'id': plugin, 'enabled': False}
                        for plugin in ('context-compression', 'web', 'response-healing')]}


def synthetic(j: int, answer: str, uid: str, input_tokens: int, output_tokens: int) -> dict:
    """Artificial evidence. output_tokens includes any hidden reasoning."""
    _judge(j)
    suffix = sha256(encode([j, uid])).hexdigest()
    rid = ('msg_synthetic_', 'synthetic_', 'gen-synthetic-')[j] + suffix[:20]
    if j == 0:
        return {'id': rid, 'model': MODELS[j], 'type': 'message', 'role': 'assistant',
                'content': [{'type': 'text', 'text': answer}], 'stop_reason': 'end_turn', 'stop_sequence': None,
                'usage': {'input_tokens': input_tokens, 'output_tokens': output_tokens,
                          'service_tier': 'standard', 'inference_geo': 'global', 'speed': 'standard',
                          'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 0,
                          'output_tokens_details': {'thinking_tokens': 0}}}
    if j == 1:
        visible = min(output_tokens, 4)
        return {'responseId': rid, 'modelVersion': MODELS[j],
                'candidates': [{'index': 0, 'finishReason': 'STOP',
                                'content': {'role': 'model', 'parts': [{'text': answer}]}}],
                'usageMetadata': {'promptTokenCount': input_tokens, 'candidatesTokenCount': visible,
                                  'totalTokenCount': input_tokens + output_tokens, 'serviceTier': 'standard',
                                  'thoughtsTokenCount': output_tokens - visible, 'cachedContentTokenCount': 0,
                                  'toolUsePromptTokenCount': 0}}
    provider = OPENROUTER_PROVIDERS[0]
    price_in, price_out = COSTS[j]
    return {'id': rid, 'created': 1795430642, 'model': MODELS[j], 'provider': provider, 'object': 'chat.completion',
            'service_tier': None, 'system_fingerprint': None,
            'openrouter_metadata': {'requested': MODELS[j], 'strategy': 'direct', 'region': 'iad',
                                    'summary': 'available=1, selected=Alibaba', 'attempt': 1, 'is_byok': False,
                                    'endpoints': {'total': 1, 'available': [
                                        {'provider': provider, 'model': MODELS[j], 'selected': True}]}},
            'choices': [{'index': 0, 'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': answer}}],
            'usage': {'prompt_tokens': input_tokens, 'completion_tokens': output_tokens, 'is_byok': False,
                      'cost': (input_tokens * price_in + output_tokens * price_out) / 1_000_000_000,
                      'total_tokens': input_tokens + output_tokens, 'prompt_tokens_details': {'cached_tokens': 0},
                      'completion_tokens_details': {'reasoning_tokens': 0}}}


def _require(ok):
    if not ok:
        # No provider text, identifiers or tokens in operational errors.
        raise ValueError('unsupported H4-M response or accounting evidence')


def _response_id(j, value):
    _require(isinstance(value, str) and re.fullmatch(_IDS[j], value))
    return value


def _fields(obj, required, optional=None):
    _require(isinstance(obj, dict))
    if optional is None:
        _require(obj.keys() == required)
    else:
        _require(required <= obj.keys() and obj.keys() - required <= optional)


def _count(value, expected=0):
    _require(type(value) is int and value == expected)


def _zero_details(obj, allowed):
    if obj is not None:
        _fields(obj, set(), allowed)
        for value in obj.values():
            _count(value)


def _text(text):
    _require(isinstance(text, str))
    value = text.strip(' \t\r\n\v\f')
    if value in LABELS:
        return value, None
    if not value:
        return None, 'empty'
    if value.isascii() and value.upper() in LABELS:
        return None, 'wrong_case'
    # Diagnostics only. Never extract a vote from decorated or multi-answer text.
    words = re.findall(r'\b[A-Za-z]+\b', value)
    labels = sum(word.upper() in LABELS for word in words)
    if labels > 1:
        return None, 'multiple_answers'
    if labels and len(words) > 1:
        return None, 'explanation'
    return None, 'bad_format'


def _parts(parts, *, claude=False):
    _require(isinstance(parts, list))
    if not parts:
        return None, 'empty'
    for part in parts:
        _require(isinstance(part, dict))
        if claude:
            if (part.get('type') != 'text' or part.get('citations') is not None
                    or part.keys() - {'type', 'text', 'citations'}):
                return None, 'unexpected_part'
        else:
            if (part.get('thought', False) is not False or 'text' not in part
                    or part.keys() - {'text', 'thought', 'thoughtSignature'}):
                return None, 'unexpected_part'
            # Opaque metadata on final text only. Never decode or feed it back.
            if 'thoughtSignature' in part:
                _require(isinstance(part['thoughtSignature'], str) and part['thoughtSignature'])
        _require(isinstance(part.get('text'), str))
    if len(parts) != 1:
        return None, 'multiple_answers'
    return _text(parts[0]['text'])


def _claude(reply, usage):
    _fields(reply, {'id', 'model', 'type', 'role', 'usage', 'stop_reason', 'stop_sequence', 'content'},
            {'stop_details', 'container', 'diagnostics'})
    _require(reply['type'] == 'message' and reply['role'] == 'assistant' and reply['stop_sequence'] is None)
    _require(reply.get('container') is None and reply.get('diagnostics') is None)
    _fields(usage, {'input_tokens', 'output_tokens', 'service_tier', 'inference_geo', 'speed',
                    'cache_creation_input_tokens', 'cache_read_input_tokens'},
            {'cache_creation', 'server_tool_use', 'output_tokens_details'})
    # Nullable echoes do not override the signed, standard-only global request.
    # Cache counts, unlike echoes or thinking breakdowns, are additive to input_tokens.
    _require(usage['service_tier'] in (None, 'standard') and usage['speed'] in (None, 'standard')
             and usage['inference_geo'] in (None, 'global'))
    _count(usage['cache_creation_input_tokens'])
    _count(usage['cache_read_input_tokens'])
    _zero_details(usage.get('cache_creation'), {'ephemeral_1h_input_tokens', 'ephemeral_5m_input_tokens'})
    _zero_details(usage.get('server_tool_use'), {'web_fetch_requests', 'web_search_requests'})
    if usage.get('output_tokens_details') is not None:
        _fields(usage['output_tokens_details'], {'thinking_tokens'})
        _count(usage['output_tokens_details']['thinking_tokens'])
    finish = reply['stop_reason']
    _require(isinstance(reply['content'], list))
    for part in reply['content']:
        _require(isinstance(part, dict) and part.get('type') not in ('thinking', 'redacted_thinking', 'server_tool_use'))
    if finish == 'refusal':
        details = reply.get('stop_details')
        if details is not None:
            _fields(details, {'type'}, {'category', 'explanation'})
            _require(details['type'] == 'refusal')
            for key in ('category', 'explanation'):
                _require(details.get(key) is None or isinstance(details[key], str))
        return None, 'refusal'
    _require(reply.get('stop_details') is None)
    if finish in ('max_tokens', 'model_context_window_exceeded'):
        return None, 'truncation'
    if finish == 'tool_use':
        return None, 'unexpected_part'
    _require(finish == 'end_turn')
    return _parts(reply['content'], claude=True)


def _gemini_usage(reply, usage, inputs):
    _fields(reply, {'responseId', 'modelVersion', 'candidates', 'usageMetadata'}, {'modelStatus'})
    if 'modelStatus' in reply:
        status = reply['modelStatus']
        _fields(status, {'modelStage'}, {'message'})
        _require(status['modelStage'] == 'STABLE' and isinstance(status.get('message', ''), str))
    _fields(usage, {'promptTokenCount', 'totalTokenCount'},
            {'serviceTier', 'candidatesTokenCount', 'thoughtsTokenCount', 'cachedContentTokenCount',
             'toolUsePromptTokenCount', 'promptTokensDetails', 'candidatesTokensDetails', 'cacheTokensDetails',
             'toolUsePromptTokensDetails'})
    _require(usage.get('serviceTier', 'unspecified') in ('standard', 'unspecified'))
    # Proto zero fields may be omitted. Reconcile exactly, including a
    # thoughts-only truncation. OFF disables writes, not reads: reject hits.
    visible = usage.get('candidatesTokenCount', 0)
    thoughts = usage.get('thoughtsTokenCount', 0)
    _require(type(visible) is int and visible >= 0 and type(thoughts) is int and thoughts >= 0)
    _count(usage.get('cachedContentTokenCount', 0))
    _count(usage.get('toolUsePromptTokenCount', 0))
    _count(usage['totalTokenCount'], inputs + visible + thoughts)
    for key, expected in (('promptTokensDetails', inputs), ('candidatesTokensDetails', visible),
                          ('cacheTokensDetails', 0), ('toolUsePromptTokensDetails', 0)):
        if key not in usage:
            continue
        details = usage[key]
        _require(isinstance(details, list))
        if not details and not expected:
            continue
        _require(len(details) == 1)
        _fields(details[0], {'modality', 'tokenCount'})
        _require(details[0]['modality'] == 'TEXT')
        _count(details[0]['tokenCount'], expected)
    return visible, visible + thoughts


def _gemini(candidate):
    _fields(candidate, {'index', 'finishReason'}, {'content', 'safetyRatings', 'finishMessage'})
    finish = candidate['finishReason']
    _require(isinstance(candidate.get('finishMessage', ''), str))
    filtered = finish in ('SAFETY', 'RECITATION', 'BLOCKLIST', 'PROHIBITED_CONTENT', 'SPII', 'ESCALATION')
    if 'safetyRatings' in candidate:
        _require(isinstance(candidate['safetyRatings'], list))
        for rating in candidate['safetyRatings']:
            _fields(rating, {'category', 'probability'}, {'blocked'})
            _require(isinstance(rating['category'], str) and isinstance(rating['probability'], str))
            blocked = rating.get('blocked', False)
            _require(type(blocked) is bool and (filtered or not blocked))
    if filtered:
        return None, 'filter'
    if finish == 'MAX_TOKENS':
        return None, 'truncation'
    if finish in ('MALFORMED_FUNCTION_CALL', 'UNEXPECTED_TOOL_CALL'):
        return None, 'unexpected_part'
    if finish in ('LANGUAGE', 'MALFORMED_RESPONSE'):
        return None, 'bad_format'
    _require(finish == 'STOP')
    if 'content' not in candidate:
        return None, 'empty'
    content = candidate['content']
    _fields(content, {'role'}, {'parts'})
    _require(content['role'] == 'model')
    return _parts(content.get('parts', []))


def _router(reply):
    _fields(reply, {'id', 'created', 'provider', 'model', 'object', 'choices', 'usage', 'openrouter_metadata'},
            {'service_tier', 'system_fingerprint'})
    _require(reply['object'] == 'chat.completion' and type(reply['created']) is int and reply['created'] > 0)
    _require(reply.get('service_tier') in (None, 'default', 'standard'))
    fingerprint = reply.get('system_fingerprint')
    _require(fingerprint is None or isinstance(fingerprint, str) and 0 < len(fingerprint) <= 256)
    provider = reply['provider']
    _require(provider in OPENROUTER_PROVIDERS)
    meta = reply['openrouter_metadata']
    _fields(meta, {'requested', 'strategy', 'region', 'summary', 'attempt', 'is_byok', 'endpoints'},
            {'attempts', 'generation_time', 'pipeline', 'params'})
    # `requested` echoes our literal wire slug; served names may use the bound checkpoint.
    _require(meta['requested'] == MODELS[2] and meta['strategy'] == 'direct' and meta['is_byok'] is False)
    _count(meta['attempt'], 1)
    # Region here identifies the edge, not the upstream inference location.
    _require(meta['region'] is None or isinstance(meta['region'], str))
    _require(isinstance(meta['summary'], str) and meta.get('pipeline', []) == [] and meta.get('params', {}) == {})
    if 'generation_time' in meta:
        _require(type(meta['generation_time']) is int and meta['generation_time'] >= 0)
    endpoints = meta['endpoints']
    _fields(endpoints, {'total', 'available'})
    _require(type(endpoints['total']) is int and endpoints['total'] >= 1)
    available = endpoints['available']
    _require(isinstance(available, list) and len(available) == 1)
    _fields(available[0], {'model', 'provider', 'selected'})
    _require(available[0]['model'] in QWEN_MODELS and available[0]['provider'] == provider
             and available[0]['selected'] is True)
    if 'attempts' in meta:
        attempts = meta['attempts']
        _require(isinstance(attempts, list) and len(attempts) == 1)
        _fields(attempts[0], {'model', 'provider', 'status'})
        _require(attempts[0]['model'] in QWEN_MODELS and attempts[0]['provider'] == provider)
        _count(attempts[0]['status'], 200)


def _usd(value, nano):
    # Wire numbers arrive as Decimal; only artificial envelopes use JSON
    # floats. Compare to an exact decimal, never quantize or round the bill.
    if type(value) is float:
        value = Decimal(repr(value))
    _require(type(value) is int or (isinstance(value, Decimal) and value.is_finite()))
    _require(value == Decimal(f'{nano}e-9'))


def _qwen_usage(usage, inputs, outputs):
    _fields(usage, {'prompt_tokens', 'completion_tokens', 'total_tokens', 'prompt_tokens_details',
                    'cost', 'is_byok'}, {'completion_tokens_details', 'cost_details', 'server_tool_use_details'})
    _require(usage['is_byok'] is False)
    _count(usage['total_tokens'], inputs + outputs)
    prompt = usage['prompt_tokens_details']
    _fields(prompt, {'cached_tokens'}, {'cache_write_tokens', 'audio_tokens', 'video_tokens'})
    for value in prompt.values():
        _count(value)
    # Nullable chat details are never evidence of zero. The generation has
    # to report an explicit integer zero even if chat also reports one.
    completion = usage.get('completion_tokens_details')
    if completion is not None:
        _fields(completion, set(), {'reasoning_tokens', 'audio_tokens', 'image_tokens',
                                    'accepted_prediction_tokens', 'rejected_prediction_tokens'})
        for name, value in completion.items():
            if name == 'image_tokens' or value is not None:
                _count(value)
    _zero_details(usage.get('server_tool_use_details'),
                  {'tool_calls_executed', 'tool_calls_requested', 'web_fetch_requests', 'web_search_requests'})
    price_in, price_out = COSTS[2]
    gross_in, gross_out = inputs * price_in, outputs * price_out
    _usd(usage['cost'], gross_in + gross_out)
    costs = usage.get('cost_details')
    if costs is not None:
        _fields(costs, {'upstream_inference_prompt_cost', 'upstream_inference_completions_cost'},
                {'upstream_inference_cost', 'upstream_inference_request_cost'})
        _usd(costs['upstream_inference_prompt_cost'], gross_in)
        _usd(costs['upstream_inference_completions_cost'], gross_out)
        if costs.get('upstream_inference_cost') is not None:
            _usd(costs['upstream_inference_cost'], gross_in + gross_out)
        if 'upstream_inference_request_cost' in costs:
            _usd(costs['upstream_inference_request_cost'], 0)


def _native_finish(finish, native):
    _require(native is None or native == finish or (finish == 'stop' and native == 'completed'))


def _qwen(choice):
    _fields(choice, {'index', 'finish_reason', 'message'}, {'logprobs', 'native_finish_reason'})
    message = choice['message']
    _fields(message, {'role', 'content'},
            {'reasoning_content', 'reasoning', 'reasoning_details', 'refusal', 'annotations', 'tool_calls'})
    _require(message['role'] == 'assistant' and choice.get('logprobs') is None)
    _require(message.get('reasoning_content') in (None, '') and message.get('reasoning') in (None, ''))
    _require(message.get('reasoning_details') in (None, []) and message.get('annotations') in (None, []))
    finish = choice['finish_reason']
    _require(finish in ('stop', 'length', 'content_filter', 'tool_calls'))
    _native_finish(finish, choice.get('native_finish_reason'))
    if isinstance(message['content'], list):
        _require(all(isinstance(part, dict) and part.get('type') == 'text' for part in message['content']))
    if finish == 'length':
        return None, 'truncation'
    if finish == 'content_filter':
        return None, 'filter'
    if finish == 'tool_calls' or message.get('tool_calls') not in (None, []):
        return None, 'unexpected_part'
    if message.get('refusal') is not None:
        _require(isinstance(message['refusal'], str))
        return None, 'refusal'
    if message['content'] is None:
        return None, 'empty'
    if isinstance(message['content'], list):
        return None, 'unexpected_part'
    return _text(message['content'])


def _candidates(items, classify):
    # Absent candidates (e.g. prompt rejection) are not a priced final answer.
    _require(isinstance(items, list) and items)
    for i, item in enumerate(items):
        result = classify(item)
        _count(item['index'], i)
        if len(items) == 1:
            return result
    return None, 'multiple_answers'


def parse(j: int, reply: dict) -> tuple[str | None, str | None, int, int, str]:
    """Return (vote, invalid reason, input tokens, billable output tokens, response ID).

    Unknown finishes, identity drift and unpriced usage are incidents, not missing
    votes. The short-context profile never extrapolates above Claude's first tier.
    """
    _judge(j)
    _require(isinstance(reply, dict))
    model = reply.get('modelVersion' if j == 1 else 'model')
    _require(model in QWEN_MODELS if j == 2 else model == MODELS[j])
    rid = _response_id(j, reply.get('responseId' if j == 1 else 'id'))
    usage = reply.get('usageMetadata' if j == 1 else 'usage')
    _require(isinstance(usage, dict))
    inputs = usage.get(('input_tokens', 'promptTokenCount', 'prompt_tokens')[j])
    _require(type(inputs) is int and 0 < inputs <= 100_000)
    if j == 1:
        visible, outputs = _gemini_usage(reply, usage, inputs)
        vote, reason = _candidates(reply['candidates'], _gemini)
    else:
        outputs = usage.get('output_tokens' if j == 0 else 'completion_tokens')
        _require(type(outputs) is int and outputs >= 0)
        visible = outputs
        if j == 0:
            vote, reason = _claude(reply, usage)
        else:
            _router(reply)
            _qwen_usage(usage, inputs, outputs)
            vote, reason = _candidates(reply['choices'], _qwen)
    if outputs > OUTPUT_CAPS[j]:
        raise OutputLimit(inputs, outputs, rid)
    _require(visible or reason in ('filter', 'refusal', 'empty', 'truncation'))
    return vote, reason, inputs, outputs, rid
