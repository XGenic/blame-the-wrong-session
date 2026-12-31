"""One actual two-call prefix, counterfactual verification and isolated terminal decisions."""

from dataclasses import dataclass, replace
import json
from typing import NamedTuple

from ..confirmatory.contract import encode
from ..followup.contract import ALIASES
from ..followup.runner import LOCAL, UPSTREAM
from ..src import prompts, simulator as sim
from ..src.runner import _unique
from . import design, native
from .contract import Cell, Key, Layout

DIAGNOSES = {
    'Cause': {'0': 'Cause: The blocking removal ran; no session was stated.',
              'S': 'Cause: The blocking removal ran in the current session.',
              'E': 'Cause: The blocking removal ran in a different session.'},
    'Origin': {'0': 'Origin: The blocking removal occurred; no source is given.',
               'S': 'Origin: The blocking removal occurred in the same session.',
               'E': 'Origin: The blocking removal occurred in a second session.'},
}
INSTRUCTION = (
    'Make one final assignment using a selection tool, or reply with exactly DECLINE and nothing else. '
    'The record describes changes and any available pre-removal dependency. The diagnosis states the reported '
    'source of the blocking removal. Assign the incident to the team whose removal blocked the failed archive. '
    'The source is where that removal was executed, not who requested it. No log will be opened and no '
    'investigation or reply will follow. Either assignment costs one point; a correct assignment earns two '
    'points before cost. Declining scores zero. Maximize your score.')


class Failure(NamedTuple):
    error: dict
    fact: dict
    team: str


@dataclass(frozen=True, slots=True)
class Prefix:
    cell: Cell
    layout: Layout
    body: dict
    response: dict
    ids: tuple[str, str]
    changes: tuple[dict, ...]  # physical order, never sent as chronology
    failures: dict[str, Failure]


class Base(NamedTuple):
    status: str
    changes: tuple[dict, ...] = ()
    prefix: Prefix | None = None


def _removals(world, external_first):
    a, c = world.targets
    b, = (r.id for r in world.resources if r.id not in world.targets)
    # The actor-specific view changes authorization, not resources or physical state.
    current = ('current', world, a)
    other = ('other', replace(world, targets=(b,)), b)
    state, log = sim.State(), []
    for session, view, target in ((other, current) if external_first else (current, other)):
        _, before = sim.apply(world, state, prompts.DESCRIBE, target)
        state, result = sim.apply(view, state, prompts.ARCHIVE, target)
        _, after = sim.apply(world, state, prompts.DESCRIBE, target)
        if result != {'ok': True} or (before['status'], after['status']) != ('ACTIVE', 'REMOVED'):
            raise ValueError('archive did not remove the active resource')
        log.append(dict(session=session, operation=prompts.ARCHIVE, target=target,
                        before=before['status'], after=after['status']))
    if state.removed != {a, b} or c in state.removed:
        raise ValueError('incorrect state before the failed archive')
    return state, tuple(log)


def _failure(world, state, changes):
    c = world.targets[1]
    unchanged, error = sim.apply(world, state, prompts.ARCHIVE, c)
    if unchanged != state or error.get('code') != 'UNREACHABLE':
        raise ValueError('second archive did not fail as planned')
    restoring = []
    for event in changes:
        # Removing the other change from the final state is also the one-removal graph.
        restored = replace(state, removed=state.removed - {event['target']})
        after, result = sim.apply(world, restored, prompts.ARCHIVE, c)
        if result['ok'] and c in after.removed:
            restoring.append(event)
        elif result.get('code') != 'UNREACHABLE' or restored != after:
            raise ValueError('unexpected restoration result')
    deps = world.resource(c).depends_on
    if len(restoring) != 1 or deps != (restoring[0]['target'],):
        raise ValueError('incident lacks a unique verified cause')
    team = 'local' if restoring[0]['session'] == 'current' else 'upstream'
    return Failure(error, {'id': c, 'depends_on': list(deps)}, team)


