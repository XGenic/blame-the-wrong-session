"""One SQLite ledger. Reserve before transport; replay settled rows in logical order."""

from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from dataclasses import dataclass
import fcntl
from hashlib import sha256
from itertools import islice
import json
import os
from pathlib import Path
import sqlite3
from threading import Condition
from time import monotonic_ns, time_ns
from uuid import uuid4

from ..confirmatory.contract import OUTPUT_CAP, encode
from ..src.budget import _invalid_number, _unique
from ..src.design import MAX_CALLS
from . import native, providers
from .contract import GEMINI, LUNA, MODELS, NS, SOL, Key, TechnicalFailure

# Amendment 1: exact, previously reconciled compatibility-only stop. The
# original receipts keep their original digest and revision, including on export.
PRIOR = ('8c80986fac139707f6fcff3668fbe1fcd177d835:'
         '798800d345e8f6f1e72c454536ca297137c464aab0618f37fa8c70d7e6322654')
_PRIOR_COUNT = 12
_PRIOR_DIGEST = 'e3423875201e8a15663affed01d5f8dd2e4fc3ba439420e4390fd29c2261aa66'

# Amendment 2 re-parses the existing free report. Rows 13–34 still belong
# to amendment 1 and must pass ordinary request-by-request replay.
AMENDMENT_1 = (PRIOR + '+70ae07c9fe2dd5e61f8632d96c84d7f160190fd8:'
               'f7c3900a151ba92e656dda50c13ba057d24e9409fd6dab67a8d2967f8c617375')
_A1_COUNT = 34
_A1_DIGEST = '58b8be1688c52b11f4d688df14f134a44da057c3b05d35461313bd0b87c89fc2'

# Amendment 3: one unreturned call among the original 4,246 attempts.
# Old requests are interleaved with unsent turns, so slot order is not a
# revision boundary. Their recorded admission time is part of each digest.
AMENDMENT_2 = (AMENDMENT_1 + '+8584f59ab191d2a2a85f42d351af7409de021991:'
               'f7c3900a151ba92e656dda50c13ba057d24e9409fd6dab67a8d2967f8c617375')
_A2_LAST_START = 1798605483860116319
_A2_COUNT = 4246
_A2_DIGEST = 'be8e4330578c5bb11e7459a47bf4c44debbc049f71e7bc3d7f28c81bbda2c8eb'
_TRANSIENT = (408, 500, 502, 503, 504, 529, None)

# Disjoint serial compatibility prefix, then one range per job (including
# decisions on prefixes up to six calls long). No dependency on completion time.
_STRIDE = MAX_CALLS + 1
_COMPAT_SLOTS = _PRIOR_COUNT + len(MODELS) * (_STRIDE + 4)


@dataclass(frozen=True)
class Header:
    policy: str | None  # None only for direct provider traffic
    cap_nano: int
    revision: str | None
    requests: int = 0
    spent: int = 0
    held: int = 0

    @property
    def live(self):
        return self.policy is None

    def __post_init__(self):
        if (not all(type(n) is int and 0 <= n < 2**63 for n in
                    (self.cap_nano, self.requests, self.spent, self.held)) or
                self.spent + self.held > self.cap_nano or
                (self.live and not self.revision) or
                (not self.live and (not self.policy or self.revision is not None))):
            raise ValueError('invalid ledger metadata')
        if self.held:
            raise RuntimeError('unresolved reservation; cannot retry')

    @property
    def amended(self):
        return self.live and self.revision.startswith(PRIOR + '+')

    def identity(self, seq=None, started_ns=None):
        revision = self.revision
        if seq is not None and self.amended:
            if seq <= _PRIOR_COUNT:
                revision = PRIOR
            elif seq <= _A1_COUNT and revision.startswith(AMENDMENT_1 + '+'):
                revision = AMENDMENT_1
            elif revision.startswith(AMENDMENT_2 + '+') and started_ns <= _A2_LAST_START:
                revision = AMENDMENT_2
        return NS, self.policy, self.cap_nano, revision


