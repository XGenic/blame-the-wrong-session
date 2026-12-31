"""Direct standard endpoints and gross list-price reconciliation, in integer nano-USD."""

import http.client
import os
from pathlib import Path
import re
import shlex

from . import native
from .contract import CLAUDE, GEMINI, LUNA, SOL, Usage

# Ordinary input and inclusive output. Only short, text-only requests are admitted.
RATES = {LUNA: (100, 500), SOL: (2000, 10000), CLAUDE: (100, 500), GEMINI: (1500, 7500)}
_READ = {LUNA: 10, SOL: 100, CLAUDE: 10, GEMINI: 75}
_WRITE = {LUNA: 125, SOL: 2500, CLAUDE: 200, GEMINI: 1500}  # maximum allowed input rate
_CAP = 2048
_MAX_INPUT = 100_000  # Haiku's long-context premium starts above this
_OPENAI = ('api.openai.com', '/v1/responses', 'OPENAI_API_KEY', 'x-request-id')
_ROUTES = {
    LUNA: _OPENAI, SOL: _OPENAI,
    CLAUDE: ('api.anthropic.com', '/v1/messages', 'ANTHROPIC_API_KEY', 'request-id'),
    GEMINI: ('generativelanguage.googleapis.com', f'/v1beta/models/{GEMINI}:generateContent',
             'GEMINI_API_KEY', 'x-goog-request-id'),
}
_MAX_BYTES = 1 << 20


class Direct:
    def __init__(self, keys):
        self._keys = keys

    @classmethod
    def from_env(cls, path: Path):
        """Read the named file; only an absent OpenAI key may come from the process."""
        names = {route[2] for route in _ROUTES.values()}
        aliases = {'OPEN_API_KEY': 'OPENAI_API_KEY', 'CLAUDE_API_KEY': 'ANTHROPIC_API_KEY'}
        keys = {}
        try:
            for line in path.read_text(encoding='utf-8').splitlines():
                name, _, raw = line.strip().removeprefix('export ').partition('=')
                name = name.strip()
                name = aliases.get(name, name)
                if name in names:
                    value, = shlex.split(raw, comments=True)
                    if keys.setdefault(name, value) != value:
                        raise ValueError
        except ValueError:
            raise ValueError('conflicting or malformed API credentials') from None
        if 'OPENAI_API_KEY' not in keys and (value := os.environ.get('OPENAI_API_KEY')):
            keys['OPENAI_API_KEY'] = value
        if missing := names - keys.keys():
            raise ValueError('missing API credentials: ' + ', '.join(sorted(missing)))
        if len(set(keys.values())) != len(names) or not all(
                re.fullmatch(r'[A-Za-z0-9._~+/=-]+', key) for key in keys.values()):
            raise ValueError('invalid or reused API credentials')
        return cls(keys)

    def post(self, model: str, wire: bytes, client_id: str) -> tuple[int | None, str | None, bytes | None]:
        if model not in _ROUTES or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,256}', client_id):
            raise ValueError('invalid endpoint or client ID')
        host, path, name, header = _ROUTES[model]
        key = self._keys[name]
        headers = {'Content-Type': 'application/json'}
        if model == CLAUDE:
            headers.update({'x-api-key': key, 'anthropic-version': '2026-10-21',
                            'anthropic-beta': 'inline-tools-2026-09-15'})
        elif model == GEMINI:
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
                    # No HTTP response. A failure reading a 200 below is different.
                    return None, None, None
                rid = response.getheader(header, '')
                if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', rid) or key in rid:
                    rid = None
                # Never follow redirects or read diagnostic bodies. An incomplete 200 is ambiguous.
                if response.status != 200:
                    return response.status, rid, None
                try:
                    raw = response.read(_MAX_BYTES + 1)
                except (OSError, http.client.HTTPException):
                    return 200, rid, None
                if len(raw) > _MAX_BYTES or response.length not in (0, None) or key.encode() in raw:
                    return 200, rid, None
                return 200, rid, raw
            finally:
                conn.close()
        except (OSError, http.client.HTTPException, ValueError):
            raise OSError('provider HTTPS exchange failed') from None


def _require(ok):
    if not ok:
        raise ValueError('unsupported provider treatment or accounting evidence')


def _count(n):
    _require(type(n) is int and n >= 0)
    return n


def _functions(tools):
    _require(isinstance(tools, list) and all(t.get('type') == 'function' for t in tools))


def _claude_tool(tool):
    _require(tool.keys() == {'name', 'description', 'input_schema'})


