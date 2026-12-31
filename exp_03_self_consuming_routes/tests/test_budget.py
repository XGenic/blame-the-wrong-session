import json
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from ..src.budget import Ledger, NANO, reserve_nano, usage_nano


LUNA = {'model': 'gpt-6-luna', 'service_tier': 'default', 'max_output_tokens': 1024,
        'store': False, 'tools': [{'type': 'function', 'name': 'inspect'}], 'input': 'café'}
SOL = dict(LUNA, model='gpt-6.2-sol', max_output_tokens=2048)
USAGE = {'input_tokens': 110, 'output_tokens': 17, 'output_tokens_details': {'reasoning_tokens': 12},
         'input_tokens_details': {'cached_tokens': 20, 'cache_write_tokens': 50}}
REPLY = {'status': 'incomplete', 'usage': USAGE, 'output': []}
RAW = json.dumps(REPLY, indent=1).encode()


def encoded(body):
    return json.dumps(body, ensure_ascii=False, separators=(',', ':')).encode()


class PricingTests(unittest.TestCase):
    def test_full_request_and_output_are_reserved_at_maximum_rates(self):
        self.assertEqual(reserve_nano(LUNA), (4096 + len(encoded(LUNA))) * 125 + 1024 * 500)
        self.assertEqual(reserve_nano(SOL), (4096 + len(encoded(SOL))) * 2500 + 2048 * 10000)

    def test_history_limits_only_discount_encrypted_fields_for_admission_not_billing(self):
        body = dict(LUNA, input=[{'type': 'reasoning', 'encrypted_content': 'x' * 40000}])
        self.assertEqual(reserve_nano(body), (len(encoded(body)) + 4096) * 125 + 1024 * 500)
        for excessive in (dict(LUNA, input='x' * 32768), dict(body, instructions='x' * 32768),
                          dict(LUNA, input=[{'type': 'reasoning', 'encrypted_content': 'x' * 131072}])):
            with self.assertRaises(ValueError):
                reserve_nano(excessive)

    def test_no_unpriced_features(self):
        for changes in ({'model': 'other'}, {'service_tier': 'priority'}, {'store': True},
                        {'background': True}, {'max_output_tokens': 2048}, {'max_output_tokens': 1024.0},
                        {'prompt_cache_retention': '24h'}, {'tools': [{'type': 'web_search'}]},
                        {'tool_choice': {'type': 'web_search'}},
                        {'previous_response_id': 'id'}, {'input': [{'type': 'item_reference'}]},
                        {'input': [{'role': 'user', 'content': [{'type': 'input_image'}]}]}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                reserve_nano(LUNA | changes)

    def test_cache_and_reasoning_are_not_billed_twice(self):
        self.assertEqual(usage_nano(LUNA['model'], USAGE), 40*100 + 20*10 + 50*125 + 17*500)
        self.assertEqual(usage_nano(SOL['model'], USAGE), 40*2000 + 20*100 + 50*2500 + 17*10000)
        for details, expected in ((None, 110*125), ({'cached_tokens': 20}, 20*10 + 90*125),
                                  ({'cache_write_tokens': 50}, 110*125)):
            usage = dict(USAGE, input_tokens_details=details)
            self.assertEqual(usage_nano(LUNA['model'], usage), expected + 17*500)


class LedgerTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'pilot.sqlite'

    def test_zero_default_and_resume_cannot_raise_cap_or_change_freeze(self):
        with Ledger(self.path, 'a') as ledger:
            with self.assertRaisesRegex(RuntimeError, 'cap'):
                ledger.send('one', LUNA, self.fail)
            self.assertEqual(ledger.status()['calls'], 0)
        for cap in (NANO, -1, 1.5, True):
            with self.assertRaises(ValueError):
                with Ledger(self.path, 'a', cap):
                    self.fail('cap accepted')
        with self.assertRaises(ValueError):
            with Ledger(self.path, 'b', replay=True):
                self.fail('wrong freeze')

    def test_exact_wire_resume_and_read_only_replay(self):
        def post(wire):
            self.assertEqual(wire, encoded(LUNA))
            return RAW

        with Ledger(self.path, 'a', NANO) as ledger:
            self.assertEqual(ledger.send('one', LUNA, post), REPLY)
            ledger.send('two', SOL, lambda _: RAW)
        with closing(sqlite3.connect(self.path)) as db, db:
            wire, raw, usage = db.execute("SELECT request,response,usage FROM calls WHERE key='one'").fetchone()
            self.assertEqual((wire, raw, json.loads(usage)), (encoded(LUNA), RAW, USAGE))
        reordered = dict(reversed(list(LUNA.items())))
        for replay in (False, True):
            with Ledger(self.path, 'a', 0 if replay else NANO, replay=replay) as ledger:
                self.assertEqual(ledger.send('one', LUNA, self.fail), REPLY)
                with self.assertRaisesRegex(RuntimeError, 'bytes'):
                    ledger.send('one', reordered, self.fail)
                if replay:
                    with self.assertRaisesRegex(RuntimeError, 'missing'):
                        ledger.send('absent', SOL, self.fail)
                    with self.assertRaisesRegex(RuntimeError, 'unconsumed'):
                        ledger.verify_complete()
                    self.assertEqual(ledger.send('two', SOL), REPLY)
                    ledger.verify_complete()
                self.assertEqual(ledger.status(), dict(calls=2, cap_nano=NANO, held_nano=0,
                                 charged_nano=sum(usage_nano(b['model'], USAGE) for b in (LUNA, SOL))))

    def test_concurrent_worker_sees_hold_before_post_and_refund_afterwards(self):
        cap = reserve_nano(SOL)
        started, finish = Event(), Event()

        def post(_):
            started.set()
            if not finish.wait(5):
                self.fail('reservation remained locked during POST')
            return RAW

        def worker():
            with Ledger(self.path, 'a', cap) as ledger:
                return ledger.send('one', SOL, post)

        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(worker)
            try:
                self.assertTrue(started.wait(5))
                with Ledger(self.path, 'a', cap) as ledger:
                    self.assertEqual(ledger.status()['held_nano'], cap)
                    with self.assertRaisesRegex(RuntimeError, 'reservation'):
                        ledger.send('one', SOL, self.fail)
                    with self.assertRaisesRegex(RuntimeError, 'cap'):
                        ledger.send('two', LUNA, self.fail)
            finally:
                finish.set()
            self.assertEqual(pending.result(), REPLY)
        with Ledger(self.path, 'a', cap) as ledger:
            self.assertEqual(ledger.send('two', LUNA, lambda _: RAW), REPLY)

    def test_ambiguous_post_and_interruption_never_release_or_retry(self):
        def timeout(_):
            raise TimeoutError('private transport diagnostic')

        def interrupt(_):
            raise KeyboardInterrupt

        with Ledger(self.path, 'a', NANO) as ledger:
            with self.assertRaisesRegex(RuntimeError, 'transport failure'):
                ledger.send('timeout', LUNA, timeout)
            with self.assertRaises(KeyboardInterrupt):
                ledger.send('interrupted', SOL, interrupt)
        self.assertNotIn(b'private transport diagnostic', self.path.read_bytes())
        with Ledger(self.path, 'a', NANO) as ledger:
            for key, body in (('timeout', LUNA), ('interrupted', SOL)):
                with self.assertRaises(RuntimeError):
                    ledger.send(key, body, self.fail)
            self.assertEqual(ledger.status()['held_nano'], reserve_nano(LUNA) + reserve_nano(SOL))

    def test_http_errors_or_unusable_usage_are_archived_not_policy_responses(self):
        responses = [b'{"error":{"code":"bad_request"}}', b'not json', b'{"usage":{},"usage":null}',
                     b'{"usage":{"input_tokens":1,"output_tokens":false}}',
                     encoded({'usage': dict(USAGE, output_tokens=5)}),
                     encoded({'usage': dict(USAGE, input_tokens=69)})]
        with Ledger(self.path, 'a', NANO) as ledger:
            for i, response in enumerate(responses):
                with self.assertRaises(RuntimeError):
                    ledger.send(str(i), LUNA, lambda _: response)
            self.assertEqual(ledger.status()['held_nano'], len(responses) * reserve_nano(LUNA))
        with closing(sqlite3.connect(self.path)) as db, db:
            self.assertEqual([r[0] for r in db.execute('SELECT response FROM calls ORDER BY key')], responses)
        with Ledger(self.path, 'a', replay=True) as ledger:
            with self.assertRaisesRegex(RuntimeError, 'provider error'):
                ledger.send('0', LUNA)

    def test_overage_persists_and_stops_both_models_despite_remaining_cap(self):
        usage = dict(USAGE, input_tokens=50000)
        with Ledger(self.path, 'a', NANO) as ledger:
            with self.assertRaisesRegex(RuntimeError, 'overage'):
                ledger.send('one', LUNA, lambda _: encoded({'usage': usage}))
        with Ledger(self.path, 'a', NANO) as ledger:
            self.assertEqual(ledger.status()['charged_nano'], usage_nano(LUNA['model'], usage))
            with self.assertRaisesRegex(RuntimeError, 'overage'):
                ledger.send('two', SOL, self.fail)

    def test_corrupt_but_parseable_archive_blocks_replay_and_live_resume(self):
        with Ledger(self.path, 'a', NANO) as ledger:
            ledger.send('one', LUNA, lambda _: RAW)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('UPDATE calls SET response=?', (encoded(dict(REPLY, status='completed')),))
        for replay in (True, False):
            with self.assertRaisesRegex(RuntimeError, 'corrupt'):
                with Ledger(self.path, 'a', NANO, replay=replay) as ledger:
                    ledger.send('one', LUNA, self.fail)
