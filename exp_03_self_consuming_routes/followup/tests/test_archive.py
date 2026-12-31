from contextlib import closing
import sqlite3

import pytest

from exp_03_self_consuming_routes.followup import archive, native
from exp_03_self_consuming_routes.followup.contract import LUNA, Key


KEY = Key('assigned', LUNA, 'IAM', 4000, 'X_NEEDS_Y', 'YX', 'none', 'base', 'none', 1)
NEXT = KEY._replace(turn=2)
BODY = native.initial(LUNA, {'instructions': 'Select.', 'input': [{'role': 'user', 'content': 'A or B?'}],
                            'tools': []})
CAP = 10**9


def answer(model, body, nonce):
    return native.mock_response(model, body, 'DECLINE', nonce)


def test_cap_includes_settled_usage_and_releases_unused_hold(tmp_path):
    with archive.record(tmp_path / 'probe', 'decline', CAP) as ar:
        raw = ar.exchange(KEY, BODY, answer)
        usage = native.usage(LUNA, raw)
        charge = usage.input_tokens * 100 + usage.output_tokens * 500
        hold = ar.finish()['peak_exposure_nano']
    with archive.record(tmp_path / 'tight', 'decline', hold + charge - 1) as ar:
        ar.exchange(KEY, BODY, answer)
        with pytest.raises(RuntimeError, match='cap'):
            ar.exchange(NEXT, BODY, pytest.fail)
        assert ar.finish()['simulated_nano'] == charge
    with archive.record(tmp_path / 'exact', 'decline', hold + charge) as ar:
        ar.exchange(KEY, BODY, answer)
        ar.exchange(NEXT, BODY, answer)
        summary = ar.finish()
        assert summary['simulated_nano'] == charge * 2
        assert summary['paid_nano'] == summary['held_nano'] == 0


def test_interruption_preserves_hold_before_callback(tmp_path):
    db = tmp_path / 'study'

    def interrupt(*_):
        with pytest.raises(RuntimeError, match='reservation'), archive.replay(db):
            pytest.fail('another reader must see the hold')
        raise InterruptedError

    with pytest.raises(InterruptedError), archive.record(db, 'decline', CAP) as ar:
        ar.exchange(KEY, BODY, interrupt)
    with pytest.raises(RuntimeError, match='reservation'), archive.record(db, 'decline', CAP, resume=True):
        pytest.fail('ambiguous work cannot be resumed')


def test_unpriceable_response_is_retained_but_never_redrawn(tmp_path):
    db = tmp_path / 'study'

    def unpriceable(*args):
        response = answer(*args)
        del response['usage']
        return response

    with pytest.raises(ValueError, match='usage'), archive.record(db, 'decline', CAP) as ar:
        ar.exchange(KEY, BODY, unpriceable)
    with closing(sqlite3.connect(db)) as conn:
        raw, charge = conn.execute('SELECT response,charge FROM calls').fetchone()
        assert b'DECLINE' in raw and charge is None
    with pytest.raises(RuntimeError, match='reservation'), archive.record(db, 'decline', CAP, resume=True):
        pytest.fail('staged responses cannot be redrawn')


def test_resume_and_replay_consume_exact_prefix(tmp_path):
    db, raw = tmp_path / 'study', tmp_path / 'study.jsonl'
    with archive.record(db, 'decline', CAP) as ar:
        first = ar.exchange(KEY, BODY, answer)
    for policy, cap in [('other', CAP), ('decline', CAP + 1)]:
        with pytest.raises(ValueError, match='mismatch'), archive.record(db, policy, cap, resume=True):
            pytest.fail('configuration changed')
    with archive.record(db, 'decline', CAP, resume=True) as ar:
        assert ar.exchange(KEY, BODY, pytest.fail) == first
        second = ar.exchange(NEXT, BODY, answer)
        assert first['id'] != second['id']
        summary = ar.finish()
    archive.export(db, raw)
    for path in (db, raw):
        with archive.replay(path) as ar:
            assert ar.policy == 'decline'
            assert ar.exchange(KEY, BODY, None) == first
            assert ar.exchange(NEXT, BODY, None) == second
            assert ar.finish() == summary
        with pytest.raises(ValueError, match='unconsumed'), archive.replay(path) as ar:
            ar.exchange(KEY, BODY, None)
            ar.finish()
        for key, body in [(NEXT, BODY), (KEY, dict(BODY, instructions='Other'))]:
            with pytest.raises(ValueError, match='mismatch'), archive.replay(path) as ar:
                ar.exchange(key, body, None)


def test_changed_bytes_and_missing_or_trailing_rows_fail_closed(tmp_path):
    db, raw = tmp_path / 'study', tmp_path / 'raw.jsonl'
    with archive.record(db, 'decline', CAP) as ar:
        ar.exchange(KEY, BODY, answer)
    archive.export(db, raw)
    header, payload = raw.read_bytes().splitlines(keepends=True)
    for data in (header, header + payload * 2, header + payload[:-1],
                 header.replace(b'decline', b'another') + payload,
                 header + payload.replace(b'DECLINE', b'WRONG')):
        raw.write_bytes(data)
        with pytest.raises(ValueError), archive.replay(raw) as ar:
            ar.exchange(KEY, BODY, None)
            ar.finish()
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE calls SET response=CAST(replace(response,'DECLINE','WRONG') AS BLOB)")
    with pytest.raises(ValueError), archive.record(db, 'decline', CAP, resume=True) as ar:
        ar.exchange(KEY, BODY, pytest.fail)


def test_missing_reasoning_is_not_zero_and_truncation_is_counted(tmp_path):
    def truncated(*args):
        response = answer(*args)
        del response['usage']['output_tokens_details']
        return dict(response, status='incomplete', incomplete_details={'reason': 'max_output_tokens'})

    with archive.record(tmp_path / 'study', 'decline', CAP) as ar:
        ar.exchange(KEY, BODY, truncated)
        stats = ar.finish()['by_model_and_phase'][f'{LUNA}/assigned']
        assert stats['reasoning_missing'] == stats['truncated'] == 1
        assert stats['reasoning_tokens'] is stats['reasoning_positive_share'] is None
