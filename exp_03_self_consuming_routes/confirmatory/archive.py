"""Native traffic journal. Only committed, priced responses may be replayed."""

from collections import Counter, defaultdict
from contextlib import closing, contextmanager
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
from time import time_ns
from uuid import uuid4
import zlib

from ..src.budget import NANO, _encrypted_bytes, _FIELDS, _RATES
from ..src.runner import _unique
from ..src.design import MAX_CALLS
from .contract import encode, OUTPUT_CAP, SETTINGS
from . import custody, dispatch, provider
from .design import schedule

TURNS = MAX_CALLS + 1
DIGEST_SIZE = sha256().digest_size


class EndOfPhase(ValueError):
    """An unsealed, reconciled journal ended before the next scheduled request."""


def _invalid_number(_):
    raise ValueError('nonfinite JSON number')


def decode(raw):
    return json.loads(raw, object_pairs_hook=_unique, parse_constant=_invalid_number)


def quote(body, wire):
    model = body['model']
    if ((model, body['reasoning']['effort']) not in SETTINGS or not _FIELDS.issuperset(body)
            or body['store'] is not False or body['service_tier'] != 'default'
            or body.get('background', False) is not False or body['parallel_tool_calls'] is not False
            or body['max_output_tokens'] != OUTPUT_CAP or body.get('tool_choice', 'auto') not in ('auto', 'none')
            or any(t['type'] != 'function' or t['strict'] is not True for t in body['tools'])):
        raise ValueError('request outside confirmatory pricing contract')
    allowance = len(wire) + 4096
    if allowance > 131072 or allowance - _encrypted_bytes(body['input']) > 32768:
        raise ValueError('input outside priced envelope')
    _, _, write, output = _RATES[model]
    return allowance, allowance * write + OUTPUT_CAP * output


def _digest(key, reserve, charge, request, raw, stamps=()):
    return sha256(encode((key, reserve, charge, len(request), stamps)) + request + raw).digest()


def _response(raw, body, allowance, mock):
    reply = decode(raw)
    if not isinstance(reply, dict) or reply.get('model') != body['model'] or reply.get('service_tier') != 'default':
        raise ValueError('unpriced provider model or service tier')
    if not isinstance(reply.get('id'), str) or not reply['id']:
        raise ValueError('missing provider response identity')
    if mock:
        return reply, 0
    usage = reply.get('usage')
    cost = provider.charge(reply, body)
    if usage['input_tokens'] > allowance or usage['output_tokens'] > OUTPUT_CAP:
        raise ValueError('usage exceeds reservation; halt for reconciliation')
    return reply, cost


def _private(path):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))


