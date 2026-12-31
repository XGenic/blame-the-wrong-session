"""Study 03 v0.2.2. Offline by default; freeze and spending are separate decisions."""

import argparse
from contextlib import contextmanager
from functools import partial
import gzip
import os
from pathlib import Path
import sqlite3

from .provider import post_responses
from ..src.pilot import cap_nano
from . import analysis, coding, custody, design, freeze, h4, incidents, power
from .archive import decode, journal
from .baselines import POLICIES
from .checks import adversaries
from .estimate import estimate
from .instrument import execute, LOCK, manifest, ROOT

LIVE = ROOT.parent / 'live' / 'confirmatory-v2' / 'study.sqlite3'


@contextmanager
def _stream(path):
    if not path:
        yield None
        return
    path.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
    with (gzip.open if path.suffix == '.gz' else open)(path, 'xb') as stream:
        yield stream


def _save(path, data):
    text = custody.document(data)
    if path is None:
        print(text.decode(), end='')
    else:
        with _stream(path) as out:
            out.write(text)
        print(path)


def _load(path):
    with (gzip.open if path.suffix == '.gz' else open)(path, 'rb') as stream:
        return decode(stream.read())


def authorize(args, fingerprint):
    cap = cap_nano(args.max_paid_usd)
    if (not args.live or cap <= 0 or not LOCK.is_file() or
            args.accept_freeze != fingerprint or LOCK.read_text().strip() != fingerprint):
        raise ValueError('no spend: requires an approved confirmatory freeze, matching digest and positive cap')
    key = os.environ.get('OPENAI_API_KEY', '').strip()
    if not key:
        raise ValueError('OPENAI_API_KEY required for separately authorized collection')
    return {'post': partial(post_responses, api_key=key), 'cap': cap, 'resume': args.resume,
            'operator': custody.public_key(args.operator_key), 'freeze': fingerprint}


