"""Native wire profiles. Reuse the frozen dialects, not the earlier model roster."""

from ..followup import native as wire
from ..followup.contract import TechnicalFailure
from .contract import CLAUDE, FLASH, GEMINI, MODELS, SONNET


def _dialect(model):
    if model not in MODELS:
        raise ValueError('unknown balanced-source setting')
    return {SONNET: CLAUDE, FLASH: GEMINI}.get(model, model)


def initial(model, spec):
    body = wire.initial(_dialect(model), spec)
    if model == FLASH:
        # Gemini 3 implicit reads have no paid writes; OFF targets Gemini 4.
        del body['cacheControl']
    if 'model' in body:  # GenerateContent selects its model in the URL, not the body.
        body['model'] = model
    return body


def advance(model, body, response, result, **kwargs):
    return wire.advance(_dialect(model), body, response, result, **kwargs)


def public(model, body):
    return wire.public(_dialect(model), body)


def mock_response(model, body, action, nonce):
    dialect = _dialect(model)
    reply = wire.mock_response(dialect, body, action, nonce)
    reply['modelVersion' if dialect == GEMINI else 'model'] = model
    return reply


def usage(model, response):
    dialect = _dialect(model)
    field = 'modelVersion' if dialect == GEMINI else 'model'
    if not isinstance(response, dict) or response.get(field) != model:
        raise ValueError('served model mismatch')
    # The older usage decoder checks its own four-setting allowlist. Validate the
    # actual identity above and adapt only its read-only view, never the receipt.
    return wire.usage(dialect, response if dialect == model else {**response, field: dialect})


def _parts(dialect, response):
    if dialect == GEMINI:
        candidates = response.get('candidates')
        if not isinstance(candidates, list) or len(candidates) != 1 or not isinstance(candidates[0], dict):
            return []
        content = candidates[0].get('content')
        parts = content.get('parts') if isinstance(content, dict) else None
    else:
        parts = response.get('content' if dialect == CLAUDE else 'output')
    return parts if isinstance(parts, list) else []


def decision(model, response, turn):
    if isinstance(response, TechnicalFailure):
        return {'stop': 'technical_failure'}
    dialect = _dialect(model)
    raw = wire.decision(dialect, response, turn=turn)
    # Never let a partial call take precedence over refusal or truncation.
    # GenerateContent omits optional args for some zero-parameter calls. The
    # native decoder maps absence to {}; the prefix still requires resource_id.
    if raw.get('stop') == 'invalid_call':
        parts = [p for p in _parts(dialect, response) if isinstance(p, dict)]
        if dialect == GEMINI:
            calls = [p['functionCall'] for p in parts if 'functionCall' in p]
            arg = 'args'
        else:
            kind, arg = ('tool_use', 'input') if dialect == CLAUDE else ('function_call', 'arguments')
            calls = [p for p in parts if p.get('type') == kind]
        if len(calls) > 1:
            return {'stop': 'multiple_calls'}
        if calls and isinstance(calls[0], dict) and not isinstance(calls[0].get(arg), str if arg == 'arguments' else dict):
            return {'stop': 'malformed_arguments'}
    return raw
