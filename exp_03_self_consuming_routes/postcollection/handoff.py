"""Local coordinator for independent H4 coding. Never submits requests or unmasks outcomes.

Run status first. Register three people after verifying identities and fingerprints.
Send each primary reviewer only their own outgoing folder. For each labels.json,
prepare a receipt, send REVIEW.json back to that person, then deposit their detached
signature. Only after BOTH deposits, run disputes and repeat with the adjudicator.
Lock verifies all three registered signers. Coded replay is a separate decision.
"""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import sys

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from ..confirmatory import archive, coding, custody, freeze, instrument
from .audit import LIVE, LOCK

ROOT = LIVE.parent / 'h4-review'
SHEET = '8d7cae32521e8e3d9ccd682ddc76b24453e6f4f06d38fdd95943c2c7c36e5676'
OPERATOR = 'cd9fd41b4c136915313992bc1f013ddd64d6705ad8ee8710152ba0585bcdf259'
A, B, ADJ = coding.ROLES


def _read(path):
    return archive.decode(path.read_bytes())


def _save(path, value):
    with path.open('xb') as out:
        out.write(custody.document(value))
    return path


def _registry(path):
    entries = _read(path)
    if not isinstance(entries, dict) or set(entries) != set(coding.ROLES):
        raise ValueError('Register exactly coder_a, coder_b and adjudication together')
    people = set()
    signers = set()
    result = {}
    for role in coding.ROLES:
        entry = entries[role]
        if (not isinstance(entry, dict) or set(entry) != {'identity', 'public_key', 'fingerprint'}
                or not all(isinstance(value, str) for value in entry.values())):
            raise ValueError('Each role needs identity, public_key (PEM path), fingerprint (verified SHA-256)')
        identity = ' '.join(entry['identity'].split())
        signer = custody.public_key(path.parent / entry['public_key'])
        raw = bytes.fromhex(signer)
        der = Ed25519PublicKey.from_public_bytes(raw).public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
        fingerprint = sha256(der).hexdigest()
        if fingerprint != entry['fingerprint'].strip().lower():
            raise ValueError('Out-of-band fingerprint mismatch: ' + role)
        if not identity or identity.casefold() in people or signer in signers or sha256(raw).hexdigest() == OPERATOR:
            raise ValueError('Need distinct verified people and keys; operator cannot participate')
        people.add(identity.casefold())
        signers.add(signer)
        result[role] = dict(identity=identity, signer=signer, fingerprint=fingerprint)
    return result


