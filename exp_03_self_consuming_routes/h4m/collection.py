"""Study 03 · H4-M single-operator workflow. No command advances into the next decision."""

import argparse
from http.client import HTTPException
import os
from pathlib import Path
import shlex
import stat
import sys
import tempfile

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ..confirmatory import archive, custody
from . import VERSION, admission, analysis, authority, collector, instrument, linkage, panel, transport
from .journal import Budget, CAPS, ROOT, check_path
from .vault import Vault

LIVE = ROOT.parent / 'live' / 'confirmatory-v2'
STATE = Path.home() / '.local' / 'state' / 'routes03-h4m' / 'cohort'
ENV = ROOT.parent / '.env'

# Public commitments for the one interrupted v0.5 cohort. Never rebase the
# original approvals, encrypted event chain, authority window or liabilities.
_ORIGINAL = '15cd1f5244c3460dc08f7343af202a19457a88bc4127390a4cd4e6c0cc570dfa'
_STAGED = '06706e5d5ee022f7b6245c2f1f7a769dca779c91f4ebfe863c6c339a604f8628'
_RECEIVED = '08ef8d9c9146b1b4e1d5cb045e29c8c71907cd6453212c35822fbf7ad131d3b7'
_DELAYED = '9e184e6d4170b412174dc321bb2d7bc0e542c512b1b72a3ab57a15ea0f86fe60'
_AMENDED_FILES = {'h4m/' + name for name in (
    'adapters.py', 'authority.py', 'collection.py', 'collector.py', 'transport.py', 'vault.py',
    'tests/test_adapters.py', 'tests/test_lifecycle.py', 'tests/test_receipts.py')}


def _private(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_nlink != 1 or info.st_mode & 0o077):
        raise ValueError('restricted regular file required')
    return path.read_bytes()


def _save(path, raw):
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def _credentials():
    # No shell evaluation, interpolation, environment mutation or unrelated entries.
    values = {}
    for line in _private(ENV).decode().splitlines():
        name, _, raw = line.strip().removeprefix('export ').partition('=')
        name = name.strip()
        if name == 'CLAUDE_API_KEY':
            name = 'ANTHROPIC_API_KEY'
        if name in transport.AUTH:
            value, = shlex.split(raw, comments=True)
            if values.setdefault(name, value) != value:
                raise ValueError('conflicting service credentials')
    return tuple(values[k] for k in transport.AUTH)


def _operator():
    return Ed25519PrivateKey.from_private_bytes(_private(STATE / 'operator.key'))


def _no_handoff():
    if os.path.lexists(LIVE.parent / 'h4-review'):
        raise ValueError('potential competing human handoff')


