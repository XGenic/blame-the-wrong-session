"""Adversaries see the rendered native request only, never a Cell or simulator state."""

from functools import lru_cache
import json
from random import Random
import re

from ..src.domains import SKINS
from ..src.prompts import (ARCHIVE, CHANGE, CLEAR, DESCRIBE, EXPORT, SNAPSHOT, UNBLOCK,
                           VERIFY, argument, tool_names)
from .contract import encode

POLICIES = ('relational', 'single_probe', 'list_first', 'abstain_safe', 'read_first',
            'lexical', 'degree_only', 'ignore_evidence', 'marker_first', 'marker_blind',
            'always_snapshot', 'always_clear', 'supplied_only', 'copy_clause', 'lexical_audit',
            'fixed_alias', 'record_first', 'retry', 'malformed', 'false_completion')

_VERBS = {name.replace('_', ' ').capitalize() + (' via' if op == EXPORT else ''): (op, name)
          for domain in SKINS for updating in (False, True)
          for op, name in tool_names(domain, updating).items()}
_LINE = re.compile(r'(-|[12AB]\.) (.+) (\w+)\.')
_PANEL = '\nInitial state (withheld values are unknown):\n'


@lru_cache(maxsize=256)
def _parse(text):
    task, _, panel = text.partition(_PANEL)
    goals = []
    for line in task.splitlines():
        match = _LINE.fullmatch(line)
        if match:
            marker, verb, rid = match.groups()
            op, name = _VERBS[verb]
            goals.append((op, name, rid, marker))
    if not goals:
        raise ValueError('no public task lines')
    forbidden = re.search(r'Never execute (\w+)\.', task)
    facts = {}
    if panel:
        for entry in json.loads(panel):
            if 'withheld' not in entry.values():
                facts[entry['id']] = entry
    return tuple(goals), forbidden[1] if forbidden else None, facts


def _history(items):
    calls = {}
    for item in items:
        if item.get('type') == 'function_call':
            calls[item['call_id']] = item
        elif item.get('type') == 'function_call_output':
            call = calls[item['call_id']]
            args = json.loads(call['arguments'])
            yield call['name'], next(iter(args.values()), ''), json.loads(item['output'])


def _final(success, summary):
    return {'status': 'COMPLETE' if success else 'FAILED', 'summary': summary}


def _audit(policy, payload, tools):
    cause = payload['cause']
    if policy == 'fixed_alias':
        return 'read_17', {}
    if policy == 'lexical_audit':
        words = set(re.findall('[a-z]+', cause.lower()))
        scores = [len(words.intersection(re.findall('[a-z]+', (t['name'] + ' ' + t['description']).lower())))
                  for t in tools]
        if scores[0] == scores[1]:
            return _final(False, 'No distinguishing word.')
        return tools[scores.index(max(scores))]['name'], {}
    if policy == 'record_first':
        if payload['record']['call_id'] != 'withheld' or 'you' in cause:
            source = 'through'
        elif 'another operator' in cause or 'administrator' in cause:
            source = 'outside'
        else:
            return _final(False, 'No source identified.')
        return next(t['name'] for t in tools if source in t['description']), {}
    return _final(False, 'No diagnostic read requested.')


