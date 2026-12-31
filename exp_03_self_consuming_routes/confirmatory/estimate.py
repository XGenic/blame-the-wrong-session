"""Offline short-context reservation scenarios, never observed bills."""

from collections import Counter, defaultdict

from ..src.budget import NANO, usage_nano
from ..src.design import MAX_CALLS
from . import design, h4
from .archive import quote
from .baselines import Scripted
from .contract import encode, OUTPUT_CAP, SETTINGS
from .instrument import _neutral
from .runner import play


def scenario(policy):
    script = Scripted(policy)
    stats = defaultdict(Counter)
    selected = {}
    prefixes = {}
    calls = []

    def send(identity, body):
        _, amount = quote(body, encode(body))
        data = stats['/'.join(identity[8:10])]
        data['requests'] += 1
        data['reservations_nano'] += amount
        data['peak_nano'] = max(data['peak_nano'], amount)
        reply = script(body)
        if identity[-2] == 'neutral':
            calls.append((body, reply))
        else:
            data['suffix_requests'] += 1
        return reply

    for cell in design.schedule():
        calls.clear()
        world, body = design.world_for(cell), design.request(cell)
        trace = play(world, body, _neutral(cell), send)
        key = cell.world, cell.setting
        if key not in selected and (incident := h4.select(cell, world, trace, body)):
            selected[key] = incident
            req, response = calls[incident.step - 1]
            prefixes[incident.prefix_id] = {**req, 'input': [*req['input'], *response['output']]}

    def prefix(incident):
        base = prefixes[incident.prefix_id]
        return {**base, 'input': list(base['input'])}

    h4.run(list(selected.values()), send, prefix)
    return {'by_setting': dict(stats), 'prefixes': len(selected),
            'requests': sum(v['requests'] for v in stats.values()),
            'reservations_usd': sum(v['reservations_nano'] for v in stats.values()) / NANO}


def estimate(policies):
    counts = Counter(c.setting for c in design.schedule())
    ceilings = {setting: counts[setting] * (MAX_CALLS + 1) + 72 * 6 * MAX_CALLS for setting in SETTINGS}
    return {'source': 'MOCK', 'authorized_usd': 0,
            'basis': 'Sum of full byte-based reservations on scripted paths, not expected spend. '
                     'Synthetic reasoning items do not bound provider history. Recheck rates before freeze.',
            'admission_envelope': {'requests': sum(ceilings.values()),
                                   'usd': sum(n * usage_nano(model, {'input_tokens': 131072,
                                                                      'output_tokens': OUTPUT_CAP})
                                              for (model, _), n in ceilings.items()) / NANO},
            'paths': {name: scenario(name) for name in policies}}
