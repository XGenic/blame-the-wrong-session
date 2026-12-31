"""Prospective dev-only pilot. Collection and read-only replay use the same episode driver."""

from collections import Counter
from dataclasses import asdict, replace
from functools import partial
from hashlib import sha256
import json
import os
from pathlib import Path
import re

from .analyze import analyze
from .budget import Ledger, NANO
from .domains import make_world, panel_keys
from .native import MODELS, initial, native_episode, post_responses
from .qualification import attribution, qualify
from .runner import _unique

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / 'live' / 'pilot.sqlite3'
LOCK = ROOT / 'PILOT.sha256'


def schedule(model):
    """A reproducible, independently shuffled presentation order for each model."""
    def priority(key):
        return sha256(f'routes03-pilot-v1:{model}:{key}'.encode()).digest()
    return sorted(panel_keys('dev'), key=priority)


def fingerprint():
    """Bind the instructions, implementation, actual request bytes and both schedules."""
    digest = sha256()
    for path in (ROOT / 'PROTOCOL.md', *sorted(ROOT.glob('*.py')), *sorted((ROOT / 'src').glob('*.py'))):
        digest.update(path.relative_to(ROOT).as_posix().encode() + b'\0')
        digest.update(sha256(path.read_bytes()).digest())
    for model in MODELS:
        for key in schedule(model):
            digest.update(json.dumps([key, initial(make_world(*key), model)], separators=(',', ':')).encode())
    return digest.hexdigest()


def frozen():
    token = LOCK.read_text().strip()
    if token != fingerprint():
        raise ValueError('Pilot freeze mismatch: do not run or replay under an amended specification')
    return token


def cap_nano(value: str) -> int:
    if not re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,9})?', value):
        raise ValueError('Use a nonnegative decimal USD cap with at most nine fractional places')
    dollars, _, fraction = value.partition('.')
    return int(dollars) * NANO + int(fraction.ljust(9, '0'))


def execute(ledger, post=None, *, traffic=None, codes=None):
    """Interleave the two independently ordered panels, never feed private data to a model."""
    panels = {model: [] for model in MODELS}
    failures = {model: set() for model in MODELS}
    stops = {model: Counter() for model in MODELS}
    exposed = []
    send = partial(ledger.send, post=post)
    for block in zip(*(schedule(m) for m in MODELS), strict=True):
        for model, key in zip(MODELS, block, strict=True):
            score, record = native_episode(make_world(*key), model, send)
            panels[model].append(score)
            endings = [record['neutral']['stop'], *(b['stop'] for b in record['forks'].values())]
            stops[model].update(endings)
            if 'API_INCOMPLETE' in endings:
                failures[model].add(key)
            if record['forks']:
                exposed.append((model, record))
            if traffic:
                print(json.dumps({'model': model, 'episode': record, 'score': asdict(score)},
                                 separators=(',', ':')), file=traffic)
    if post is None:
        ledger.verify_complete()
    reports = {}
    for model, rows in panels.items():
        # Qualification counts branch losses; never let a failed response enter a
        # paired contrast as a deliberate decision not to retry.
        valid = [replace(s, forks={}) if s.forks and (
            (s.domain, s.seed, s.family, s.arm) in failures[model]
            or any(b.protocol_fail for b in s.forks.values())) else s for s in rows]
        reports[model] = {'qualification': qualify(rows, failures[model]),
                          'trace_endings': stops[model], 'behavior': analyze(valid)}
    audit = attribution(exposed, codes)
    worksheet = audit.pop('rows')
    return {'models': reports, 'attribution': audit, 'ledger': ledger.status()}, worksheet


def run(args, traffic=None):
    token = frozen()
    live = args.command == 'pilot'
    post = codes = None
    cap = 0
    if live:
        cap = cap_nano(args.max_paid_usd)
        if not args.live or cap == 0 or args.accept_freeze != token:
            raise ValueError('No spend: requires --live, a positive --max-paid-usd and --accept-freeze PILOT_DIGEST')
        key = os.environ.get('OPENAI_API_KEY')
        if not key:
            raise ValueError('OPENAI_API_KEY is required only for explicitly authorized collection')
        post = partial(post_responses, api_key=key)
        LEDGER.parent.mkdir(mode=0o700, exist_ok=True)
    elif args.codes:
        codes = json.loads(args.codes.read_text(encoding='utf8'), object_pairs_hook=_unique)
        if not isinstance(codes, dict):
            raise ValueError('Attribution codes must be an object mapping blind IDs to labels')
    with Ledger(LEDGER, token, cap, replay=not live) as ledger:
        report, worksheet = execute(ledger, post, traffic=traffic, codes=codes)
    if not live and args.worksheet:
        with args.worksheet.open('x', encoding='utf8') as out:
            print(json.dumps(worksheet, ensure_ascii=False, indent=2), file=out)
    return {'source': 'LIVE', 'freeze': token, **report}
