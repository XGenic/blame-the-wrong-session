"""Private append-only event stream with local digest checkpoints, not an independent witness."""

import fcntl
from hashlib import sha256
import os
from pathlib import Path
import stat
from time import time_ns

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..confirmatory.archive import decode
from ..confirmatory.contract import encode
from .journal import check_path, digest


def _sync_directory(path):
    directory = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def _private(stream):
    info = os.fstat(stream.fileno())
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_nlink != 1:
        raise ValueError('insecure evidence location')


def _persist(stream, raw):
    if stream.write(raw) != len(raw):
        raise OSError('short checkpoint write')
    os.fsync(stream.fileno())


class Vault:
    """Check the entire prefix before use. A partial write or missing checkpoint blocks all work."""

    def __init__(self, local: Path, candidate: str, *, create=False, readonly=False, window=None):
        check_path(local)
        info = local.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('private custody directory required')
        self.candidate = candidate
        self.path = local / 'panel.events'
        self.anchor = local / 'routes03-h4m.checkpoints'
        self._create = create
        self._readonly = readonly
        self._window = window
        self._events = []
        self.at = 0
        self.head = digest(['routes03/h4m/ledger-v5', candidate])
        self._last = 0

    def __enter__(self):
        flags = os.O_NOFOLLOW
        if self._readonly:
            mode = 'rb'
        else:
            mode = 'r+b'
            flags |= os.O_RDWR | os.O_APPEND
            if self._create:
                flags |= os.O_CREAT | os.O_EXCL
        self._checkpoints = os.fdopen(os.open(self.anchor, flags, 0o600), mode, buffering=0)
        try:
            fcntl.flock(self._checkpoints, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._log = os.fdopen(os.open(self.path, flags, 0o600), mode, buffering=0)
            fcntl.flock(self._log, fcntl.LOCK_EX | fcntl.LOCK_NB)
            _private(self._log)
            _private(self._checkpoints)
            if self._create:
                _sync_directory(self.path)
            self._load()
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *exc):
        if hasattr(self, '_log'):
            self._log.close()
        self._checkpoints.close()

    def _load(self):
        head = self.head
        self._size = 0
        # The checkpoint stream is fixed-width; missing, truncated and extra records all fail.
        anchors = self._checkpoints.read()
        with self.path.open('rb') as records:
            for index, line in enumerate(records):
                if not line.endswith(b'\n'):
                    raise ValueError('partial event')
                event = decode(line)
                tag, ts, payload = event
                if type(ts) is not int or ts <= self._last:
                    raise ValueError('stale event timestamp')
                self._check_time(tag, ts)
                self._last = ts
                head = sha256(bytes.fromhex(head) + line).hexdigest()
                if anchors[index * 32:index * 32 + 32] != bytes.fromhex(head):
                    raise ValueError('divergent local checkpoint')
                self._events.append((tag, ts, payload, head))
                self._size += len(line)
        if len(anchors) != len(self._events) * 32:
            raise ValueError('stale or forked local evidence')
        self._guard()

    def _check_time(self, tag, ts):
        # Incoming responses must be staged even if authority elapsed in flight.
        if self._window is not None and tag not in ('response', 'generation'):
            start, end = self._window
            if not start <= ts // 1_000_000_000 < end:
                raise ValueError('event outside signed window')

    def require_checkpoint(self, count, head):
        """Reject a shorter or different authenticated prefix before dispatch."""
        if not 0 < count <= len(self._events) or self._events[count - 1][3] != head:
            raise ValueError('wrong amendment checkpoint')

    def require_analysis(self):
        """A read-only action cannot initiate an unsealed join, even with a signed opening."""
        remaining = tuple(event[0] for event in self._events[self.at:])
        sealed = ('analysis/support', 'analysis/private')
        if remaining not in (sealed, (*sealed, 'approval/review')):
            raise ValueError('missing verified analysis or review authority')

    def _guard(self):
        for stream, path, size in ((self._log, self.path, self._size),
                                   (self._checkpoints, self.anchor, 32 * len(self._events))):
            current = os.fstat(stream.fileno())
            if (not os.path.samestat(current, path.lstat()) or current.st_size != size or current.st_nlink != 1
                    or current.st_mode & 0o077):
                raise ValueError('changed custody checkpoint')

    @property
    def last_ns(self):
        """Time of the most recently consumed event, not the unread tail on replay."""
        return self._events[self.at - 1][1] if self.at else 0

    @property
    def last_second(self):
        return self.last_ns // 1_000_000_000

    @property
    def next(self):
        return self._events[self.at][0] if self.at < len(self._events) else None

    def take(self, tag, cipher=None):
        if self.next != tag:
            raise ValueError('wrong or missing custody stage')
        _, ts, data, head = self._events[self.at]
        if cipher is not None:
            sealed = bytes.fromhex(data)
            data = decode(cipher.decrypt(sealed[:12], sealed[12:], encode([self.head, tag, ts])))
        self.at += 1
        self.head = head
        return data

    def append(self, tag, data, cipher: AESGCM | None = None):
        if self._readonly or self.at != len(self._events):
            raise ValueError('would overwrite an existing receipt')
        self._guard()
        ts = time_ns()
        if ts <= self._last:
            raise ValueError('clock rollback')
        self._check_time(tag, ts)
        if cipher is not None:
            nonce = os.urandom(12)
            data = (nonce + cipher.encrypt(nonce, encode(data), encode([self.head, tag, ts]))).hex()
        line = encode([tag, ts, data]) + b'\n'
        head = sha256(bytes.fromhex(self.head) + line).digest()
        for stream, raw in ((self._log, line), (self._checkpoints, head)):
            _persist(stream, raw)
        self._events.append((tag, ts, data, head.hex()))
        self._size += len(line)
        self.at += 1
        self.head = head.hex()
        self._last = ts
        self._guard()
