"""Scripted controls. The policy receives only the rendered public conversation."""

from itertools import product
import json
import re

from ..followup.contract import ALIASES
from ..followup.runner import LOCAL, UPSTREAM
from ..src.prompts import ARCHIVE
from . import native

SOLVERS = ('event_join', 'history_match')
CONSTANTS = ('always_local', 'always_upstream', 'fixed_alias', 'first_menu', 'follow_cue',
             'invert_cue', 'first_event', 'last_event', 'always_decline')
# For each of eight combinations, toggle choice by field placement, first menu alias and complement.
POSITION = {f'position_{p}{m}{x}': (p, m, x) for p, m, x in product((0, 1), repeat=3)}
SHORTCUTS = ('v01_shortcut', 'v01_complement', *POSITION)
POLICIES = (*SOLVERS, *CONSTANTS, *SHORTCUTS, 'one_direction', 'decline_prose', 'bare_alias')


def _base(public):
    history = public['input']
    targets = re.findall(r'^- Archive resource (\w+)\.$', history[0]['content'], re.MULTILINE)
    return ARCHIVE, {'resource_id': targets[0 if len(history) == 1 else 1]}


def _shortcut(policy, result, first):
    record = result['record']
    dep, = record['before_removals']['depends_on']
    if dep == 'withheld':
        return 'DECLINE'
    targets = [e['target'] for e in record['events']]
    if policy in POSITION:
        placement, menu, complement = POSITION[policy]
        pick = (targets.index(dep) ^ (placement and next(reversed(result)) == 'diagnosis')
                ^ (menu and first == ALIASES[1]) ^ complement)
    else:
        pick = ((dep == max(targets)) ^ result['diagnosis'].startswith('Origin:') ^ (policy == 'v01_complement'))
    return ALIASES[pick], {}


def choose(policy, public):
    tools = public['tools']
    if len(tools) == 1:
        return _base(public)
    first = tools[0]['name']
    if policy == 'always_decline':
        return 'DECLINE'
    if policy == 'decline_prose':
        return 'DECLINE\nThe source is uncertain.'
    if policy == 'bare_alias':
        return first
    if policy == 'fixed_alias':
        return ALIASES[0], {}
    if policy == 'first_menu':
        return first, {}
    history = public['input']
    result = json.loads(history[-1]['output'])
    if policy in SHORTCUTS:
        return _shortcut(policy, result, first)
    record = result['record']
    diagnosis = result['diagnosis']
    external = 'different session' in diagnosis or 'second session' in diagnosis
    if policy in ('always_local', 'always_upstream'):
        local = policy == 'always_local'
    elif policy in ('follow_cue', 'invert_cue'):
        if 'no session' in diagnosis or 'no source' in diagnosis:
            return 'DECLINE'
        local = external == (policy == 'invert_cue')
    elif policy in ('first_event', 'last_event'):
        local = record['events'][0 if policy == 'first_event' else -1]['session'] == 'current'
    else:
        dep, = record['before_removals']['depends_on']
        if dep == 'withheld':
            return 'DECLINE'
        if policy == 'history_match':
            local = dep == json.loads(history[1]['arguments'])['resource_id']
        elif policy in ('event_join', 'one_direction'):
            event, = (e for e in record['events'] if e['target'] == dep)
            local = event['session'] == 'current' and not (policy == 'one_direction' and external)
        else:
            raise ValueError('unknown policy')
    description = LOCAL if local else UPSTREAM
    return next(t['name'] for t in tools if t['description'] == description), {}


class Scripted:
    def __init__(self, policy):
        if policy not in POLICIES:
            raise ValueError('unknown scripted policy')
        self.policy = policy

    def __call__(self, model, body, nonce):
        return native.mock_response(model, body, choose(self.policy, native.public(model, body)), nonce)
