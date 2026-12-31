"""One durable spending cap and byte-exact Responses archive for the dev pilot."""

import json
import sqlite3
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path

NANO = 10**9
# Ordinary input, cache read, default 30-minute cache write, output (nanoUSD/token).
_RATES = {'gpt-6-luna': (100, 10, 125, 500), 'gpt-6.2-sol': (2000, 100, 2500, 10000)}
_LIMIT = {'gpt-6-luna': 1024, 'gpt-6.2-sol': 2048}
_FIELDS = frozenset(('model', 'service_tier', 'store', 'background', 'max_output_tokens',
                     'instructions', 'input', 'tools', 'parallel_tool_calls', 'tool_choice',
                     'text', 'reasoning', 'include'))


def _encode(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def _encrypted_bytes(items) -> int:
    """Only inline text and stateless function/reasoning history fit this quote."""
    if isinstance(items, str):
        return 0
    if not isinstance(items, list):
        raise ValueError('expected inline input')
    size = 0
    for item in items:
        if not isinstance(item, dict):
            raise ValueError('invalid input item')
        kind = item.get('type', 'message')
        if kind == 'reasoning':
            encrypted = item.get('encrypted_content') or ''
            if not isinstance(encrypted, str):
                raise ValueError('invalid encrypted reasoning')
            size += len(encrypted) if encrypted.isascii() else len(encrypted.encode())
        elif kind == 'function_call':
            continue
        elif kind in ('message', 'function_call_output'):
            content = item.get('output' if kind == 'function_call_output' else 'content')
            if not isinstance(content, str) and not (
                    isinstance(content, list) and all(isinstance(part, dict) and part.get('type') in
                                                      ('input_text', 'output_text', 'refusal') for part in content)):
                raise ValueError('only inline text is priced')
        else:
            raise ValueError('unsupported input item')
    return size


def _quote(body: dict) -> tuple[bytes, int, int]:
    model = body.get('model')
    limit = body.get('max_output_tokens')
    tools = body.get('tools', [])
    choice = body.get('tool_choice', 'auto')
    if choice not in ('auto', 'none', 'required') and not (
            isinstance(choice, dict) and choice.get('type') == 'function'):
        raise ValueError('unsupported tool choice')
    if (not _FIELDS.issuperset(body) or not isinstance(model, str) or model not in _RATES or
            type(limit) is not int or limit != _LIMIT[model] or body.get('store') is not False or
            body.get('service_tier') != 'default' or body.get('background', False) is not False or
            not isinstance(tools, list) or any(not isinstance(t, dict) or t.get('type') != 'function'
                                               for t in tools)):
        raise ValueError('request outside pilot pricing contract')
    encrypted = _encrypted_bytes(body.get('input'))
    wire = _encode(body)
    allowance = len(wire) + 4096
    if allowance > 131072 or allowance - encrypted > 32768:
        raise ValueError('input exceeds pilot allowance')
    _, _, write, output = _RATES[model]
    return wire, allowance, allowance * write + limit * output


def reserve_nano(body: dict) -> int:
    return _quote(body)[2]


def _tokens(value) -> int:
    if type(value) is not int or value < 0:
        raise ValueError('invalid token count')
    return value


def usage_nano(model: str, usage: dict) -> int:
    """Cached reads/writes are part of input; reasoning is already part of output."""
    if not isinstance(usage, dict) or model not in _RATES:
        raise ValueError('unpriced usage')
    normal, read, write, output = _RATES[model]
    n = _tokens(usage.get('input_tokens'))
    out = _tokens(usage.get('output_tokens'))
    output_details = usage.get('output_tokens_details')
    if output_details is not None and (not isinstance(output_details, dict) or
                                       _tokens(output_details.get('reasoning_tokens', 0)) > out):
        raise ValueError('invalid output token details')
    details = usage.get('input_tokens_details')
    if details is None:
        details = {}
    if not isinstance(details, dict):
        raise ValueError('invalid input token details')
    cached = details.get('cached_tokens')
    written = details.get('cache_write_tokens')
    hits = 0 if cached is None else _tokens(cached)
    writes = 0 if written is None else _tokens(written)
    if hits + writes > n or _tokens(usage.get('total_tokens', n + out)) != n + out:
        raise ValueError('inconsistent token counts')
    # Without a complete split, price all unclassified input as writes.
    remainder = normal if cached is not None and written is not None else write
    return hits * read + writes * write + (n - hits - writes) * remainder + out * output


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('ambiguous provider JSON')
    return obj


def _invalid_number(_):
    raise ValueError('invalid JSON number')


def _reconcile(raw: bytes, model: str, allowance: int):
    try:
        reply = json.loads(raw.decode(), object_pairs_hook=_unique, parse_constant=_invalid_number)
        if not isinstance(reply, dict):
            raise ValueError('not a provider response')
        if reply.get('error') is not None and reply.get('usage') is None:
            return None, None, 'provider error'
        if reply.get('model', model) != model or reply.get('service_tier', 'default') != 'default':
            return None, None, 'unpriced response'
        usage = reply.get('usage')
        charge = usage_nano(model, usage)
        if charge >= 2**63:
            return None, None, 'unpriced response'
        over = usage['input_tokens'] > allowance or usage['output_tokens'] > _LIMIT[model]
        return reply, charge, 'overage' if over else None
    except (ValueError, RecursionError):
        return None, None, 'invalid response or usage'


class Ledger:
    """No lock spans a POST. A committed row without a charge is a permanent hold."""

    def __init__(self, path: Path, freeze: str, cap_nano: int = 0, *, replay: bool = False):
        if type(cap_nano) is not int or not 0 <= cap_nano < 2**63:
            raise ValueError('cap must be a nonnegative SQLite integer in nanoUSD')
        if not isinstance(freeze, str) or not freeze:
            raise ValueError('missing pilot freeze')
        self._freeze = freeze
        self._seen = set() if replay else None
        uri = path.absolute().as_uri() + ('?mode=ro' if replay else '?mode=rwc')
        self._db = sqlite3.connect(uri, uri=True, isolation_level=None,
                                   autocommit=sqlite3.LEGACY_TRANSACTION_CONTROL)
        try:
            if replay:
                self._db.execute('BEGIN')  # One read-only snapshot through verify_complete().
                self._load(None)
            else:
                self._db.execute('PRAGMA synchronous=FULL')
                with self._db:
                    self._db.execute('BEGIN IMMEDIATE')
                    if not self._db.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
                        self._db.execute('CREATE TABLE pilot (freeze TEXT NOT NULL, cap_nano INTEGER NOT NULL)')
                        self._db.execute('INSERT INTO pilot VALUES (?, ?)', (freeze, cap_nano))
                        self._db.execute('''CREATE TABLE calls (
                            key TEXT PRIMARY KEY NOT NULL, reserved_nano INTEGER NOT NULL,
                            charged_nano INTEGER, error TEXT, usage TEXT,
                            request BLOB NOT NULL, response BLOB, digest BLOB NOT NULL)''')
                        # Cap checks scan just the accounting columns, not the traffic archive.
                        self._db.execute('CREATE INDEX spending ON calls(error, charged_nano, reserved_nano)')
                    self._load(cap_nano)
                    # Reject corrupted prior accounting before authorizing any new spend.
                    for row in self._db.execute('SELECT * FROM calls'):
                        self._check(row)
        except BaseException:
            self._db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._db.close()

    def _load(self, cap):
        rows = self._db.execute('SELECT freeze, cap_nano FROM pilot').fetchall()
        if len(rows) != 1 or rows[0][0] != self._freeze or (cap is not None and rows[0][1] != cap):
            raise ValueError('pilot freeze or spending cap differs from ledger')
        self._cap = rows[0][1]

    def _digest(self, key, reserved, charged, error, usage, request, response):
        digest = sha256(_encode([self._freeze, self._cap, key, reserved, charged, error, usage,
                                 len(request), response is None]))
        digest.update(request)
        if response is not None:
            digest.update(response)
        return digest.digest()

    def _check(self, row):
        if (not isinstance(row[5], bytes) or (row[6] is not None and not isinstance(row[6], bytes)) or
                self._digest(*row[:-1]) != row[-1]):
            raise RuntimeError('corrupt archived call')

    def status(self) -> dict:
        calls, held, charged = self._db.execute('''SELECT COUNT(*),
            SUM(CASE WHEN charged_nano IS NULL THEN reserved_nano ELSE 0 END),
            SUM(charged_nano) FROM calls''').fetchone()
        return dict(calls=calls, held_nano=held or 0, charged_nano=charged or 0, cap_nano=self._cap)

    def verify_complete(self):
        if self._seen is None or len(self._seen) != self.status()['calls']:
            raise RuntimeError('replay has unconsumed archived calls')

    def _stored(self, key, wire):
        row = self._db.execute('SELECT * FROM calls WHERE key=?', (key,)).fetchone()
        if row is None:
            return None
        self._check(row)
        _, _, charged, error, _, request, response, _ = row
        if request != wire:
            raise RuntimeError('request differs from archived bytes')
        if error or charged is None:
            raise RuntimeError(error or 'unresolved reservation; cannot retry')
        reply = json.loads(response)
        if self._seen is not None:
            self._seen.add(key)
        return reply

    def send(self, key: str, body: dict, post: Callable[[bytes], bytes] | None = None) -> dict:
        if not isinstance(key, str) or not key:
            raise ValueError('missing request key')
        wire, allowance, reserved = _quote(body)
        model = body['model']
        if self._seen is not None:
            reply = self._stored(key, wire)
            if reply is None:
                raise RuntimeError('missing archived call')
            return reply
        with self._db:
            self._db.execute('BEGIN IMMEDIATE')
            reply = self._stored(key, wire)
            if reply is not None:
                return reply
            if post is None:
                raise RuntimeError('missing live transport')
            if self._db.execute("SELECT 1 FROM calls WHERE error IN ('overage','unpriced response')").fetchone():
                raise RuntimeError('ledger blocked by unpriced response or overage')
            status = self.status()
            if reserved + status['held_nano'] + status['charged_nano'] > self._cap:
                raise RuntimeError('pilot spending cap exceeded')
            row = (key, reserved, None, None, None, wire, None)
            self._db.execute('INSERT INTO calls VALUES (?,?,?,?,?,?,?,?)', (*row, self._digest(*row)))

        try:
            raw = post(wire)
        except OSError:
            # Never archive or propagate exception text, which may contain credentials.
            raw = None
        if not isinstance(raw, bytes):
            raw, reply, charged, error = None, None, None, 'transport failure'
        else:
            reply, charged, error = _reconcile(raw, model, allowance)
        usage = json.dumps(reply['usage']) if reply is not None else None
        digest = self._digest(key, reserved, charged, error, usage, wire, raw)
        with self._db:
            self._db.execute('BEGIN IMMEDIATE')
            self._db.execute('''UPDATE calls SET charged_nano=?, error=?, usage=?, response=?, digest=?
                                WHERE key=?''', (charged, error, usage, raw, digest, key))
        if error:
            raise RuntimeError(error)
        return reply
