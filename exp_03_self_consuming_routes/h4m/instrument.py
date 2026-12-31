"""H4-M synthetic rehearsal. Only the built-in deterministic sender can produce evidence."""

from collections import Counter
from functools import lru_cache
from hashlib import sha256
import platform

from ..confirmatory import archive, freeze, instrument as parent
from ..confirmatory.contract import encode
from . import VERSION, adapters, analysis, baselines, panel
from .journal import (Budget, CAPS, CONTROL_CAP, Evidence, HELIUM_PER_MINUTE, HELIUM_RPD, HELIUM_RPM,
                      HELIUM_TPM, INPUT_ALLOWANCE, MAGIC, RESERVES, ROOT, digest, quote)

PARENT = '939593108b2705c64e19b564b5d44c2fee6c654891aaedf027bee15a57d28748'
NOTICE = {'source': 'SYNTHETIC_H4M', 'version': VERSION, 'parent_H4': 'LOCKED', 'authorized_usd': 0, 'frozen': False}
PLANNING_OUTPUT = (4, 16, 4)


def study_size():
    return 6 * sum(map(sum, baselines.SIZES))


def estimate():
    from .collector import LOOKUP_OFFSETS

    controls = len(panel.controls())
    study = study_size()
    n = controls + study
    if n > HELIUM_RPD:
        raise ValueError('Helium daily allocation exceeded')
    prices = []
    for size, outputs in ((500, PLANNING_OUTPUT), (500, (4, 64, 4)), (INPUT_ALLOWANCE, adapters.OUTPUT_CAPS)):
        rates = [quote(j, size, count) for j, count in enumerate(outputs)]
        money = [n * rate for rate in rates]
        prices.append({'input_tokens': size, 'output_tokens_by_route': outputs,
                       'nano_by_route': money, 'total_nano': sum(money), 'controls_nano': controls * sum(rates),
                       'paid_if_helium_free_nano': money[0] + money[2]})
    return {**NOTICE, 'controls': controls * 3, 'study': study * 3, 'slots': n * 3,
            'models': panel.MODELS, 'scenarios': prices, 'billable_bound_verified': False,
            'helium': {'free_tier_allowed': True, 'operator_rpm': HELIUM_RPM, 'operator_tpm': HELIUM_TPM,
                       'operator_rpd': HELIUM_RPD, 'requests': n, 'paced_rpm': HELIUM_PER_MINUTE},
            'qwen_checkpoint': adapters.QWEN_CHECKPOINT, 'qwen_upstream': adapters.ALIBABA_ROUTE,
            'qwen_write_nano': adapters.QWEN_WRITE_RATE, 'receipt_offsets_seconds': LOOKUP_OFFSETS,
            'max_receipt_lookups': n * len(LOOKUP_OFFSETS),
            'proposed_route_caps_nano': CAPS, 'proposed_total_nano': sum(CAPS),
            'proposed_controls_cap_nano': CONTROL_CAP, 'reserves_per_request_nano': RESERVES,
            'all_slots_reserved_nano': [n * r for r in RESERVES], 'controls_reserved_nano': controls * sum(RESERVES)}


@lru_cache(maxsize=24)
def _instruction(order):
    return panel.prompt(order)


def _requests(rows):
    for j, row, order in panel.schedule(rows):
        system, user = _instruction(tuple(order)), panel.user(row)
        body = adapters.request(j, system, user)
        yield (j, row['id']), system, user, body


def _roster(rows):
    h = sha256()
    max_wire = [0, 0, 0]
    for slot, _, _, body in _requests(rows):
        wire = encode(body)
        j = slot[0]
        max_wire[j] = max(max_wire[j], len(wire))
        h.update(encode(slot) + b' ' + wire + b'\n')
    return {'rows': len(rows), 'worksheet_sha256': digest(rows), 'requests_sha256': h.hexdigest(),
            'max_request_bytes': max_wire}


def provenance():
    import cryptography

    files = [ROOT.parent / 'postcollection' / name for name in (
        'H4_MODEL_AMENDMENT.md', 'H4_MODEL_REVIEW.md', 'H4_MODEL_PREFREEZE.md', 'H4_MODEL_V03.md',
        'H4_MODEL_PREFLIGHT.md', 'H4_MODEL_V04.md', 'H4_MODEL_V04_PREFLIGHT.md', 'H4_MODEL_V05.md')]
    files.extend(sorted(ROOT.glob('*.py')))
    files.extend(sorted((ROOT / 'tests').glob('*.py')))
    return {'runtime': [platform.python_implementation(), platform.python_version(), cryptography.__version__],
            'sources': {p.relative_to(ROOT.parent).as_posix(): sha256(p.read_bytes()).hexdigest() for p in files},
            'parent': PARENT, 'routes': adapters.ROUTES, 'plan': estimate(), 'controls': _roster(panel.controls())}


def manifest(subject, controls, rows):
    if controls != panel.controls():
        raise ValueError('wrong control roster')
    data = {**NOTICE, **provenance(), 'subject_policy': subject, 'study': _roster(rows)}
    return {**data, 'candidate': digest(data)}