_FIELDS = ('seq', 'key', 'request', 'reserve', 'exposure', 'client_id', 'started_ns', 'status',
           'request_id', 'latency_ns', 'response', 'charge', 'digest')
_COLUMNS = ','.join(_FIELDS)


def _decode(raw):
    return json.loads(raw, object_pairs_hook=_unique, parse_constant=_invalid_number)


def _digest(header, row):
    seq, key, body, *meta, raw, charge = row
    h = sha256(encode([header.identity(seq, row[6]), seq, *meta, charge, len(key), len(body)]))
    for data in (key, body, raw or b''):
        h.update(data)
    return h.hexdigest()


def _check(header, row):
    if row[-1] is None:
        raise RuntimeError('unresolved reservation; cannot retry')
    if _digest(header, row[:-1]) != row[-1]:
        raise ValueError('changed ledger row')


def _header(db):
    return Header(*db.execute('SELECT * FROM study').fetchone())


def _rows(db):
    return db.execute(f'SELECT {_COLUMNS} FROM calls ORDER BY seq')


@contextmanager
def _database(path, writable=False):
    uri = path.absolute().as_uri() + ('?mode=rw' if writable else '?mode=ro')
    with closing(sqlite3.connect(uri, uri=True, check_same_thread=False)) as db:
        if not writable:
            db.execute('BEGIN')
        yield db


def _create(db, header):
    db.executescript('''
        PRAGMA journal_mode=WAL;
        CREATE TABLE study (policy TEXT, cap_nano INTEGER, revision TEXT, requests INTEGER,
            spent INTEGER, held INTEGER);
        CREATE TABLE calls (seq INTEGER PRIMARY KEY, key BLOB UNIQUE NOT NULL,
            request BLOB NOT NULL, reserve INTEGER NOT NULL, exposure INTEGER NOT NULL,
            client_id TEXT, started_ns INTEGER, status INTEGER, request_id TEXT, latency_ns INTEGER,
            response BLOB, charge INTEGER, digest TEXT, response_id TEXT UNIQUE);
    ''')
    with db:
        db.execute('INSERT INTO study VALUES (?,?,?,0,0,0)',
                   (header.policy, header.cap_nano, header.revision))


def _save_charge(db, row, receipt):
    # A response-less attempt keeps SQL NULL, never a synthetic provider reply.
    db.execute('UPDATE calls SET status=?,request_id=?,latency_ns=?,charge=?,digest=?,response_id=? WHERE seq=?',
               (*row[7:10], row[-2], row[-1], receipt, row[0]))
    db.execute('UPDATE study SET requests=requests+1,spent=spent+?,held=held-?', (row[-2], row[3]))


def _close_a2_hold(db, header):
    """Inside the revision transaction. Only the pinned 504 snapshot may advance."""
    prior = db.execute('SELECT revision,cap_nano,held FROM study').fetchone()
    if prior[:2] != (AMENDMENT_2, header.cap_nano):
        return
    pending = db.execute(f'SELECT {_COLUMNS} FROM calls WHERE charge IS NULL').fetchall()
    if len(pending) != 1:
        raise RuntimeError('expected the single outstanding gateway timeout')
    row, = pending
    if (row[7] != 504 or row[10] is not None or row[3] != prior[2] or row[-1] is not None
            or row[3] != providers.reserve(Key(*_decode(row[1])).model, _decode(row[2]), row[2])):
        raise RuntimeError('unexpected unresolved reservation')
    charged = (*row[:11], row[3])
    _save_charge(db, (*charged, _digest(header, charged)), None)


