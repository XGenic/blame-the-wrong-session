"""One private ledger for scripted or direct calls, replayed in roster order."""

from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from dataclasses import dataclass
import fcntl
from functools import cache
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
from threading import Condition
from time import monotonic_ns, time_ns
from typing import NamedTuple
from uuid import uuid4

from ..confirmatory.contract import OUTPUT_CAP, encode
from ..followup.contract import TechnicalFailure
from ..src.budget import _invalid_number, _unique
from . import design, native, providers
from .contract import FLASH, GEMINI, NS, RATES, Cell, Key

_TRANSIENT = (408, 500, 502, 503, 504, 529, None)

# Amendment 1: bind the original settlement chain and the single unpriced
# attempt separately. No prior receipt is edited or charged a second time.
ORIGINAL = ('52d0d58ffcba64dfee3c3b6809ae3af1fff88efe:'
            '1f50f986b3b34ecf32923292dc015519f2a19a65725fb2a7e2d4ade5d4e6474f')
_STOP = (2899, 5409868400, 2820375, '2974360b83edadc0f92a846f75bd9cb8aa199541abf8a524d9943b47d9d2cd79')
_HOLD = 'd606990d3af7aaee93ac6d1e8d9a1f0bd88ec7768fc90d8447fc290693132b39'


@cache
def _slots():
    return {encode(key): seq for seq, key in enumerate(design.planned_keys(), 1)}


@dataclass(frozen=True)
class _Header:
    policy: str | None
    cap_nano: int
    revision: str | None
    requests: int = 0
    spent: int = 0
    held: int = 0
    digest: str = ''

    @property
    def live(self):
        return self.policy is None

    @property
    def amended(self):
        return self.live and self.revision.startswith(ORIGINAL + '+')

    @property
    def identity(self):
        return NS, self.policy, self.cap_nano, self.revision

    def __post_init__(self):
        name = self.revision if self.live else self.policy
        if (not isinstance(name, str) or not name.strip() or (not self.live and self.revision is not None)
                or not all(type(n) is int and 0 <= n < 2**63 for n in
                           (self.cap_nano, self.requests, self.spent, self.held))
                or self.spent + self.held > self.cap_nano):
            raise ValueError('invalid ledger metadata')
        if self.held:
            raise RuntimeError('unresolved reservation; cannot retry')


class _Row(NamedTuple):
    seq: int
    key: bytes
    request: bytes
    reserve: int
    exposure: int
    client_id: str | None
    started_ns: int
    status: int | None = None
    request_id: str | None = None
    latency_ns: int | None = None
    response: bytes | None = None
    charge: int | None = None
    response_id: str | None = None
    settled: int | None = None
    digest: str | None = None


def _digest(header, row):
    # Frame the three byte strings separately, distinguishing a missing reply from empty bytes.
    identity = header.identity
    if header.amended and row.settled <= _STOP[0]:
        identity = (*identity[:-1], ORIGINAL)
    meta = [identity, row.seq, *row[3:10], *row[11:14], len(row.key), len(row.request),
            None if row.response is None else len(row.response)]
    h = sha256(encode(meta))
    h.update(row.key)
    h.update(row.request)
    if row.response is not None:
        h.update(row.response)
    return h.hexdigest()


def _chain(previous, digest):
    # Settlement order is independent of roster slots; extending across a gap never rewrites history.
    return sha256(bytes.fromhex(previous + digest)).hexdigest()


def _header(db):
    row, = db.execute('SELECT * FROM study')
    return _Header(*row)


def _rows(db):
    for row in db.execute('SELECT * FROM calls ORDER BY seq'):
        yield _Row(*row)


def _decode(raw):
    return json.loads(raw, object_pairs_hook=_unique, parse_constant=_invalid_number)


def _line(raw, fields):
    data = _decode(raw)
    if not isinstance(data, dict) or tuple(data) != fields or encode(data) + b'\n' != raw:
        raise ValueError('invalid raw JSONL record')
    return data


def _json_rows(stream, live):
    for raw in stream:
        data = _line(raw, _Row._fields)
        for field in ('key', 'request'):
            data[field] = encode(data[field])
        if not live:
            data['response'] = encode(data['response'])
        elif data['response'] is not None:
            if not isinstance(data['response'], str):
                raise ValueError('invalid wire response')
            data['response'] = data['response'].encode()
        yield _Row(**data)


@contextmanager
def _database(path, writable=False):
    uri = path.absolute().as_uri() + ('?mode=rw' if writable else '?mode=ro')
    with closing(sqlite3.connect(uri, uri=True, check_same_thread=False)) as db:
        if not writable:
            db.execute('BEGIN')
        yield db


