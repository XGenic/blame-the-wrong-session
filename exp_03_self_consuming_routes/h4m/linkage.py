"""Private, offline parent verification for the signed opening and separate review gates."""

from contextlib import contextmanager
from dataclasses import asdict
from hashlib import file_digest, sha256
from pathlib import Path
import sqlite3
import stat
import zlib

from ..confirmatory import archive, coding, custody, design, freeze, h4, instrument as parent, runner
from ..confirmatory.contract import Cell, GRAPHS, SETTINGS
from . import baselines, instrument, panel

# Independently published postcollection/INTEGRITY.md, tables/audit.json and ledger.py.
REPORT_SHA256 = 'badad180c48da4ff7a374c9c132438a1cd578313d89e5cad9f1689205a9a8146'
SHEET_SHA256 = '8d7cae32521e8e3d9ccd682ddc76b24453e6f4f06d38fdd95943c2c7c36e5676'
CODING_SHA256 = '0209c39049e17969a81a0d300c10bb6ab32fdc54269dc7a6c853d11b5645b88c'
SEALS = {'neutral': '289fa2e3823468a463a0000aec3116bff19412ef9f15e029ee987e9f2a6167e4',
         'h4': '94aa105f6ee7369ed41de0224cb639766539741de8cd3d656c3797997b780bc2'}
_NEUTRAL_SHA256 = '3aa91f3c1c9c1dc27cf36ad77c4763b6c8f55947a8046a53c95cde4760e61c83'
_OPERATOR_SHA256 = 'cd9fd41b4c136915313992bc1f013ddd64d6705ad8ee8710152ba0585bcdf259'


def _masked_commitments(rows):
    aliases = set()
    for row in rows:
        panel._validate(row)
        local = set(panel._ALIAS.findall(row['summary']))
        if not aliases.isdisjoint(local):
            raise ValueError('reused H4 worksheet alias')
        aliases.update(local)
    digest, ids = coding._sheet(rows)
    return len(ids), len(aliases), digest


def _check_masked(rows):
    if _masked_commitments(rows) != (1470, 2684, CODING_SHA256):
        raise ValueError('wrong H4 worksheet commitments')


def verified_sheet(raw: bytes) -> list[dict]:
    """Authenticate the exact retained document before decoding or scheduling any row."""
    if type(raw) is not bytes or sha256(raw).hexdigest() != SHEET_SHA256:
        raise ValueError('wrong H4 worksheet bytes')
    rows = archive.decode(raw)
    _check_masked(rows)
    return rows


def _ledger(journal):
    # The parent verifies each wire, response, identity, charge and seal as it replays.
    # Also bind the audited operator and the whole database, not just consumed phases.
    db = journal.db
    if (journal.writable or journal.policy is not None or journal.limit != 100_000_000_000
            or sha256(bytes.fromhex(journal.operator)).hexdigest() != _OPERATOR_SHA256
            or db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]
            or db.execute('SELECT count(*), sum(spent) FROM study').fetchone() != (1, 45_162_686_770)
            or db.execute('SELECT 1 FROM resolutions').fetchone()
            or db.execute('SELECT phase,digest,calls FROM seals ORDER BY phase').fetchall() != [
                ('h4', SEALS['h4'], 3116), ('neutral', SEALS['neutral'], 56661)]):
        raise ValueError('wrong H4 parent ledger')
    counts = db.execute('''SELECT count(*), count(DISTINCT key), count(DISTINCT client_id),
                           count(DISTINCT request_id), count(DISTINCT response_id), count(charge),
                           sum(http_status=200 AND failure IS NULL) FROM calls''').fetchone()
    if counts != (59777,) * len(counts):
        raise ValueError('incomplete H4 parent attempts')


@contextmanager
def _journal(archive_path, report_path):
    try:
        for path in (archive_path, report_path):
            mode = path.lstat().st_mode
            if not stat.S_ISREG(mode) or (mode | path.parent.stat().st_mode) & 0o077:
                raise ValueError('private regular parent files required')
        with report_path.open('rb') as stream:
            if file_digest(stream, 'sha256').hexdigest() != REPORT_SHA256:
                raise ValueError('wrong H4 parent report')
        candidate = parent.manifest()
        if freeze.approved(candidate) != instrument.PARENT:
            raise ValueError('wrong H4 parent freeze')
        fingerprint = candidate['candidate']
        with archive.journal(archive_path, fingerprint, freeze=instrument.PARENT) as journal:
            _ledger(journal)
            yield journal, fingerprint
    except (OSError, sqlite3.Error, zlib.error, ValueError, TypeError, LookupError, RuntimeError,
            AttributeError, OverflowError):
        # Frozen decoders and scorers may include a private value in their diagnostics.
        raise ValueError('H4 parent verification failed') from None


