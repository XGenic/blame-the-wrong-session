"""A single opt-in launch: disjoint compatibility checks, collection, offline replay."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys

from . import archive, instrument, providers

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / '.env'
LEDGER = ROOT / 'live' / 'followup' / 'study.sqlite3'
WIDTH = 4


def frozen_revision():
    """The committed protocol and runnable inputs are the freeze, not a second key ceremony."""
    paths = ['FOLLOWUP_PROTOCOL.md', '__init__.py']
    for name in ('followup', 'src', 'confirmatory'):
        paths.extend(str(p.relative_to(ROOT)) for p in sorted((ROOT / name).glob('*.py')))
    paths.extend(str(p.relative_to(ROOT)) for p in sorted((ROOT / 'followup/tests').glob('*.py')))

    def git(*args):
        return subprocess.run(['git', *args], cwd=ROOT, check=True, capture_output=True).stdout.strip()

    try:
        head = git('rev-parse', '--verify', 'HEAD').decode('ascii')
        git('ls-files', '--error-unmatch', '--', *paths)
        git('diff', '--quiet', head, '--', *paths)
    except subprocess.CalledProcessError:
        raise ValueError('commit the follow-up protocol and implementation before collection') from None
    return head + ':' + instrument.manifest()['roster_sha256']


class _Dispatcher:
    """Only independent jobs overlap. Publish in roster order, never completion order."""

    def __init__(self, pool, ledger, post):
        self.pool = pool
        self.ledger = ledger
        self.post = post
        self.slot = 0

    def _job(self, fn, item, slot):
        def send(key, body):
            return self.ledger.exchange(key, body, self.post, slot=slot)
        try:
            return fn(item, send)
        except BaseException as exc:
            self.ledger.abort(exc)
            raise

    def __call__(self, fn, items):
        pending = deque()
        for item in items:
            self.slot += 1
            pending.append(self.pool.submit(self._job, fn, item, self.slot))
            if len(pending) == WIDTH:
                yield pending.popleft().result()
        while pending:
            yield pending.popleft().result()


def execute(path, revision, cap_nano, post, *, resume=False, progress=None):
    """Compatibility is serial and charged to the same cap. No decision before replay."""
    with archive.record(path, None, cap_nano, resume=resume, revision=revision) as ledger:
        with ThreadPoolExecutor(max_workers=WIDTH, thread_name_prefix='routes-xp') as pool:
            dispatch = _Dispatcher(pool, ledger, post)
            try:
                sample = instrument.collect(lambda k, b: ledger.exchange(k, b, post),
                                            dispatch=dispatch, progress=progress, verified_free=ledger.verified_free)
            except BaseException as exc:
                ledger.abort(exc)
                if ledger.failure is not exc:
                    raise ledger.failure from None
                raise
        return sample.digest, ledger.finish()


def launch(*, live, cap_nano, resume):
    if not live or not 0 < cap_nano <= 100_000_000_000:
        raise ValueError('collection requires --live and a positive --max-paid-usd no higher than $100')
    revision = archive.AMENDMENT_2 + '+' + frozen_revision()
    if not resume:
        raise ValueError('use --resume with the original study ledger')
    client = providers.Direct.from_env(ENV)

    def progress(message):
        print(message, file=sys.stderr, flush=True)

    expected = execute(LEDGER, revision, cap_nano, client.post, resume=resume, progress=progress)
    return instrument.replay(LEDGER, expected=expected)
