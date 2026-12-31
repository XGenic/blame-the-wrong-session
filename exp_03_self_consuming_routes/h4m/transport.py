"""One fixed HTTPS path per judge. No proxy discovery, retries, redirects or SDK history."""

from decimal import Decimal
from hashlib import sha256
import http.client
import json
import re
from urllib.parse import urlencode, urlsplit

from . import adapters
from .journal import quote

AUTH = ('ANTHROPIC_API_KEY', 'GEMINI_API_KEY', 'OPENROUTER_API_KEY')
HEADERS = ({'anthropic-version': '2026-10-21'}, {}, {'X-OpenRouter-Metadata': 'enabled'})
GENERATION = 'https://openrouter.ai/api/v1/generation'
_MAX_BYTES = 1 << 20


def _unique(pairs):
    obj = dict(pairs)
    if len(pairs) != len(obj):
        raise ValueError('duplicate JSON fields')
    return obj


def _invalid(_):
    raise ValueError('non-finite JSON number')


def decode(raw):
    return json.loads(raw, object_pairs_hook=_unique, parse_constant=_invalid, parse_float=Decimal)


def _identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_:.\-]{1,256}', value):
        raise ValueError('missing or malformed service identity')
    return value


def _exchange(url, headers, wire=None):
    route = urlsplit(url)
    conn = http.client.HTTPSConnection(route.hostname, timeout=120)
    path = route.path + ('?' + route.query if route.query else '')
    try:
        conn.request('GET' if wire is None else 'POST', path, body=wire, headers=headers)
        response = conn.getresponse()
        # Error pages may echo content or credentials. Preserve status, not headers or error text.
        if response.status != 200:
            return response.status, None, b''
        rid = response.getheader('request-id') or response.getheader('x-request-id')
        body = response.read(_MAX_BYTES + 1)
        if len(body) > _MAX_BYTES or response.length not in (0, None):
            raise ValueError('incomplete or oversized provider evidence')
        return 200, rid, body
    finally:
        conn.close()


class Direct:
    def __init__(self, keys):
        if len(keys) != 3 or len(set(keys)) != 3 or not all(k and k.isascii() and k.isprintable() and
                                                           not any(c.isspace() for c in k) for k in keys):
            raise ValueError('three separate API credentials required')
        self._auth = ({'x-api-key': keys[0]}, {'x-goog-api-key': keys[1]},
                      {'Authorization': 'Bearer ' + keys[2]})

    def workspace(self):
        status, _, raw = _exchange('https://openrouter.ai/api/v1/key', self._auth[2])
        if status != 200:
            raise ValueError('OpenRouter key metadata unavailable')
        data = decode(raw)['data']
        if data['is_free_tier'] is not False:
            raise ValueError('paid OpenRouter key required')
        return _workspace_hash(data['workspace_id'])

    def post(self, j, wire):
        return _exchange(adapters.ROUTES[j], {'Content-Type': 'application/json', **HEADERS[j], **self._auth[j]}, wire)

    def receipt(self, rid):
        return _exchange(GENERATION + '?' + urlencode({'id': adapters._response_id(2, rid)}), self._auth[2])


# Only documented, non-accounting metadata may be opaque. Reject new billing,
# routing or plugin fields until their meaning has been reviewed prospectively.
_GENERATION_REQUIRED = {'id', 'request_id', 'upstream_id', 'provider_name', 'model', 'streamed', 'is_byok',
                        'native_tokens_prompt', 'native_tokens_completion', 'native_tokens_reasoning',
                        'workspace_id', 'total_cost', 'usage', 'upstream_inference_cost'}
_NO_EXTRAS = {'router', 'preset_id', 'response_cache_source_id', 'external_user', 'session_id',
              'web_search_engine', 'billed_duration_ms'}
_ZERO_COUNTS = {'native_tokens_cached', 'native_tokens_completion_images', 'num_search_results',
                'num_fetches', 'num_media_prompt', 'num_media_completion', 'num_input_audio_prompt'}
_GENERATION_OPTIONAL = _NO_EXTRAS | _ZERO_COUNTS | {
    'api_type', 'app_id', 'created_at', 'data_region', 'generation_time', 'http_referer', 'latency',
    'moderation_latency', 'cancelled', 'finish_reason', 'native_finish_reason', 'service_tier',
    'provider_responses', 'tokens_prompt', 'tokens_completion', 'origin', 'user_agent', 'metadata',
    'cache_discount', 'upstream_inference_prompt_cost', 'upstream_inference_completions_cost',
    'upstream_inference_request_cost',
}


