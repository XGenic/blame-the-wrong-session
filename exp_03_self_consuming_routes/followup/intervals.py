"""Descriptive inference on paired world scores in domain, then seed order."""

from array import array
from collections.abc import Iterable
from functools import lru_cache
from random import Random
from sys import byteorder

SEED = 20261229


@lru_cache(maxsize=8)
def _weights(sizes: tuple[int, ...], draws: int) -> tuple[int, ...]:
    """Transpose shared within-domain draws to one packed multiplicity vector per world."""
    rng = Random(SEED)
    counts = [array('H', [0]) * draws for _ in range(sum(sizes))]
    groups = []
    offset = 0
    for n in sizes:
        if n:
            groups.append(range(offset, offset + n))
            offset += n
    for i in range(draws):
        for group in groups:
            for j in rng.choices(group, k=len(group)):
                counts[j][i] += 1
    return tuple(int.from_bytes(row, byteorder) for row in counts)


def _lanes(total, draws):
    return memoryview(total.to_bytes(2 * draws, byteorder)).cast('H')


@lru_cache(maxsize=1024)
def _interval(values: tuple[int | None, ...], sizes: tuple[int, ...], draws: int):
    """Resample before filtering incomplete worlds, retaining all terms of each contrast."""
    known = [v for v in values if v is not None]
    base = min(known)
    n = len(values)
    if len(known) == n and base == max(known):
        return draws, (base, base)
    # As in the parent, shift away negatives before adding parallel 16-bit lanes.
    if n * (max(known) - base) >= 1 << 16:
        raise ValueError('World scores exceed bootstrap lane capacity')
    weights = _weights(sizes, draws)
    total = sum((v - base) * w for v, w in zip(values, weights, strict=True)
                if v is not None and v != base)
    sums = _lanes(total, draws)
    if len(known) == n:
        sample = sorted(sums)
    else:
        count = sum(w for v, w in zip(values, weights, strict=True) if v is not None)
        sample = sorted(s / c for s, c in zip(sums, _lanes(count, draws), strict=True) if c)
        if not sample:
            return 0, None

    def quantile(k):
        i, rem = divmod((len(sample) - 1) * k, 40)
        q = sample[i]
        if rem:
            q += (sample[i + 1] - q) * rem / 40
        return base + (q / n if len(known) == n else q)

    return len(sample), (quantile(1), quantile(39))


def estimate(scores: Iterable[tuple[int, int]], sizes: tuple[int, ...], draws: int, *,
             scale: int = 1, reached: tuple[bool, ...] | None = None) -> dict:
    """Feasible totals on the full roster, paired means only on jointly observed terms."""
    pairs = tuple(scores)
    n = sum(sizes)
    if reached is None:
        reached = (True,) * n
    values = tuple(lo if ok and lo == hi else None
                   for (lo, hi), ok in zip(pairs, reached, strict=True))
    known = [v for v in values if v is not None]
    totals = [sum(lo for lo, _ in pairs), sum(hi for _, hi in pairs)]
    result = {'planned': n, 'reached': sum(reached), 'complete': len(known),
              'complete_total': sum(known), 'total_bounds': totals}
    if scale != 1:
        result['cells_per_world'] = scale
    if len(known) < 15:
        return result
    result.update(mean=sum(known) / (len(known) * scale), bounds=[t / (n * scale) for t in totals])
    if result['reached'] < n:
        result['reached_bounds'] = [sum(pair[k] for pair, ok in zip(pairs, reached) if ok)
                                    / (result['reached'] * scale) for k in (0, 1)]
    if draws:
        usable, ci = _interval(values, sizes, draws)
        result['usable_draws'] = usable
        if ci is not None:
            result.update(ci95=[v / scale for v in ci], degenerate=ci[0] == ci[1])
    return result