def command(args):
    if args.command == 'freeze':
        return freeze.publish()
    if args.command == 'verify-freeze':
        return {'freeze': freeze.approved(manifest()), 'authorized_usd': 0}
    if args.command == 'label-receipt':
        return coding.receipt(_load(args.sheet), args.role, _load(args.labels), custody.public_key(args.public_key),
                              args.signature.read_bytes() if args.signature else None)
    if args.command == 'lock-codes':
        return h4.lock(*(_load(getattr(args, k)) for k in ('sheet', 'coder_a', 'coder_b', 'adjudication')))
    if args.command == 'validate':
        return {'source': 'MOCK', 'authorized_usd': 0, 'design': design.validate(),
                'adversaries': adversaries()}
    if args.command == 'estimate':
        return estimate(args.policy)
    if args.command == 'manifest':
        with _stream(args.roster) as out:
            return manifest(out)
    if args.command == 'collect' and not LOCK.is_file():
        raise ValueError('no spend: no approved confirmatory freeze')
    design_record = manifest()
    fingerprint = design_record['candidate']
    kwargs = {}
    codes = None
    if args.command == 'run':
        kwargs = {'policy': args.policy}
    elif args.command in ('incident', 'reconcile'):
        return incidents.review(LIVE, freeze.approved(design_record), custody.public_key(args.operator_key),
                                decision=args.decision, evidence=args.evidence.read_bytes() if args.evidence else None,
                                original=args.original.read_bytes() if args.original else None, loss=args.loss_nano,
                                signature=args.signature.read_bytes() if args.command == 'reconcile' else None)
    elif args.command == 'collect':
        kwargs = authorize(args, freeze.approved(design_record))
    else:
        if LOCK.is_file():
            kwargs['freeze'] = freeze.approved(design_record)
        if args.codes:
            codes = _load(args.codes)
    with journal(args.archive, fingerprint, **kwargs) as archive, _stream(args.traffic) as stream:
        report, worksheet = execute(archive, traffic=stream, codes=codes, draws=args.draws,
                                    partial=getattr(args, 'partial', False))
    if args.worksheet:
        _save(args.worksheet, worksheet)
    return {'instrument': fingerprint, 'freeze': kwargs.get('freeze') if report['source'] == 'LIVE' else None,
            **report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    publish = subs.add_parser('freeze', help='run required offline gates and publish a new lock, once')
    verify = subs.add_parser('verify-freeze', help='check the protocol, evidence, roster, runtime and lock')
    receipt = subs.add_parser('label-receipt', help='prepare or verify one independently signed worksheet submission')
    receipt.add_argument('sheet', type=Path)
    receipt.add_argument('role', choices=coding.ROLES)
    receipt.add_argument('labels', type=Path)
    receipt.add_argument('--public-key', type=Path, required=True)
    receipt.add_argument('--signature', type=Path, help='detached signature of the prepared JSON')
    incident = subs.add_parser('incident', help='inspect earliest pending slot or prepare its resolution', allow_abbrev=False)
    resolve = subs.add_parser('reconcile', help='apply a detached signed resolution offline', allow_abbrev=False)
    for sub in (incident, resolve):
        sub.add_argument('--operator-key', required=True, type=Path)
        sub.add_argument('--decision', choices=('not-executed', 'recover', 'terminate'), required=sub is resolve)
        sub.add_argument('--evidence', type=Path, required=sub is resolve)
        sub.add_argument('--original', type=Path, help='provider-confirmed original response bytes')
        sub.add_argument('--loss-nano', type=int, help='documented final charge for terminal incident')
    resolve.add_argument('--signature', required=True, type=Path)
    validate = subs.add_parser('validate', help='check all fixtures and adversarial behaviors offline')
    plan = subs.add_parser('manifest', help='hash candidate protocol, rosters, requests and schedules; does not freeze')
    plan.add_argument('--roster', type=Path, help='new JSONL[.gz] list of keys, time strata and request digests')
    subs.add_parser('power', help='run the offline operating scenarios through the production gates')
    budget = subs.add_parser('estimate', help='estimate reservations on full scripted paths')
    budget.add_argument('--policy', choices=POLICIES, nargs='+', default=['relational', 'list_first'])
    mock = subs.add_parser('run', help='run one scripted policy on the entire roster, archive and verify')
    mock.add_argument('--policy', choices=POLICIES, required=True)
    mock.add_argument('--archive', type=Path, required=True, help='new private SQLite archive')
    replay = subs.add_parser('replay', help='read-only reconstruction from native responses, without a key')
    replay.add_argument('archive', type=Path)
    replay.add_argument('--partial', action='store_true', help='reconciled interruption: score complete rosters only')
    replay.add_argument('--codes', type=Path, help='sealed independent H4 codes; otherwise only masked outputs')
    lock = subs.add_parser('lock-codes', help='bind two complete labels files and masked dispute decisions')
    for name in ('sheet', 'coder_a', 'coder_b', 'adjudication'):
        lock.add_argument(name, type=Path)
    paid = subs.add_parser('collect', help='requires separate published authorization', allow_abbrev=False)
    paid.add_argument('--live', action='store_true')
    paid.add_argument('--operator-key', type=Path, required=True, help='operator Ed25519 public PEM, pinned on first use')
    paid.add_argument('--accept-freeze')
    paid.add_argument('--max-paid-usd', default='0')
    paid.add_argument('--resume', action='store_true', help='only the exact same cap, digest and reconciled archive')
    paid.set_defaults(archive=LIVE, draws=10_000)
    for sub in (mock, replay):
        sub.add_argument('--draws', type=int, choices=(0, 10_000), default=10_000,
                         help='0 for MOCK point estimates only')
    for sub in (mock, replay, paid):
        sub.add_argument('--worksheet', type=Path, help='new blinded H4 worksheet')
        sub.add_argument('--traffic', type=Path, help='new private trajectory JSONL[.gz]; H4 only after coding')
    for sub in (mock, replay, plan, validate, budget, lock, paid, receipt, incident, resolve, publish, verify):
        sub.add_argument('--output', type=Path, help='new report JSON[.gz] (default stdout)')
    args = parser.parse_args()
    if args.command == 'power':
        power.main(rules=analysis)
        return
    os.umask(0o077)
    paths = [p.resolve() for name in ('output', 'worksheet', 'traffic', 'roster') if (p := getattr(args, name, None))]
    if args.command == 'run':
        paths.append(args.archive.resolve())
    if len(set(paths)) != len(paths) or any(p.exists() for p in paths) or any(
            p.resolve() in paths for p in (LIVE, LOCK, freeze.EVIDENCE, freeze.ROSTER)):
        parser.error('exports require distinct, unused paths outside the live ledger and freeze lock')
    try:
        _save(args.output, command(args))
    except (OSError, sqlite3.Error, ValueError, RuntimeError, ExceptionGroup) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