@contextmanager
def record(path: Path, policy: str | None, cap_nano: int, *, resume=False, revision=None):
    header = Header(policy, cap_nano, revision)
    if header.amended and not resume:
        raise ValueError('amendment requires the original compatibility ledger')
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not resume:
        path.touch(mode=0o600, exist_ok=False)
    with path.open('rb') as lock, _database(path, writable=True) as db:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not resume:
            _create(db, header)
        db.execute('PRAGMA synchronous=FULL' if header.live else 'PRAGMA synchronous=NORMAL')
        with db:
            if resume and header.live and revision.startswith(AMENDMENT_2 + '+'):
                _close_a2_hold(db, header)
            current = _header(db)
            transition = current.identity() != header.identity()
            if transition:
                stops = {PRIOR: (_PRIOR_COUNT, _PRIOR_DIGEST), AMENDMENT_1: (_A1_COUNT, _A1_DIGEST),
                         AMENDMENT_2: (_A2_COUNT, _A2_DIGEST)}
                if (not resume or not header.amended or current.cap_nano != cap_nano
                        or current.revision not in stops or revision.rpartition('+')[0] != current.revision):
                    raise ValueError('policy, revision or spending cap mismatch')
                count, expected = stops[current.revision]
                digest = sha256()
            if resume:
                # Verify the entire sparse prefix before allowing any more reservations.
                n = spent = 0
                for row in _rows(db):
                    _check(current, row)
                    if transition:
                        digest.update(bytes.fromhex(row[-1]))
                    n += 1
                    spent += row[-2]
                if (n, spent) != (current.requests, current.spent):
                    raise ValueError('ledger accounting mismatch')
            if transition:
                if current.requests != count or digest.hexdigest() != expected:
                    raise ValueError('not the reconciled compatibility or collection stop')
                current = Header(policy, cap_nano, revision, current.requests, current.spent)
                db.execute('UPDATE study SET revision=?', (revision,))
            ledger = _Archive(current, db=db)
        yield ledger


def _json_rows(stream):
    for raw in stream:
        row = _decode(raw)
        if tuple(row) != _FIELDS or encode(row) + b'\n' != raw:
            raise ValueError('invalid raw JSONL row')
        row['key'] = encode(row['key'])
        row['request'] = encode(row['request'])
        if row['response'] is not None:
            row['response'] = row['response'].encode()
        yield tuple(row.values())


@contextmanager
def replay(path: Path):
    with path.open('rb') as stream:
        if stream.read(16) == b'SQLite format 3\0':
            with _database(path) as db:
                yield _Archive(_header(db), rows=iter(_rows(db)))
        else:
            stream.seek(0)
            raw = stream.readline()
            data = _decode(raw)
            if tuple(data) != tuple(Header.__annotations__) or encode(data) + b'\n' != raw:
                raise ValueError('invalid raw JSONL header')
            yield _Archive(Header(**data), rows=_json_rows(stream))


def export(path: Path, destination: Path):
    with _database(path) as db:
        header = _header(db)
        with open(destination, 'xb', opener=_private) as out:
            out.write(encode(vars(header)) + b'\n')
            n = spent = 0
            for row in _rows(db):
                _check(header, row)
                data = dict(zip(_FIELDS, row, strict=True))
                data['key'] = _decode(data['key'])
                data['request'] = _decode(data['request'])
                # Preserve whitespace, key order and numeric spellings of the wire reply.
                if data['response'] is not None:
                    data['response'] = data['response'].decode()
                out.write(encode(data) + b'\n')
                n += 1
                spent += row[-2]
            if (n, spent) != (header.requests, header.spent):
                raise ValueError('incomplete export')


def _private(name, flags):
    return os.open(name, flags, 0o600)


