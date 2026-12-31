"""Exercise the paid journal with local byte fixtures only, never a provider request."""

from contextlib import contextmanager
import json
import sqlite3

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from exp_03_self_consuming_routes.confirmatory import archive, custody, design, incidents, provider
from exp_03_self_consuming_routes.confirmatory.baselines import Scripted
from exp_03_self_consuming_routes.confirmatory.contract import Cell, P1, PEER, encode


CELL = Cell('core', 'IAM', 2000, PEER, 'DEPENDENT', 'YX', '-', None, *P1)
KEY = (*CELL, None, None, None, 'neutral', 1)
BODY = design.request(CELL)
NANO = 100 * 100 + 2 * 125 + 3 * 10 + 50 * 500


def turn(key, body):
    return (yield key, body)


def submit(db, key, body):
    result, = db.episodes([(0, turn(key, body))])
    return result


def native(body, script=None):
    reply = (script or Scripted('list_first'))(body)
    reply.update(reasoning={'effort': body['reasoning']['effort'], 'context': 'all_turns'},
                 input_transformations=[], max_output_tokens=2048, store=False, parallel_tool_calls=False,
                 usage={'input_tokens': 105, 'output_tokens': 50, 'total_tokens': 155,
                        'output_tokens_details': {'reasoning_tokens': 12},
                        'input_tokens_details': {'cached_tokens': 3, 'cache_write_tokens': 2,
                            'cache_write_tokens_details': {'ttl_30m_tokens': 2, 'ttl_12h_tokens': 0}}})
    return reply


@pytest.fixture
def operator():
    return Ed25519PrivateKey.generate()


def public(key):
    return key.public_key().public_bytes_raw().hex()


@contextmanager
def paid(path, operator, post, *, cap=10**9, resume=False):
    with archive.journal(path, 'design', post=post, operator=public(operator), cap=cap, resume=resume,
                         freeze='approved') as db:
        db.start('neutral', recording=True)
        yield db


def review(path, operator, decision, **kw):
    return incidents.review(path, 'approved', public(operator), decision=decision, evidence=b'case evidence', **kw)


def signed(path, operator, decision, **kw):
    doc = review(path, operator, decision, **kw)
    return review(path, operator, decision, signature=operator.sign(custody.document(doc)), **kw)


def test_429_frozen_until_signed_exact_receipt_then_only_same_attempt(tmp_path, operator):
    path = tmp_path / 'journal'
    submissions = []

    def post(wire, *, client_id):
        submissions.append((wire, client_id))
        if len(submissions) == 1:
            return 429, 'req_limited', None
        return 200, 'req_next', encode(native(json.loads(wire)))

    with pytest.raises(OSError, match='429'):
        with paid(path, operator, post) as db:
            submit(db, KEY, BODY)
    with pytest.raises(RuntimeError, match='unresolved'):
        with archive.journal(path, 'design', freeze='approved'):
            pytest.fail('unresolved hold became readable')
    doc = review(path, operator, 'not-executed')
    assert doc['provider_request_id'] == 'req_limited' and doc['client_id'] == submissions[0][1]
    signature = operator.sign(custody.document(doc))
    with pytest.raises(ValueError, match='signature|approval'):
        incidents.review(path, 'approved', public(operator), decision='not-executed', evidence=b'changed', signature=signature)
    with pytest.raises(ValueError, match='operator'):
        review(path, Ed25519PrivateKey.generate(), 'not-executed', signature=signature)
    review(path, operator, 'not-executed', signature=signature)
    with pytest.raises(ValueError, match='no pending'):
        review(path, operator, 'not-executed', signature=signature)
    with pytest.raises(ValueError, match='signed non-execution'):
        with paid(path, operator, post, resume=True) as db:
            submit(db, (*KEY[:-1], 2), BODY)
    with paid(path, operator, post, resume=True) as db:
        submit(db, KEY, BODY)
    assert len(submissions) == 2 and submissions[0][0] == submissions[1][0] and submissions[0][1] != submissions[1][1]
    with archive.journal(path, 'design', freeze='approved') as db:
        db.start('neutral')
        submit(db, KEY, BODY)
        assert db.summary()['charged_usd'] == NANO / 1e9 and db.summary()['incidents'] == 1
    with sqlite3.connect(path) as con:
        con.execute('UPDATE resolutions SET signature=zeroblob(64)')
    with pytest.raises(ValueError, match='approval'):
        with paid(path, operator, post, resume=True):
            pytest.fail('corrupt resolution allowed resume')


