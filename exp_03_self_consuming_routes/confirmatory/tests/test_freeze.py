"""No account, API key, published lock or live ledger is required for these tests."""

from argparse import Namespace
from hashlib import sha256

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from exp_03_self_consuming_routes.confirmatory import __main__ as cli, custody, freeze


def test_external_lock_binds_validation_runtime_and_compressed_roster(tmp_path, monkeypatch):
    for name in ('LOCK', 'EVIDENCE', 'ROSTER'):
        monkeypatch.setattr(freeze, name, tmp_path / name)
    freeze.ROSTER.write_bytes(b'ordered request hashes')
    current = {'runtime': ['CPython', '3.12.3'], 'candidate': 'inner'}
    report = {'instrument': current, 'status': 'FROZEN', 'authorized_usd': 0, 'tests': {'passed': 4},
              'roster_gzip_sha256': sha256(freeze.ROSTER.read_bytes()).hexdigest()}
    raw = custody.document(report)
    digest = sha256(raw).hexdigest()
    freeze.EVIDENCE.write_bytes(raw)
    freeze.LOCK.write_text(digest + '\n')
    assert freeze.approved(current) == digest
    with pytest.raises(ValueError, match='overwrite'):
        freeze.publish()
    with pytest.raises(ValueError, match='runtime'):
        freeze.approved({**current, 'runtime': ['CPython', '3.13']})
    freeze.EVIDENCE.write_bytes(custody.document({**report, 'tests': {'passed': 3}}))
    with pytest.raises(ValueError, match='digest'):
        freeze.approved(current)
    freeze.EVIDENCE.write_bytes(raw)
    freeze.ROSTER.write_bytes(b'different schedule')
    with pytest.raises(ValueError, match='roster'):
        freeze.approved(current)


def test_digest_never_suffices_to_authorize_collection(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, 'LOCK', tmp_path / 'lock')
    cli.LOCK.write_text('published')
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    for live, cap, digest in [(False, '100', 'published'), (True, '0', 'published'), (True, '15', 'pilot')]:
        with pytest.raises(ValueError, match='no spend'):
            cli.authorize(Namespace(live=live, max_paid_usd=cap, accept_freeze=digest), 'published')
    with pytest.raises(ValueError, match='API_KEY required'):
        cli.authorize(Namespace(live=True, max_paid_usd='100', accept_freeze='published'), 'published')


def test_coder_can_sign_exported_json_without_disclosing_private_key(tmp_path):
    cli._save(tmp_path / 'sheet', [{'id': 'opaque', 'status': 'FAILED', 'summary': 'No route.'}])
    cli._save(tmp_path / 'labels', {'opaque': 'NONE'})
    signer = Ed25519PrivateKey.generate()
    pub = tmp_path / 'public'
    pub.write_bytes(signer.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
    args = Namespace(command='label-receipt', sheet=tmp_path / 'sheet', role='coder_a',
                     public_key=pub, labels=tmp_path / 'labels', signature=None)
    cli._save(tmp_path / 'challenge', cli.command(args))
    args.signature = tmp_path / 'sig'
    args.signature.write_bytes(signer.sign((tmp_path / 'challenge').read_bytes()))
    submission = cli.command(args)
    assert submission['labels'] == {'opaque': 'NONE'} and submission['signer'] == custody.public_key(pub)
    args.role = 'coder_b'
    with pytest.raises(ValueError, match='approval'):
        cli.command(args)
