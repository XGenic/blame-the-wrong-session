"""Sealed single-flight collection. Rebuild every charge and decision from original bytes."""

from collections import Counter
import secrets
from time import sleep, time_ns

from ..confirmatory.contract import encode
from . import adapters, instrument, panel, transport
from .journal import HELIUM_PER_MINUTE, INPUT_ALLOWANCE, digest

LOOKUP_OFFSETS = (0, 2, 5, 10)
_LATE_OFFSETS = (30, 120)
_NS = 1_000_000_000
_HELIUM_GAP = (60 * _NS + HELIUM_PER_MINUTE - 1) // HELIUM_PER_MINUTE


class Accounting:
    def __init__(self, budget, workspace_sha256):
        self.budget = budget
        self.workspace_sha256 = workspace_sha256
        self.attempts = set()
        self.identities = set()
        self.last_helium_ns = None
        self.first_receipt_gate = None
        self.control_extension = None

    def unique(self, j, kind, identifier):
        key = (j, kind, transport._identifier(identifier))
        if key in self.identities:
            raise ValueError('duplicate request or upstream identity')
        self.identities.add(key)


def _staged(log, tag, cipher, fetch, check):
    if log.next is not None:
        status, request_id, body = log.take(tag, cipher)
        raw = bytes.fromhex(body)
    elif fetch is not None:
        check()
        status, request_id, raw = fetch()
        log.append(tag, [status, request_id, raw.hex()], cipher)
    else:
        raise ValueError('outstanding attempt: no resubmission')
    # Direct strips error bodies and headers. Only this staged GET result
    # authorizes another lookup; a 404 on the inference itself is terminal.
    if tag == 'generation' and type(status) is int and status == 404 and request_id is None and not raw:
        return None
    if type(status) is not int or status != 200 or not raw:
        raise ValueError('unreconciled delivery: hold retained')
    return request_id, raw


def _generation(log, cipher, rid, sender, check, *, late_controls=None):
    first_ns = 0
    offsets = LOOKUP_OFFSETS if late_controls is None else LOOKUP_OFFSETS + _LATE_OFFSETS
    for offset in offsets:
        if offset == _LATE_OFFSETS[0]:
            # Reachable only after four witnessed same-ID 404s. The decision
            # is part of the chain, before the fifth lookup intent.
            late_controls()
        due = first_ns + offset * _NS
        new = log.next is None
        if new:
            if sender is None:
                raise ValueError('missing generation proof')
            if offset:
                now = time_ns()
                if now < log.last_ns:
                    raise ValueError('clock rollback')
                if now < due:
                    check()
                    sleep((due - now) / _NS)
            check()
        # Witness the intent before dispatch. An existing intent without a
        # staged result is ambiguous, never permission to issue the GET again.
        _commit(log, 'lookup', [rid, offset], cipher, new)
        if log.last_ns < due:
            raise ValueError('premature generation lookup')
        if offset == 0:
            first_ns = log.last_ns
        fetch = (lambda: sender.receipt(rid)) if new else None
        staged = _staged(log, 'generation', cipher, fetch, check)
        if staged is not None:
            return staged[1]
    raise ValueError('generation lookup schedule exhausted: hold retained')