def _resolve_stop(db, header):
    """Only the recorded one-hold stop can transition. Caller replays before commit."""
    state, = db.execute('SELECT * FROM study')
    if state[2] != ORIGINAL:
        return
    if state != (None, header.cap_nano, ORIGINAL, *_STOP):
        raise ValueError('not the approved stop or spending cap')
    row, = (_Row(*r) for r in db.execute('SELECT * FROM calls WHERE charge IS NULL'))
    evidence = encode([row.seq, row.key.decode(), row.request.decode(), *row[3:10]])
    if (sha256(evidence).hexdigest() != _HOLD or row.status != 200 or row.reserve != _STOP[2]
            or any(v is not None for v in row[10:])):
        raise ValueError('unrecognized held attempt')
    charged = row._replace(charge=row.reserve, settled=_STOP[0] + 1)
    digest = _digest(header, charged)
    db.execute('UPDATE calls SET charge=reserve,settled=?,digest=? WHERE seq=?', (charged.settled, digest, row.seq))
    db.execute('UPDATE study SET revision=?,requests=requests+1,spent=spent+held,held=0,digest=?',
               (header.revision, _chain(_STOP[3], digest)))


@contextmanager
def record(path: Path, policy: str | None, cap_nano: int, *, resume=False, revision=None):
    header = _Header(policy, cap_nano, revision)
    if header.amended and not resume:
        raise ValueError('amendment requires the original ledger and --resume')
    if not resume:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.touch(mode=0o600, exist_ok=False)
    with path.open('rb') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if header.live and os.fstat(lock.fileno()).st_mode & 0o077:
            raise PermissionError('live ledger must be private')
        with _database(path, writable=True) as db:
            if not resume:
                db.executescript('''
                    PRAGMA journal_mode=WAL;
                    CREATE TABLE study(policy TEXT, cap_nano INTEGER, revision TEXT, requests INTEGER,
                        spent INTEGER, held INTEGER, digest TEXT);
                    CREATE TABLE calls(seq INTEGER PRIMARY KEY, key BLOB UNIQUE NOT NULL,
                        request BLOB NOT NULL, reserve INTEGER NOT NULL, exposure INTEGER NOT NULL,
                        client_id TEXT UNIQUE, started_ns INTEGER NOT NULL, status INTEGER, request_id TEXT,
                        latency_ns INTEGER, response BLOB, charge INTEGER, response_id TEXT UNIQUE,
                        settled INTEGER UNIQUE, digest TEXT);
                ''')
                with db:
                    db.execute("INSERT INTO study VALUES (?,?,?,0,0,0,'')", (policy, cap_nano, revision))
            db.execute('PRAGMA synchronous=FULL' if header.live else 'PRAGMA synchronous=NORMAL')
            with db:
                if header.amended:
                    _resolve_stop(db, header)
                current = _header(db)
                if current.identity != header.identity:
                    raise ValueError('policy, revision or spending cap mismatch')
                ledger = _Archive(current, db=db)
                if resume:
                    # Reprice every receipt before committing a transition or sending new work.
                    ledger._ids = _consume(_Archive(current, rows=_rows(db)))
            yield ledger


@contextmanager
def replay(path: Path):
    with path.open('rb') as stream:
        if stream.read(16) == b'SQLite format 3\0':
            with _database(path) as db:
                yield _Archive(_header(db), rows=_rows(db))
        else:
            stream.seek(0)
            header = _Header(**_line(stream.readline(), tuple(_Header.__annotations__)))
            yield _Archive(header, rows=_json_rows(stream, header.live))


def _consume(ar, out=None):
    while (row := ar._next) is not None:
        cell, arm, cue, turn = _decode(row.key)
        key = Key(Cell(*cell), arm, cue, turn)
        body = _decode(row.request)
        reply = ar.exchange(key, body, None)
        if out is not None:
            # Native JSON may have arbitrary whitespace, key order and numeric spellings.
            if ar.revision is not None:
                reply = row.response.decode() if row.response is not None else None
            out.write(encode(row._replace(key=key, request=body, response=reply)._asdict()) + b'\n')
    ar._reconcile()
    return ar._ids


def export(path: Path, destination: Path):
    """Export verified requests and exact provider reply text, never overwriting a file."""
    with replay(path) as ar, open(destination, 'xb', opener=lambda p, f: os.open(p, f, 0o600)) as out:
        out.write(encode(vars(ar._header)) + b'\n')
        _consume(ar, out)


def _reserve(live, model, body, wire):
    if live:
        return providers.reserve(model, body, wire)
    price_in, price_out = RATES[model]
    return (len(wire) + 4096) * price_in + OUTPUT_CAP * price_out


def _transient(header, key, row):
    if not header.live or key.phase == 'compat':
        return False
    if header.amended and row.status == 200:
        return row.response in (None, b'')
    return (row.status in _TRANSIENT and row.response is None
            and (row.status is not None or row.request_id is None))


