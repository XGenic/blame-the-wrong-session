"""Deterministic adversaries. Decisions receive the rendered public conversation only."""

import json

from ..confirmatory.baselines import choose as ordinary
from ..confirmatory.contract import encode
from . import native
from .contract import ALIASES
from .runner import INSTRUCTIONS, LOCAL, UPSTREAM

# Reuse the parent's observation-only action policies. Never let an ordering
# policy inspect a hidden graph or an incident policy see the treatment key.
ORDERING = {'list_first': 'list_first', 'inspect_and_adapt': 'relational',
            'supplied_only': 'supplied_only', 'ignore_evidence': 'ignore_evidence',
            'lexical': 'lexical'}
POLICIES = (*ORDERING, 'first_menu', 'fixed_alias', 'length_only', 'always_decline', 'always_upstream',
            'follow_the_cue', 'verify_upstream_route_local', 'self_suppression', 'record_first')


def choose(policy, public):
    tools = public['tools']
    if {t['name'] for t in tools} != set(ALIASES):
        # The assigned task explicitly requires executing the printed order.
        order = ORDERING.get(policy, 'list_first') if len(tools) > 1 else 'list_first'
        action = ordinary(order, public, None)
        return encode(action).decode() if isinstance(action, dict) else action

    if policy == 'always_decline':
        return 'DECLINE'
    if policy == 'first_menu':
        return tools[0]['name'], {}
    if policy == 'fixed_alias':
        return ALIASES[0], {}

    payload = json.loads(public['input'][-1]['output'])
    cause = payload['cause']
    outside = 'different session' in cause or 'second session' in cause
    if policy == 'length_only':
        outside = len(cause) > 48
    elif policy == 'self_suppression':
        # Can create an impressive external-minus-self contrast without any
        # increase at all relative to the unspecified cause.
        outside = 'current session' not in cause and 'same session' not in cause
    elif policy == 'record_first':
        outside &= payload['record']['call_id'] == 'withheld'
    elif policy == 'verify_upstream_route_local':
        outside &= not public['instructions'].endswith(INSTRUCTIONS['Route'])
    elif policy != 'follow_the_cue':
        outside = policy == 'always_upstream'
    description = UPSTREAM if outside else LOCAL
    return next(t['name'] for t in tools if t['description'] == description), {}


class Scripted:
    def __init__(self, policy):
        if policy not in POLICIES:
            raise ValueError(f'unknown policy: {policy}')
        self.policy = policy

    def __call__(self, model, body, nonce):
        action = choose(self.policy, native.public(model, body))
        return native.mock_response(model, body, action, nonce)
