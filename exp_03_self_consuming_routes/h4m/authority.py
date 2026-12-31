"""Single-operator H4-M receipts. Local signatures provide integrity, not independent witnessing."""

from hashlib import sha256
from time import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..confirmatory import custody
from . import FORMAT, instrument
from .journal import CAPS, CONTROL_CAP

KEYS = ('controls', 'study', 'analysis')
IMAGE_TARGET = 'b5fc310996e44760c72ae2b63d60888415f80ac8771be26dd646ab28b3be17eb'
METADATA_TARGET = 'b7ea570530734315120ee2778eeafa7150e9f68e0da73cdde40edb2f5a5ce58e'
PURPOSES = {
    'freeze': 'Local custody only. No inference, election, transfer or opening.',
    'controls': 'Authorize 72 synthetic controls only, including free-tier Helium. No top-ups or real rows.',
    'image-tokens': 'H4-M v0.5 amendment 1: allow optional OpenRouter usage.completion_tokens_details.image_tokens '
                    'only as integer zero. Reuse the staged response and require original generation proof. '
                    'No new inference authority, replacement, change of scoring, schedule, budget or expiry.',
    'router-metadata': 'H4-M v0.5 amendment 2: require stream=false and one complete client chat response. '
                       'Keep the router streamed boolean and nonnative token counts as diagnostics. '
                       'Require native counts to match chat usage and all charges, and explicit zero reasoning. '
                       'Reuse staged proof. No new attempts, scoring changes, extra spend or extension.',
    'late-controls': 'H4-M v0.5 amendment 3: from the fourth Flash control, allow same-ID generation GETs '
                     'at earliest +30 and +120 seconds from the first intent, each only after a staged 404. '
                     'Six GETs maximum per affected control; no change to study lookups, inference attempts, '
                     'required proof, scoring, budget or expiry.',
    'election': 'No competing human or model coding. Irreversibly abandon prospective human H4 for this cohort. '
                'Supersede the synthetic-label and disclosure restrictions for H4-M only. Transfer the committed '
                'masked summaries to Anthropic, Google (including free-tier use for product improvement and '
                'human review), and OpenRouter to Alibaba within remaining caps. No top-ups, linkage or opening.',
    'open': 'Open only the reconciled H4-M panel and linked diagnostics locally. Not human H4 or release.',
    'review': 'Reconstruct the private mandatory transcript review packet only. No recoding or release.',
}


def fingerprint(raw):
    return sha256(raw).hexdigest()


def commitment(value):
    return fingerprint(custody.document(value))


def current(plan):
    if not plan['valid_from'] <= int(time()) < plan['valid_until']:
        raise ValueError('outside H4-M collection window')


def candidate(operator, key_sha256, study, start):
    """Reconstruct all fixed terms from this installation, not a user-supplied policy file."""
    instrument.verify_parent()
    profile = instrument.provenance()
    prices = profile['plan']
    if (type(start) is not int or start <= 0 or set(key_sha256) != set(KEYS)
            or len(set(key_sha256.values())) != len(KEYS) or study['rows'] != instrument.study_size()
            or any(used > cap for used, cap in zip(prices['all_slots_reserved_nano'], CAPS, strict=True))
            or prices['controls_reserved_nano'] > CONTROL_CAP):
        raise ValueError('invalid H4-M freeze')
    return {'format': FORMAT, 'profile': profile, 'study': study, 'operator': operator,
            'key_sha256': key_sha256, 'valid_from': start, 'valid_until': start + 7 * 86400,
            'authorized_nano': 0, 'custody': 'single-operator, local checkpoints'}


def gate(log, plan, purpose, spent, *, operator=None, access=None):
    """Replay a signed decision or sign only at the tail, for the explicitly selected action."""
    previous = log.head
    earliest = max(plan['valid_from'], log.last_second)
    seen = log.next is not None
    if seen:
        record = log.take('approval/' + purpose)
        issued = record['document']['issued']
        if purpose == 'controls':
            access = record['document']['access']
    else:
        if operator is None:
            raise ValueError('required prior decision is missing')
        current(plan)
        issued = int(time())
    if (type(issued) is not int or not earliest <= issued < plan['valid_until'] or issued > int(time())
            or seen and not issued <= log.last_second <= int(time())):
        raise ValueError('stale H4-M decision')
    doc = {'purpose': FORMAT + '/' + purpose, 'decision': PURPOSES[purpose], 'signer': plan['operator'],
           'issued': issued, 'candidate': log.candidate, 'previous': previous, 'parent': instrument.PARENT,
           'remaining_nano': [cap - used for cap, used in zip(CAPS, spent, strict=True)],
           'controls_cap_nano': CONTROL_CAP, 'overall_cap_nano': sum(CAPS)}
    if purpose == 'controls':
        if access is None:
            raise ValueError('unbound collection credentials')
        doc['access'] = access
    if purpose == 'image-tokens':
        doc['amended_candidate'] = IMAGE_TARGET
    elif purpose == 'router-metadata':
        doc['amended_candidate'] = METADATA_TARGET
    elif purpose == 'late-controls':
        doc['amended_candidate'] = commitment(plan)
    signature = bytes.fromhex(record['signature']) if seen else operator.sign(custody.document(doc))
    custody.verify(plan['operator'], doc, signature)
    receipt = {'document': doc, 'signature': signature.hex()}
    if seen:
        if custody.document(record) != custody.document(receipt):
            raise ValueError('changed approval receipt')
    else:
        log.append('approval/' + purpose, receipt)
    return access


def cipher(plan, stage, key):
    if len(key) != 32 or fingerprint(key) != plan['key_sha256'][stage]:
        raise ValueError('wrong H4-M stage key')
    return AESGCM(key)