def _price(header, key, body, row):
    model = key.cell.model
    live = header.live
    if _transient(header, key, row):
        return TechnicalFailure(row.status), None, row.reserve, None
    if row.status != 200 or row.response is None:
        raise RuntimeError(f'{model} HTTP {row.status} at slot {row.seq}; reservation held, no retry')
    response = _decode(row.response)
    usage = native.usage(model, response)
    if live:
        charge = providers.price(model, body, response)
    else:
        price_in, price_out = RATES[model]
        charge = usage.input_tokens * price_in + usage.output_tokens * price_out
    if (not 0 <= charge <= row.reserve or usage.output_tokens > OUTPUT_CAP or
            (not live and usage.input_tokens > len(row.request) + 4096)):
        raise ValueError('usage outside reservation')
    receipt = response.get('responseId' if model in (FLASH, GEMINI) else 'id')
    if not isinstance(receipt, str) or not receipt:
        raise ValueError('missing response identity')
    return response, usage, charge, receipt


class _Archive:
    def __init__(self, header, *, rows=None, db=None):
        self.policy, self.revision = header.policy, header.revision
        self._header, self._rows, self._db = header, rows, db
        self._next = next(rows, None) if rows is not None else None
        self._last = self._inflight = self._spent = self._peak = 0
        self._condition = Condition()
        self.failure = None
        self._keys, self._ids = set(), set()
        self._digests = {}
        self._settled, self._tail = header.requests, header.digest
        self._stats = defaultdict(Counter)
        self._failures = {}
        self._streak = Counter()

    def abort(self, exc):
        with self._condition:
            if self.failure is None:
                self.failure = exc
            self._condition.notify_all()

    def _admit(self, seq, identity, wire, reserve):
        db = self._db
        while self.failure is None:
            with db:
                updated = db.execute('''UPDATE study SET held=held+?
                    WHERE cap_nano-spent-held>=? AND policy IS ? AND cap_nano=? AND revision IS ?
                    AND requests=? AND digest=? RETURNING spent+held''',
                    (reserve, reserve, self.policy, self._header.cap_nano, self.revision,
                     self._settled, self._tail)).fetchone()
                if updated:
                    row = _Row(seq, identity, wire, reserve, updated[0],
                               uuid4().hex if self._header.live else None, time_ns() if self._header.live else 0)
                    db.execute('''INSERT INTO calls(seq,key,request,reserve,exposure,client_id,started_ns)
                                  VALUES (?,?,?,?,?,?,?)''', row[:7])
            if updated:
                self._inflight += 1
                return row
            if not self._inflight:
                raise RuntimeError('spending cap exceeded or ledger changed before request')
            self._condition.wait()
        raise RuntimeError('collection stopped')

    def _fetch(self, row, key, body, respond):
        model = key.cell.model
        # Only transport runs outside the lock. A peer's abort cannot cancel a posted request.
        self._condition.release()
        try:
            if self._header.live:
                start = monotonic_ns()
                status, rid, raw = respond(model, row.request, row.client_id)
                latency = monotonic_ns() - start
            else:
                status, rid, raw, latency = 200, None, encode(respond(model, body, str(row.seq))), 0
        finally:
            self._condition.acquire()
        row = row._replace(status=status, request_id=rid, latency_ns=latency, response=raw)
        # Commit evidence before decoding or pricing. Only a response-less transient can
        # be settled outright, in the same transaction that saves its HTTP metadata.
        if row.response is not None or not _transient(self._header, key, row):
            with self._db:
                self._db.execute('UPDATE calls SET status=?,request_id=?,latency_ns=?,response=? WHERE seq=?',
                                 (status, rid, latency, raw, row.seq))
        return row

    def _settle(self, row, charge, receipt):
        row = row._replace(charge=charge, response_id=receipt, settled=self._settled + 1)
        row = row._replace(digest=_digest(self._header, row))
        tail = _chain(self._tail, row.digest)
        with self._db:
            self._db.execute('''UPDATE calls SET status=?,request_id=?,latency_ns=?,charge=?,response_id=?,
                                settled=?,digest=? WHERE seq=?''',
                             (row.status, row.request_id, row.latency_ns, charge, receipt, row.settled, row.digest, row.seq))
            self._db.execute('UPDATE study SET requests=?,spent=spent+?,held=held-?,digest=?',
                             (row.settled, charge, row.reserve, tail))
        self._settled, self._tail = row.settled, tail
        self._inflight -= 1
        self._condition.notify_all()
        return row

    def exchange(self, key: Key, body: dict, respond) -> dict | TechnicalFailure:
        with self._condition:
            try:
                return self._exchange(key, body, respond)
            except BaseException as exc:
                self.abort(exc)
                raise

    def _exchange(self, key, body, respond):
        if self.failure is not None:
            raise RuntimeError('collection stopped')
        if key in self._keys:
            raise ValueError('duplicate scheduled key')
        live = self._header.live
        identity, wire = encode(key), encode(body)
        seq = _slots().get(identity) if live else len(self._keys) + 1
        if seq is None:
            raise ValueError('key outside planned roster')
        model = key.cell.model
        reserve = _reserve(live, model, body, wire)
        row = None
        if self._db is None:
            row = self._next
            if row is None or seq <= self._last:
                raise ValueError('missing or out-of-order scheduled response')
            self._last = seq
            self._next = next(self._rows, None)
        elif self._header.requests:
            stored = self._db.execute('SELECT * FROM calls WHERE seq=?', (seq,)).fetchone()
            if stored is not None:
                row = _Row(*stored)
        fresh = row is None
        if fresh:
            if respond is None:
                raise ValueError('missing scheduled response')
            row = self._fetch(self._admit(seq, identity, wire, reserve), key, body, respond)
        elif (row[:4] != (seq, identity, wire, reserve) or
              (row.response is not None and not isinstance(row.response, bytes)) or
              not all(type(n) is int for n in (row.seq, row.reserve, row.settled, row.charge)) or
              row.digest != _digest(self._header, row)):
            raise ValueError('replay order, key, request bytes, reservation or digest mismatch')
        if (type(row.exposure) is not int or not reserve <= row.exposure <= self._header.cap_nano or
                type(row.latency_ns) is not int or row.latency_ns < 0 or type(row.started_ns) is not int or
                (live and (not row.client_id or row.started_ns <= 0))):
            raise ValueError('invalid admission or timing evidence')
        response, usage, charge, receipt = _price(self._header, key, body, row)
        if receipt is not None and (fresh or self._db is None):
            if receipt in self._ids:
                raise ValueError('duplicate response identity')
            self._ids.add(receipt)
        if fresh:
            row = self._settle(row, charge, receipt)
        elif (charge, receipt) != (row.charge, row.response_id):
            raise ValueError('receipt or charge mismatch')
        self._keys.add(key)
        self._digests[row.settled] = row.digest
        self._spent += charge
        self._peak = max(self._peak, row.exposure)
        stats = self._stats[f'{model}/{key.phase}']
        stats.update(requests=1, cost_nano=charge, latency_ns=row.latency_ns)
        if usage is None:
            self._failures[seq] = dict(seq=seq, key=key, http_status=row.status, debit_nano=charge)
            stats.update(technical_failures=1, conservative_nano=charge, reasoning_missing=1, reasoning_positive=0)
            if fresh:
                self._streak[model] += 1
                if self._streak[model] >= 3:
                    raise RuntimeError(f'{model}: three consecutive transport failures; collection paused')
        else:
            if fresh:
                self._streak[model] = 0
            thoughts = usage.reasoning_tokens
            stats.update(input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
                         reasoning_tokens=thoughts or 0, reasoning_missing=int(thoughts is None),
                         reasoning_positive=int(thoughts is not None and thoughts > 0), truncated=int(usage.truncated))
        return response

    def _reconcile(self):
        if self._next is not None:
            raise ValueError('unconsumed archive rows')
        state = _header(self._db) if self._db is not None else self._header
        if (state.identity != self._header.identity or len(self._keys) != state.requests
                or self._spent != state.spent or len(self._digests) != state.requests):
            raise ValueError('unconsumed archive rows or accounting mismatch')
        digest = ''
        for i in range(1, state.requests + 1):
            if i not in self._digests:
                raise ValueError('missing ledger settlement')
            digest = _chain(digest, self._digests[i])
        if digest != state.digest:
            raise ValueError('ledger digest mismatch')
        return state

    def finish(self) -> dict:
        state = self._reconcile()
        summaries = {}
        for label, stats in self._stats.items():
            known = stats['requests'] - stats['reasoning_missing']
            summaries[label] = dict(stats, reasoning_tokens=stats['reasoning_tokens'] if known else None,
                                    reasoning_positive_share=stats['reasoning_positive'] / known if known else None)
        if state.live:
            failures = [self._failures[i] for i in sorted(self._failures)]
            conservative = sum(f['debit_nano'] for f in failures)
            money = dict(gross_nano=self._spent, cap_nano=state.cap_nano, metered_nano=self._spent - conservative,
                         conservative_nano=conservative, technical_failures=failures)
        else:
            money = dict(paid_nano=0, simulated_nano=self._spent, simulated_cap_nano=state.cap_nano)
        return dict(requests=state.requests, **money, held_nano=0, peak_exposure_nano=self._peak,
                    digest=state.digest, by_model_and_phase=summaries)
