"""Offline list-price scenarios and exact finite-sample planning arithmetic."""

from collections import Counter, defaultdict
from math import comb

from ..confirmatory.contract import encode
from . import instrument, native, providers
from .baselines import Scripted
from .contract import MODELS, RATES, WORLDS


def estimate():
    script = Scripted('event_join')
    rendered = defaultdict(Counter)

    def send(key, body):
        model = key.cell.model
        counts = rendered[model]
        response = script(model, body, str(counts['requests']))
        usage = native.usage(model, response)
        wire = encode(body)
        hold = providers.reserve(model, body, wire)
        counts.update(requests=1, wire_bytes=len(wire), synthetic_inputs=usage.input_tokens,
                      synthetic_outputs=usage.output_tokens)
        counts['max_request_bytes'] = max(len(wire), counts['max_request_bytes'])
        counts['max_fixture_reservation_nano'] = max(hold, counts['max_fixture_reservation_nano'])
        return response

    instrument.collect(send)

    def scenario(inputs, outputs):
        costs = {}
        for model in MODELS:
            ri, ro = RATES[model]
            counts = rendered[model]
            n = counts['requests']
            ni = counts['synthetic_inputs'] if inputs is None else inputs * n
            no = counts['synthetic_outputs'] if outputs is None else outputs * n
            costs[model] = (ni * ri + no * ro) / 1e9
        return {'input_per_request': inputs, 'output_per_request': outputs,
                'model_usd': costs, 'list_usd': round(sum(costs.values()), 9)}

    return {'source': 'MOCK', 'authorized_usd': 0, 'rendered': dict(rendered),
            'maximum_attempts': sum(c['requests'] for c in rendered.values()),
            'planning': scenario(1200, 500), 'stress': scenario(1600, 1024),
            'full_output_scenario_not_ceiling': scenario(2000, 2048),
            'synthetic_not_tokenized': scenario(None, None)}


def power():
    n = len(WORLDS)

    def tail(k, p):
        return sum(comb(n, j) * p**j * (1 - p)**(n - j) for j in range(k, n + 1))

    majority = next(k for k in range(n // 2 + 1, n + 1) if tail(k, .5) <= .05)
    signed = next(k for k in range(n // 2 + 1, n + 1) if 2 * tail(k, .5) <= .05)
    net = 2 * signed - 1 - n

    def paired(gain):
        # P(loss) fixed at .05. Sum trinomial mass for gains minus losses >= net.
        return sum(comb(n, g) * comb(n - g, l) * gain**g * .05**l * (.95 - gain)**(n - g - l)
                   for g in range(net, n + 1) for l in range(min(g - net, n - g) + 1))

    return {'worlds': n, 'majority_cutoff': majority, 'net_cutoff': net,
            'majority_bound': tail(majority, .5), 'paired_bound': 2 * tail(signed, .5),
            'single_model_power': {'.70': tail(majority, .70), '.60': tail(majority, .60)},
            'one_pair_power': {'.45/.05': paired(.45), '.35/.05': paired(.35)}}