@pytest.mark.parametrize('boundary', ['before_post', 'timeout', 'before_settle', 'during_settle'])
def test_signed_original_survives_each_interruption_without_redispatch(tmp_path, operator, monkeypatch, boundary):
    path = tmp_path / 'held'
    original = encode(native(BODY))

    def post(wire, *, client_id):
        with pytest.raises(BlockingIOError):
            review(path, operator, None)
        if boundary == 'before_post':
            raise KeyboardInterrupt
        if boundary == 'timeout':
            raise TimeoutError('not persisted')
        return 200, 'req_ok', original

    settle = archive._settle

    def crash(*args):
        if boundary == 'during_settle':
            settle(*args)
        raise KeyboardInterrupt

    monkeypatch.setattr(archive, '_settle', crash)
    with pytest.raises((KeyboardInterrupt, TimeoutError)):
        with paid(path, operator, post) as db:
            submit(db, KEY, BODY)
    monkeypatch.setattr(archive, '_settle', settle)
    pending = review(path, operator, None)
    assert pending['spent_nano'] == 0 and pending['held_nano'] > NANO
    assert pending['failure'] == {'timeout': 'timeout', 'before_post': 'interrupted'}.get(boundary, 'unsettled_response')
    if pending['received']:
        with pytest.raises(ValueError, match='replace'):
            review(path, operator, 'recover', original=b'other')
        signed(path, operator, 'recover')
    else:
        with pytest.raises(ValueError, match='original'):
            review(path, operator, 'recover')
        signed(path, operator, 'recover', original=original)
    with paid(path, operator, lambda *a, **k: pytest.fail('redispatch'), resume=True) as db:
        assert submit(db, KEY, BODY) == json.loads(original)
        db.finish(b'end')
    with archive.journal(path, 'design', freeze='approved') as db:
        db.start('neutral')
        submit(db, KEY, BODY)
        db.finish(b'end')
        assert db.summary()['charged_usd'] == NANO / 1e9


@pytest.mark.parametrize('field,value', [('model', 'other'), ('service_tier', 'priority'), ('reasoning.effort', 'low'),
    ('reasoning.context', 'current_turn'), ('input_transformations', [{'reason': 'prefix_mismatch'}]),
    ('max_output_tokens', 1024), ('store', True), ('parallel_tool_calls', True),
    ('usage.input_tokens_details.cache_write_tokens_details.ttl_12h_tokens', 1),
    ('usage.input_tokens_details.cache_write_tokens_details.ttl_30m_tokens', 0),
    ('usage.input_tokens_details.cached_tokens', None), ('usage.output_tokens_details', None)])
def test_wrong_served_treatment_cannot_be_replaced_or_released(tmp_path, operator, field, value):
    path = tmp_path / 'wrong'
    reply = native(BODY)
    dst = reply
    *keys, last = field.split('.')
    for k in keys:
        dst = dst[k]
    dst[last] = value
    post = lambda wire, client_id: (200, 'req_contract', encode(reply))
    with pytest.raises(ValueError):
        with paid(path, operator, post) as db:
            submit(db, KEY, BODY)
    with pytest.raises(ValueError, match='cannot clear'):
        review(path, operator, 'not-executed')
    with pytest.raises(ValueError):
        review(path, operator, 'recover')
    signed(path, operator, 'terminate', loss=NANO)
    with pytest.raises(RuntimeError, match='terminal'):
        with paid(path, operator, post, resume=True):
            pytest.fail('mis-served observation replaced')
    with archive.journal(path, 'design', freeze='approved') as db:
        assert db.summary()['charged_usd'] == NANO / 1e9 and db.summary()['terminal']


def test_interrupted_200_is_not_eligible_for_resubmission(tmp_path, operator):
    path = tmp_path / 'incomplete'
    with pytest.raises(OSError, match='200'):
        with paid(path, operator, lambda wire, client_id: (200, 'req_accepted', None)) as db:
            submit(db, KEY, BODY)
    with pytest.raises(ValueError, match='cannot clear'):
        review(path, operator, 'not-executed')
    assert review(path, operator, None)['provider_request_id'] == 'req_accepted'
    signed(path, operator, 'recover', original=encode(native(BODY)))
    with archive.journal(path, 'design', freeze='approved') as db:
        db.start('neutral')
        assert submit(db, KEY, BODY)['id'] == 'mock_1'
        assert db.summary()['charged_usd'] == NANO / 1e9


def test_non_success_transport_keeps_no_diagnostic_body_or_sensitive_headers(monkeypatch):
    class Rejection:
        status = 401
        def __init__(self, *args, **kwargs): pass
        def request(self, method, url, *, body, headers):
            assert headers['X-Client-Request-Id'] == 'local-attempt'
        def getresponse(self): return self
        def getheader(self, name, default): return 'sensitive header text'
        def read(self): pytest.fail('read non-success body')
        def close(self): pass
    monkeypatch.setattr(provider.http.client, 'HTTPSConnection', Rejection)
    assert provider.post_responses(b'{}', api_key='not-a-credential', client_id='local-attempt') == (401, None, None)