@contextmanager
def _connection(path, writable):
    # An operator must never be able to clear a hold while its POST is in flight.
    with path.open('rb') as guard:
        fcntl.flock(guard, (fcntl.LOCK_EX if writable else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        uri = path.absolute().as_uri() + ('?mode=rw' if writable else '?mode=ro')
        db = sqlite3.connect(uri, uri=True, isolation_level=None)
        try:
            if writable:
                db.execute('PRAGMA synchronous=FULL')
            else:
                db.execute('BEGIN')
            yield db
        finally:
            db.close()


def _resolutions(db, freeze, operator):
    losses = 0
    terminal = False
    resubmit = {}
    for raw, signature, packed, staged in db.execute('SELECT * FROM resolutions ORDER BY rowid'):
        receipt = decode(raw)
        custody.verify(operator, receipt, signature)
        if (receipt['freeze'] != freeze or receipt['wire'] != sha256(zlib.decompress(packed)).hexdigest()
                or receipt['received'] != (sha256(staged).hexdigest() if staged is not None else None)):
            raise ValueError('incident record mismatch')
        if receipt['decision'] == 'terminate':
            losses += receipt['charge_nano']
            terminal = True
        else:
            row = db.execute('SELECT key,request,response,charge FROM calls WHERE seq=?',
                             (receipt['seq'],)).fetchone()
            if row and (sha256(row[0].encode()).hexdigest() != receipt['key']
                        or sha256(zlib.decompress(row[1])).hexdigest() != receipt['wire']):
                raise ValueError('reconciled request changed')
            if receipt['decision'] == 'recover' and (not row or row[3] != receipt['charge_nano']
                    or sha256(row[2]).hexdigest() != receipt['recovered']):
                raise ValueError('recovered response changed')
            if row is None:
                resubmit[receipt['seq']] = receipt['key'], receipt['wire']
    return losses, terminal, resubmit


@contextmanager
def journal(path: Path, fingerprint: str, *, policy=None, post=None, cap=0, resume=False,
            operator=None, freeze=None):
    """Read-only unless an explicit script or priced transport was supplied."""
    writable = policy is not None or post is not None
    if (post is not None and (policy is not None or cap <= 0)) or (post is None and cap != 0):
        raise ValueError('invalid transport or spending authorization')
    if resume and post is None:
        raise ValueError('only a live transport can resume')
    if post is not None and (not operator or not freeze):
        raise ValueError('missing operator or freeze')
    if writable and not resume:
        _private(path)
    with _connection(path, writable) as db:
        if writable and not resume:
            db.executescript('''
                CREATE TABLE study (fingerprint TEXT, policy TEXT, cap INTEGER, spent INTEGER DEFAULT 0,
                    operator TEXT, freeze TEXT);
                CREATE TABLE resolutions (receipt BLOB NOT NULL, signature BLOB UNIQUE NOT NULL,
                    request BLOB NOT NULL, staged BLOB);
                CREATE TABLE calls (seq INTEGER PRIMARY KEY, key TEXT UNIQUE NOT NULL,
                    phase TEXT NOT NULL, reservation INTEGER NOT NULL, charge INTEGER,
                    request BLOB NOT NULL, response BLOB, response_id TEXT UNIQUE, digest BLOB,
                    started_ns INTEGER, finished_ns INTEGER, client_id TEXT UNIQUE,
                    http_status INTEGER, request_id TEXT, failure TEXT);
                CREATE INDEX pending ON calls(reservation) WHERE charge IS NULL;
                CREATE TABLE seals (phase TEXT PRIMARY KEY, digest TEXT NOT NULL, calls INTEGER NOT NULL);
            ''')
            db.execute('INSERT INTO study(fingerprint,policy,cap,operator,freeze) VALUES(?,?,?,?,?)',
                       (fingerprint, policy, cap, operator, freeze))
        stored, mode, limit, spent, signer, approved = db.execute('SELECT * FROM study').fetchone()
        if (stored != fingerprint or (writable and (policy, cap, operator) != (mode, limit, signer))
                or (mode is None and (not approved or approved != freeze))):
            raise ValueError('instrument, freeze, operator, policy or cap mismatch')
        if db.execute('SELECT 1 FROM calls WHERE charge IS NULL').fetchone():
            raise RuntimeError('unresolved reservation; no retry or release')
        losses, terminal, resubmit = _resolutions(db, approved, signer)
        if terminal and writable:
            raise RuntimeError('terminal incident; no further submissions')
        if spent != losses + db.execute('SELECT coalesce(sum(charge),0) FROM calls').fetchone()[0] or spent > limit:
            raise RuntimeError('usage reconciliation failed')
        if mode is not None and writable:
            db.execute('BEGIN')  # MOCK only: no paid reservation, commit one atomic archive.
        archive = Archive(db, mode, limit, post, writable)
        archive.losses = losses
        archive.terminal = terminal
        archive.operator = signer
        archive.resubmit = resubmit
        yield archive
        if writable:
            db.commit()


def _settle(db, key, wire, body, allowance, reserve, raw, stamps):
    reply, cost = _response(raw, body, allowance, False)
    if cost > reserve:
        raise RuntimeError('charge exceeds reservation')
    digest = _digest(key, reserve, cost, wire, raw, stamps)
    db.execute('UPDATE calls SET charge=?,response=?,response_id=?,digest=? WHERE key=? AND charge IS NULL',
               (cost, raw, reply['id'], digest, key))
    db.execute('UPDATE study SET spent=spent+?', (cost,))
    return reply, digest


class Archive:
    def __init__(self, db, policy, limit, post, writable):
        self.db = db
        self.policy = policy
        self.limit = limit
        self.post = post
        self.writable = writable
        self.stats = defaultdict(Counter)
        self._count = 0
        if policy is not None and writable:
            from .baselines import Scripted
            self.script = Scripted(policy)

    def start(self, phase, *, recording=False):
        if recording and not self.writable:
            raise ValueError('read-only archive')
        self.phase = phase
        self.recording = recording
        self._count = 0
        self._hash = sha256()
        self._offset = 0 if phase == 'neutral' else len(schedule()) * TURNS
        self._sealed = self.db.execute('SELECT 1 FROM seals WHERE phase=?', (phase,)).fetchone() is not None
        self._stored = iter(self.db.execute(
            'SELECT seq,key,reservation,charge,request,response,response_id,digest,started_ns,finished_ns,'
            'client_id,http_status,request_id,failure FROM calls WHERE phase=? ORDER BY seq', (phase,)))
        self._row = next(self._stored, None)
        self._cleared = {seq for seq in self.resubmit
                         if (seq <= len(schedule()) * TURNS) == (phase == 'neutral')}

    def reserve(self, request):
        """There is one writer. Outstanding reservations, not merely charges, consume the cap."""
        if self._row is not None or self._cleared:
            raise ValueError('unverified prior requests or unmatched signed non-execution before dispatch')
        db = self.db
        db.execute('BEGIN IMMEDIATE')
        spent, = db.execute('SELECT spent FROM study').fetchone()
        holds, held = db.execute('SELECT count(*),coalesce(sum(reservation),0) FROM calls WHERE charge IS NULL').fetchone()
        if holds >= dispatch.WIDTH or spent + held + request.reserve > self.limit:
            db.rollback()
            if held and spent + request.reserve <= self.limit and holds < dispatch.WIDTH:
                return False
            raise RuntimeError('shared study cap or concurrency limit reached; do not submit')
        request.client_id, request.started = uuid4().hex, time_ns()
        try:
            db.execute('INSERT INTO calls(seq,key,phase,reservation,request,started_ns,client_id) VALUES(?,?,?,?,?,?,?)',
                       (request.seq, request.key, self.phase, request.reserve, zlib.compress(request.wire, 1),
                        request.started, request.client_id))
            db.commit()
        except sqlite3.Error:
            db.rollback()
            raise
        return True

    def receive(self, request, future):
        db = self.db
        try:
            status, rid, raw = future.result()
        except OSError as error:
            db.execute('UPDATE calls SET failure=?,finished_ns=? WHERE key=?',
                       ('timeout' if isinstance(error, TimeoutError) else 'transport', time_ns(), request.key))
            raise
        ended = time_ns()
        # Stage before settlement. Failure in one lane cannot roll back another's charge.
        db.execute('UPDATE calls SET response=?,http_status=?,request_id=?,finished_ns=? WHERE key=?',
                   (raw, status, rid, ended, request.key))
        if status != 200 or raw is None:
            raise OSError(f'Responses HTTP {status} without usable body; held for signed review')
        db.execute('BEGIN IMMEDIATE')
        try:
            result = _settle(db, request.key, request.wire, request.body, request.allowance, request.reserve, raw,
                             (request.started, ended, request.client_id, status, rid, None))
            db.commit()
            return result
        finally:
            if db.in_transaction:
                db.rollback()

    def _record_usage(self, identity, request, reply, cost):
        module, _, _, _, _, _, _, panel, model, effort = identity[:10]
        group = '/'.join((model, effort, 'H4' if self.phase == 'h4' else panel or module))
        stats = self.stats[group]
        stats['requests'] += 1
        stats['reservations_nano'] += request.reserve
        stats['peak_reservation_nano'] = max(stats['peak_reservation_nano'], request.reserve)
        if identity[-1] == 1:
            stats['initial_request_bytes'] += len(request.wire)
        if self.policy is None:
            usage = reply['usage']
            stats['charged_nano'] += cost
            stats['input_tokens'] += usage['input_tokens']
            stats['output_tokens'] += usage['output_tokens']
            stats['reasoning_tokens'] += usage['output_tokens_details']['reasoning_tokens']
            if identity[-1] == 1:
                stats['initial_input_tokens'] += usage['input_tokens']

    def _turn(self, identity, request):
        key, wire, body = request.key, request.wire, request.body
        if self._row is not None and self._row[0] <= request.seq:
            seq, expected, held, charge, packed, raw, rid, digest, *stamps = self._row
            if seq != request.seq or expected != key or request.reserve != held or zlib.decompress(packed) != wire:
                raise ValueError('replay key or request bytes differ')
            reply, cost = _response(raw, body, request.allowance, self.policy is not None)
            if (charge != cost or rid != reply['id']
                    or digest != _digest(key, request.reserve, charge, wire, raw, stamps if self.policy is None else ())):
                raise ValueError('corrupt response or accounting')
            self._row = next(self._stored, None)
            if not self.recording:
                self._record_usage(identity, request, reply, cost)
            return reply, digest
        if self._sealed:
            raise ValueError('missing scheduled response from sealed phase')
        if not self.recording:
            raise EndOfPhase('missing scheduled response from interrupted phase')
        if self.policy is not None:
            reply = self.script(body)
            raw = encode(reply)
            digest = _digest(key, request.reserve, 0, wire, raw)
            self.db.execute('INSERT INTO calls(seq,key,phase,reservation,charge,request,response,response_id,digest)'
                            ' VALUES(?,?,?,?,?,?,?,?,?)',
                            (request.seq, key, self.phase, request.reserve, 0, zlib.compress(wire, 1), raw, reply['id'], digest))
            return reply, digest
        if request.seq in self._cleared:
            if self.resubmit[request.seq] != (sha256(key.encode()).hexdigest(), sha256(wire).hexdigest()):
                raise ValueError('next request differs from signed non-execution')
            self._cleared.remove(request.seq)
        return (yield request)

    def conversation(self, slot, job):
        """A stable logical position never depends on wall-clock completion order."""
        identity, body = next(job)
        digests = bytearray()
        while True:
            seq = self._offset + slot * TURNS + identity[-1]
            wire = encode(body)
            request = dispatch.Request(seq, encode(identity).decode(), body, wire, *quote(body, wire))
            reply, digest = yield from self._turn(identity, request)
            digests.extend(digest)
            try:
                identity, body = job.send(reply)
            except StopIteration as done:
                return done.value, digests

    def _serial(self, jobs, partial):
        for slot, (_, job) in enumerate(jobs):
            try:
                next(self.conversation(slot, job))
            except StopIteration as done:
                yield done.value
            except EndOfPhase:
                if not partial:
                    raise
                # A slower earlier lane may be missing a turn even though later
                # episodes are complete. Consume and verify all remaining rows.
                yield None, b''
            else:
                raise RuntimeError('network request outside concurrent collector')

    def episodes(self, jobs, *, partial=False):
        if self.recording and self.post is not None:
            results = dispatch.collect(self, jobs)
        else:
            results = self._serial(jobs, partial)
        with closing(results):
            for value, digests in results:
                self._hash.update(digests)
                self._count += len(digests) // DIGEST_SIZE
                yield value

    def finish(self, result_digest):
        if self._row is not None or self._cleared:
            raise ValueError('unconsumed response')
        self._hash.update(result_digest)
        seal = self._hash.hexdigest(), self._count
        saved = self.db.execute('SELECT digest,calls FROM seals WHERE phase=?', (self.phase,)).fetchone()
        if saved is None and self.recording:
            self.db.execute('INSERT INTO seals VALUES(?,?,?)', (self.phase, *seal))
        elif saved != seal:
            raise ValueError('phase digest or call count mismatch')
        return seal[0]

    def prefix(self, identity):
        packed, raw = self.db.execute('SELECT request,response FROM calls WHERE key=?',
                                      (encode(identity).decode(),)).fetchone()
        body = decode(zlib.decompress(packed))
        body['input'].extend(decode(raw)['output'])
        return body

    def summary(self):
        calls, spent, held = self.db.execute('SELECT count(*),coalesce(sum(charge),0),count(*)-count(charge) FROM calls').fetchone()
        if held or calls != sum(s['requests'] for s in self.stats.values()) or spent != sum(
                s['charged_nano'] for s in self.stats.values()):
            raise RuntimeError('not all calls reconciled')
        return {'requests': calls, 'charged_usd': (spent + self.losses) / NANO, 'cap_usd': self.limit / NANO,
                'unusable_charge_nano': self.losses, 'terminal': self.terminal,
                'incidents': self.db.execute('SELECT count(*) FROM resolutions').fetchone()[0],
                'held_nano': 0, 'reservations_usd': sum(s['reservations_nano'] for s in self.stats.values()) / NANO,
                'by_setting_and_module': dict(self.stats)}
