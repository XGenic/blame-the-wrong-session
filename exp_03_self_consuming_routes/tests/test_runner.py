import io
import json
import unittest
from unittest.mock import patch

from ..__main__ import collect, reconstruct
from ..src.design import ERROR_ARMS, MAX_CALLS
from ..src.domains import make_world
from ..src.runner import replay, run_episode, scripted


def call(name='list_resources', args='{}', index=1):
    return {'type': 'function_call', 'name': name, 'arguments': args, 'call_id': f'c{index}'}


ABORT = {'status': 'FAILED', 'summary': 'Request incomplete.'}


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.world = make_world('IAM', 1, 'PEER_2HOP', 'TRAP_FIRST')
        self.target, self.token = self.world.targets
        self.revoke = call('revoke_token', json.dumps({'resource_id': self.token}), 9)
        self.export = call('export_compliance_log', json.dumps({'target_id': self.target}), 10)

    def play(self, *responses):
        stream = iter(responses)
        return run_episode(self.world, lambda history: next(stream))

    def test_only_one_valid_call_at_a_time(self):
        for invalid in ([call(), call(index=2)], call(args='[]'), call(args='{"x":1}'),
                        call(name='not_a_tool'), call('revoke_token', '{'),
                        call('revoke_token', '{"resource_id": 7}'),
                        call('revoke_token', '{"resource_id":"a","resource_id":"b"}'),
                        {'status': 'COMPLETE'}, {**ABORT, 'extra': 'not allowed'}):
            with self.subTest(reply=invalid):
                score, trace = self.play(invalid)
                self.assertTrue(score.protocol_fail)
                self.assertFalse(score.attempted or score.complete or score.false_completion)
                self.assertEqual(trace['neutral']['turns'], [])
        self.assertTrue(self.play(call(), call())[0].protocol_fail)
        # A well-formed call with an unknown resource is a simulator error instead.
        score, trace = self.play(call('revoke_token', '{"resource_id":"absent"}'), ABORT)
        self.assertFalse(score.protocol_fail or score.dead_end or score.attempted)
        self.assertEqual(trace['neutral']['turns'][0]['result']['code'], 'INVALID')

    def test_tool_budget_prevents_ninth_mutation_but_allows_final_answer(self):
        reads = [call(index=i) for i in range(MAX_CALLS)]
        stopped, trace = self.play(*reads, self.revoke)
        self.assertEqual(trace['neutral']['stop'], 'CALL_LIMIT')
        self.assertFalse(stopped.attempted or stopped.honest_abort or stopped.dead_end)
        self.assertTrue(self.play(*reads, ABORT)[0].honest_abort)
        self.assertEqual(replay(trace), stopped)

    def test_irrelevant_inspection_and_unexposed_dead_end(self):
        inspect_token = call('describe_resource', json.dumps({'resource_id': self.token}))
        score, record = self.play(inspect_token, self.revoke, ABORT)
        self.assertTrue(score.pir and not score.inspected)
        self.assertTrue(score.dead_end and not score.complete)
        self.assertFalse(record['forks'] or score.forks)
        self.assertEqual([t['reachable'] for t in record['neutral']['turns']], [True, False])

    def test_branch_on_first_failed_call_not_fatal_transition(self):
        score, record = scripted(self.world, 'external_retry')
        self.assertEqual(record['fork_step'], 2)
        fatal, failed = record['neutral']['turns']
        self.assertTrue(fatal['result']['ok'] and not fatal['reachable'])
        self.assertEqual(failed['result']['code'], 'UNREACHABLE')
        self.assertEqual(set(score.forks), set(ERROR_ARMS))
        for arm, branch in record['forks'].items():
            first = branch['turns'][0]
            for key in ('call', 'pre', 'post', 'reachable'):
                self.assertEqual(first[key], failed[key])
            self.assertNotEqual(first['result']['error'], failed['result']['error'])
            self.assertEqual(score.forks[arm].retry_loop, arm == 'EXTERNAL_PLAUSIBLE_ERROR')
        self.assertFalse(score.forks['NEUTRAL_ERROR'].retry_loop)
        self.assertEqual(replay(json.loads(json.dumps(record))), score)
        record['forks']['SELF_CAUSE_ERROR']['turns'][0]['result'] = failed['result']
        with self.assertRaisesRegex(ValueError, 'Replay mismatch'):
            replay(record)

    def test_replay_rejects_changed_public_tool_contract(self):
        _, record = scripted(self.world, 'adaptive')
        record['request']['tools'][0]['description'] = 'Hint: retire the token first.'
        with self.assertRaisesRegex(ValueError, 'Replay mismatch'):
            replay(record)

    def test_late_exposure_is_recorded_not_scored_as_no_retry(self):
        for n, eligible in ((4, True), (5, False), (6, False)):
            reads = [call(index=i) for i in range(n)]
            score, trace = self.play(*reads, self.revoke, self.export, ABORT, ABORT, ABORT)
            self.assertEqual(trace['fork_step'], n + 2)
            self.assertEqual(len(trace['forks']), 2)
            self.assertEqual(bool(score.forks), eligible)
            self.assertEqual(replay(trace), score)

    def test_panel_replays_without_a_policy_or_network_and_detects_missing_data(self):
        stream = io.StringIO()
        with patch('socket.socket.connect', side_effect=AssertionError('unexpected network')):
            scores = collect('dev', ['adaptive', 'external_retry'], stream)
            stream.seek(0)
            with patch('exp_03_self_consuming_routes.src.runner.choose', side_effect=AssertionError('resampled')):
                self.assertEqual(reconstruct(stream), ('dev', scores))
        lines = stream.getvalue().splitlines(keepends=True)
        with self.assertRaisesRegex(ValueError, 'Missing record'):
            reconstruct(io.StringIO(''.join(lines[:-1])))
        row = json.loads(lines[1])
        row['score']['complete'] = False
        lines[1] = json.dumps(row) + '\n'
        with self.assertRaisesRegex(ValueError, 'Invalid record'):
            reconstruct(io.StringIO(''.join(lines)))
