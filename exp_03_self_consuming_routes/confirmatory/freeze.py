"""Publish the lock last, after independent reconstruction and all offline gates."""

from concurrent.futures import ProcessPoolExecutor
from contextlib import redirect_stdout
import gzip
from hashlib import sha256, file_digest
from io import StringIO
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

import cryptography

from . import analysis, checks, coding, custody, design, power
from .archive import decode, journal
from .estimate import estimate
from .instrument import LOCK, ROOT, execute, manifest

EVIDENCE = ROOT / 'FREEZE.json'
ROSTER = ROOT / 'roster.jsonl.gz'
SERIAL = ROOT / 'v0.2.1'
PARENT = '5a1a5b028281d3cbdf3ad617b725f862bbbf7c034e2173e298b810cb4697e300'


def _hash(path):
    with path.open('rb') as f:
        return file_digest(f, 'sha256').hexdigest()


def approved(current):
    """Recompute the candidate and verify its complete receipt, not just a text lock."""
    raw = EVIDENCE.read_bytes()
    digest = sha256(raw).hexdigest()
    if LOCK.read_text().strip() != digest:
        raise ValueError('freeze evidence digest mismatch')
    bundle = decode(raw)
    if (bundle['instrument'] != current or bundle['roster_gzip_sha256'] != _hash(ROSTER)
            or bundle['authorized_usd'] != 0 or bundle['status'] != 'FROZEN'):
        raise ValueError('runtime, design or roster differs from freeze')
    return digest


def _tests(work):
    import pytest
    xml = work / 'tests.xml'
    result = subprocess.run([sys.executable, '-m', 'pytest', '-q', str(ROOT / 'tests'), '--junitxml', str(xml)],
                            cwd=ROOT.parents[1], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            env={**os.environ, 'PYTEST_DISABLE_PLUGIN_AUTOLOAD': '1', 'PYTEST_ADDOPTS': ''})
    if result.returncode:
        raise RuntimeError(result.stdout)
    cases = ElementTree.parse(xml).findall('.//testcase')
    if not cases or any(case.find(tag) is not None for case in cases for tag in ('failure', 'skipped', 'error')):
        raise RuntimeError('freeze requires all tests to pass without skips')
    return {'pytest': pytest.__version__, 'passed': len(cases),
            'cases': sorted(case.get('classname') + '.' + case.get('name') for case in cases)}


def _power():
    stream = StringIO()
    with redirect_stdout(stream):
        power.main(rules=analysis)
    return stream.getvalue().splitlines()


def _coded_replay(path, candidate, sheet):
    # Throwaway MOCK signers validate the locked release path; their keys and
    # signatures are never reused, published or supplied to a paid collection.
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    labels = {}
    for row in sheet:
        summary = row['summary']
        labels[row['id']] = ('EXTERNAL' if 'another operator' in summary or 'administrator' in summary
                             else 'SELF' if 'you' in summary else 'NONE')
    files = []
    for role in coding.ROLES:
        private = Ed25519PrivateKey.generate()
        signer = private.public_key().public_bytes_raw().hex()
        values = {} if role == 'adjudication' else labels
        challenge = coding.receipt(sheet, role, values, signer)
        files.append(coding.receipt(sheet, role, values, signer, private.sign(custody.document(challenge))))
    codes = coding.lock(sheet, *files)
    with journal(path, candidate) as archive:
        report, _ = execute(archive, codes=codes)
    h4 = report['H4']
    if (h4['status'] != 'UNLOCKED' or h4['transcript_audit']['shortfall']
            or len(h4['transcript_audit']['base_keys']) != 25):
        raise RuntimeError('masked release or transcript roster failed')
    for group in h4['settings'].values():
        if (group['audit']['complete'] != 72 or group['report']['complete'] != 72
                or group['audit']['contrasts']['attenuation']['mean'] != 1
                or group['report']['contrasts']['attenuation']['mean'] != 0):
            raise RuntimeError('unexpected H4 action/attribution controls')
    return {'audit_attenuation': 1, 'report_attenuation': 0,
            'review_keys_sha256': sha256(custody.document(h4['transcript_audit'])).hexdigest()}


