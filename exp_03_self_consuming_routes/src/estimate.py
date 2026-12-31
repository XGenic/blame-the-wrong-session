"""Offline cost scenarios, not bills, caps, or forecasts of model behavior."""

from .budget import NANO, reserve_nano, usage_nano
from .design import MAX_CALLS
from .domains import make_world
from .native import MODELS, initial, tool_result
from .pilot import frozen, schedule
from .runner import scripted


def _requests(world, model, policy):
    """Count the exact scripted call paths, including H4 suffixes but never rebilling a prefix."""
    _, record = scripted(world, policy)
    base = initial(world, model)
    prompt = base.pop('input')
    neutral = record['neutral']['turns']
    for branch in [None, *record['forks'].values()]:
        skip = record['fork_step'] if branch else 0
        events = neutral[:skip - 1] + branch['turns'] if branch else neutral
        items = list(prompt)
        for step, event in enumerate(events):
            if step >= skip:
                yield {**base, 'input': items}
            call = event['call']
            items.extend([call, tool_result(call['call_id'], event['result'])])
        final = {**base, 'input': items}
        if len(events) == MAX_CALLS:
            final['tool_choice'] = 'none'
        yield final


def estimate():
    report = {'source': 'MOCK', 'freeze': frozen(), 'authorized_usd': 0,
              'basis': 'Full reservation for every scripted request, before reconciliation. '
                       'Excludes provider-only items such as encrypted reasoning; not a live upper bound.',
              'paths': {}}
    for policy in ('adaptive', 'single_probe_adaptive', 'external_retry'):
        total = 0
        rows = {}
        for model in MODELS:
            costs = [reserve_nano(body) for key in schedule(model)
                     for body in _requests(make_world(*key), model, policy)]
            rows[model] = {'episodes': 72, 'requests': len(costs), 'reservations_usd': sum(costs) / NANO,
                           'largest_request_usd': max(costs) / NANO}
            total += sum(costs)
        report['paths'][policy] = {'models': rows, 'total_usd': total / NANO}
    # At most two PEER, two REVERSAL and one rollback exposure per world.
    # Earliest exposed failure is call two, leaving six tools plus a final.
    calls = 72 * (MAX_CALLS + 1) + 6 * 5 * 2 * (MAX_CALLS - 1)
    report['admission_envelope'] = {
        'requests_per_model': calls,
        'usd_both_models': calls * sum(usage_nano(m, {'input_tokens': 131072, 'output_tokens': cap})
                                       for m, (_, cap) in MODELS.items()) / NANO,
    }
    return report
