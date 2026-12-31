from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from exp_03_self_consuming_routes.balanced_source import archive, native
from exp_03_self_consuming_routes.balanced_source.contract import LUNA, Cell, Key
from exp_03_self_consuming_routes.confirmatory.contract import encode


KEY = Key(Cell(LUNA, 'IAM', 7000), 'base', '', 1)
NEXT = KEY._replace(turn=2)
BODY = native.initial(LUNA, {'instructions': 'Select.', 'input': [{'role': 'user', 'content': 'A or B?'}],
                            'tools': []})
CAP = 10**9


def answer(model, body, nonce):
    return native.mock_response(model, body, 'DECLINE', nonce)


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / 'study'
        self.raw = Path(directory.name) / 'raw.jsonl'

    def test_cap_reserves_before_callback_and_releases_only_unused_tokens(self):
        usage = native.usage(LUNA, answer(LUNA, BODY, '1'))
        charge = usage.input_tokens * 100 + usage.output_tokens * 500
        hold = (len(encode(BODY)) + 4096) * 100 + 2048 * 500
        with archive.record(self.db, 'decline', hold + charge - 1) as ar:
            ar.exchange(KEY, BODY, answer)
            with self.assertRaisesRegex(RuntimeError, 'cap'):
                ar.exchange(NEXT, BODY, self.fail)
            self.assertEqual(ar.finish()['simulated_nano'], charge)
        with archive.record(self.db.with_name('exact'), 'decline', hold + charge) as ar:
            ar.exchange(KEY, BODY, answer)
            ar.exchange(NEXT, BODY, answer)
            summary = ar.finish()
            self.assertEqual(summary['simulated_nano'], 2 * charge)
            self.assertEqual(summary['peak_exposure_nano'], hold + charge)
            self.assertEqual((summary['held_nano'], summary['paid_nano']), (0, 0))

    def test_callback_interruption_leaves_visible_hold(self):
        def interrupt(*args):
            with self.assertRaisesRegex(RuntimeError, 'reservation'), archive.replay(self.db):
                self.fail('reservation not visible to another reader')
            raise InterruptedError

        with self.assertRaises(InterruptedError), archive.record(self.db, 'decline', CAP) as ar:
            ar.exchange(KEY, BODY, interrupt)
        with self.assertRaisesRegex(RuntimeError, 'reservation'), archive.record(self.db, 'decline', CAP, resume=True):
            self.fail('ambiguous work cannot be resumed')

    def test_unpriceable_reply_remains_under_hold(self):
        def unpriced(*args):
            reply = answer(*args)
            del reply['usage']
            return reply

        with self.assertRaisesRegex(ValueError, 'usage'), archive.record(self.db, 'decline', CAP) as ar:
            ar.exchange(KEY, BODY, unpriced)
        with closing(sqlite3.connect(self.db)) as db:
            raw, charge = db.execute('SELECT response,charge FROM calls').fetchone()
            self.assertIn(b'DECLINE', raw)
            self.assertIsNone(charge)
        with self.assertRaisesRegex(RuntimeError, 'reservation'):
            archive.export(self.db, self.raw)

    def test_unsent_only_resume_and_policy_free_replay(self):
        with self.assertRaises(ValueError), archive.record(self.db, None, CAP):
            self.fail('no direct collection mode')
        with archive.record(self.db, 'decline', CAP) as ar:
            first = ar.exchange(KEY, BODY, answer)
        with self.assertRaises(FileExistsError), archive.record(self.db, 'decline', CAP):
            self.fail('must not overwrite a ledger')
        for policy, cap in [('other', CAP), ('decline', CAP + 1)]:
            with self.assertRaises(ValueError), archive.record(self.db, policy, cap, resume=True):
                self.fail('resume changed policy or cap')
        with archive.record(self.db, 'decline', CAP, resume=True) as ar:
            self.assertEqual(ar.exchange(KEY, BODY, None), first)
            second = ar.exchange(NEXT, BODY, answer)
            self.assertNotEqual(first['id'], second['id'])
            summary = ar.finish()
        archive.export(self.db, self.raw)
        with self.assertRaises(FileExistsError):
            archive.export(self.db, self.raw)
        for path in (self.db, self.raw):
            with archive.replay(path) as ar:
                self.assertEqual(ar.policy, 'decline')
                self.assertEqual(ar.exchange(KEY, BODY, None), first)
                self.assertEqual(ar.exchange(NEXT, BODY, None), second)
                self.assertEqual(ar.finish(), summary)
            with self.assertRaisesRegex(ValueError, 'unconsumed'), archive.replay(path) as ar:
                ar.exchange(KEY, BODY, None)
                ar.finish()
            for key, body in ((NEXT, BODY), (KEY, dict(reversed(BODY.items())))):
                with self.assertRaisesRegex(ValueError, 'mismatch'), archive.replay(path) as ar:
                    ar.exchange(key, body, None)

    def test_changed_or_incomplete_raw_rows_fail_closed(self):
        with archive.record(self.db, 'decline', CAP) as ar:
            ar.exchange(KEY, BODY, answer)
        archive.export(self.db, self.raw)
        header, payload = self.raw.read_bytes().splitlines(keepends=True)
        for data in (header, header + payload * 2, header + payload[:-1],
                     header.replace(b'decline', b'other') + payload,
                     header + payload.replace(b'DECLINE', b'WRONG')):
            self.raw.write_bytes(data)
            with self.assertRaises(ValueError), archive.replay(self.raw) as ar:
                ar.exchange(KEY, BODY, None)
                ar.finish()

    def test_tampered_accounting_blocks_extension(self):
        with archive.record(self.db, 'decline', CAP) as ar:
            ar.exchange(KEY, BODY, answer)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute('UPDATE study SET spent=spent+1')
            db.execute('UPDATE calls SET charge=charge+1')
        with self.assertRaises(ValueError), archive.record(self.db, 'decline', CAP, resume=True) as ar:
            ar.exchange(KEY, BODY, None)
            ar.exchange(NEXT, BODY, self.fail)
        with self.assertRaises(ValueError):
            archive.export(self.db, self.raw)

    def test_reasoning_missing_is_not_zero(self):
        def truncated(*args):
            reply = answer(*args)
            del reply['usage']['output_tokens_details']
            return dict(reply, status='incomplete', incomplete_details={'reason': 'max_output_tokens'})

        with archive.record(self.db, 'decline', CAP) as ar:
            ar.exchange(KEY, BODY, truncated)
            stats = ar.finish()['by_model_and_phase'][f'{LUNA}/base']
            self.assertEqual((stats['reasoning_missing'], stats['truncated']), (1, 1))
            self.assertIsNone(stats['reasoning_tokens'])
            self.assertIsNone(stats['reasoning_positive_share'])
            ar.exchange(NEXT, BODY, answer)
            stats = ar.finish()['by_model_and_phase'][f'{LUNA}/base']
            self.assertEqual(stats['reasoning_positive'], 1)
            self.assertEqual(stats['reasoning_positive_share'], 1.0)