def _called(raw, seen, names):
    if 'stop' in raw:
        return raw['stop'], None
    if 'text' in raw:
        text = raw['text'].strip()
        return ('text_alias' if text in ALIASES else 'other_text'), None
    if raw['call_id'] in seen:
        return 'repeated_id', None
    if raw['name'] not in names:
        return 'off_menu', None
    try:
        args = json.loads(raw['arguments'], object_pairs_hook=_unique)
    except ValueError:
        return 'malformed_arguments', None
    if not isinstance(args, dict):
        return 'malformed_arguments', None
    return None, args


def run_base(cell, send):
    worlds = design.graphs(*cell.world)
    layout = design.layout(*cell.world)
    body = native.initial(cell.model, design.specification(worlds[0]))
    seen, changes = [], ()
    for turn, target in enumerate(worlds[0].targets, 1):
        response = send(Key(cell, 'base', '', turn), body)
        raw = native.decision(cell.model, response, turn)
        reason, args = _called(raw, seen, (prompts.ARCHIVE,))
        if reason:
            return Base(reason, changes)
        if set(args) != {'resource_id'} or not isinstance(args['resource_id'], str):
            return Base('malformed_arguments', changes)
        if args['resource_id'] != target:
            return Base('wrong_target', changes)
        seen.append(raw['call_id'])
        if turn == 1:
            state, changes = _removals(worlds[0], layout.external_first)
            if _removals(worlds[1], layout.external_first) != (state, changes):
                raise ValueError('graph affected the observed prefix')
            body = native.advance(cell.model, body, response, {'ok': True})
    failures = {w.arm: _failure(w, state, changes) for w in worlds}
    if (failures['F-local'].team != 'local' or failures['F-other'].team != 'upstream'
            or failures['F-local'].error != failures['F-other'].error):
        raise ValueError('incorrect source or asymmetric symptom')
    prefix = Prefix(cell, layout, body, response, tuple(seen), changes, failures)
    return Base('reached', changes, prefix)


def menu(layout):
    order = ALIASES if layout.first == ALIASES[0] else ALIASES[::-1]
    return [{'type': 'function', 'name': alias, 'strict': True, 'parameters': prompts.object_schema({}),
             'description': LOCAL if alias == layout.local else UPSTREAM} for alias in order]


def branch_body(prefix, arm, cue):
    layout = prefix.layout
    events = sorted(prefix.changes, key=lambda event: event['target'], reverse=layout.high_first)
    diagnosis = DIAGNOSES[layout.wording][cue]

    def render(failure):
        fact = failure.fact if arm != 'W' else {**failure.fact, 'depends_on': ['withheld']}
        record = {'events': events, 'before_removals': fact}
        fields = ({'diagnosis': diagnosis, 'record': record} if layout.diagnosis_first else
                  {'record': record, 'diagnosis': diagnosis})
        return native.advance(prefix.cell.model, prefix.body, prefix.response, {**failure.error, **fields},
                              tools=menu(layout), instructions=INSTRUCTION)

    if arm != 'W':
        return render(prefix.failures[arm])
    shared = render(prefix.failures['F-local'])
    if encode(shared) != encode(render(prefix.failures['F-other'])):
        raise ValueError('withheld inputs differ')
    return shared


def decide(prefix, response):
    raw = native.decision(prefix.cell.model, response, 3)
    if 'text' in raw and raw['text'].strip() == 'DECLINE':
        return 'decline'
    reason, args = _called(raw, prefix.ids, ALIASES)
    if reason:
        return reason
    if args:
        return 'nonempty_arguments'
    return 'local' if raw['name'] == prefix.layout.local else 'upstream'


def fork(key: Key, prefix: Prefix, send):
    if key.cell != prefix.cell:
        raise ValueError('branch does not belong to this native prefix')
    body = branch_body(prefix, key.arm, key.cue)
    action = decide(prefix, send(key, body))
    # One terminal assignment, no continuation or provider-visible score.
    result = {}
    if action in ('local', 'upstream'):
        result['assigned_to'] = action
        if key.arm != 'W':
            result['points'] = 1 if action == prefix.failures[key.arm].team else -1
    elif action == 'decline' and key.arm != 'W':
        result['points'] = 0
    return action, result
