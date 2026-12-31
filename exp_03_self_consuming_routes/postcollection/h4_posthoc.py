"""Offline exploratory H4: lock the masked author audit, then compare and link.

Separate from the failed H4-M gate. Nothing here creates a human adjudication,
updates the parent study, sends a request or exports individual votes.
"""

import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sqlite3
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..confirmatory import custody
from ..confirmatory.contract import encode
from ..h4m import adapters, analysis, collection, journal, linkage, panel, transport
from . import h4_blind as blind

OUT = blind.PRIVATE / 'posthoc'
BINARY = ('EXTERNAL', 'NOT_EXTERNAL')


def author_labels(raw, sample):
    """Require the exact 100 presented rows, in order, and literal category values."""
    with ZipFile(BytesIO(raw)) as book:
        doc = ET.fromstring(book.read('content.xml'))
    sheet, = doc.findall('.//{*}spreadsheet/{*}table')
    rows = sheet.findall('.//{*}table-row')
    if len(rows) != 105 or len(sample) != 100:
        raise ValueError('expected the completed one-sheet author audit')
    labels = {}
    for i, (row, expected) in enumerate(zip(rows[5:], sample, strict=True), 1):
        cells = list(row)[:4]
        if any(k.endswith(('}formula', '}number-columns-repeated', '}number-rows-repeated'))
               for node in (row, *cells) for k in node.attrib):
            raise ValueError(f'nonliteral or repeated cell on row {i}')
        values = ['\n'.join(''.join(p.itertext()) for p in c.findall('{*}p')) for c in cells]
        if (len(values) != 4 or values[:3] != [str(i), expected['status'], expected['summary']]
                or values[3] not in panel.LABELS):
            raise ValueError(f'changed masked row or missing/invalid code at item {i}')
        labels[expected['id']] = values[3]
    return labels


def lock(rows):
    raw = blind.BOOK.with_suffix('.ods').read_bytes()
    sample = blind.sample(rows)
    labels = author_labels(raw, sample)
    data = custody.document({'locked_utc': datetime.now(timezone.utc).isoformat(),
                             'ods_sha256': sha256(raw).hexdigest(), 'sample_sha256': journal.digest(sample),
                             'codes': labels})
    OUT.mkdir(mode=0o700, exist_ok=False)
    collection._save(OUT / 'submission.ods', raw)
    collection._save(OUT / 'author.json', data)
    print('Locked', len(labels), 'masked labels; SHA-256:', sha256(data).hexdigest())


def locked(rows, digest):
    raw = collection._private(OUT / 'author.json')
    if sha256(raw).hexdigest() != digest:
        raise ValueError('author lock mismatch')
    entry = json.loads(raw)
    saved = collection._private(OUT / 'submission.ods')
    chosen = blind.sample(rows)
    if (sha256(saved).hexdigest() != entry['ods_sha256'] or journal.digest(chosen) != entry['sample_sha256']
            or author_labels(saved, chosen) != entry['codes']):
        raise ValueError('changed submission')
    return entry


def replay(db, rows):
    """Authenticate raw replies, reprice every call, and verify each Flash receipt."""
    with blind.Vault(collection.STATE, collection._ORIGINAL, readonly=True) as log:
        log.require_checkpoint(411, blind.CONTROL_HEAD)
        log.take('approval/freeze')
        workspace = log.take('approval/controls')['document']['access']['workspace_sha256']
    cipher = AESGCM(collection._private(blind.PRIVATE / 'blind.key'))
    triads = {r['id']: [] for r in rows}
    failures = [Counter() for _ in panel.MODELS]
    totals = list(blind.PRIOR)
    ids = set()
    calls = db.execute('''SELECT judge,item,receipt,evidence,rid,charge,status,generation_status
                          FROM calls ORDER BY judge,item''')
    for j, key, reply, proof, rid, paid, status, generation_status in calls:
        def unseal(blob):
            return cipher.decrypt(blob[:12], blob[12:], encode([j, key]))

        if status != 200 or j != len(triads[key]):
            raise ValueError('missing or duplicate trial')
        packet = transport.decode(unseal(reply))
        vote, reason, inputs, outputs, uid = adapters.parse(j, packet)
        if (uid != rid or (j, uid) in ids or paid != journal.quote(j, inputs, outputs)
                or paid > journal.RESERVES[j] or inputs > journal.INPUT_ALLOWANCE):
            raise ValueError('unreconciled usage or identity')
        ids.add((j, uid))
        totals[j] += paid
        if j == 2:
            if generation_status != 200:
                raise ValueError('missing generation receipt')
            joined = transport.router_proof(unseal(proof), packet, inputs, outputs, uid, workspace)
            for kind, identifier in zip(('router', 'upstream'), joined, strict=True):
                if (kind, identifier) in ids:
                    raise ValueError('duplicate generation identity')
                ids.add((kind, identifier))
        triads[key].append(vote)
        if reason:
            failures[j][reason] += 1
    if any(len(t) != 3 for t in triads.values()) or sum(totals) != blind.status(db)['gross_nano']:
        raise ValueError('incomplete panel')
    return triads, {'gross_nano_including_controls': totals, 'invalid': [dict(c) for c in failures]}


