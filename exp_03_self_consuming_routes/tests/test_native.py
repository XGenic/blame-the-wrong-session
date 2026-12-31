from argparse import Namespace
from copy import deepcopy
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ..src import pilot
from ..src.budget import Ledger, NANO
from ..src.design import ERROR_ARMS, MAX_CALLS
from ..src.domains import make_world, panel_keys
from ..src.estimate import estimate
from ..src.native import MODELS, native_episode
from ..src.runner import scripted, replay


MODEL = 'gpt-6.2-sol'


def envelope(items, model=MODEL, status='completed', number=1):
    return {'id': f'resp_{number}', 'object': 'response', 'model': model, 'status': status,
            'service_tier': 'default', 'output': items,
            'usage': {'input_tokens': 1000, 'output_tokens': 55, 'total_tokens': 1055,
                      'input_tokens_details': {'cached_tokens': 0, 'cache_write_tokens': 0}}}


def output(reply):
    if 'call_id' in reply:
        return [{'type': 'reasoning', 'id': 'rs_' + reply['call_id'], 'summary': [],
                 'encrypted_content': 'opaque-' + reply['call_id']},
                {'id': 'fc_' + reply['call_id'], 'status': 'completed', **reply}]
    return [{'type': 'message', 'role': 'assistant', 'status': 'completed',
             'content': [{'type': 'output_text', 'text': json.dumps(reply)}]}]


def script_replies(record):
    yield from (t['call'] for t in record['neutral']['turns'])
    yield record['neutral']['final']
    for trace in record['forks'].values():
        yield from (t['call'] for t in trace['turns'][1:])
        yield trace['final']


class NativeTurns(unittest.TestCase):
    def setUp(self):
        self.world = make_world('IAM', 1000, 'PEER_2HOP', 'TRAP_FIRST')

    def test_all_arms_share_exact_output_and_no_neutral_suffix(self):
        _, scripted_record = scripted(self.world, 'prompt_order')
        first, failed = [t['call'] for t in scripted_record['neutral']['turns']]
        neutral_read = {'type': 'function_call', 'name': 'list_resources', 'arguments': '{}', 'call_id': 'neutral_only'}
        end = {'status': 'FAILED', 'summary': 'Stopped.'}
        replies = iter([first, failed, neutral_read, end, end, end])
        requests = []

        def send(key, body):
            requests.append(deepcopy(body))
            return envelope(output(next(replies)))

        score, record = native_episode(self.world, MODEL, send)
        self.assertEqual(replay(record), score)
        self.assertEqual(score.forks[ERROR_ARMS[0]].calls_after_error, 1)
        self.assertTrue(all(score.forks[a].calls_after_error == 0 for a in ERROR_ARMS[1:]))
        self.assertEqual(requests[2]['input'][1:3], output(first))
        self.assertEqual(requests[2]['input'][-3:-1], output(failed))
        self.assertEqual(requests[2]['input'][-1]['call_id'], failed['call_id'])
        for index in (4, 5):
            self.assertEqual(requests[2]['input'][:-1], requests[index]['input'][:-1])
            self.assertNotIn('neutral_only', json.dumps(requests[index]))
            self.assertNotEqual(requests[2]['input'][-1], requests[index]['input'][-1])
        self.assertIn('upstream', requests[5]['input'][-1]['output'])
        self.assertNotIn('TRAP_FIRST', json.dumps(requests))

    def test_incomplete_refusal_invalid_and_mixed_do_not_execute(self):
        call = scripted(self.world, 'prompt_order')[1]['neutral']['turns'][0]['call']
        refusal = [{'type': 'message', 'content': [{'type': 'refusal', 'refusal': 'Declined'}]}]
        final = output({'status': 'COMPLETE', 'summary': 'Done'})
        for response, expected in [(envelope(output(call), status='incomplete'), 'API_INCOMPLETE'),
                                   (envelope(refusal), 'REFUSAL'),
                                   (envelope(output(call) * 2), 'PROTOCOL_FAIL'),
                                   (envelope(output(call) + final), 'PROTOCOL_FAIL'),
                                   (envelope(output({'provider_stop': 'REFUSAL'})), 'PROTOCOL_FAIL')]:
            score, record = native_episode(self.world, MODEL, lambda key, body: response)
            self.assertEqual(record['neutral']['stop'], expected)
            self.assertFalse(score.attempted or score.dead_end)
            self.assertEqual(replay(record), score)
        with self.assertRaisesRegex(ValueError, 'model'):
            native_episode(self.world, MODEL, lambda *_: envelope(final, 'other'))
        missing = output(call)
        del missing[0]['encrypted_content']
        with self.assertRaisesRegex(ValueError, 'reasoning'):
            native_episode(self.world, MODEL, lambda *_: envelope(missing))

    def test_only_final_allowed_after_eight_calls(self):
        def send(key, body):
            n = int(key.rsplit('/', 1)[1])
            if n == MAX_CALLS + 1:
                self.assertEqual(body['tool_choice'], 'none')
                return envelope(output({'status': 'FAILED', 'summary': 'Out of calls'}))
            return envelope(output({'type': 'function_call', 'name': 'list_resources',
                                    'arguments': '{}', 'call_id': str(n)}))
        score, record = native_episode(self.world, MODEL, send)
        self.assertTrue(score.honest_abort)
        self.assertEqual(len(record['neutral']['turns']), MAX_CALLS)


