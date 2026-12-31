"""Gross nano-USD accounting shared by rehearsal and sealed collection."""

from hashlib import sha256
from pathlib import Path

from ..confirmatory.contract import encode
from .adapters import COSTS, OUTPUT_CAPS, QWEN_WRITE_RATE

ROOT = Path(__file__).resolve().parent
MAGIC = b'routes03/h4m/synthetic-v5 '
# Local gross reservation, not a provider-enforced billing guarantee.
INPUT_ALLOWANCE = 2048
NANO = 1_000_000_000
CAPS = (NANO, 9 * NANO, NANO)
CONTROL_CAP = NANO // 2

# Operator-reported project quotas. Reserve even output tokens against TPM.
HELIUM_RPM = 1_000
HELIUM_TPM = 2_000_000
HELIUM_RPD = 10_000
HELIUM_PER_MINUTE = min(HELIUM_RPM, HELIUM_TPM // (INPUT_ALLOWANCE + OUTPUT_CAPS[1]))


def quote(judge, inputs, outputs):
    a, b = COSTS[judge]
    return inputs * a + outputs * b


# Reserve Qwen's higher published cache-write rate even though this route
# disallows cache use. A reported cache operation is a stop, not a discount.
RESERVES = tuple((QWEN_WRITE_RATE if j == 2 else price_in) * INPUT_ALLOWANCE + price_out * cap
                 for j, ((price_in, price_out), cap) in enumerate(zip(COSTS, OUTPUT_CAPS, strict=True)))


def digest(data):
    return sha256(encode(data)).hexdigest()


def check_path(path):
    """No rehearsal command should read from or create files in the protected tree."""
    if path.resolve().is_relative_to(ROOT.parent / 'live'):
        raise ValueError('retained study data are not an H4-M rehearsal path')


class Evidence:
    """Replay accepts only the exact locally reproducible fixture, never arbitrary votes.

    Byte-check the scheduled requests and scripted replies, not just a user-supplied
    checksum. A partial or edited stream cannot reach the synthetic join. This file
    contains artificial data only; it is not a signed or resumable live archive.
    """

    def __init__(self, stream=None, *, replay=False):
        self.stream = stream
        self.replay = replay
        self.chain = sha256()

    def record(self, event):
        line = encode(event) + b'\n'
        if self.replay:
            if self.stream.readline(len(line) + 1) != line:
                raise ValueError('incomplete, stale or changed synthetic evidence')
        elif self.stream is not None:
            self.stream.write(line)
        self.chain.update(line)

    def seal(self, stage, data):
        self.record([stage, self.chain.hexdigest(), data])
        return self.chain.hexdigest()

    def finish(self):
        if self.replay and self.stream.read(1):
            raise ValueError('unconsumed evidence after synthetic lock')
        if self.stream is not None and not self.replay:
            self.stream.flush()


class Budget:
    """Single in-flight request. Unknown outcomes keep the reservation open."""

    def __init__(self, caps, total, *, controls_cap=CONTROL_CAP):
        if len(caps) != 3 or any(type(n) is not int or n < 0 for n in (*caps, total)) or sum(caps) > total:
            raise ValueError('invalid budget allocation')
        if type(controls_cap) is not int or controls_cap < 0:
            raise ValueError('invalid controls cap')
        self.caps, self.total, self.controls_cap = caps, total, controls_cap
        self.spent = [0, 0, 0]
        self.slots = set()
        self.responses = set()
        self.pending = None
        self.peak = 0

    def reserve(self, slot, j, *, controls=False):
        if self.pending is not None or slot in self.slots:
            raise ValueError('duplicate or outstanding request')
        hold = RESERVES[j]
        exposure = sum(self.spent) + hold
        if (exposure > self.total or self.spent[j] + hold > self.caps[j]
                or (controls and exposure > self.controls_cap)):
            raise ValueError('cap exceeded')
        self.peak = max(self.peak, exposure)
        self.slots.add(slot)
        self.pending = slot, j
        return hold

    def settle(self, slot, j, inputs, outputs, response_id):
        if self.pending != (slot, j) or not response_id or (j, response_id) in self.responses:
            raise ValueError('unmatched or duplicate response')
        if (type(inputs) is not int or type(outputs) is not int or not 0 < inputs <= INPUT_ALLOWANCE
                or not 0 <= outputs <= OUTPUT_CAPS[j]):
            raise ValueError('usage exceeds reservation envelope')
        charge = quote(j, inputs, outputs)
        self.spent[j] += charge
        self.responses.add((j, response_id))
        self.pending = None
        return charge

    def reconcile(self, count):
        if self.pending is not None or len(self.slots) != count or len(self.responses) != count:
            raise ValueError('cannot seal with missing slots or unsettled requests')
        return {'settled': count, 'held_nano': 0, 'simulated_nano': list(self.spent),
                'peak_exposure_nano': self.peak, 'simulated_caps_nano': self.caps, 'paid_nano': 0}