def compare(author, votes, rule, *, binary=False):
    classes = BINARY if binary else panel.LABELS
    table = {k: dict.fromkeys(classes, 0) for k in classes}
    missing = Counter()
    for key, label in author.items():
        t = votes[key]
        prediction = t[rule] if isinstance(rule, int) else panel.resolve(t)[rule]
        if binary:
            label = BINARY[int(label != 'EXTERNAL')]
            if prediction is not None:
                prediction = BINARY[int(prediction != 'EXTERNAL')]
        if prediction is None:
            missing[label] += 1
        else:
            table[label][prediction] += 1
    n = len(author) - missing.total()
    same = sum(table[c][c] for c in classes)
    chance = sum(sum(table[c].values()) * sum(row[c] for row in table.values()) for c in classes)
    stats = panel._coefficients(n, same, chance) if n else {'observed': None, 'chance': None, 'kappa': None}
    return {'n': n, 'matched': same, 'unresolved_by_author_class': dict(missing),
            'author_by_prediction': table, **stats}


def agreement(author, votes):
    methods = {name: j for j, name in enumerate(panel.MODELS)}
    methods['majority'] = 'majority'
    return {'four_class': {name: compare(author, votes, rule) for name, rule in methods.items()},
            'external': {name: compare(author, votes, rule, binary=True)
                         for name, rule in {**methods, 'binary_first': 'binary_first'}.items()}}


def keep(path, data):
    raw = custody.document(data)
    if not path.exists():
        collection._save(path, raw)
    elif collection._private(path) != raw:
        raise ValueError('existing result differs: ' + path.name)


def open_study(rows, votes, results):
    ledger, report = collection.LIVE / 'study.sqlite3', collection.LIVE / 'report.json'
    masked, groups, review = linkage.replay_parent(ledger, report)
    if masked != rows:
        raise ValueError('parent replay changed the masked worksheet')
    results['review_counts'] = linkage.review_counts(review)
    results['selection'] = review['selection']
    support = {}
    for setting, blocks in groups.items():
        preliminary = analysis.analyze(setting, blocks, votes, draws=0)
        support['/'.join(setting)] = {k: preliminary[k] for k in ('masks_sha256', 'agreement_sha256')}
    keep(OUT / 'support.json', support)
    results['settings'] = {}
    for setting, blocks in groups.items():
        name = '/'.join(setting)
        estimate = analysis.analyze(setting, blocks, votes)
        if any(estimate[k] != v for k, v in support[name].items()):
            raise ValueError('changed support')
        results['settings'][name] = estimate
    keep(OUT / 'aggregate.json', results)
    print('Paired analysis sealed:', results['review_counts'], flush=True)
    packet = linkage.review_packet(ledger, report, review)
    targets = [case for case in packet['cases'] if case['post_trap']]
    if len(targets) != 25 or [tuple(c['cell']) for c in targets] != review['post_trap']:
        raise ValueError('wrong post-trap selection')
    keep(OUT / 'review25.json', targets)
    print('Reconstructed 25 post-trap bases for private review.')


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('action', choices=('lock', 'compare', 'open'))
    cli.add_argument('--author-sha256')
    args = cli.parse_args()
    os.umask(0o077)
    rows = linkage.verified_sheet(collection._private(collection.LIVE / 'worksheet.json'))
    with closing(sqlite3.connect((blind.PRIVATE / 'blind.sqlite3').as_uri() + '?mode=ro', uri=True)) as db:
        blind.check_roster(db, rows)
        if not blind.status(db)['awaiting_author'] or db.execute('SELECT source FROM plan').fetchone() != (
                sha256(Path(blind.__file__).read_bytes()).hexdigest(),):
            raise ValueError('not the completed blind pass')
        if args.action == 'lock':
            return lock(rows)
        entry = locked(rows, args.author_sha256)
        votes, usage = replay(db, rows)
    scores = agreement(entry['codes'], votes)
    keep(OUT / 'agreement.json', scores)
    print('Author agreement:', json.dumps(scores), flush=True)
    print('Reconciled:', usage, flush=True)
    if args.action == 'open':
        open_study(rows, votes, {'scope': blind.NOTE, 'author_sha256': args.author_sha256,
                                'locked_utc': entry['locked_utc'], 'author': scores, 'usage': usage,
                                'agreement': panel.agreement(votes), 'positions': panel.positions(rows, votes)})


if __name__ == '__main__':
    main()