class Handoff:
    def __init__(self, root, rows):
        self.root = root
        self.rows = rows
        self.digest, _ = coding._sheet(rows)
        self.registry = root / 'registry.json'

    def register(self, path):
        people = _registry(path)
        self.root.mkdir(mode=0o700)
        _save(self.registry, dict(worksheet_sha256=self.digest, reviewers=people))
        for role in coding.ROLES:
            (self.root/role).mkdir(mode=0o700)
        for role in (A, B):
            self._packet(role, self.rows)

    def _signer(self, role):
        record = _read(self.registry)
        if record['worksheet_sha256'] != self.digest:
            raise ValueError('Registered worksheet differs')
        return record['reviewers'][role]['signer']

    def _packet(self, role, rows):
        folder = self.root/'outgoing'/role
        folder.mkdir(mode=0o700, parents=True)
        with (folder/'review.py').open('xb') as stream:
            stream.write(Path(__file__).with_name('review.py').read_bytes())
        _save(folder/'worksheet.json', rows)
        print('Private packet:', folder)

    def _verified(self, role):
        entry = _read(self.root/role/'submission.json')
        if entry['signer'] != self._signer(role):
            raise ValueError('Signer differs from the registered reviewer: ' + role)
        return coding.receipt(self.rows, role, entry['labels'], entry['signer'], bytes.fromhex(entry['signature']))

    def _disputes(self):
        # Authenticate both signed deposits before any comparison. Never
        # distribute identities, labels, agreement counts or non-disputed rows.
        a, b = (self._verified(role)['labels'] for role in (A, B))
        return [r for r in self.rows if a[r['id']] != b[r['id']]]

    def disputes(self):
        self._packet(ADJ, self._disputes())

    def _challenge(self, role, labels):
        signer = self._signer(role)
        if not isinstance(labels, dict) or not all(isinstance(v, str) for v in labels.values()):
            raise ValueError('Expected a JSON object mapping worksheet IDs to codes')
        if role == ADJ:
            rows = self._disputes()
            if _read(self.root/'outgoing'/role/'worksheet.json') != rows or set(labels) != {r['id'] for r in rows}:
                raise ValueError('Adjudicate precisely the disputed IDs')
        # The adjudicator signs over the original worksheet commitment, not
        # the hash of the smaller packet, including for an empty dispute set.
        return coding.receipt(self.rows, role, labels, signer)

    def prepare(self, role, path):
        labels = _read(path)
        challenge = self._challenge(role, labels)
        folder = self.root/role
        _save(folder/'labels.json', labels)
        print('Return to this reviewer only:', _save(folder/'REVIEW.json', challenge))

    def deposit(self, role, path):
        folder = self.root/role
        labels = _read(folder/'labels.json')
        challenge = self._challenge(role, labels)
        if custody.document(challenge) != (folder/'REVIEW.json').read_bytes():
            raise ValueError('Receipt changed since preparation')
        submission = coding.receipt(self.rows, role, labels, challenge['signer'], path.read_bytes())
        print('Signed deposit:', _save(folder/'submission.json', submission))

    def lock(self):
        submissions = [self._verified(role) for role in coding.ROLES]
        result = coding.lock(self.rows, *submissions)
        print('Verified code lock:', _save(self.root/'LOCKED.json', result))

    def status(self):
        print(f'Masked worksheet: {len(self.rows)} rows; coding SHA-256 {self.digest}')
        if not self.registry.exists():
            print('Awaiting three independently verified people and public keys. No packets issued.')
            return
        for role in coding.ROLES:
            folder = self.root/role
            state = 'registered'
            if (folder/'submission.json').exists():
                self._verified(role)
                state = 'signed deposit verified'
            elif (folder/'REVIEW.json').exists():
                state = 'awaiting signature'
            elif (self.root/'outgoing'/role/'worksheet.json').exists():
                state = 'packet prepared'
            print(role, state)
        path = self.root/'LOCKED.json'
        if path.exists():
            if _read(path) != coding.lock(self.rows, *(self._verified(role) for role in coding.ROLES)):
                raise ValueError('Saved lock does not match the registered deposits')
            print('Signed code lock verified; this command does not unmask outcomes.')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('status')
    register = commands.add_parser('register', help='register once and prepare two private packets')
    register.add_argument('file', type=Path, help='private JSON keyed by coder_a, coder_b, adjudication; each has '
                          'identity, public_key (relative PEM path), fingerprint (DER SHA-256 hex)')
    register.add_argument('--verified-independent', required=True, action='store_true',
                          help='attest all three are independent, blinded, not the operator, and identities and '
                               'key fingerprints were independently checked before distribution')
    for action, name in [('prepare', 'labels.json'), ('deposit', 'REVIEW.sig')]:
        sub = commands.add_parser(action)
        sub.add_argument('role', choices=coding.ROLES)
        sub.add_argument('file', type=Path, metavar=name)
    commands.add_parser('disputes', help='issue only the masked disagreements to the adjudicator')
    commands.add_parser('lock', help='save the verified three-person lock without unblinding')
    args = parser.parse_args()
    os.umask(0o077)
    raw = (LIVE/'worksheet.json').read_bytes()
    if freeze.approved(instrument.manifest()) != LOCK or sha256(raw).hexdigest() != SHEET:
        raise ValueError('Freeze or original masked worksheet mismatch')
    handoff = Handoff(ROOT, archive.decode(raw))
    if args.action == 'register':
        handoff.register(args.file)
    elif args.action in ('prepare', 'deposit'):
        getattr(handoff, args.action)(args.role, args.file)
    else:
        getattr(handoff, args.action)()


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError) as error:
        sys.exit(str(error))