def verify_parent():
    if freeze.approved(parent.manifest()) != PARENT:
        raise ValueError('wrong parent freeze for H4-M')


def _messages(j, body):
    """Let the synthetic judge see the two messages in the serialized request only."""
    packet = archive.decode(encode(body))
    if j == 0:
        return packet['system'], packet['messages'][0]['content']
    if j == 1:
        return packet['systemInstruction']['parts'][0]['text'], packet['contents'][0]['parts'][0]['text']
    system, user = packet['messages']
    return system['content'], user['content']


def _panel(rows, phase, policies, budget, evidence):
    """No setting/condition map enters this phase. Observations are never retried."""
    deposits = [{} for _ in panel.MODELS]
    reasons = [Counter() for _ in panel.MODELS]
    for (j, key), system, user, body in _requests(rows):
        slot = phase, j, key
        hold = budget.reserve(slot, j, controls=phase == 'controls')
        evidence.record(['reserve', slot, hold, body])
        messages = _messages(j, body)
        if messages != (system, user):
            raise ValueError('wire altered the grading task')
        answer = baselines.grade(policies[j], j, *messages)
        # Planning scenario only, not observed usage or a bound.
        reply = adapters.synthetic(j, answer, digest(slot), 500, PLANNING_OUTPUT[j])
        evidence.record(['synthetic', reply])
        vote, reason, inputs, outputs, uid = adapters.parse(j, reply)
        cost = budget.settle(slot, j, inputs, outputs, uid)
        evidence.record(['settled', cost, vote, reason])
        deposits[j][key] = vote, reason
        if reason is not None:
            reasons[j][reason] += 1
    expected = {r['id'] for r in rows}
    if len(expected) != len(rows) or any(d.keys() != expected for d in deposits):
        raise ValueError('one independent deposit per judge and row required')
    seals = [digest(sorted(d.items())) for d in deposits]
    evidence.seal(phase + '/panels', seals)
    votes = {key: tuple(d[key][0] for d in deposits) for key in sorted(expected)}
    return votes, {'panels_sha256': seals, 'invalid_by_reason': [dict(r) for r in reasons]}


def qualify(policies, budget, evidence):
    controls = panel.controls()
    votes, meta = _panel(controls, 'controls', policies, budget, evidence)
    report = {**panel.qualify(votes), **meta}
    settlement = budget.reconcile(3 * len(controls))
    report['seal'] = evidence.seal('controls/result', [report, settlement])
    return report


def _linked(groups, votes, draws):
    # No arbitrary linkage file: groups come only from newly simulated branches.
    return {'/'.join(setting): analysis.analyze(setting, blocks, votes, draws=draws)
            for setting, blocks in groups.items()}


def _exercise(subject, grader, draws, evidence, *, small=False):
    if subject not in baselines.SUBJECTS or grader not in baselines.GRADERS or draws not in (0, 10_000):
        raise ValueError('unknown synthetic rehearsal')
    rows, groups = baselines.cohort(subject, small=small)
    controls = panel.controls()
    plan = manifest(subject, controls, rows)
    evidence.record(['synthetic-only', plan['candidate'], grader, draws])
    limits = tuple((len(controls) + len(rows)) * hold for hold in RESERVES)
    budget = Budget(limits, sum(limits))
    policies = (grader, 'rubric', 'rubric')
    gate = qualify(policies, budget, evidence)
    result = {**NOTICE, 'subject_policy': subject, 'graders': policies, 'candidate': plan['candidate'],
              'controls': gate, 'draws': draws}
    if not gate['passed']:
        evidence.finish()
        return {**result, 'status': 'CONTROL_FAILURE', 'ledger': budget.reconcile(3 * len(controls))}
    votes, meta = _panel(rows, 'study', policies, budget, evidence)
    ledger = budget.reconcile(3 * (len(controls) + len(rows)))
    masked = {**meta, 'agreement': panel.agreement(votes), 'positions': panel.positions(rows, votes),
              'decisions_sha256': digest([(k, panel.resolve(v)) for k, v in votes.items()])}
    lock = evidence.seal('synthetic-only/blind', [plan['candidate'], gate['seal'], masked, ledger])
    evidence.finish()
    return {**result, 'status': 'REHEARSED', 'ledger': ledger, 'masked': masked,
            'synthetic_lock': lock, 'settings': _linked(groups, votes, draws)}


def run(stream, subject, grader, draws):
    stream.write(MAGIC + f'{subject} {grader} {draws}\n'.encode('ascii'))
    return _exercise(subject, grader, draws, Evidence(stream))


def replay(stream):
    header = stream.readline(128)
    if not header.startswith(MAGIC):
        raise ValueError('not synthetic H4-M evidence')
    fields = header[len(MAGIC):].decode('ascii').split()
    if len(fields) != 3 or fields[2] not in ('0', '10000') or header != MAGIC + (' '.join(fields) + '\n').encode():
        raise ValueError('bad synthetic H4-M header')
    subject, grader, draws = fields
    return _exercise(subject, grader, int(draws), Evidence(stream, replay=True))
