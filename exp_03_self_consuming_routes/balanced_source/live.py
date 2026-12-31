"""Direct collection from a committed freeze. No paid path from preflight or replay."""

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
import subprocess
import sys

from . import archive, checks, instrument, providers

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / '.env'
LEDGER = ROOT / 'live' / 'balanced-source' / 'study.sqlite3'
WIDTH = 4
MAX_NANO = 25_000_000_000


def frozen_revision():
    manifest = instrument.manifest()
    if not manifest['frozen']:
        raise ValueError('protocol is still a draft or the ordered roster digest does not match')
    paths = [instrument.PROTOCOL.name, '__init__.py']
    for package in ('balanced_source', 'balanced_source/tests', 'src', 'confirmatory', 'followup'):
        paths.extend(str(p.relative_to(ROOT)) for p in sorted((ROOT / package).glob('*.py')))

    def git(*args):
        return subprocess.run(['git', *args], cwd=ROOT, check=True, capture_output=True).stdout.strip()

    try:
        head = git('rev-parse', '--verify', 'HEAD').decode('ascii')
        git('ls-files', '--error-unmatch', '--', *paths)
        git('diff', '--quiet', head, '--', *paths)
    except subprocess.CalledProcessError:
        raise ValueError('commit the balanced-source freeze and implementation before collection') from None
    if manifest['roster_sha256'] != archive.ORIGINAL.split(':')[1]:
        raise ValueError('amendment cannot change the original roster')
    return archive.ORIGINAL + '+' + head + ':' + manifest['roster_sha256']


def preflight():
    providers.Direct.from_env(ENV)
    result = checks.validate()
    revision = frozen_revision() if result['manifest']['frozen'] else None
    return {'credentials': 'present locally; provider access not tested', 'requests_sent': 0,
            'revision': revision, 'ledger_exists': LEDGER.exists(), 'maximum_usd': MAX_NANO / 1e9,
            **result}


def _ordered(pool, work, items):
    """Keep at most four jobs active, preserving logical order even across slow replies."""
    jobs = iter(enumerate(items))
    pending, ready = {}, {}
    index = 0
    while True:
        while len(pending) < WIDTH:
            job = next(jobs, None)
            if job is None:
                break
            number, item = job
            pending[pool.submit(work, item)] = number
        if not pending:
            return
        done, _ = wait(pending, return_when=FIRST_COMPLETED)
        for future in done:
            ready[pending.pop(future)] = future.result()
        while index in ready:
            yield ready.pop(index)
            index += 1


def execute(path, revision, cap_nano, post, *, resume=False, progress=None):
    """Reserve and replay in one ledger. Only the transport is injected for offline rehearsal."""
    with archive.record(path, None, cap_nano, revision=revision, resume=resume) as ledger:
        def send(key, body):
            return ledger.exchange(key, body, post)

        def verify(fixtures):
            # No science admission until all six real histories and the three
            # fixture decisions per setting have replayed from settled receipts.
            with archive.replay(path) as reader:
                decoded = instrument.compatibility(lambda k, b: reader.exchange(k, b, None))
                if reader.revision != revision or decoded != fixtures:
                    raise ValueError('compatibility replay mismatch')

        with ThreadPoolExecutor(max_workers=WIDTH, thread_name_prefix='routes-bs') as pool:
            def dispatch(fn, items):
                def work(item):
                    try:
                        return fn(item, send)
                    except BaseException as exc:
                        ledger.abort(exc)
                        raise
                return _ordered(pool, work, items)

            try:
                _, digest = instrument.collect(send, dispatch=dispatch, verify_compat=verify, progress=progress)
            except BaseException as exc:
                ledger.abort(exc)
                if ledger.failure is not exc:
                    raise ledger.failure from None
                raise
        return digest, ledger.finish()


def launch(*, live, cap_nano, resume):
    if not live or not 0 < cap_nano <= MAX_NANO:
        raise ValueError('collection requires --live and a positive cumulative --max-paid-usd at most 25')
    revision = frozen_revision()
    if not resume:
        raise ValueError('the original study has started; use --resume')
    raw = LEDGER.with_name('raw.jsonl')
    if raw.exists():
        raise FileExistsError(f'{raw} already exists; use replay, not another collection')
    client = providers.Direct.from_env(ENV)
    expected = execute(LEDGER, revision, cap_nano, client.post, resume=resume,
                       progress=lambda message: print(message, file=sys.stderr, flush=True))
    archive.export(LEDGER, raw)
    return instrument.replay(raw, expected=expected)
