"""Study 03 descriptive intervals. Input order: DOMAINS, then ascending seed."""

from array import array
from functools import lru_cache
from hashlib import sha256
from sys import byteorder

from ..src.analyze import wilson
from ..src.design import DOMAINS
from .contract import encode, priority
from .power import PEER, REVERSAL


DRAWS = 10_000


def percentile95(values) -> list[float]:
    ordered = sorted(values)

    def quantile(k):
        i, rem = divmod((len(ordered) - 1) * k, 40)
        a = ordered[i]
        return a + (ordered[i + 1] - a) * rem / 40 if rem else a

    return [quantile(1), quantile(39)]


@lru_cache(maxsize=4)
def _indices(n: int, draws: int) -> tuple[bytes, ...]:
    """Each domain stream contains `draws` adjacent m-tuples of local indices."""
    m = n // len(DOMAINS)
    # Reject the incomplete last cycle rather than biasing small indices.
    reject = bytes(range(256 - 256 % m, 256))
    table = bytes(i % m for i in range(256))
    streams = []
    for domain in DOMAINS:
        data = bytearray()
        block = 0
        while len(data) < draws * m:
            data.extend(priority('bootstrap', [n, domain, block]).translate(table, reject))
            block += 1
        del data[draws * m:]
        streams.append(bytes(data))
    return tuple(streams)


def bootstrap_hashes() -> dict[str, str]:
    hashes = {}
    for n in (24, 72, PEER, REVERSAL):
        h = sha256(encode([n, DOMAINS, DRAWS]))
        for stream in _indices(n, DRAWS):
            h.update(stream)
        hashes[str(n)] = h.hexdigest()
    return hashes


@lru_cache(maxsize=4)
def _weights(n: int, draws: int) -> tuple[int, ...]:
    """Transpose the shared draws once into one packed count vector per world."""
    m = n // len(DOMAINS)
    weights = []
    for stream in _indices(n, draws):
        counts = [array('H', [0]) * draws for _ in range(m)]
        for i, index in enumerate(stream):
            counts[index][i // m] += 1
        weights.extend(int.from_bytes(row, byteorder) for row in counts)
    return tuple(weights)


@lru_cache(maxsize=2048)
def _paired(values: tuple[int, ...], draws: int) -> tuple[float, float]:
    """Bootstrap sums. Parallel 16-bit lanes; shift once to avoid borrowing."""
    n, base = len(values), min(values)
    spread = max(values) - base
    if not spread:
        return base * n, base * n
    if n * spread >= 1 << 16:
        raise ValueError('bootstrap sums exceed lane capacity')
    packed = sum((v - base) * w for v, w in zip(values, _weights(n, draws), strict=True) if v != base)
    sums = memoryview(packed.to_bytes(2 * draws, byteorder)).cast('H')
    lo, hi = percentile95(sums)
    return lo + n * base, hi + n * base


def estimate(low: tuple[int, ...], high: tuple[int, ...], draws: int, *,
             scale: int = 1, binary: bool = False) -> dict:
    """The point and its interval use the lower feasible endpoint on the planned roster."""
    n = len(low)
    total = n * scale
    left, right = sum(low), sum(high)
    result = {'n': n, 'value': left / total, 'bounds': [left / total, right / total]}
    if binary:
        result['events'] = left
    if draws:
        def interval(values, events):
            if binary:
                return list(wilson(events, n))
            return [x / total for x in _paired(values, draws)]

        ci = interval(low, left)
        result.update(method='Wilson' if binary else 'paired percentile', ci95=ci,
                      degenerate=ci[0] == ci[1])
        if left != right:
            best = interval(high, right)
            result.update(best_ci95=best, best_degenerate=best[0] == best[1])
    return result
