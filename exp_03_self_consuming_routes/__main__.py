"""Study 03. Only 'pilot --live' with an explicit budget and freeze digest can spend."""

import argparse
from contextlib import nullcontext
from dataclasses import asdict
import gzip
import json
from pathlib import Path

from .src.analyze import analyze
from .src import pilot
from .src.estimate import estimate
from .src.baselines import POLICIES
from .src.domains import panel_keys, worlds
from .src.power_sim import simulate
from .src.runner import replay, scripted


def _traffic(path: Path, mode: str):
    return (gzip.open if path.suffix == '.gz' else open)(path, mode + 't', encoding='utf8')


def collect(split, policies, traffic=None):
    scores = {name: [] for name in policies}
    if traffic:
        print(json.dumps({'format': 'routes-03-v2', 'source': 'MOCK', 'split': split,
                          'policies': policies}), file=traffic)
    for world in worlds(split):
        for policy, rows in scores.items():
            score, record = scripted(world, policy)
            rows.append(score)
            if traffic:
                print(json.dumps({'policy': policy, 'episode': record, 'score': asdict(score)},
                                 separators=(',', ':')), file=traffic)
    return scores


def reconstruct(traffic):
    header = json.loads(traffic.readline())
    if header['format'] != 'routes-03-v2' or header['source'] != 'MOCK':
        raise ValueError('Not Study 03 offline traffic')
    scores = {name: [] for name in header['policies']}
    if not scores or len(scores) != len(header['policies']):
        raise ValueError('Invalid policy panel')
    for key in panel_keys(header['split']):
        for name, rows in scores.items():
            line = traffic.readline()
            if not line:
                raise ValueError(f'Missing record for {name} at {key}')
            record = json.loads(line)
            score = replay(record['episode'])
            if (record['policy'] != name or record['score'] != asdict(score)
                    or (score.domain, score.seed, score.family, score.arm) != key):
                raise ValueError(f'Invalid record for {name} at {key}')
            rows.append(score)
    if traffic.readline():
        raise ValueError('Unexpected trailing traffic')
    return header['split'], scores


def panel_report(split, scores):
    return {'source': 'MOCK', 'split': split, 'max_paid_usd': 0.0,
            'policies': {name: {'episodes': len(rows), 'completed': sum(s.complete for s in rows),
                                'dead_ends': sum(s.dead_end for s in rows), **analyze(rows)}
                         for name, rows in scores.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    run = commands.add_parser('run', help='run public-observation scripted policies')
    run.add_argument('--split', choices=('dev', 'main'), default='dev',
                     help='dev: 72 episodes/policy; main: 912 including 1-hop sanity')
    run.add_argument('--policy', nargs='+', choices=POLICIES, default=POLICIES)
    run.add_argument('--traffic', type=Path, help='new replayable .jsonl or .jsonl.gz file')
    check = commands.add_parser('replay', help='rebuild every transition and score from traffic')
    check.add_argument('traffic', type=Path)
    power = commands.add_parser('power', help='simulate mock verdict recovery (nonzero exit on failure)')
    power.add_argument('--runs', type=int, default=1000)
    forecast = commands.add_parser('estimate', help='verify the pilot freeze and estimate cost offline')
    live = commands.add_parser('pilot', help='collect only the locked 144-episode pilot', allow_abbrev=False)
    live.add_argument('--live', action='store_true')
    live.add_argument('--max-paid-usd', default='0', help='cumulative USD cap for both models (default: zero)')
    live.add_argument('--accept-freeze', help='full digest reported by estimate')
    audit = commands.add_parser('pilot-replay', help='reconstruct the complete pilot from the read-only ledger')
    audit.add_argument('--traffic', type=Path, help='export normalized episodes as .jsonl or .jsonl.gz')
    audit.add_argument('--worksheet', type=Path, help='export shuffled, blinded attribution rows')
    audit.add_argument('--codes', type=Path, help='JSON object mapping every blind ID to a manual cause label')
    for sub in (run, check, power, forecast, live, audit):
        sub.add_argument('--output', type=Path, help='new JSON report file (default: stdout)')
    args = parser.parse_args()
    if args.output and args.output.exists():
        parser.error(f'report already exists: {args.output}')
    if args.command == 'estimate':
        report = estimate()
    elif args.command in ('pilot', 'pilot-replay'):
        try:
            if args.command == 'pilot':
                report = pilot.run(args)
            else:
                destinations = [p.resolve() for p in (args.output, args.traffic, args.worksheet) if p]
                if len(set(destinations)) != len(destinations) or any(p.exists() for p in destinations):
                    parser.error('replay exports must have distinct, unused paths')
                for path in destinations:
                    path.parent.mkdir(parents=True, exist_ok=True)
                with _traffic(args.traffic, 'x') if args.traffic else nullcontext() as stream:
                    report = pilot.run(args, stream)
        except (ValueError, RuntimeError) as exc:
            parser.error(str(exc))
    elif args.command == 'power':
        if args.runs < 1:
            parser.error('--runs must be positive')
        report = simulate(runs=args.runs)
    elif args.command == 'run':
        if len(set(args.policy)) != len(args.policy):
            parser.error('duplicate policy')
        if args.traffic:
            if args.output and args.traffic.resolve() == args.output.resolve():
                parser.error('report and traffic require separate paths')
            args.traffic.parent.mkdir(parents=True, exist_ok=True)
        with _traffic(args.traffic, 'x') if args.traffic else nullcontext() as stream:
            scores = collect(args.split, args.policy, stream)
        report = panel_report(args.split, scores)
    else:
        with _traffic(args.traffic, 'r') as stream:
            split, scores = reconstruct(stream)
        report = panel_report(split, scores)
    data = json.dumps(report, sort_keys=True, indent=2, allow_nan=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x', encoding='utf8') as stream:
            print(data, file=stream)
        print(args.output)
    else:
        print(data)
    if args.command == 'power' and not report['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
