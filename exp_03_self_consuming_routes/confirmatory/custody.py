"""Verify detached Ed25519 approvals. Signing keys never enter the study process."""

import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key


def public_key(path):
    key = load_pem_public_key(path.read_bytes())
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError('expected Ed25519 public key')
    return key.public_bytes_raw().hex()


def document(data):
    return (json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2) + '\n').encode()


def verify(signer, data, signature):
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(signer)).verify(signature, document(data))
    except (InvalidSignature, TypeError, ValueError) as exc:
        raise ValueError('invalid signed approval') from exc