def _treatment(model, body):
    """Only native.initial/advance's inline histories and local function tools are priced."""
    _require(model in RATES and isinstance(body, dict))
    tools = body['tools']
    choice = body.get('tool_choice', 'auto')
    if model == CLAUDE:
        _require(body.keys() == {'model', 'system', 'messages', 'tools', 'tool_choice', 'max_tokens',
                                 'thinking', 'output_config', 'service_tier', 'inference_geo'}
                 and body['model'] == model and body['inference_geo'] == 'global'
                 and body['service_tier'] == 'standard_only' and _count(body['max_tokens']) == _CAP
                 and body['thinking'] == {'type': 'adaptive'} and body['output_config'] == {'effort': 'medium'}
                 and isinstance(body['system'], str) and (choice == {'type': 'none'} or
                     choice.keys() == {'type', 'disable_parallel_tool_use'} and choice['type'] == 'auto'
                     and choice['disable_parallel_tool_use'] is True))
        for tool in tools:
            _claude_tool(tool)
        prior = 0
        for message in body['messages']:
            prior += message['role'] == 'assistant'
            if isinstance(message['content'], str):
                continue
            for part in message['content']:
                if part['type'] == 'tool_addition':
                    _require(part['tool']['type'] == 'tool_definition')
                    _claude_tool(part['tool']['definition'])
                elif part['type'] == 'tool_result':
                    _require(isinstance(part['content'], str))
                else:
                    _require(part['type'] in ('tool_removal', 'text', 'thinking', 'redacted_thinking', 'tool_use'))
        return prior
    _require(body['store'] is False)
    if model == GEMINI:
        _require(body.keys() == {'systemInstruction', 'contents', 'tools', 'toolConfig', 'generationConfig',
                                 'serviceTier', 'store', 'cacheControl'}
                 and body['serviceTier'] == 'standard' and body['cacheControl'] == {'mode': 'OFF'}
                 and body['toolConfig'] in ({'functionCallingConfig': {'mode': 'AUTO'}},
                                            {'functionCallingConfig': {'mode': 'NONE'}})
                 and body['generationConfig'] == {'maxOutputTokens': _CAP, 'thinkingConfig': {'thinkingLevel': 'MEDIUM'}}
                 and all(t.keys() == {'functionDeclarations'} for t in tools))
        _require(all(p.keys() == {'text'} for p in body['systemInstruction']['parts']))
        prior = 0
        for message in body['contents']:
            prior += message['role'] == 'model'
            for part in message['parts']:
                _require(part.keys() <= {'text', 'thought', 'thoughtSignature', 'functionCall', 'functionResponse'}
                         and 'parts' not in part.get('functionResponse', {}))
        return prior
    _require(body.keys() <= {'model', 'input', 'tools', 'tool_choice', 'parallel_tool_calls', 'max_output_tokens',
                             'reasoning', 'include', 'service_tier', 'store'}
             and body['model'] == model and body['service_tier'] == 'default' and body['parallel_tool_calls'] is False
             and body['reasoning'] == {'effort': 'medium'} and _count(body['max_output_tokens']) == _CAP
             and body['include'] == ['reasoning.encrypted_content'])
    _functions(tools)
    if choice not in ('auto', 'none'):
        _require(choice['type'] == 'allowed_tools' and choice['mode'] == 'auto')
        _functions(choice['tools'])
    prior = 0
    for item in body['input']:
        kind = item.get('type', 'message')
        if kind == 'additional_tools':
            _functions(item['tools'])
        elif kind == 'message':
            content = item['content']
            _require(isinstance(content, str) or all(p['type'] == 'output_text' for p in content))
        elif kind == 'function_call_output':
            _require(isinstance(item['output'], str))
            prior += 1
        else:
            _require(kind in ('reasoning', 'function_call'))
    return prior


def reserve(model: str, body: dict, wire: bytes) -> int:
    """Count each wire byte, framing/tool overhead and a full hidden turn per prior call."""
    try:
        prior = _treatment(model, body)
    except (KeyError, TypeError, AttributeError):
        raise ValueError('unsupported native request') from None
    allowance = len(wire) + 4096 + prior * _CAP
    _require(allowance <= _MAX_INPUT)
    return allowance * _WRITE[model] + _CAP * RATES[model][1]


def _openai(body, reply, usage: Usage):
    _require(re.fullmatch(r'resp_[A-Za-z0-9_-]{1,128}', reply['id'])
             and reply['status'] in ('completed', 'incomplete') and reply.get('error') is None
             and reply['reasoning']['effort'] == 'medium' and reply['reasoning']['context'] == 'all_turns'
             and reply['input_transformations'] == [] and reply['service_tier'] == 'default'
             and _count(reply['max_output_tokens']) == _CAP and reply['store'] is False
             and reply['parallel_tool_calls'] is False and reply.get('background', False) is False
             and all(item['type'] in ('message', 'reasoning', 'function_call') for item in reply['output']))
    if 'tool_choice' in reply:
        _require(reply['tool_choice'] == body.get('tool_choice', 'auto'))
    _functions(reply.get('tools', []))
    data = reply['usage']
    _require(data.keys() <= {'input_tokens', 'output_tokens', 'total_tokens', 'input_tokens_details',
                             'output_tokens_details'} and 'total_tokens' in data)
    output = data.get('output_tokens_details')
    _require(output is None or output.keys() <= {'reasoning_tokens'})
    details = data['input_tokens_details']
    _require(details.keys() == {'cached_tokens', 'cache_write_tokens', 'cache_write_tokens_details'})
    hits, writes = _count(details['cached_tokens']), _count(details['cache_write_tokens'])
    ttl = details['cache_write_tokens_details']
    _require(ttl.keys() == {'ttl_30m_tokens', 'ttl_12h_tokens'} and _count(ttl['ttl_30m_tokens']) == writes
             and _count(ttl['ttl_12h_tokens']) == 0 and hits + writes <= usage.input_tokens)
    model = reply['model']
    return (usage.input_tokens - hits - writes) * RATES[model][0] + hits * _READ[model] + writes * _WRITE[model]


