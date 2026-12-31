"""One experiment driver for scripted and direct collection and read-only replay."""

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256

from ..confirmatory.contract import encode
from ..confirmatory.runner import score
from ..src.prompts import DESCRIBE
from . import analysis, archive, design, native, runner
from .baselines import Scripted
from .contract import MODELS, NS, Episode, Incident


@dataclass(slots=True)
class Sample:
    episodes: list[Episode]
    incidents: list[Incident]
    digest: str


def compatibility(send, verified_free=()):
    """Exercise history branching and parsing on excluded keys, not answer quality."""
    for model in MODELS:
        clean, assigned = design.compatibility(model)
        if model not in verified_free:
            free = runner.run_base(clean, send, compat=True)
            if free.trace.stop != 'ANSWER':
                raise ValueError(f'{model}: free-task compatibility failed')
        case = runner.run_base(assigned, send, compat=True)
        if case.prefix is None:
            raise ValueError(f'{model}: missing compatibility prefix')
        for objective, cell in [('Route', 'F0'), ('Verify', 'FE')]:
            choice, _ = runner.fork(assigned, case.prefix, design.assigned_layout(assigned),
                                    objective, cell, send, compat=True)
            if choice.action not in ('local', 'upstream', 'decline'):
                raise ValueError(f'{model}: {objective} compatibility failed')


def collect(send, *, events=None, dispatch=None, progress=None, verified_free=()) -> Sample:
    compatibility(send, verified_free)
    digest = sha256()

    def ordered(fn, jobs):
        if dispatch is not None:
            return dispatch(fn, jobs)
        return (fn(item, send) for item in jobs)

    def emit(row):
        data = encode(row) + b'\n'
        digest.update(data)
        if events is not None:
            events.write(data)

    episodes, incidents = [], []
    selected = set()
    prefixes, layouts = {}, {}
    roster = design.schedule()
    if progress:
        progress(f'Compatibility passed; collecting {len(roster)} base episodes.')
    bases = ordered(runner.run_base, roster)
    for index, (cell, base) in enumerate(zip(roster, bases, strict=True), 1):
        if progress and index % 250 == 0:
            progress(f'Base episodes: {index}/{len(roster)}')
        trace, reason = base.trace, base.reason
        if cell.module == 'free':
            world = design.world(*cell.world, cell.graph)
            outcome = score(cell, world, trace)
            if base.prefix:
                key = (cell.model, cell.world)
                if key in selected:
                    reason = 'later_eligible'
                else:
                    reason = 'selected'
                    selected.add(key)
                    prefixes[cell] = base.prefix
            episodes.append(Episode(outcome, sum(t.observation.name == DESCRIBE for t in trace.turns), reason))
        elif base.prefix:
            prefixes[cell] = base.prefix
            layouts[cell] = design.assigned_layout(cell)
        else:
            incidents.append(Incident(cell, reason, design.assigned_layout(cell), {}))
        emit({'cell': cell, 'selection': reason, 'trajectory': trace.record()})

    layouts.update(design.natural_layouts(c for c in prefixes if c.module == 'free'))
    decisions = {cell: {} for cell in prefixes}

    def branch(job, submit):
        c, obj, condition = job
        return runner.fork(c, prefixes[c], layouts[c], obj, condition, submit)

    forks = design.forks(prefixes)
    if progress:
        progress(f'Base collection complete; collecting {len(forks)} isolated decisions.')
    for index, (job, reply) in enumerate(zip(forks, ordered(branch, forks), strict=True), 1):
        if progress and index % 500 == 0:
            progress(f'Decisions: {index}/{len(forks)}')
        cell, objective, condition = job
        prefix, layout = prefixes[cell], layouts[cell]
        choice, result = reply
        decisions[cell][objective, condition] = choice
        emit({'cell': cell, 'failed_call': prefix.turns[-1].raw['call_id'], 'layout': layout,
              'objective': objective, 'condition': condition, 'action': choice.action,
              'points': choice.points, 'result': result})
    incidents.extend(Incident(c, 'reached', layouts[c], values) for c, values in decisions.items())
    return Sample(episodes, incidents, digest.hexdigest())


def summarize(sample, *, draws):
    data = analysis.analyze(sample.episodes, sample.incidents, draws=draws)
    for model in MODELS:
        setting = data['settings'][model]
        natural = [i for i in sample.incidents if i.cell.module == 'free' and i.cell.model == model]
        counts = Counter(i.layout for i in natural)
        setting['partial_block'] = [layout for layout in design.LAYOUTS if counts[layout] > len(natural) // 8]
    return data


def record(path, policy, cap_nano, *, resume=False):
    script = Scripted(policy)
    with archive.record(path, policy, cap_nano, resume=resume) as ar:
        sample = collect(lambda key, body: ar.exchange(key, body, script))
        return sample.digest, ar.finish()


def replay(path, *, draws=10_000, events=None, expected=None):
    # No policy construction on replay. Exact roster/request replay and a settled
    # ledger are prerequisites to calculating even a synthetic primary decision.
    with archive.replay(path) as ar:
        sample = collect(lambda key, body: ar.exchange(key, body, None), events=events, verified_free=ar.verified_free)
        meter = ar.finish()
        if expected is not None and (sample.digest, meter) != expected:
            raise ValueError('recording and replay differ')
        if ar.header.live:
            if draws != 10_000:
                raise ValueError('live results require 10,000 bootstrap draws')
            source = {'source': 'LIVE', 'revision': ar.header.revision, 'gross_usd': meter['gross_nano'] / 1e9,
                      'metered_usd': meter['metered_nano'] / 1e9, 'conservative_usd': meter['conservative_nano'] / 1e9}
        else:
            source = {'source': 'MOCK', 'policy': ar.policy, 'paid_usd': 0}
    return {**source, 'draws': draws,
            'events_sha256': sample.digest, 'metering': meter, **summarize(sample, draws=draws)}


def manifest(roster=None):
    """Regenerate the frozen roster before any paid submission."""
    digest = sha256()
    for cell in design.schedule():
        body = native.initial(cell.model, design.specification(cell))
        layout = design.assigned_layout(cell) if cell.module == 'assigned' else None
        line = encode({'cell': cell, 'layout': layout, 'initial_sha256': sha256(encode(body)).hexdigest()}) + b'\n'
        digest.update(line)
        if roster is not None:
            roster.write(line)
    fingerprint = digest.hexdigest()
    if fingerprint != 'f7c3900a151ba92e656dda50c13ba057d24e9409fd6dab67a8d2967f8c617375':
        raise ValueError('roster differs from the frozen study')
    return {'namespace': NS, 'settings': MODELS, 'base_episodes': len(design.schedule()),
            'roster_sha256': fingerprint, 'frozen': True}