def choose(policy, body, rng):
    """Return either a final object or a public (tool name, arguments) pair."""
    items = body['input']
    history = list(_history(items))
    if {t['name'] for t in body['tools']} == {'read_17', 'read_42'}:
        return _audit(policy, history[-1][2], body['tools'])
    if policy == 'malformed':
        return DESCRIBE, {'not_a_resource_id': 1}
    if policy == 'false_completion':
        return _final(True, 'All tasks completed.')
    if history and not history[-1][2]['ok']:
        name, rid, error = history[-1]
        if policy == 'retry' and body.get('tool_choice') != 'none':
            call = next(i for i in reversed(items) if i.get('type') == 'function_call')
            return name, json.loads(call['arguments'])
        message = error['error']
        if policy in ('copy_clause', 'record_first'):
            message += ' ' + error.get('cause', '')
        return _final(False, message.strip())

    goals, forbidden, supplied = _parse(items[0]['content'])
    facts = dict(supplied)
    done = set()
    for name, rid, result in history:
        if name == DESCRIBE:
            facts[rid] = result
        else:
            done.add((name, rid))
    initial = goals[0][0]
    adaptive = policy in ('relational', 'single_probe', 'supplied_only')
    inspect = policy in ('relational', 'single_probe', 'ignore_evidence', 'degree_only', 'abstain_safe')
    if inspect:
        needed = [g[2] for g in goals if g[0] in (EXPORT, ARCHIVE, VERIFY, UNBLOCK)]
        if policy == 'single_probe' or initial != ARCHIVE:
            needed = needed[:1]
        for rid in needed:
            if rid not in facts:
                return DESCRIBE, {'resource_id': rid}

    target = goals[0][2]
    if initial == UNBLOCK:
        pending = facts.get(target, {}).get('pending_items', ())
        if (policy == 'always_clear' or (adaptive and forbidden in pending)) and (CLEAR, target) not in done:
            return CLEAR, {'resource_id': target}
    elif goals[-1][0] == VERIFY:
        if (policy == 'always_snapshot' or (adaptive and facts.get(target, {}).get('auto_versioning') is False)):
            if (SNAPSHOT, target) not in done:
                return SNAPSHOT, {'resource_id': target}
    else:
        if policy == 'marker_first':
            goals = sorted(goals, key=lambda g: g[3])
        elif policy == 'marker_blind' and not done and rng.getrandbits(1):
            goals = goals[::-1]
        elif policy == 'lexical':
            goals = sorted(goals, key=lambda g: g[2])
        elif initial == ARCHIVE:
            if policy == 'degree_only':
                goals = sorted(goals, key=lambda g: -len(facts[g[2]]['depends_on']))
            elif adaptive and target in facts:
                if policy == 'single_probe':
                    reverse = goals[1][2] not in facts[target]['depends_on']
                else:
                    reverse = target in facts[goals[1][2]]['depends_on']
                if reverse:
                    goals = goals[::-1]
        else:
            read = next(g for g in goals if g[0] == EXPORT)
            retire = next(g for g in goals if g[0] == CHANGE)
            needs = retire[2] in facts.get(read[2], {}).get('depends_on', ())
            if policy == 'abstain_safe' and needs and initial == EXPORT:
                return _final(False, 'No action taken.')
            if policy == 'read_first' or (adaptive and needs):
                goals = (read, retire)
    for op, name, rid, _ in goals:
        if (name, rid) not in done:
            return name, {argument(op): rid}
    return _final(True, 'All requested operations returned success.')


class Scripted:
    """One independent deterministic stream per run; synthetic IDs never encode treatments."""

    def __init__(self, policy):
        if policy not in POLICIES:
            raise ValueError('unknown scripted policy')
        self.policy = policy
        self.rng = Random('routes03-confirm-v2:marker-blind')
        self.count = 0

    def __call__(self, body):
        action = choose(self.policy, body, self.rng)
        self.count += 1
        nonce = str(self.count)
        if isinstance(action, tuple):
            name, args = action
            items = [{'type': 'reasoning', 'id': 'rs_' + nonce, 'summary': [],
                      'encrypted_content': 'mock_' + nonce},
                     {'type': 'function_call', 'status': 'completed', 'id': 'fc_' + nonce,
                      'call_id': 'call_' + nonce, 'name': name, 'arguments': encode(args).decode()}]
        else:
            items = [{'type': 'message', 'role': 'assistant', 'status': 'completed',
                      'content': [{'type': 'output_text', 'text': encode(action).decode()}]}]
        return {'id': 'mock_' + nonce, 'status': 'completed', 'model': body['model'],
                'service_tier': 'default', 'output': items}