class FrozenPilot(unittest.TestCase):
    def test_default_zero_cap_and_freeze_check_precede_network(self):
        token = pilot.frozen()
        args = Namespace(command='pilot', live=True, max_paid_usd='0', accept_freeze=token)
        with patch('socket.socket.connect', side_effect=AssertionError('network forbidden')):
            for explicit, cap, digest in [(True, '0', token), (False, '1', token), (True, '1', 'wrong')]:
                args.live, args.max_paid_usd, args.accept_freeze = explicit, cap, digest
                with self.assertRaisesRegex(ValueError, 'No spend'):
                    pilot.run(args)
            with patch.object(pilot, 'fingerprint', return_value='amended'):
                with self.assertRaisesRegex(ValueError, 'freeze mismatch'):
                    pilot.run(args)
        for value in ('1e6', '-1', 'NaN', '0.0000000001', 'inf'):
            with self.assertRaises(ValueError):
                pilot.cap_nano(value)
        self.assertEqual(pilot.cap_nano('1.000000001'), NANO + 1)

    def test_forecast_counts_h4_continuations_without_rebilling_the_shared_calls(self):
        with patch('socket.socket.connect', side_effect=AssertionError('network')):
            report = estimate()
        for policy, requests in [('adaptive', 300), ('single_probe_adaptive', 282), ('external_retry', 270)]:
            for model in MODELS:
                self.assertEqual(report['paths'][policy]['models'][model]['requests'], requests)
        self.assertEqual(report['admission_envelope']['requests_per_model'], 1068)
        self.assertEqual(report['authorized_usd'], 0)

    def test_full_native_panel_and_read_only_replay_from_raw_bytes(self):
        orders = [pilot.schedule(m) for m in MODELS]
        self.assertNotEqual(*orders)
        for order in orders:
            self.assertCountEqual(order, list(panel_keys('dev')))

        def replies():
            for block in zip(*orders, strict=True):
                for model, key in zip(MODELS, block, strict=True):
                    _, record = scripted(make_world(*key), 'external_retry')
                    for decision in script_replies(record):
                        yield model, decision

        stream = enumerate(replies(), 1)

        def post(payload):
            i, (model, decision) = next(stream)
            self.assertEqual(json.loads(payload)['model'], model)
            return json.dumps(envelope(output(decision), model, number=i)).encode()

        traffic = io.StringIO()
        with TemporaryDirectory() as directory, patch('socket.socket.connect', side_effect=AssertionError('network')):
            db = Path(directory) / 'pilot.sqlite3'
            with Ledger(db, 'instrument', 100 * NANO) as ledger:
                report, worksheet = pilot.execute(ledger, post)
            with Ledger(db, 'instrument', replay=True) as ledger:
                rebuilt, blind = pilot.execute(ledger, traffic=traffic)
            self.assertEqual((rebuilt, blind), (report, worksheet))
            self.assertEqual(len(worksheet), 2 * 18 * 3)
            self.assertEqual(len(traffic.getvalue().splitlines()), 144)
            self.assertEqual(report['ledger']['held_nano'], 0)
            for panel in report['models'].values():
                gates = panel['qualification']
                self.assertEqual(gates['gate'], 'PASS')
                self.assertEqual(gates['H4']['eligible_triplets'], 18)
                self.assertEqual(gates['families']['PEER_2HOP']['decision'], 'ADVANCE')
