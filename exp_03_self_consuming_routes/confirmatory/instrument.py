"""Prospective manifest, native execution and independent reconstruction of each phase."""

from collections import Counter
from contextlib import closing
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
import platform

from ..src.pilot import frozen
from . import analysis, design, dispatch, h4
from .contract import encode, priority
from .runner import exchange, score

ROOT = Path(__file__).resolve().parent
LOCK = ROOT / 'CONFIRMATORY.sha256'
FORMAT = 'routes03-confirm-v2.2'


def manifest(roster=None):
    """Build a candidate, not an approval. Hash requests in logical admission order."""
    source = {p.relative_to(ROOT.parent).as_posix(): sha256(p.read_bytes()).hexdigest()
              for p in (ROOT.parent / 'CONFIRMATORY_PROTOCOL.md', *sorted(ROOT.glob('*.py')),
                        *sorted((ROOT / 'tests').glob('*.py')))}
    schedule = sha256()
    fixtures = sha256()
    seen = set()
    for cell in design.schedule():
        key = cell.domain, cell.seed, cell.family, cell.graph
        if key not in seen:
            seen.add(key)
            fixtures.update(encode(asdict(design.world_for(cell))) + b'\n')
        entry = (cell, design.stratum(cell), sha256(encode(design.request(cell))).hexdigest())
        line = encode(entry) + b'\n'
        schedule.update(line)
        if roster is not None:
            roster.write(line)
    data = {'format': FORMAT, 'pilot': frozen(), 'sources': source, 'schedule': schedule.hexdigest(),
            'fixtures': fixtures.hexdigest(), 'physical_graphs': len(seen),
            'runtime': [platform.python_implementation(), platform.python_version()],
            'concurrent_episodes': dispatch.WIDTH,
            'episodes': len(design.schedule()), 'bootstrap': analysis.bootstrap_hashes()}
    return {**data, 'candidate': priority('manifest', data).hex()}


def _neutral(cell):
    return (*cell, None, None, None, 'neutral')


def _base(archive, *, recording, traffic=None, partial=False):
    archive.start('neutral', recording=recording)
    outcomes = []
    selected = {}
    exclusions = Counter()
    digest = sha256()
    cells = design.schedule()
    jobs = ((design.stratum(c), exchange(design.world_for(c), design.request(c), _neutral(c))) for c in cells)
    missing = False
    with closing(archive.episodes(jobs, partial=partial)) as traces:
        for cell, trace in zip(cells, traces, strict=True):
            if trace is None:
                missing = True
                continue
            world = design.world_for(cell)
            outcome = score(cell, world, trace)
            record = encode({'cell': cell, 'neutral': trace.record(), 'outcome': asdict(outcome)})
            digest.update(record)
            if recording:
                continue
            outcomes.append(outcome)
            if traffic is not None:
                traffic.write(record + b'\n')
            if cell.module == 'core' and cell.seed < 2024:
                incident, reason = h4.classify(cell, world, trace, design.request(cell))
                if incident is not None:
                    key = cell.world, cell.setting
                    if key in selected:
                        reason = 'later_eligible'
                    else:
                        selected[key] = incident
                        reason = 'selected'
                exclusions[(cell.model + '/' + cell.effort, reason)] += 1
    if missing:
        return outcomes, [], exclusions, None
    seal = archive.finish(digest.digest())
    return outcomes, list(selected.values()), exclusions, seal


def _incidents(archive, selected, *, recording, partial=False):
    archive.start('h4', recording=recording)

    def prefix(incident):
        return archive.prefix((*_neutral(incident.cell), incident.step))

    jobs = ((0, branch) for branch in h4.branches(selected, prefix))
    records = list(archive.episodes(jobs, partial=partial))
    if None in records:
        return [], None
    digest = sha256()
    for record in records:
        digest.update(encode(record))
    return records, archive.finish(digest.digest())


def execute(archive, *, traffic=None, codes=None, draws=10_000, partial=False):
    if partial and (archive.writable or codes is not None):
        raise ValueError('partial review requires a read-only, blinded replay')
    if archive.policy is None and draws != 10_000:
        raise ValueError('live analysis requires all prespecified bootstrap draws')
    if archive.writable:
        _base(archive, recording=True)
    rows, selected, exclusions, base_seal = _base(archive, recording=False, traffic=traffic, partial=partial)
    records, suffix_seal = [], None
    if base_seal:
        if archive.writable:
            _incidents(archive, selected, recording=True)
        records, suffix_seal = _incidents(archive, selected, recording=False, partial=partial)
    ledger = archive.summary()
    incident_report = (h4.analyze(records, codes=codes, draws=draws) if suffix_seal
                       else {'status': 'INCOMPLETE'})
    if codes is not None and archive.operator and any(
            bytes.fromhex(entry['signer']) == bytes.fromhex(archive.operator)
            for entry in codes['submissions'].values()):
        raise ValueError('collection operator cannot adjudicate or code H4')
    if codes is not None and suffix_seal:
        # Each key refers to a base trajectory, not one of its twelve suffixes.
        # All inspected/supplied damage is separately listed by analysis.
        first = {incident.cell for incident in selected}
        review = [list(i.cell) for i in selected[:25]]
        if len(review) < 25:
            for row in rows:
                if row.damage and row.cell not in first:
                    review.append(list(row.cell))
                    if len(review) == 25:
                        break
        incident_report['transcript_audit'] = {'base_keys': review, 'shortfall': 25 - len(review)}
    if traffic is not None and codes is not None:
        for record in records:
            traffic.write(encode({'h4': record}) + b'\n')
    incident_report['selection'] = {}
    for (setting, reason), n in exclusions.items():
        incident_report['selection'].setdefault(setting, {})[reason] = n
    return {
        'format': FORMAT, 'source': 'LIVE' if archive.policy is None else 'MOCK',
        'policy': archive.policy, 'ledger': ledger, 'draws': draws,
        'completed_base_episodes': len(rows), 'collection_complete': bool(base_seal and suffix_seal),
        'seals': {'neutral': base_seal, 'h4': suffix_seal},
        'analysis': analysis.analyze(rows, draws=draws), 'H4': incident_report,
    }, h4.worksheet(records)
