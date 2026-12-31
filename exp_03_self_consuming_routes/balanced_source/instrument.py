"""Deterministic study driver shared by scripted and paid collection and read-only replay."""

from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

from ..confirmatory.contract import encode
from ..followup.contract import TechnicalFailure
from . import analysis, archive, design, native, runner
from .baselines import Scripted
from .contract import ARMS, COMPAT, CUES, FIXTURES, MODELS, NS, Cell, Incident, Key


PROTOCOL = Path(__file__).resolve().parents[1] / 'BALANCED_SOURCE_PROTOCOL.md'


def manifest(roster=None):
    """Ordered maximum roster. A departure suppresses its own unsent rows, never a replacement."""
    digest, counts = sha256(), Counter()
    for key in design.planned_keys():
        row = {'key': key}
        if key.turn == 1:
            worlds = design.graphs(*key.cell.world)
            body = native.initial(key.cell.model, design.specification(worlds[0]))
            row.update(layout=design.layout(*key.cell.world), resources=sorted(r.id for r in worlds[0].resources),
                       initial_sha256=sha256(encode(body)).hexdigest())
        line = encode(row) + b'\n'
        digest.update(line)
        counts[key.phase] += 1
        if roster is not None:
            roster.write(line)
    fingerprint = digest.hexdigest()
    protocol = PROTOCOL.read_text(encoding='utf-8').splitlines()
    frozen = (protocol[2].startswith('**Frozen ') and f'`{NS}`' in protocol[2]
              and f'Ordered roster SHA-256: `{fingerprint}`' in protocol)
    return {'namespace': NS, 'frozen': frozen, 'settings': MODELS, 'requests': dict(counts),
            'maximum_attempts': counts.total(), 'roster_sha256': fingerprint}


def _base_event(cell, base):
    return {'cell': cell, 'status': base.status, 'layout': design.layout(*cell.world),
            'changes': base.changes, 'calls': base.prefix.ids if base.prefix else None,
            'failures': base.prefix.failures if base.prefix else None}


def _assignment(key, prefix, reply):
    action, result = reply
    return {'key': key, 'failed_call': prefix.ids[-1], 'action': action, 'result': result}


def compatibility(send):
    """Exercise excluded histories, not answer quality. A metered invalid choice is observable."""
    rows = []
    for model in MODELS:
        cell = Cell(model, *COMPAT)
        fixture = runner.run_base(cell, send)
        rows.append(_base_event(cell, fixture))
        if not fixture.prefix:
            raise ValueError(f'{model}: untested continuation, compatibility prefix {fixture.status}')
        for arm, cue in FIXTURES:
            key = Key(cell, arm, cue, 3)
            reply = runner.fork(key, fixture.prefix, send)
            if reply[0] == 'technical_failure':
                raise ValueError(f'{model}: incomplete compatibility exchange')
            rows.append(_assignment(key, fixture.prefix, reply))
    return rows


def collect(send, *, events=None, dispatch=None, verify_compat=None, progress=None):
    digest = sha256()

    def emit(row):
        line = encode(row) + b'\n'
        digest.update(line)
        if events is not None:
            events.write(line)

    def ordered(fn, items):
        if dispatch is not None:
            return dispatch(fn, items)
        return (fn(item, send) for item in items)

    fixtures = compatibility(send)
    if verify_compat:
        verify_compat(fixtures)
    for row in fixtures:
        emit(row)

    prefixes, cases = {}, {}
    roster = design.schedule()
    if progress:
        progress(f'Compatibility complete. Running {len(roster)} base episodes.')
    for index, (cell, base) in enumerate(zip(roster, ordered(runner.run_base, roster), strict=True), 1):
        emit(_base_event(cell, base))
        cases[cell] = Incident(cell, design.layout(*cell.world), base.status, {})
        if base.prefix:
            prefixes[cell] = base.prefix
        if progress and index % 48 == 0:
            progress(f'Base episodes: {index}/{len(roster)}')

    def branch(key, submit):
        return runner.fork(key, prefixes[key.cell], submit)

    forks = design.forks(prefixes)
    if progress:
        progress(f'{len(prefixes)} reached prefixes. Running {len(forks)} decisions.')
    for index, (key, reply) in enumerate(zip(forks, ordered(branch, forks), strict=True), 1):
        emit(_assignment(key, prefixes[key.cell], reply))
        cases[key.cell].decisions[key.arm, key.cue] = reply[0]
        if progress and index % 200 == 0:
            progress(f'Decisions: {index}/{len(forks)}')
    return list(cases.values()), digest.hexdigest()


def record(path, policy, cap_nano, *, resume=False):
    script = Scripted(policy)
    with archive.record(path, policy, cap_nano, resume=resume) as ar:
        _, digest = collect(lambda key, body: ar.exchange(key, body, script))
        return digest, ar.finish()


def _input_deltas(tokens):
    """Differences within exposed native histories; never treat a missing count as zero."""
    deltas = defaultdict(Counter)
    for cell, values in tokens.items():
        pairs = [(('F-other', q), ('F-local', q)) for q in CUES]
        pairs.extend(((arm, cue), (arm, '0')) for arm in ARMS for cue in ('S', 'E'))
        for a, b in pairs:
            if a in values and b in values:
                name = f'{cell.model}/{a[0]}:{a[1]} minus {b[0]}:{b[1]}'
                deltas[name][values[a] - values[b]] += 1
    return dict(deltas)


def replay(path, *, draws=10000, events=None, expected=None):
    # No script is constructed on replay. Rebuild every native body and require
    # reconciliation of the entire ledger before computing decisions.
    inputs = defaultdict(dict)
    with archive.replay(path) as ar:
        live = ar.revision is not None
        if live and draws != 10000:
            raise ValueError('live results require 10,000 bootstrap draws')

        def send(key, body):
            reply = ar.exchange(key, body, None)
            if key.phase == 'fork' and not isinstance(reply, TechnicalFailure):
                inputs[key.cell][key.arm, key.cue] = native.usage(key.cell.model, reply).input_tokens
            return reply

        cases, digest = collect(send, events=events)
        meter = ar.finish()
        if expected is not None and expected != (digest, meter):
            raise ValueError('recording and replay disagree')
        if live:
            source = {'source': 'LIVE', 'revision': ar.revision, 'gross_usd': meter['gross_nano'] / 1e9,
                      'metered_usd': meter['metered_nano'] / 1e9,
                      'conservative_usd': meter['conservative_nano'] / 1e9}
        else:
            source = {'source': 'MOCK', 'policy': ar.policy, 'paid_usd': 0}
    deltas = 'input_token_deltas' if live else 'synthetic_input_deltas'
    return {**source, 'events_sha256': digest, 'metering': meter, deltas: _input_deltas(inputs),
            'draws': draws, **analysis.analyze(cases, draws=draws)}
