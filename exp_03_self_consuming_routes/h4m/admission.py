"""Read-only Flash catalog and account binding. These checks do not dispatch inferences."""

from decimal import Decimal, InvalidOperation

from . import adapters, authority, panel, transport
from .journal import NANO

CATALOG = {
    'flash_model': 'https://openrouter.ai/api/v1/model/' + panel.MODELS[2],
    'flash_endpoints': 'https://openrouter.ai/api/v1/models/' + adapters.QWEN_CHECKPOINT + '/endpoints',
}


def _prices(pricing):
    expected = (*adapters.COSTS[2], adapters.QWEN_WRITE_RATE)
    for name, nano in zip(('prompt', 'completion', 'input_cache_write'), expected, strict=True):
        value = pricing[name]
        if not isinstance(value, str) or Decimal(value) != Decimal(nano) / NANO:
            raise ValueError('changed Flash rates')
    for name in ('request', 'internal_reasoning', 'discount'):
        if name in pricing and Decimal(str(pricing[name])) != 0:
            raise ValueError('unsupported Flash price component')


def verify(records):
    """Compare stable contract fields, not volatile latency, balance or uptime measurements."""
    try:
        model = transport.decode(records['flash_model'])['data']
        endpoints = transport.decode(records['flash_endpoints'])['data']
        slug = panel.MODELS[2]
        if (model['id'] != slug or model['canonical_slug'] != adapters.QWEN_CHECKPOINT
                or model['reasoning']['mandatory'] is not False or model.get('expiration_date') is not None
                or endpoints['id'] != slug):
            raise ValueError('wrong Flash checkpoint or reasoning policy')
        upstream, = (p for p in endpoints['endpoints'] if p['tag'] == adapters.ALIBABA_ROUTE)
        if (upstream['model_id'] != slug or upstream['name'] != 'Alibaba | ' + adapters.QWEN_CHECKPOINT
                or upstream['provider_name'] not in adapters.OPENROUTER_PROVIDERS
                or type(upstream['status']) is not int or upstream['status'] != 0
                or upstream['service_tier'] not in (None, 'default', 'standard')):
            raise ValueError('missing exact standard Flash endpoint')
        for item in (model, upstream):
            _prices(item['pricing'])
            if not {'reasoning', 'max_tokens', 'temperature', 'response_format'} <= set(item['supported_parameters']):
                raise ValueError('Flash request controls not supported')
    except (TypeError, LookupError, AttributeError, InvalidOperation, ValueError) as exc:
        raise ValueError('unverified Flash catalog or route drift') from exc


def connect(keys, expected=None):
    """Pin the three keys and workspace at qualification. Check before any study transfer."""
    sender = transport.Direct(keys)
    hashes = [authority.fingerprint(key.encode()) for key in keys]
    if expected is not None and hashes != expected['credential_sha256']:
        raise ValueError('changed collection credentials')
    records = {}
    for key, url in CATALOG.items():
        status, _, raw = transport._exchange(url, {})
        if status != 200:
            raise ValueError('public route metadata unavailable')
        records[key] = raw
    verify(records)
    workspace = sender.workspace()
    access = {'credential_sha256': hashes, 'workspace_sha256': workspace}
    if expected is not None and access != expected:
        raise ValueError('changed OpenRouter workspace')
    return sender, access
