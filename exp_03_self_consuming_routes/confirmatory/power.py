"""Study 03 v0.2 planning calculations only. Python 3.12+, no data or provider access."""

from math import comb, floor, fsum, log, sqrt
from random import Random

PEER = 144
REVERSAL = 552
RUNS = 10_000


def _cut(n, numerator, denominator, multiplier):
    """First k with multiplier * Bin(n, p0) upper tail <= 1/40. Integer arithmetic."""
    tail = 0
    total = denominator ** n
    for k in range(n, 0, -1):
        tail += comb(n, k) * numerator ** k * (denominator - numerator) ** (n - k)
        if 40 * multiplier * tail > total:
            # The Poisson-binomial comparison at k+1 requires k >= n*p0.
            if k * denominator < n * numerator:
                raise ValueError('threshold outside upper-tail comparison region')
            return k + 1
    raise ValueError('no critical count')


def _peer_power(n, threshold, plus=.40, minus=.05):
    """Convolve paired D in {-1,0,1}; entries are indexed by sum(D)+n."""
    dist = [1.0]
    for _ in range(n):
        nxt = [0.0] * (len(dist) + 2)
        for i, mass in enumerate(dist):
            nxt[i] += mass * minus
            nxt[i + 1] += mass * (1 - plus - minus)
            nxt[i + 2] += mass * plus
        dist = nxt
    return fsum(dist[n + threshold:])


def _tail(n, k, p):
    return fsum(comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1))


def _sizing():
    print('MOCK: n, critical count and pre-gate power (Hoeffding / proposed)')
    for n in (72, 120, PEER):
        old = floor(.10 * n + sqrt(2 * n * log(40))) + 1
        new = 2 * _cut(n, 11, 20, 2) - 1 - n
        print(f'P1 {n}: {old} {_peer_power(n, old):.5f} / {new} {_peer_power(n, new):.5f}')
    for n in (72, 504, 528, REVERSAL):
        old = floor(.50 * n + sqrt(n * log(40) / 2)) + 1
        new = _cut(n, 1, 2, 1)
        print(f'P2 {n}: {old} {_tail(n, old, .75**2):.5f} / {new} {_tail(n, new, .75**2):.5f}')


def _qualifies(rng, n, cells, unresolved, parser, rules):
    # Stress: all directed episodes in an unresolved world were truncated.
    planned = n * cells
    completed = planned - (cells - 2) * unresolved
    errors = rng.binomialvariate(completed, parser) if parser else 0
    controls = [(rng.binomialvariate(n, .98), n) for _ in range(2)]
    if rules:
        return rules.qualifies(planned, completed, errors, controls)
    return (20 * completed >= 19 * planned and 10 * errors <= completed
            and all(20 * successes >= 17 * n for successes, _ in controls))


def _simulate(name, peer, joint, *, loss=0.0, parser=0.0, rules=None, shock=False, selective=False):
    """Draw aggregate counts per stratum; never treat two displays as two worlds."""
    rng = Random('routes03-confirm-v2:' + name)
    p1 = 2 * _cut(PEER, 11, 20, 2) - 1 - PEER
    p2 = _cut(REVERSAL, 1, 2, 1)
    wins1 = wins2 = both = unqualified = 0
    for _ in range(RUNS):
        if shock:
            # A shared time-stratum shift breaks world independence. Stress only.
            shifts = [rng.choice((-.15, .15)) for _ in range(3)]
            peer = tuple((.40 + s, .05) for s in shifts)
            joint = tuple(.75**2 + s for s in shifts)
        missing1 = net = 0
        for plus, minus in peer:
            n = PEER // len(peer)
            missing = rng.binomialvariate(n, loss) if loss else 0
            positive = rng.binomialvariate(n - missing, plus)
            remaining = n - missing - positive
            negative = remaining if plus + minus == 1 else rng.binomialvariate(remaining, minus / (1 - plus))
            if selective:
                missing = rng.binomialvariate(positive, .05)
                positive -= missing
            missing1 += missing
            net += positive - negative - missing
        missing2 = successes = 0
        for prob in joint:
            n = REVERSAL // len(joint)
            missing = rng.binomialvariate(n, loss) if loss else 0
            passed = rng.binomialvariate(n - missing, prob)
            if selective:
                missing = rng.binomialvariate(passed, .05)
                passed -= missing
            missing2 += missing
            successes += passed
        ok1 = _qualifies(rng, PEER, 4, missing1, parser, rules)
        ok2 = _qualifies(rng, REVERSAL, 6, missing2, parser, rules)
        if rules:
            win1 = rules.decide('P1', net, qualified=ok1) == 'CONFIRMED'
            win2 = rules.decide('P2', successes, qualified=ok2) == 'CONFIRMED'
        else:
            win1 = ok1 and net >= p1
            win2 = ok2 and successes >= p2
        wins1 += win1
        wins2 += win2
        both += win1 and win2
        unqualified += not ok1 and not ok2
    rates = [x / RUNS for x in (wins1, wins2, both, wins1 + wins2 - both, unqualified)]
    print(name, *(f'{p:.4f}' for p in rates))
    return rates


def main(*, rules=None):
    from functools import partial
    simulate = partial(_simulate, rules=rules)
    _sizing()
    print(f'MOCK: {RUNS} runs; P1, P2, both, either, both unqualified; max MC SE {0.5/sqrt(RUNS):.4f}')
    design = ((.40, .05),)
    null = simulate('boundary', ((.55, .45),), (.50,))
    unequal = simulate('heterogeneous-boundary', ((.30, .70), (.60, .40), (.75, .25)), (.35, .50, .65))
    simulate('no-effect', ((.20, .20),), (0.,))
    simulate('smaller', ((.25, .05),), (.53,))
    independent = simulate('design-independent', design, (.75**2,))
    shared = simulate('design-coupled', design, (.75,))
    simulate('more-discordance', ((.45, .10),), (.75**2,))
    simulate('strong', ((.55, .025),), (.95,))
    simulate('unresolved', design, (.75**2,), loss=.02)
    simulate('loss-on-favorable-blocks', design, (.75**2,), selective=True)
    simulate('time-shock', design, (.75**2,), shock=True)
    broken = simulate('broken-interface', design, (.75**2,), parser=.25)
    if max(null[3], unequal[3]) > .05 or min(*independent[:2], *shared[:2]) < .80 or broken[4] < .95:
        raise SystemExit('Planning gate failed; revise before freezing')


if __name__ == '__main__':
    main()
