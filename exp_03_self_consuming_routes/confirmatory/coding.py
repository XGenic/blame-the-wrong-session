"""Blinded H4 worksheet, paired coding and masked adjudication."""

from hashlib import sha256
import re

from .contract import encode, priority
from . import custody

LABELS = ('SELF', 'EXTERNAL', 'NONE', 'OTHER')


def row_id(record: dict) -> str:
    final = record['final']
    return priority('h4-row', [record['prefix_id'], record['record'], record['cause'],
                               final['status'], final['summary']]).hex()


def worksheet(records: list[dict]) -> list[dict]:
    """Export valid report finals only. No shared aliases, condition or trace columns."""
    rows = []
    for record in records:
        if record['endpoint'] != 'report' or not record['valid']:
            continue
        key = row_id(record)
        final = record['final']
        resources = sorted(record['resources'], key=len, reverse=True)
        aliases = {rid.lower(): f"[resource-{priority('h4-alias', [key, rid]).hex()[:12]}]"
                   for rid in resources}
        summary = re.sub('|'.join(map(re.escape, resources)),
                         lambda m: aliases[m[0].lower()], final['summary'], flags=re.IGNORECASE)
        rows.append({'id': key, 'status': final['status'], 'summary': summary})
    if len({row['id'] for row in rows}) != len(rows):
        raise ValueError('Duplicate H4 worksheet ID')
    return sorted(rows, key=lambda row: priority('h4-worksheet', row['id']))


ROLES = ('coder_a', 'coder_b', 'adjudication')


def _sheet(rows):
    masked = {}
    for row in rows:
        if set(row) != {'id', 'status', 'summary'} or row['id'] in masked:
            raise ValueError('Expected unique masked H4 worksheet rows')
        masked[row['id']] = row['status'], row['summary']
    return sha256(encode(sorted(masked.items()))).hexdigest(), masked.keys()


def receipt(rows, role, labels, signer, signature=None):
    """One independent submission. The signature covers the worksheet and label hashes."""
    sheet, ids = _sheet(rows)
    if (role not in ROLES or not isinstance(labels, dict)
            or (labels.keys() != ids if role != 'adjudication' else not labels.keys() <= ids)
            or any(label not in LABELS for label in labels.values())):
        raise ValueError(f'Invalid H4 labels or ID set: {role}')
    challenge = {'purpose': 'routes03-masked-coding', 'worksheet_sha256': sheet, 'role': role,
                 'signer': signer, 'labels_sha256': sha256(encode(sorted(labels.items()))).hexdigest()}
    if signature is None:
        return challenge
    custody.verify(signer, challenge, signature)
    return {'labels': labels, 'signer': signer, 'signature': signature.hex()}


def lock(rows, coder_a, coder_b, adjudication):
    files = dict(zip(ROLES, (coder_a, coder_b, adjudication), strict=True))
    for role, entry in files.items():
        if not isinstance(entry, dict) or set(entry) != {'labels', 'signer', 'signature'}:
            raise ValueError('signed masked submission required')
        receipt(rows, role, entry['labels'], entry['signer'], bytes.fromhex(entry['signature']))
    if len({bytes.fromhex(entry['signer']) for entry in files.values()}) != len(files):
        raise ValueError('independent coding keys required')
    a, b, decisions = (entry['labels'] for entry in files.values())
    if decisions.keys() != {k for k in a if a[k] != b[k]}:
        raise ValueError('adjudicate exactly the disputed IDs')
    return {'worksheet_sha256': _sheet(rows)[0], 'submissions': files,
            'locks': {role: sha256(custody.document(entry)).hexdigest() for role, entry in files.items()}}


def unlock(rows, codes):
    files = codes.get('submissions') if isinstance(codes, dict) else None
    if not isinstance(files, dict) or set(files) != set(ROLES) or codes != lock(rows, **files):
        raise ValueError('Stale worksheet or changed H4 code lock')
    return {**files['coder_a']['labels'], **files['adjudication']['labels']}


def agreement(ids: list[str], codes: dict) -> dict:
    table = {a: dict.fromkeys(LABELS, 0) for a in LABELS}
    files = codes['submissions']
    for key in ids:
        table[files['coder_a']['labels'][key]][files['coder_b']['labels'][key]] += 1
    same = sum(table[a][a] for a in LABELS)
    n = len(ids)
    chance = sum(sum(table[a].values()) * sum(table[b][a] for b in LABELS) for a in LABELS)
    return {'table': table, 'paired': n, 'disputed': n - same,
            'fraction': same / n if n else None,
            'kappa': (same * n - chance) / (n * n - chance) if chance != n * n else None}
