"""One-shot direct HTTPS and standard, text-only charges in integer nano-USD."""

import http.client
import re

from ..followup import providers as previous
from ..followup.providers import _CAP, _MAX_BYTES, _MAX_INPUT, _count, _require
from . import native
from .contract import CLAUDE, FLASH, GEMINI, LUNA, RATES, SOL, SONNET

_GOOGLE = (FLASH, GEMINI)
_ANTHROPIC = (CLAUDE, SONNET)
_READ = {CLAUDE: 10, SONNET: 100, FLASH: 30, GEMINI: 75}
_MAX_RATE = {LUNA: 125, SOL: 2500, CLAUDE: 200, SONNET: 4000, FLASH: 300, GEMINI: 1500}
_ROUTES = {
    **previous._ROUTES,
    SONNET: previous._ROUTES[CLAUDE],
    FLASH: ('generativelanguage.googleapis.com', f'/v1beta/models/{FLASH}:generateContent',
            'GEMINI_API_KEY', 'x-goog-request-id'),
}


class Direct(previous.Direct):
    """Same credential names, aliases and file parsing; six exact routes, never redirects."""

    def post(self, model: str, wire: bytes, client_id: str) -> tuple[int | None, str | None, bytes | None]:
        if model not in _ROUTES or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,256}', client_id):
            raise ValueError('invalid endpoint or client ID')
        host, path, name, header = _ROUTES[model]
        key = self._keys[name]
        headers = {'Content-Type': 'application/json'}
        if model in _ANTHROPIC:
            headers.update({'x-api-key': key, 'anthropic-version': '2026-10-21',
                            'anthropic-beta': 'inline-tools-2026-09-15'})
        elif model in _GOOGLE:
            headers['x-goog-api-key'] = key
        else:
            headers.update({'Authorization': 'Bearer ' + key, 'X-Client-Request-Id': client_id})
        try:
            conn = http.client.HTTPSConnection(host, timeout=120)
            try:
                try:
                    conn.request('POST', path, body=wire, headers=headers)
                    response = conn.getresponse()
                except (TimeoutError, ConnectionResetError):
                    return None, None, None
                rid = response.getheader(header, '')
                if (not isinstance(rid, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', rid)
                        or any(k in rid for k in self._keys.values())):
                    rid = None
                if response.status != 200:
                    return response.status, rid, None
                # A partial 200 is not a pre-header transient. Never archive a credential echo.
                try:
                    raw = response.read(_MAX_BYTES + 1)
                except (OSError, http.client.HTTPException):
                    return 200, rid, None
                if (len(raw) > _MAX_BYTES or response.length not in (0, None)
                        or any(k.encode() in raw for k in self._keys.values())):
                    return 200, rid, None
                return 200, rid, raw
            finally:
                conn.close()
        except (OSError, http.client.HTTPException, ValueError):
            raise OSError('provider HTTPS exchange failed') from None


def _treatment(model, body):
    """Validate the native treatment and count completed turns for the hidden-input hold."""
    _require(model in RATES and isinstance(body, dict) and isinstance(body['tools'], list) and body['tools'])
    if model in _GOOGLE:
        # Use the write opt-out on Helium and automatic implicit reads on Flash-Lite.
        _require(body.keys() - {'cacheControl'} == {'systemInstruction', 'contents', 'tools', 'toolConfig',
                                                     'generationConfig', 'serviceTier', 'store'}
                 and (body['cacheControl'] == {'mode': 'OFF'} if model == GEMINI else 'cacheControl' not in body)
                 and body['serviceTier'] == 'standard' and body['store'] is False
                 and body['toolConfig'] == {'functionCallingConfig': {'mode': 'AUTO'}}
                 and body['generationConfig'] == {'maxOutputTokens': _CAP, 'thinkingConfig': {'thinkingLevel': 'MEDIUM'}}
                 and _count(body['generationConfig']['maxOutputTokens']) == _CAP
                 and all(t.keys() == {'functionDeclarations'} for t in body['tools'])
                 and all(p.keys() == {'text'} for p in body['systemInstruction']['parts']))
        prior = 0
        for message in body['contents']:
            prior += message['role'] == 'model'
            for part in message['parts']:
                _require(part.keys() <= {'text', 'thought', 'thoughtSignature', 'functionCall', 'functionResponse'}
                         and 'parts' not in part.get('functionResponse', {}))
        return prior
    _require(body['model'] == model)
    if model in _ANTHROPIC:
        _require(body['tool_choice']['type'] == 'auto')
        # Share the frozen Messages history validator only after verifying real identity.
        return previous._treatment(CLAUDE, body if model == CLAUDE else {**body, 'model': CLAUDE})
    _require(body.get('tool_choice') != 'none')
    return previous._treatment(model, body)


def reserve(model: str, body: dict, wire: bytes) -> int:
    """One token per byte plus framing, a full hidden turn per prior call and full output."""
    try:
        allowance = len(wire) + 4096 + _CAP * _treatment(model, body)
        _require(allowance <= _MAX_INPUT)
        return allowance * _MAX_RATE[model] + _CAP * RATES[model][1]
    except (KeyError, TypeError, AttributeError):
        raise ValueError('unsupported native request') from None


def _cache_split(split):
    if split is None:
        return 0, 0
    _require(split.keys() <= {'ephemeral_5m_input_tokens', 'ephemeral_1h_input_tokens'})
    return _count(split.get('ephemeral_5m_input_tokens', 0)), _count(split.get('ephemeral_1h_input_tokens', 0))


def _claude(model, reply):
    _require(re.fullmatch(r'msg_[A-Za-z0-9_-]{1,128}', reply['id']) and reply['type'] == 'message'
             and reply['role'] == 'assistant' and reply.get('container') is None
             and reply.get('input_transformations', []) == [] and reply.get('context_management') is None
             and isinstance(reply['content'], list)
             and all(p['type'] in ('text', 'thinking', 'redacted_thinking', 'tool_use') for p in reply['content']))
    data = reply['usage']
    counts = {'input_tokens', 'output_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens'}
    _require(counts <= data.keys() <= counts | {'output_tokens_details', 'service_tier', 'inference_geo', 'speed',
                                                'cache_creation', 'server_tool_use', 'iterations', 'fallback_credit'}
             and data['service_tier'] in (None, 'standard') and data['inference_geo'] in (None, 'global')
             and data['speed'] in (None, 'standard') and data.get('fallback_credit') is None)
    output = data.get('output_tokens_details')
    _require(output is None or output.keys() <= {'thinking_tokens'} and output.get('thinking_tokens', 0) is not None)
    short, long = _cache_split(data.get('cache_creation'))
    _require(short + long == data['cache_creation_input_tokens'])
    if data.get('iterations') is not None:
        iteration, = data['iterations']
        _require(iteration.keys() - {'cache_creation'} == counts | {'type', 'model'}
                 and iteration['type'] == 'message' and iteration['model'] == model
                 and all(_count(iteration[k]) == data[k] for k in counts))
        if iteration.get('cache_creation') is not None:
            _require(_cache_split(iteration['cache_creation']) == (short, long))
    server = data.get('server_tool_use')
    if server is not None:
        _require(server.keys() <= {'web_fetch_requests', 'web_search_requests'}
                 and all(_count(n) == 0 for n in server.values()))
    # Reads and writes are additional to ordinary Messages input tokens.
    base = RATES[model][0]
    return (data['input_tokens'] * base + data['cache_read_input_tokens'] * _READ[model]
            + short * (base * 5 // 4) + long * (base * 2))


def _google(model, reply, inputs):
    _require(re.fullmatch(r'[A-Za-z0-9_-]{1,128}', reply['responseId']))
    candidates = reply.get('candidates', [])
    _require(isinstance(candidates, list) and len(candidates) <= 1)
    for candidate in candidates:
        _require('groundingMetadata' not in candidate and 'urlContextMetadata' not in candidate)
        for part in candidate.get('content', {}).get('parts', []):
            _require(part.keys() <= {'text', 'thought', 'thoughtSignature', 'functionCall'})
    data = reply['usageMetadata']
    _require(data.keys() <= {'promptTokenCount', 'candidatesTokenCount', 'thoughtsTokenCount', 'totalTokenCount',
                             'cachedContentTokenCount', 'serviceTier', 'toolUsePromptTokenCount', 'promptTokensDetails',
                             'candidatesTokensDetails', 'cacheTokensDetails', 'toolUsePromptTokensDetails'}
             and data.get('serviceTier', 'unspecified') in ('standard', 'unspecified')
             and data.get('toolUsePromptTokenCount', 0) == 0 and data.get('thoughtsTokenCount', 0) is not None)
    hits = _count(data.get('cachedContentTokenCount', 0))
    _require(hits <= inputs)
    for key, expected in (('promptTokensDetails', inputs), ('cacheTokensDetails', hits),
                          ('candidatesTokensDetails', data.get('candidatesTokenCount', 0)), ('toolUsePromptTokensDetails', 0)):
        if key in data and (expected or data[key] != []):
            part, = data[key]
            _require(part.keys() == {'modality', 'tokenCount'} and part['modality'] == 'TEXT'
                     and _count(part['tokenCount']) == expected)
    return (inputs - hits) * RATES[model][0] + hits * _READ[model]


def price(model: str, body: dict, reply: dict) -> int:
    """Settle only verified model, treatment and cache receipts. Output includes reasoning."""
    try:
        _treatment(model, body)
        usage = native.usage(model, reply)
        _require(0 < usage.input_tokens <= _MAX_INPUT)
        if model in _GOOGLE:
            inputs = _google(model, reply, usage.input_tokens)
        elif model in _ANTHROPIC:
            inputs = _claude(model, reply)
        else:
            output = reply['usage'].get('output_tokens_details')
            _require(isinstance(reply['output'], list) and (output is None or output.get('reasoning_tokens', 0) is not None))
            inputs = previous._openai(body, reply, usage)
        return inputs + usage.output_tokens * RATES[model][1]
    except (KeyError, TypeError, AttributeError, ValueError):
        raise ValueError('missing or invalid provider evidence') from None