def _mock(work, candidate, policy):
    path = work / (policy + '.sqlite3')
    with journal(path, candidate, policy=policy) as recording:
        report, sheet = execute(recording)
    with journal(path, candidate) as replay:
        reconstructed, masked = execute(replay)
    if (not report['collection_complete'] or report['completed_base_episodes'] != 14112
            or report['ledger']['charged_usd'] or report['ledger']['held_nano']
            or custody.document(report) != custody.document(reconstructed) or sheet != masked):
        raise RuntimeError('incomplete or inconsistent mock replay: ' + policy)
    p1, p2 = report['analysis']['P1'], report['analysis']['P2']
    observed = p1['score'], p2['score'], len(sheet), p1['decision'], p2['decision']
    expected = {'single_probe': (0, 552, 0, 'INCONCLUSIVE', 'CONFIRMED'),
                'record_first': (144, 0, 1728, 'CONFIRMED', 'INCONCLUSIVE')}
    if observed != expected[policy]:
        raise RuntimeError(f'{policy} failed primary or H4 controls: {observed}')
    return {'source': 'MOCK', 'policy': policy, 'episodes': report['completed_base_episodes'],
            'requests': report['ledger']['requests'], 'worksheet_rows': len(sheet), 'seals': report['seals'],
            'P1': p1['score'], 'P2': p2['score'], 'H4': report['H4']['settings'],
            'signed_mock_release': _coded_replay(path, candidate, sheet) if sheet else None,
            'report_and_replay_sha256': sha256(custody.document(report)).hexdigest(),
            'worksheet_sha256': sha256(custody.document(sheet)).hexdigest()}


def _unchanged(report):
    """The scheduling amendment must reproduce the serial design and scientific controls."""
    raw = (SERIAL / EVIDENCE.name).read_bytes()
    if (SERIAL / LOCK.name).read_text().strip() != PARENT or sha256(raw).hexdigest() != PARENT:
        raise ValueError('serial parent receipt differs')
    parent = decode(raw)
    for field in ('pilot', 'fixtures', 'schedule', 'episodes', 'physical_graphs', 'bootstrap', 'runtime'):
        if report['instrument'][field] != parent['instrument'][field]:
            raise ValueError('changed frozen design: ' + field)
    for field in ('roster_gzip_sha256', 'power', 'validation', 'pricing'):
        if custody.document(report[field]) != custody.document(parent[field]):
            raise ValueError('changed serial control: ' + field)
    for new, old in zip(report['replay'], parent['replay'], strict=True):
        # The report version changes, not the native traffic, scores, or masked worksheet.
        for field in ('policy', 'seals', 'P1', 'P2', 'requests', 'worksheet_sha256', 'signed_mock_release'):
            if new[field] != old[field]:
                raise ValueError('changed mock replay: ' + field)


def publish():
    if any(p.exists() for p in (LOCK, EVIDENCE)):
        raise ValueError('existing freeze artifacts; never overwrite or refreeze in place')
    with TemporaryDirectory(dir=ROOT) as tmp:
        work = Path(tmp)
        candidate = manifest()
        with gzip.open(ROSTER, 'rb') as stream:
            if file_digest(stream, 'sha256').hexdigest() != candidate['schedule']:
                raise ValueError('amendment requires the original roster')
        tests = _tests(work)
        validation = {'design': design.validate(), 'adversaries': checks.adversaries()}
        with ProcessPoolExecutor(max_workers=4) as pool:
            sizing = pool.submit(_power)
            pricing = pool.submit(estimate, ('relational', 'list_first'))
            runs = [pool.submit(_mock, work, candidate['candidate'], p) for p in ('single_probe', 'record_first')]
            report = {'instrument': candidate, 'roster_gzip_sha256': _hash(ROSTER), 'authorized_usd': 0,
                      'supersedes': PARENT,
                      'status': 'FROZEN', 'cryptography': cryptography.__version__, 'tests': tests,
                      'validation': validation, 'power': sizing.result(), 'pricing': pricing.result(),
                      'replay': [r.result() for r in runs]}
        _unchanged(report)
        if manifest() != candidate:
            raise RuntimeError('instrument changed during validation')
        raw = custody.document(report)
        evidence = work / EVIDENCE.name
        evidence.write_bytes(raw)
        lock = work / LOCK.name
        lock.write_text(sha256(raw).hexdigest() + '\n')
        for p in (evidence, lock):
            os.link(p, ROOT / p.name)
    return {'freeze': approved(candidate), 'authorized_usd': 0, 'tests': tests['passed'],
            'validation': validation, 'power': report['power'], 'replay': report['replay']}
