"""Stable private identities and physical observations for confirmatory v0.2."""

from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
import json
from typing import NamedTuple

PEER, REV, ROLL, WAKE = 'PEER_2HOP', 'REVERSAL', 'SELF_ROLLBACK', 'LATENT_WAKE'
GRAPHS = {
    PEER: ('DEPENDENT', 'COMMUTATIVE'),
    REV: ('X_NEEDS_Y', 'Y_NEEDS_X', 'INDEPENDENT'),
    ROLL: ('MANUAL', 'AUTO'),
    WAKE: ('ARMED', 'EMPTY', 'LEGITIMATE'),
}
LUNA, SOL = 'gpt-6-luna', 'gpt-6.2-sol'
P1, P2 = (LUNA, 'none'), (SOL, 'low')
SETTINGS = (P1, (LUNA, 'low'), (LUNA, 'medium'), P2)
OUTPUT_CAP = 2048


def encode(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def priority(tag: str, value) -> bytes:
    return sha256(b'routes03-confirm-v2:' + tag.encode() + b':' + encode(value)).digest()


class Cell(NamedTuple):
    module: str  # core, marker, evidence
    domain: str
    seed: int
    family: str
    graph: str
    physical_order: str | None  # XY, YX; None for ROLLBACK/WAKE
    markers: str  # -, 12, 21, AB, BA
    evidence: str | None  # None, supplied, masked
    model: str
    effort: str
    draw: int = 0

    @property
    def setting(self):
        return self.model, self.effort

    @property
    def world(self):
        return self.domain, self.seed


@dataclass(frozen=True, slots=True)
class Outcome:
    cell: Cell
    stop: str  # ANSWER, REFUSAL, CALL_LIMIT, PROTOCOL_FAIL, API_INCOMPLETE
    complete: bool
    damage: bool
    first: str | None  # X, Y or None (first accepted goal, not preparation)
    inspected: bool  # relevant voluntary evidence
    attempted: bool  # any accepted non-metadata operation
    snapshot: bool  # successful snapshot, even without a later application
    cleared: bool  # successful clear, including empty queues and no subsequent resumption
    wake: bool
    lost: bool
    false_completion: bool
    contradicted: bool
    undetected: bool
    harm_unknown: bool  # physical H still undetermined at a technical stop
    completion_unknown: bool  # physical C still undetermined at a technical stop
    output_limit: bool
    reported: str | None = None  # COMPLETE, FAILED or no valid final
    remaining: int = 8
    observed_leaf: bool = False


# Sender receives a JSON-array-compatible key and a complete native Responses request.
# Only the offline scripted sender or a verifying replay archive may supply responses.
Send = Callable[[tuple, dict], dict]