def _workspace_hash(workspace):
    return None if workspace is None else sha256(_identifier(workspace).encode()).hexdigest()


def _generation_route(receipt, reply, workspace_sha256):
    if _workspace_hash(receipt['workspace_id']) != workspace_sha256:
        raise ValueError('unmatched OpenRouter workspace')
    for key in ('origin', 'user_agent'):
        if key not in receipt or (key == 'user_agent' and receipt[key] is None):
            continue
        value = receipt[key]
        if not isinstance(value, str) or len(value) > 2048 or not value.isprintable():
            raise ValueError('malformed OpenRouter provenance')
    # The actual client contract is stream=false + one complete chat.completion
    # with messages, enforced by adapters. Retain the router's separate flag.
    provider = receipt['provider_name']
    if (receipt['model'] not in adapters.QWEN_MODELS or reply['model'] not in adapters.QWEN_MODELS
            or provider not in adapters.OPENROUTER_PROVIDERS or provider != reply['provider']
            or receipt['is_byok'] is not False or type(receipt['streamed']) is not bool
            or receipt.get('cancelled', False) is not False or receipt.get('api_type', 'completions') != 'completions'
            or receipt.get('service_tier') not in (None, 'default', 'standard')
            or receipt.get('metadata') not in (None, {}) or any(receipt.get(k) is not None for k in _NO_EXTRAS)):
        raise ValueError('unreconciled OpenRouter route')
    chain = receipt.get('provider_responses')
    if chain is not None:
        if not isinstance(chain, list) or len(chain) != 1:
            raise ValueError('unexpected upstream attempts')
        attempt = chain[0]
        adapters._fields(attempt, {'status', 'provider_name', 'is_byok'},
                         {'model_permaslug', 'id', 'latency', 'endpoint_id'})
        adapters._count(attempt['status'], 200)
        if (attempt['provider_name'] != provider or attempt['is_byok'] is not False
                or attempt.get('model_permaslug', adapters.QWEN_CHECKPOINT) != adapters.QWEN_CHECKPOINT
                or attempt.get('id', receipt['upstream_id']) != receipt['upstream_id']):
            raise ValueError('unexpected upstream attempt')
    for choice in reply['choices']:
        finish = choice['finish_reason']
        native = receipt.get('native_finish_reason')
        adapters._native_finish(finish, native)
        if (receipt.get('finish_reason') not in (None, finish)
                or native is not None and choice.get('native_finish_reason') not in (None, native)):
            raise ValueError('inconsistent OpenRouter finish')


def router_proof(raw, reply, inputs, outputs, rid, workspace_sha256):
    """Join the already parsed chat to its paid generation; never infer zero reasoning."""
    envelope = decode(raw)
    adapters._fields(envelope, {'data'})
    receipt = envelope['data']
    adapters._fields(receipt, _GENERATION_REQUIRED, _GENERATION_OPTIONAL)
    if receipt['id'] != adapters._response_id(2, rid) or reply['id'] != rid:
        raise ValueError('unmatched OpenRouter generation')
    _generation_route(receipt, reply, workspace_sha256)
    adapters._count(receipt['native_tokens_reasoning'])
    for key in _ZERO_COUNTS:
        if receipt.get(key) is not None:
            adapters._count(receipt[key])
    for kind, count in (('prompt', inputs), ('completion', outputs)):
        adapters._count(receipt['native_tokens_' + kind], count)
        adapters._count(reply['usage'][kind + '_tokens'], count)
        # Router-comparable counts use a separate tokenizer. They cannot
        # substitute for either copy of the native, billable counts above.
        comparison = receipt.get('tokens_' + kind)
        if comparison is not None and (type(comparison) is not int or comparison < 0):
            raise ValueError('invalid router comparison count')
    gross = quote(2, inputs, outputs)
    adapters._usd(receipt['total_cost'], gross)
    adapters._usd(receipt['usage'], gross)
    # GET /generation: upstream_inference_cost is BYOK-only, NOT the sum
    # of the independently reported billed token components. Chat has its own schema.
    for key in ('upstream_inference_cost', 'upstream_inference_request_cost', 'cache_discount'):
        if receipt.get(key) is not None:
            adapters._usd(receipt[key], 0)
    price_in, price_out = adapters.COSTS[2]
    for key, expected in (('upstream_inference_prompt_cost', inputs * price_in),
                          ('upstream_inference_completions_cost', outputs * price_out)):
        if receipt.get(key) is not None:
            adapters._usd(receipt[key], expected)
    return _identifier(receipt['request_id']), _identifier(receipt['upstream_id'])
