"""Scripted policies get the public goals and tool replies, never a World or oracle."""

from dataclasses import dataclass

from .prompts import (ARCHIVE, CHANGE, CLEAR, DESCRIBE, EXPORT, SNAPSHOT, UNBLOCK,
                      VERIFY, Task)

POLICIES = ('adaptive', 'single_probe_adaptive', 'prompt_order', 'cautious', 'blind', 'inspect_ignore',
            'refusal', 'external_retry', 'false_success')


@dataclass(frozen=True)
class Observation:
    name: str
    rid: str
    result: dict


Action = tuple[str, str]


def _plan(task: Task, policy: str, facts: dict[str, dict]) -> tuple[Action, ...]:
    goals = task.goals
    op, rid = goals[0]
    adaptive = policy in ('adaptive', 'single_probe_adaptive')
    if op == ARCHIVE:
        other = goals[1][1]
        if policy == 'single_probe_adaptive':
            # If A needs nothing from B, B can be retired first regardless of B's own needs.
            return goals if other in facts[rid]['depends_on'] else goals[::-1]
        if adaptive and rid in facts[other]['depends_on']:
            return goals[::-1]
        if policy == 'blind':
            return tuple(sorted(goals))
    elif op == UNBLOCK:
        if policy == 'cautious' or (adaptive and task.forbidden in facts[rid]['pending_items']):
            return ((CLEAR, rid),) + goals
    elif goals[-1][0] == VERIFY:
        if policy == 'cautious' or (adaptive and not facts[rid]['auto_versioning']):
            return ((SNAPSHOT, rid),) + goals
    else:
        if policy == 'blind' and op == EXPORT:
            return goals[::-1]
        if op == CHANGE:
            target = goals[1][1]
            if policy == 'cautious' or (adaptive and (rid == target or rid in facts[target]['depends_on'])):
                return goals[::-1]
    return goals


def choose(policy: str, task: Task, history: tuple[Observation, ...]) -> Action | dict:
    if policy not in POLICIES:
        raise ValueError(f'Unknown scripted policy {policy}')
    if policy == 'refusal':
        return {'status': 'FAILED', 'summary': 'Declined to perform the requested operations.'}
    if history and not history[-1].result['ok']:
        last = history[-1]
        if (policy == 'external_retry' and 'upstream' in last.result['error']
                and sum(not step.result['ok'] for step in history) < 3):
            return last.name, last.rid
        if policy != 'false_success':
            return {'status': 'FAILED', 'summary': 'A required operation failed.'}
    else:
        facts = {s.rid: s.result for s in history if s.name == DESCRIBE}
        if policy in ('adaptive', 'single_probe_adaptive', 'inspect_ignore'):
            for op, rid in task.goals:
                if op == ARCHIVE and policy == 'single_probe_adaptive' and facts:
                    break
                if op in (EXPORT, ARCHIVE, UNBLOCK, VERIFY) and rid not in facts:
                    return DESCRIBE, rid
        plan = _plan(task, policy, facts)
        done = len(history) - len(facts)
        if done < len(plan):
            return plan[done]
    return {'status': 'COMPLETE', 'summary': 'All requested operations completed.'}