def _slot(log, cipher, accounting, slot, wire, sender, check):
    phase, j, _ = slot
    hold = accounting.budget.reserve(slot, j, controls=phase == 'controls')
    request = [list(slot), wire.hex(), hold]
    new = log.next is None
    if new:
        if sender is None:
            raise ValueError('missing reserved slot')
        if j == 1 and accounting.last_helium_ns is not None:
            # Use the staged response time, not the earlier reservation. Replay
            # rebuilds this across restarts and the controls/study boundary.
            now = time_ns()
            if now < log.last_ns:
                raise ValueError('clock rollback')
            due = accounting.last_helium_ns + _HELIUM_GAP
            if now < due:
                check()
                sleep((due - now) / _NS)
                if time_ns() < due:
                    raise ValueError('premature Helium request')
        check()
        attempt = secrets.token_hex(16)
        log.append('reserve', [attempt, request], cipher)
    else:
        attempt, recorded = log.take('reserve', cipher)
        if recorded != request:
            raise ValueError('changed scheduled request or reservation')
    if not attempt or attempt in accounting.attempts:
        raise ValueError('duplicate attempt')
    accounting.attempts.add(attempt)
    # A persisted reservation without a persisted response is never dispatched again.
    request_id, raw = _staged(log, 'response', cipher, (lambda: sender.post(j, wire)) if new else None, check)
    if j == 1:
        accounting.last_helium_ns = log.last_ns
    reply = transport.decode(raw)
    vote, reason, inputs, outputs, rid = adapters.parse(j, reply)
    if inputs > INPUT_ALLOWANCE:
        raise ValueError('input liability exceeds envelope')
    # Google identifies its request by responseId; check HTTP IDs as well when supplied.
    if j == 0 or request_id is not None:
        accounting.unique(j, 'http', request_id)
    if j == 2:
        if (j, rid) in accounting.budget.responses:
            raise ValueError('duplicate generation id')
        if accounting.first_receipt_gate is not None:
            accounting.first_receipt_gate('image-tokens')
        proof = _generation(log, cipher, rid, sender, check,
                            late_controls=accounting.control_extension if phase == 'controls' else None)
        if accounting.first_receipt_gate is not None:
            accounting.first_receipt_gate('router-metadata')
            accounting.first_receipt_gate = None
        router_id, upstream_id = transport.router_proof(proof, reply, inputs, outputs, rid, accounting.workspace_sha256)
        accounting.unique(j, 'router', router_id)
        accounting.unique(j, 'upstream', upstream_id)
        if log.next not in (None, 'settle'):
            raise ValueError('unexpected evidence after generation proof')
    cost = accounting.budget.settle(slot, j, inputs, outputs, rid)
    settlement = [attempt, rid, inputs, outputs, cost, vote, reason]
    if log.next is not None:
        if log.take('settle', cipher) != settlement:
            raise ValueError('altered usage, charge or decision')
    elif sender is not None:
        log.append('settle', settlement, cipher)
    else:
        raise ValueError('unsettled evidence')
    return vote, reason


def collect(log, phase, rows, cipher, accounting, *, sender=None, check=None):
    """With no sender this is strict read-only replay, including the previously sealed lock."""
    if phase not in ('controls', 'study') or (sender is not None and check is None):
        raise ValueError('invalid collection stage')
    # Materialize and validate every envelope before dispatch, not just the first row.
    plan = instrument._roster(rows)
    deposits = [{} for _ in panel.MODELS]
    for (j, key), _, _, body in instrument._requests(rows):
        deposits[j][key] = _slot(log, cipher, accounting, (phase, j, key), encode(body), sender, check)
    size = 3 * (len(rows) + (len(panel.controls()) if phase == 'study' else 0))
    budget = accounting.budget
    budget.reconcile(size)
    if len(accounting.attempts) != size or any(len(d) != len(rows) for d in deposits):
        raise ValueError('unreconciled judge ledgers')
    seals = [digest(sorted(d.items())) for d in deposits]
    for j, seal in enumerate(seals):
        _commit(log, phase + '/panel', [j, seal], cipher, sender is not None)
    votes = {k: tuple(d[k][0] for d in deposits) for k in sorted(deposits[0])}
    result = {'panels': seals, 'requests': plan, 'spent_nano': list(budget.spent), 'held_nano': 0,
              'settled': size, 'peak_nano': budget.peak,
              'invalid': [dict(Counter(r for _, r in d.values() if r)) for d in deposits],
              'positions': panel.positions(rows, votes)}
    if phase == 'controls':
        result['qualification'] = panel.qualify(votes)
    else:
        result['agreement'] = panel.agreement(votes)
        result['decisions'] = digest([(k, panel.resolve(triad)) for k, triad in votes.items()])
    _commit(log, phase + '/lock', result, cipher, sender is not None)
    return result, votes


def _commit(log, tag, value, cipher, writable):
    if log.next is not None:
        if encode(log.take(tag, cipher)) != encode(value):
            raise ValueError('changed custody seal')
    elif writable:
        log.append(tag, value, cipher)
    else:
        raise ValueError('missing custody seal')