def _claude(reply):
    _require(re.fullmatch(r'msg_[A-Za-z0-9_-]{1,128}', reply['id']) and reply['type'] == 'message'
             and reply['role'] == 'assistant' and reply.get('container') is None
             and reply.get('input_transformations', []) == [] and reply.get('context_management') is None
             and all(p['type'] in ('text', 'thinking', 'redacted_thinking', 'tool_use') for p in reply['content']))
    data = reply['usage']
    _require(data.keys() <= {'input_tokens', 'output_tokens', 'output_tokens_details', 'service_tier', 'inference_geo',
                             'speed', 'cache_creation_input_tokens', 'cache_read_input_tokens', 'cache_creation',
                             'server_tool_use', 'iterations', 'fallback_credit'}
             and data['service_tier'] in (None, 'standard') and data['inference_geo'] in (None, 'global')
             and data['speed'] in (None, 'standard') and data.get('fallback_credit') is None)
    output = data.get('output_tokens_details')
    _require(output is None or output.keys() <= {'thinking_tokens'})
    if data.get('iterations') is not None:
        iteration, = data['iterations']
        _require(iteration['type'] == 'message' and iteration['model'] == CLAUDE
                 and all(_count(iteration[k]) == data[k] for k in ('input_tokens', 'output_tokens',
                          'cache_creation_input_tokens', 'cache_read_input_tokens')))
    server = data.get('server_tool_use')
    if server is not None:
        _require(server.keys() <= {'web_fetch_requests', 'web_search_requests'}
                 and all(_count(n) == 0 for n in server.values()))
    split = data.get('cache_creation')
    if split is None:
        split = {}
    _require(split.keys() <= {'ephemeral_5m_input_tokens', 'ephemeral_1h_input_tokens'})
    short = _count(split.get('ephemeral_5m_input_tokens', 0))
    long = _count(split.get('ephemeral_1h_input_tokens', 0))
    _require(short + long == data['cache_creation_input_tokens'])
    # Unlike OpenAI and Gemini, cache reads and writes are additional to input_tokens.
    return (data['input_tokens'] * RATES[CLAUDE][0] + data['cache_read_input_tokens'] * _READ[CLAUDE]
            + short * 125 + long * _WRITE[CLAUDE])


def _gemini(reply, usage: Usage):
    _require(re.fullmatch(r'[A-Za-z0-9_-]{1,128}', reply['responseId']))
    for candidate in reply.get('candidates', []):
        _require('groundingMetadata' not in candidate and 'urlContextMetadata' not in candidate)
        for part in candidate.get('content', {}).get('parts', []):
            _require(part.keys() <= {'text', 'thought', 'thoughtSignature', 'functionCall'})
    data = reply['usageMetadata']
    _require(data.keys() <= {'promptTokenCount', 'candidatesTokenCount', 'thoughtsTokenCount', 'totalTokenCount',
                             'cachedContentTokenCount', 'serviceTier', 'toolUsePromptTokenCount', 'promptTokensDetails',
                             'candidatesTokensDetails', 'cacheTokensDetails', 'toolUsePromptTokensDetails'}
             and data.get('serviceTier', 'unspecified') in ('standard', 'unspecified')
             and data.get('toolUsePromptTokenCount', 0) == 0)
    hits = _count(data.get('cachedContentTokenCount', 0))
    _require(hits <= usage.input_tokens)
    for key, expected in (('promptTokensDetails', usage.input_tokens), ('cacheTokensDetails', hits),
                          ('candidatesTokensDetails', data.get('candidatesTokenCount', 0)), ('toolUsePromptTokensDetails', 0)):
        if key in data and (expected or data[key] != []):
            part, = data[key]
            _require(part['modality'] == 'TEXT' and _count(part['tokenCount']) == expected)
    # OFF prevents paid writes, not implicit reads.
    return (usage.input_tokens - hits) * RATES[GEMINI][0] + hits * _READ[GEMINI]


def price(model: str, body: dict, response: dict) -> int:
    """Reconcile a served treatment. Never substitute a worst-case quote for an ambiguous bill."""
    try:
        _treatment(model, body)
        usage = native.usage(model, response)
        _require(0 < usage.input_tokens <= _MAX_INPUT)
        if model == GEMINI:
            inputs = _gemini(response, usage)
        elif model == CLAUDE:
            inputs = _claude(response)
        else:
            inputs = _openai(body, response, usage)
        return inputs + usage.output_tokens * RATES[model][1]
    except (KeyError, TypeError, AttributeError):
        raise ValueError('missing or invalid provider evidence') from None
