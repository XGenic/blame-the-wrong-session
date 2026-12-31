"""Study 03 balanced-source routing. Only collect --live can send paid requests."""

import argparse
from contextlib import nullcontext
import json
import os
from pathlib import Path
import sqlite3

from ..src.pilot import cap_nano
from . import archive, checks, instrument, live, planning
from .baselines import POLICIES


def _output(path):
    return open(path, 'xb', opener=lambda name, flags: os.open(name, flags, 0o600)) if path else nullcontext(None)


def execute(args):
    if args.command == 'preflight':
        return live.preflight()
    if args.command == 'collect':
        return live.launch(live=args.live, cap_nano=args.max_paid_usd, resume=args.resume)
    if args.command == 'validate':
        return checks.validate()
    if args.command == 'estimate':
        return planning.estimate()
    if args.command == 'power':
        return planning.power()
    if args.command == 'manifest':
        with _output(args.roster) as stream:
            return instrument.manifest(stream)
    if args.command == 'export':
        archive.export(args.archive, args.jsonl)
        return {'export': str(args.jsonl)}
    expected = None
    if args.command == 'run':
        expected = instrument.record(args.archive, args.policy, args.simulated_cap_usd, resume=args.resume)
    with _output(args.events) as events:
        return instrument.replay(args.archive, draws=args.draws, events=events, expected=expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name, help_text in [('validate', 'check every layout, native history and adversarial policy'),
                            ('manifest', 'regenerate the maximum ordered roster'),
                            ('estimate', 'list-price scenarios and rendered mock request sizes'),
                            ('power', 'exact individual decision bounds and power scenarios'),
                            ('run', 'record and replay a synthetic study'),
                            ('preflight', 'offline checks and local credential presence; no API requests'),
                            ('collect', 'one paid collection from a committed freeze, including compatibility'),
                            ('replay', 'rebuild a study from SQLite or raw JSONL'),
                            ('export', 'export a new raw JSONL from a SQLite ledger')]:
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument('--output', type=Path, help='new JSON report (default stdout)')
        if name == 'manifest':
            sub.add_argument('--roster', type=Path, help='new ordered key JSONL')
        if name == 'collect':
            sub.add_argument('--live', action='store_true', required=True)
            sub.add_argument('--max-paid-usd', type=cap_nano, required=True, help='cumulative USD ceiling, at most 25')
            sub.add_argument('--resume', action='store_true', help='only unsent work, same cap and freeze')
        if name == 'run':
            sub.add_argument('--archive', type=Path, required=True)
            sub.add_argument('--policy', required=True, choices=POLICIES)
            sub.add_argument('--resume', action='store_true')
            sub.add_argument('--simulated-cap-usd', type=cap_nano, default='25')
        if name in ('replay', 'export'):
            sub.add_argument('archive', type=Path)
        if name == 'export':
            sub.add_argument('jsonl', type=Path)
        if name in ('run', 'replay'):
            sub.add_argument('--events', type=Path, help='new derived event JSONL')
            sub.add_argument('--draws', type=int, choices=(0, 10000), default=10000,
                             help='0 omits descriptive intervals for quick checks')
    args = parser.parse_args()
    try:
        if args.output and args.output.exists():
            parser.error(f'output already exists: {args.output}')
        result = execute(args)
        text = json.dumps(result, indent=2, allow_nan=False) + '\n'
        with _output(args.output) as stream:
            if stream is None:
                print(text, end='')
            else:
                stream.write(text.encode())
                print(args.output)
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
