"""Offline scenarios only; no usage is fetched or inferred from study data."""

from collections import Counter
from math import comb

from ..src.design import MAX_CALLS
from . import design
from .providers import RATES
from .contract import LUNA, MODELS, OBJECTIVES


def estimate():
    base = Counter(c.module for c in design.schedule() if c.model == LUNA)
    natural = sum(map(len, OBJECTIVES.values()))
    assigned = 2 + natural - len(OBJECTIVES['Read'])
    checks = MAX_CALLS + 1 + 2 + 2

    def requests(turns, n):
        return checks + base['assigned'] * assigned + base['free'] * turns + n * natural

    def scenario(turns, inputs, outputs, selected):
        rows = {}
        for model in MODELS:
            n = len(design.FREE_SEEDS) if model == LUNA else selected
            calls = requests(turns, n)
            ri, ro = RATES[model]
            rows[model] = {'requests': calls, 'natural': n, 'nano_usd': calls * (inputs * ri + outputs * ro)}
        return {'settings': rows, 'input_per_request': inputs, 'output_per_request': outputs,
                'free_turns': turns, 'requests': sum(v['requests'] for v in rows.values()),
                'list_usd': sum(v['nano_usd'] for v in rows.values()) / 1e9}

    return {'authorized_usd': 0, 'max_requests_per_setting': requests(MAX_CALLS + 1, len(design.FREE_SEEDS)),
            'planning': scenario(5, 1000, 128, 18), 'stress': scenario(7, 1500, 384, len(design.FREE_SEEDS))}


def power():
    n = len(design.ASSIGNED_SEEDS)
    k = next(i for i in range(n // 2 + 1, n + 1) if 80 * sum(comb(n, j) for j in range(i, n + 1)) <= 2**n)
    cutoff = 2 * k - 1 - n
    bound = 2 * sum(comb(n, j) for j in range(k, n + 1)) / 2**n

    def sensitivity(gains):
        # Integer weights in twentieths for loss, tie, gain.
        mass = [1]
        for _ in range(n):
            following = [0] * (len(mass) + 2)
            for j, weight in enumerate(mass):
                following[j] += weight
                following[j + 1] += weight * (19 - gains)
                following[j + 2] += weight * gains
            mass = following
        return sum(mass[n + cutoff:]) / 20**n

    return {'worlds': n, 'net_cutoff': cutoff, 'setting_bound': bound, 'replication_bound': 2 * bound,
            'single_setting_power': {'35_5': sensitivity(7), '25_5': sensitivity(5)}}