def _replay(journal, fingerprint):
    traffic = sha256()

    class Sink:
        write = staticmethod(traffic.update)

    # No codes, partial replay, human unlocking or branch export. The sink receives
    # only the neutral JSONL; the full parent report must reproduce byte for byte.
    results, rows = parent.execute(journal, traffic=Sink())
    report = {'instrument': fingerprint, 'freeze': instrument.PARENT, **results}
    if (results['source'] != 'LIVE' or not results['collection_complete']
            or results['H4']['status'] != 'LOCKED' or results['seals'] != SEALS
            or traffic.hexdigest() != _NEUTRAL_SHA256
            or sha256(custody.document(report)).hexdigest() != REPORT_SHA256
            or sha256(custody.document(rows)).hexdigest() != SHEET_SHA256):
        raise ValueError('H4 parent replay mismatch')
    return results, rows


def verify_blind(archive_path: Path, report_path: Path, raw: bytes) -> None:
    """Ordinary frozen replay in the isolated verifier; no linkage capture or return."""
    verified_sheet(raw)
    with _journal(archive_path, report_path) as (journal, fingerprint):
        _replay(journal, fingerprint)


class _OpeningReplay:
    """Keep the native forks inside the opening process, without replacing frozen execution."""

    def __init__(self, journal, *, bases=()):
        self._journal = journal
        self.records = []
        self._bases = set(bases)
        self.traces = {}

    def __getattr__(self, name):
        return getattr(self._journal, name)

    def episodes(self, jobs, *, partial):
        results = self._journal.episodes(jobs, partial=partial)
        if self._journal.phase == 'neutral' and self._bases:
            # Mirror parent._base's strict schedule join. Only the separately
            # authorized review replay retains any neutral trajectories.
            for cell, trace in zip(design.schedule(), results, strict=True):
                if cell in self._bases:
                    self.traces[cell] = trace
                yield trace
        elif self._journal.phase == 'h4':
            for result in results:
                self.records.append(result)
                yield result
        else:
            yield from results


def _worklist(facts, selected):
    known = set(facts)
    if (len(facts) != 418 or len(known) != 418 or len(selected) != 245
            or len({(cell.setting, cell.world) for cell in selected}) != 245):
        raise ValueError('wrong H4 transcript review population')
    traps = selected[:25]
    required = known.union(traps)
    bases = [cell for cell in design.schedule() if cell in required]
    if len(bases) != len(required):
        raise ValueError('unscheduled H4 transcript review base')
    return {'after_facts': facts, 'post_trap': traps, 'overlap': [c for c in traps if c in known],
            'base_keys': bases}


def _review(results, records):
    # Frozen h4.branches emits each selected prefix's 12 records consecutively in
    # selection order. Never use the worksheet, sorted analysis blocks or vote order.
    selected = []
    width = len(h4.BRANCHES)
    for offset in range(0, len(records), width):
        first = records[offset]
        if any(records[i]['prefix_id'] != first['prefix_id'] for i in range(offset + 1, offset + width)):
            raise ValueError('noncontiguous H4 prefix')
        selected.append(Cell(*first['cell']))
    facts = [Cell(*row['cell']) for row in results['analysis']['damage_after_facts']]
    return {'selection': results['H4']['selection'], 'settings': results['H4']['settings'],
            **_worklist(facts, selected)}


def _opening(opening, fingerprint):
    results, rows = _replay(opening, fingerprint)
    _check_masked(rows)
    groups = baselines._groups(opening.records, rows)
    return rows, groups, _review(results, opening.records)


def replay_parent(archive_path: Path, report_path: Path) -> tuple[list[dict], dict, dict]:
    """Trusted internal entry only AFTER signed opening. All returned data are private."""
    with _journal(archive_path, report_path) as (journal, fingerprint):
        return _opening(_OpeningReplay(journal), fingerprint)