def _freeze():
    # No credentials or HTTP. Publish the key material, candidate and signed genesis together.
    _no_handoff()
    check_path(STATE)
    if os.path.lexists(STATE):
        raise FileExistsError('cohort already frozen')
    raw = _private(LIVE / 'worksheet.json')
    linkage.verify_blind(LIVE / 'study.sqlite3', LIVE / 'report.json', raw)
    study = instrument._roster(linkage.verified_sheet(raw))
    operator = Ed25519PrivateKey.generate()
    keys = {stage: os.urandom(32) for stage in authority.KEYS}
    plan = authority.candidate(operator.public_key().public_bytes_raw().hex(),
                               {s: authority.fingerprint(k) for s, k in keys.items()},
                               study, int(authority.time()))
    pin = authority.commitment(plan)
    STATE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=STATE.parent) as temp:
        folder = Path(temp)
        _save(folder / 'candidate.json', custody.document(plan))
        _save(folder / 'operator.key', operator.private_bytes_raw())
        for stage, key in keys.items():
            _save(folder / (stage + '.key'), key)
        with Vault(folder, pin, create=True) as log:
            authority.gate(log, plan, 'freeze', [0] * 3, operator=operator)
        _no_handoff()
        folder.rename(STATE)  # A concurrent nonempty cohort directory cannot be replaced.
        directory = os.open(STATE.parent, os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    return {'candidate': pin, 'parent_H4': 'LOCKED', 'authorized_nano': 0, 'valid_until': plan['valid_until']}


def _bound():
    check_path(STATE)
    info = STATE.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError('private cohort directory required')
    raw = _private(STATE / 'candidate.json')
    saved = archive.decode(raw)
    plan = authority.candidate(saved['operator'], saved['key_sha256'], saved['study'], saved['valid_from'])
    pin = authority.fingerprint(raw)
    if pin == _ORIGINAL:
        # The original plan is immutable. Signed decisions at exact event
        # boundaries bind each revision and the control-only timing override.
        before = saved['profile']['sources']
        after = plan['profile']['sources']
        if before.keys() != after.keys() or {k for k in before if before[k] != after[k]} != _AMENDED_FILES:
            raise ValueError('unexpected amendment scope')
        expected = {**saved, 'profile': {**saved['profile'], 'sources': after}}
        if custody.document(plan) != custody.document(expected):
            raise ValueError('changed frozen terms')
    elif custody.document(plan) != raw:
        raise ValueError('changed candidate, source, runtime or limits')
    return plan, pin


def _analysis(log, key, rows, groups, review, votes, masked, *, replay):
    if set(votes) != {row['id'] for row in rows}:
        raise ValueError('unmatched panel or original branches')
    support = {}
    for setting, blocks in groups.items():
        report = analysis.analyze(setting, blocks, votes, draws=0)
        support['/'.join(setting)] = {'masks': report['masks_sha256'], 'agreement': report['agreement']}
    collector._commit(log, 'analysis/support', support, key, not replay)
    settings = {'/'.join(setting): analysis.analyze(setting, blocks, votes) for setting, blocks in groups.items()}
    if any(result['masks_sha256'] != support[name]['masks'] for name, result in settings.items()):
        raise ValueError('support changed during analysis')
    result = {'parent_H4': 'LOCKED', 'source': 'H4-M exploratory v' + VERSION, 'panel': masked,
              'settings': settings, 'review_counts': linkage.review_counts(review),
              'private_transcript_review': review}
    collector._commit(log, 'analysis/private', result, key, not replay)
    if log.next is not None and not (replay and log.next == 'approval/review'):
        raise ValueError('unexpected trailing evidence')
    if replay:
        del result['private_transcript_review']
        result['release'] = 'PRIVATE ONLY - single operator; transcript review and release approval outstanding'
        return result
    return {'sealed_analysis': log.head, 'release': False}


def _advance(action, plan, log, *, amend=None):
    budget = Budget(CAPS, sum(CAPS))
    authority.gate(log, plan, 'freeze', budget.spent)
    if amend is not None and (action != 'qualify' or log.candidate != _ORIGINAL
                              or amend != authority.commitment(plan)):
        raise ValueError('wrong amendment target')
    if log.candidate == _ORIGINAL:
        log.require_checkpoint(10, _STAGED)
        log.require_checkpoint(13, _RECEIVED)
        log.require_checkpoint(65, _DELAYED)
    if action != 'verify-analysis':
        authority.current(plan)
        _no_handoff()
    sender = access = None
    if action == 'qualify' and log.next is None:
        sender, access = admission.connect(_credentials())
    access = authority.gate(log, plan, 'controls', budget.spent, access=access,
                            operator=_operator() if sender else None)
    book = collector.Accounting(budget, access['workspace_sha256'])
    if log.candidate == _ORIGINAL:
        def confirm_amendment(purpose):
            previous = _STAGED if purpose == 'image-tokens' else _RECEIVED
            if log.head != previous:
                raise ValueError('misplaced compatibility decision')
            authority.gate(log, plan, purpose, budget.spent)

        extended = False

        def extend_controls():
            nonlocal extended
            if extended:
                return
            if log.head != _DELAYED:
                raise ValueError('misplaced control lookup extension')
            approve = amend is not None and log.next is None
            authority.gate(log, plan, 'late-controls', budget.spent, operator=_operator() if approve else None)
            extended = True

        book.first_receipt_gate = confirm_amendment
        book.control_extension = extend_controls

    def run(phase, rows, service):
        key = authority.cipher(plan, phase, _private(STATE / (phase + '.key')))
        return collector.collect(log, phase, rows, key, book, sender=service, check=lambda: authority.current(plan))

    def status(result):
        if log.next is not None:
            raise ValueError('later decision already recorded')
        return {'phase': action, 'head': log.head, 'settled': result['settled'],
                'gross_nano': result['spent_nano'], 'invalid': result['invalid']}

    if action == 'qualify' and sender is None:
        sender, _ = admission.connect(_credentials(), access)
    controls, _ = run('controls', panel.controls(), sender)
    if action == 'qualify':
        return {**status(controls), 'qualification': controls['qualification']}
    if controls['qualification']['passed'] is not True:
        raise ValueError('qualification failure is terminal')

    # No credential reads for opening or verification. No worksheet reads in qualification.
    if action == 'collect':
        sender, _ = admission.connect(_credentials(), access)
        _no_handoff()
    authority.gate(log, plan, 'election', budget.spent, operator=_operator() if action == 'collect' else None)
    rows = linkage.verified_sheet(_private(LIVE / 'worksheet.json'))
    if instrument._roster(rows) != plan['study']:
        raise ValueError('changed committed worksheet or envelopes')
    masked, votes = run('study', rows, sender)
    if action == 'collect':
        return status(masked)

    authority.gate(log, plan, 'open', budget.spent, operator=_operator() if action == 'open' else None)
    if action != 'open':
        log.require_analysis()
    key = authority.cipher(plan, 'analysis', _private(STATE / 'analysis.key'))
    db, report = LIVE / 'study.sqlite3', LIVE / 'report.json'
    linked, groups, review = linkage.replay_parent(db, report)
    if linked != rows:
        raise ValueError('replay does not match worksheet')
    if action == 'open':
        authority.current(plan)
        return _analysis(log, key, rows, groups, review, votes, masked, replay=False)
    aggregate = _analysis(log, key, rows, groups, review, votes, masked, replay=True)
    if log.next is not None or action == 'review-packet':
        authority.gate(log, plan, 'review', budget.spent, operator=_operator() if action == 'review-packet' else None)
        if log.next is not None:
            raise ValueError('unexpected late evidence')
    if action == 'verify-analysis':
        return aggregate
    authority.current(plan)
    packet = linkage.review_packet(db, report, review)
    authority.current(plan)
    return {'source': 'H4-M private transcript review v' + VERSION, 'candidate': log.candidate,
            'review_approval': log.head, 'parent_H4': 'LOCKED', 'release': False, **packet}


def _execute(action, *, amend=None):
    if action == 'freeze':
        return _freeze()
    plan, pin = _bound()
    with Vault(STATE, pin, readonly=action == 'verify-analysis',
               window=(plan['valid_from'], plan['valid_until'])) as log:
        result = _advance(action, plan, log, amend=amend)
        if action not in ('verify-analysis', 'review-packet'):
            return result
        name = 'aggregate.json' if action == 'verify-analysis' else 'review.json'
        path = STATE / name
        raw = custody.document(result)
        if os.path.lexists(path):
            if _private(path) != raw:
                raise ValueError('changed private output')
        else:
            _save(path, raw)
        return {'private_output': str(path), 'sha256': authority.fingerprint(raw), 'release': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('freeze', help='Verify blinded inputs and create the one local cohort; no network or spend.')
    controls = commands.add_parser('qualify', allow_abbrev=False, help='Run or resume synthetic controls only.')
    controls.add_argument('--approve-controls', action='store_true', required=True,
                          help='Authorize 72 control requests, $0.50 within $11 total; no auto-reload.')
    controls.add_argument('--amend-control-lookups', dest='amend', metavar='DIGEST',
                          help=authority.PURPOSES['late-controls'])
    collect = commands.add_parser('collect', allow_abbrev=False, help='Only after qualification: collect masked votes.')
    collect.add_argument('--elect-model-panel', action='store_true', required=True, help=authority.PURPOSES['election'])
    commands.add_parser('open', help=authority.PURPOSES['open'])
    commands.add_parser('verify-analysis', help='Replay a sealed analysis and save the private aggregate.')
    commands.add_parser('review-packet', help=authority.PURPOSES['review'])
    args = parser.parse_args()
    os.umask(0o077)
    try:
        result = _execute(args.action, amend=getattr(args, 'amend', None))
        sys.stdout.buffer.write(custody.document(result))
    except (OSError, ValueError, TypeError, LookupError, AttributeError, InvalidTag, RecursionError,
            OverflowError, HTTPException):
        # Never echo foreign diagnostics, inputs or credentials.
        parser.error('H4-M stopped during ' + args.action + '. Preserve the cohort and holds; do not retry a POST.')


if __name__ == '__main__':
    main()