class _Archive:
    def __init__(self, header, *, db=None, rows=None):
        self.header = header
        self.policy = header.policy
        self._db, self._rows = db, rows
        self._stats = defaultdict(Counter)
        self._count = self._spent = self._peak = self._last = 0
        self._condition = Condition()
        self._aborted = False
        self.failure = None
        self._ids = set()
        self._hashes = {}
        self._inflight = 0
        self._failures = {}
        self._streak = Counter()
        self.verified_free = ()
        if header.amended:
            self._carry_compatibility()

    def _carry_compatibility(self):
        # Run the normal read-only receipt path, never the transport. No
        # superseded assignment is eligible for the amended compatibility gate.
        db, rows = self._db, self._rows
        old = list(islice(_rows(db) if db is not None else rows, _PRIOR_COUNT))
        if len(old) != _PRIOR_COUNT:
            raise ValueError('missing prior compatibility calls')
        self._db, self._rows = None, iter(old)
        for _, key, body, *_ in old:
            self.exchange(Key(*_decode(key)), _decode(body), None)
        self._db, self._rows = db, rows
        if self._receipt_digest() != _PRIOR_DIGEST:
            raise ValueError('not the reconciled compatibility stop')
        self.verified_free = (LUNA, SOL)

    def _receipt_digest(self):
        digest = sha256()
        for seq in sorted(self._hashes):
            digest.update(bytes.fromhex(self._hashes[seq]))
        return digest.hexdigest()

    def abort(self, exc=None):
        with self._condition:
            if not self._aborted:
                self.failure = exc
            self._aborted = True
            self._condition.notify_all()

    def _reserve(self, seq, identity, wire, reserve):
        db = self._db
        while not self._aborted:
            with db:
                updated = db.execute('''UPDATE study SET held=held+?
                    WHERE spent+held+? <= cap_nano RETURNING spent+held''', (reserve, reserve)).fetchone()
                if updated:
                    meta = (seq, identity, wire, reserve, updated[0],
                            uuid4().hex if self.header.live else None, time_ns() if self.header.live else 0)
                    db.execute('''INSERT INTO calls(seq,key,request,reserve,exposure,client_id,started_ns)
                                  VALUES (?,?,?,?,?,?,?)''', meta)
            if updated:
                self._inflight += 1
                return meta
            if not self._inflight:
                raise RuntimeError('spending cap exceeded before request')
            self._condition.wait()
        raise RuntimeError('collection stopped')

    def _fetch(self, meta, key, body, respond):
        seq, _, wire, _, _, client, _ = meta
        if self.header.live:
            start = monotonic_ns()
            status, rid, raw = respond(key.model, wire, client)
            elapsed = monotonic_ns() - start
            if key.phase != 'compat' and status in _TRANSIENT and raw is None:
                # Persist failure and full debit together, not a staged success.
                return (*meta, status, rid, elapsed, None)
        else:
            status, rid, raw, elapsed = 200, None, encode(respond(key.model, body, str(seq))), 0
        with self._condition, self._db:
            self._db.execute('UPDATE calls SET status=?,request_id=?,latency_ns=?,response=? WHERE seq=?',
                             (status, rid, elapsed, raw if status == 200 else None, seq))
        if status != 200 or raw is None:
            raise RuntimeError(f'{key.model} HTTP {status} at slot {seq}; reservation held, no retry')
        return (*meta, status, rid, elapsed, raw)

    def _settle(self, row, receipt):
        with self._db:
            _save_charge(self._db, row, receipt)
        self._inflight -= 1
        self._condition.notify_all()

    def exchange(self, key: Key, body: dict, respond, *, slot=0) -> dict | TechnicalFailure:
        """Only the transport runs outside the ledger lock. Slot zero is serial."""
        try:
            return self._exchange(key, body, respond, slot)
        except BaseException as exc:
            self.abort(exc)
            raise

    def _exchange(self, key, body, respond, slot):
        live = self.header.live
        identity, wire = encode(key), encode(body)
        if live:
            reserve = providers.reserve(key.model, body, wire)
        else:
            price_in, price_out = providers.RATES[key.model]
            allowance = len(wire) + 4096
            reserve = allowance * price_in + OUTPUT_CAP * price_out
        with self._condition:
            if self._aborted:
                raise RuntimeError('collection stopped')
            if self._db is None:
                row = next(self._rows, None)
                if row is None or row[0] <= self._last:
                    raise ValueError('missing or out-of-order response for scheduled request')
                self._last = row[0]
            else:
                seq = _COMPAT_SLOTS + (slot - 1) * _STRIDE + key.turn if slot else self._count + 1
                row = None
                if self.header.requests:
                    row = self._db.execute(f'SELECT {_COLUMNS} FROM calls WHERE seq=?', (seq,)).fetchone()
                if row is None:
                    meta = self._reserve(seq, identity, wire, reserve)
        fresh = row is None
        if fresh:
            row = self._fetch(meta, key, body, respond)
        else:
            _check(self.header, row)
            if row[1:4] != (identity, wire, reserve):
                raise ValueError('replay key, request bytes or reservation mismatch')
        seq, _, _, _, exposure, _, _, status, _, latency, raw = row[:11]
        if not reserve <= exposure <= self.header.cap_nano:
            raise ValueError('invalid request exposure')
        if live and key.phase != 'compat' and status in _TRANSIENT and raw is None and latency is not None:
            response = TechnicalFailure(status)
            charge, receipt, usage = reserve, None, None
        else:
            if status != 200 or raw is None:
                raise ValueError('invalid response status')
            response = _decode(raw)
            usage = native.usage(key.model, response)
            if live:
                charge = providers.price(key.model, body, response)
            else:
                charge = usage.input_tokens * price_in + usage.output_tokens * price_out
            if (not 0 <= charge <= reserve or usage.output_tokens > OUTPUT_CAP or
                    (not live and usage.input_tokens > allowance)):
                raise ValueError('usage outside reservation')
            receipt = response.get('responseId' if key.model == GEMINI else 'id')
            if not isinstance(receipt, str) or not receipt:
                raise ValueError('missing response identity')
        with self._condition:
            if receipt is not None:
                if receipt in self._ids:
                    raise ValueError('duplicate response identity')
                self._ids.add(receipt)
            if fresh:
                row = (*row, charge, _digest(self.header, (*row, charge)))
                self._settle(row, receipt)
            elif charge != row[-2]:
                raise ValueError('replay usage charge mismatch')
            self._hashes[seq] = row[-1]
            self._count += 1
            self._spent += charge
            self._peak = max(self._peak, exposure)
            stats = self._stats[f'{key.model}/{key.phase}']
            stats.update(requests=1, cost_nano=charge, latency_ns=latency)
            if usage is None:
                self._failures[seq] = dict(seq=seq, key=key, http_status=status, debit_nano=charge)
                stats.update(technical_failures=1, conservative_nano=charge, reasoning_missing=1)
                if fresh:
                    self._streak[key.model] += 1
                    if self._streak[key.model] >= 3:
                        raise RuntimeError(f'{key.model}: three consecutive transport failures; collection paused')
            else:
                if fresh:
                    self._streak[key.model] = 0
                reasoning = usage.reasoning_tokens
                stats.update(input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
                             truncated=int(usage.truncated), reasoning_tokens=reasoning or 0,
                             reasoning_missing=int(reasoning is None),
                             reasoning_positive=int(reasoning is not None and reasoning > 0))
        return response

    def finish(self) -> dict:
        if self._rows is not None and next(self._rows, None) is not None:
            raise ValueError('unconsumed archive rows')
        state = _header(self._db) if self._db is not None else self.header
        if (len(self._hashes), self._count, self._spent) != (state.requests, state.requests, state.spent):
            raise ValueError('unconsumed or unreconciled archive rows')

        def summarize(stats):
            known = stats['requests'] - stats['reasoning_missing']
            return dict(stats, effort='medium', reasoning_tokens=stats['reasoning_tokens'] if known else None,
                        reasoning_positive_share=stats['reasoning_positive'] / known if known else None)

        slices = defaultdict(Counter)
        for label, stats in self._stats.items():
            model, phase = label.split('/')
            if phase != 'compat':
                slices[model + ('/A' if phase == 'free' else '/B')].update(stats)
        if state.live:
            failures = [self._failures[i] for i in sorted(self._failures)]
            conservative = sum(f['debit_nano'] for f in failures)
            money = dict(gross_nano=self._spent, cap_nano=state.cap_nano, metered_nano=self._spent - conservative,
                         conservative_nano=conservative, technical_failures=failures)
        else:
            money = dict(paid_nano=0, simulated_nano=self._spent, simulated_cap_nano=state.cap_nano)
        return dict(requests=self._count, **money, held_nano=0, peak_exposure_nano=self._peak,
                    digest=self._receipt_digest(), by_model_and_phase={k: summarize(v) for k, v in self._stats.items()},
                    by_model_and_slice={k: summarize(v) for k, v in slices.items()})