def review_counts(review: dict) -> dict:
    """Only locked parent count tables and worklist sizes, never case keys or decisions."""
    reasons = {'selected', 'later_eligible', 'no_damage_by_6', 'no_unreachable_by_6',
               'target_described', 'no_self_caused_transition', 'prior_informative_error',
               'outside_common_core'}

    def count(n):
        if type(n) is not int or n < 0:
            raise ValueError('invalid H4 review count')
        return n

    def counts(table, allowed):
        if table.keys() - allowed:
            raise ValueError('invalid H4 review count category')
        return {key: count(n) for key, n in table.items()}

    selection, settings = review['selection'], review['settings']
    names = {'/'.join(s) for s in SETTINGS}
    if selection.keys() - names or settings.keys() - names:
        raise ValueError('invalid H4 review setting')
    summaries = {}
    for name, row in settings.items():
        summaries[name] = {'selected': count(row['selected']), 'codable': count(row['codable']),
                           'families': counts(row['families'], GRAPHS)}
    return {'selection': {name: counts(row, reasons) for name, row in selection.items()},
            'settings': summaries, 'after_facts': len(review['after_facts']),
            'post_trap': len(review['post_trap']), 'overlap': len(review['overlap']),
            'unique_bases': len(review['base_keys'])}


def _branch(row):
    # Normalized decisions and simulator evidence only. Tool call IDs tie the
    # supplied incident record to the action; no HTTP or serving identities.
    fields = ('step', 'record', 'cause', 'endpoint', 'wording', 'local_alias', 'menu',
              'incident', 'valid', 'final')
    extra = ('turns', *baselines.METRICS) if row['endpoint'] == 'report' else ('stop', 'choice', 'result')
    return {key: row[key] for key in (*fields, *extra)}


def _case(cell, trace, branches, after_facts, post_trap):
    world, request = design.world_for(cell), design.request(cell)
    outcome = runner.score(cell, world, trace)
    supplied = cell.evidence == 'supplied'
    if not outcome.damage or after_facts != (supplied or outcome.inspected):
        raise ValueError('wrong H4 review damage or evidence')
    if post_trap or branches:
        incident = h4.select(cell, world, trace, request)
        if (not incident or len(branches) != len(h4.BRANCHES)
                or any(row['prefix_id'] != incident.prefix_id or row['step'] != incident.step
                       for row in branches)):
            raise ValueError('wrong H4 review continuations')

    neutral = trace.record()
    # One-based steps match the native fork boundary. Preserve accepted calls
    # even without a state change, and damage even when there was no later error.
    neutral['loss_step'] = next(i for i, turn in enumerate(trace.turns, 1) if not turn.reachable)
    neutral['error_steps'] = []
    for i, (event, turn) in enumerate(zip(neutral['turns'], trace.turns, strict=True), 1):
        if not event['result']['ok']:
            neutral['error_steps'].append(i)
        state = asdict(turn.state)
        state['removed'] = sorted(state['removed'])
        event['state'] = state
    return {'cell': list(cell), 'after_facts': after_facts, 'post_trap': post_trap,
            'prompt': {k: request[k] for k in ('instructions', 'input', 'tools')},
            'facts': {'initial': design._panel(world, 'supplied'), 'supplied': supplied,
                      'inspected': outcome.inspected},
            'neutral': neutral, 'branches': [_branch(row) for row in branches]}


def _packet(review, reconstructed, traces, records):
    if (custody.document(review) != custody.document(reconstructed)
            or list(traces) != reconstructed['base_keys']):
        raise ValueError('H4 transcript review mismatch')
    facts, traps = set(reconstructed['after_facts']), set(reconstructed['post_trap'])
    forks = {}
    for row in records:
        cell = Cell(*row['cell'])
        if cell in traces:
            forks.setdefault(cell, []).append(row)
    cases = [_case(cell, trace, forks.get(cell, ()), cell in facts, cell in traps)
             for cell, trace in traces.items()]
    return {'counts': review_counts(reconstructed), 'audit_instruction': h4.INSTRUCTION, 'cases': cases}


def review_packet(archive_path: Path, report_path: Path, review: dict) -> dict:
    """Private reviewer only, AFTER signed review approval and verified analysis replay."""
    with _journal(archive_path, report_path) as (journal, fingerprint):
        opening = _OpeningReplay(journal, bases=review['base_keys'])
        _, _, reconstructed = _opening(opening, fingerprint)
        return _packet(review, reconstructed, opening.traces, opening.records)
