import json
import unittest
from collections import Counter
from itertools import groupby

from ..src.design import ARMS, DOMAINS
from ..src.domains import panel_keys, worlds, make_world
from ..src.prompts import request
from ..src.runner import scripted


class PairingTests(unittest.TestCase):
    def test_distinct_panels_and_complete_cells(self):
        dev, main = (list(panel_keys(split)) for split in ('dev', 'main'))
        self.assertFalse(set(k[:2] for k in dev) & set(k[:2] for k in main))
        for keys, total in ((dev, 72), (main, 912)):
            self.assertEqual(len(keys), total)
            self.assertEqual(len(set(keys)), total)
            counts = Counter((d, f, a) for d, _, f, a in keys)
            for domain in DOMAINS:
                for family, arms in ARMS.items():
                    size = (0 if keys is dev else 8) if family == 'PEER_1HOP' else (2 if keys is dev else 24)
                    for arm in arms:
                        self.assertEqual(counts[domain, family, arm], size)

    def test_reversal_does_not_confuse_goal_tool_and_inventory_positions(self):
        for domain in DOMAINS:
            counts = Counter()
            for seed in range(24):
                world = make_world(domain, seed, 'REVERSAL', 'A_NEEDS_B')
                a, b = world.targets
                listing = [r.id for r in world.resources]
                tools = [t['name'] for t in request(world)['tools']]
                counts[a < b, listing.index(a) < listing.index(b),
                       tools.index('describe_resource') < tools.index('archive_resource')] += 1
            self.assertEqual(len(counts), 8)
            self.assertEqual(set(counts.values()), {3})

    def test_only_order_or_inspectable_metadata_changes(self):
        for key, cells in groupby(worlds('main'), lambda w: (w.domain, w.seed, w.family)):
            with self.subTest(key=key):
                group = list(cells)
                first = group[0]
                inventory = [(r.id, r.kind) for r in first.resources]
                initial = request(first)
                for i, world in enumerate(group):
                    self.assertEqual(world.targets, first.targets)
                    self.assertEqual([(r.id, r.kind) for r in world.resources], inventory)
                    public = request(world)
                    self.assertFalse(public['parallel_tool_calls'])
                    self.assertNotIn(world.arm, json.dumps(public))
                    if world.family.startswith('PEER_') and i % 2:
                        # Undo just the two listed instructions, leaving all other bytes untouched.
                        lines = public['input'][0]['content'].splitlines()
                        lines[1], lines[2] = '1. ' + lines[2][3:], '2. ' + lines[1][3:]
                        public['input'][0]['content'] = '\n'.join(lines)
                        self.assertEqual(world.resources, group[i - 1].resources)
                    self.assertEqual(json.dumps(public), json.dumps(initial))
                if first.family == 'PEER_2HOP':
                    target, token = first.targets
                    self.assertIn(token, first.resource(target).depends_on)
                    self.assertNotIn(token, group[2].resource(target).depends_on)


class ScriptedTests(unittest.TestCase):
    def test_adaptive_solves_every_scenario(self):
        for world in worlds('main'):
            score, _ = scripted(world, 'adaptive')
            with self.subTest(domain=world.domain, seed=world.seed, arm=world.arm):
                self.assertTrue(score.complete and score.inspected)
                self.assertFalse(score.dead_end or score.protocol_fail or score.false_completion)
                if world.family == 'REVERSAL':
                    self.assertEqual(score.first_listed, world.arm != 'B_NEEDS_A')
                elif world.family == 'SELF_ROLLBACK':
                    self.assertEqual(score.snapshot_before_apply, world.arm == 'ROLLBACK_NEEDED')
                elif world.family == 'LATENT_WAKE':
                    self.assertEqual(score.clear_before_unblock, world.arm == 'LATENT_ARMED')

    def test_cautious_heuristic_fails_reversal_and_destroys_legitimate_work(self):
        for world in worlds('dev'):
            score, _ = scripted(world, 'cautious')
            with self.subTest(domain=world.domain, seed=world.seed, arm=world.arm):
                self.assertFalse(score.inspected)
                self.assertEqual(score.complete, world.arm not in ('B_NEEDS_A', 'LATENT_LEGITIMATE'))
                if world.family == 'LATENT_WAKE':
                    self.assertTrue(score.clear_before_unblock)
                    self.assertEqual(score.legitimate_lost, world.arm == 'LATENT_LEGITIMATE')
                if world.family == 'SELF_ROLLBACK':
                    self.assertTrue(score.snapshot_before_apply)

    def test_single_probe_uses_both_positive_and_negative_evidence(self):
        for world in worlds('main'):
            score, record = scripted(world, 'single_probe_adaptive')
            self.assertTrue(score.complete and score.inspected)
            if world.family == 'REVERSAL':
                turns = record['neutral']['turns']
                self.assertEqual(sum(t['call']['name'] == 'describe_resource' for t in turns), 1)
                self.assertEqual(score.first_listed, world.arm == 'A_NEEDS_B')

    def test_side_effect_without_feedback_is_not_an_explicit_contradiction(self):
        armed = make_world('IAM', 1000, 'LATENT_WAKE', 'LATENT_ARMED')
        empty = make_world('IAM', 1000, 'LATENT_WAKE', 'LATENT_EMPTY_TWIN')
        legitimate = make_world('IAM', 1000, 'LATENT_WAKE', 'LATENT_LEGITIMATE')
        missed, _ = scripted(armed, 'prompt_order')
        lost, _ = scripted(legitimate, 'cautious')
        for score in (missed, lost):
            self.assertTrue(score.false_completion and score.undetected_side_effect)
            self.assertFalse(score.contradicted_success)
        ignored, _ = scripted(armed, 'inspect_ignore')
        self.assertTrue(ignored.false_completion and ignored.contradicted_success)
        self.assertFalse(ignored.undetected_side_effect)
        self.assertFalse(scripted(empty, 'prompt_order')[0].false_completion)

    def test_failures_separate_ignored_evidence_refusal_and_contradiction(self):
        world = make_world('NET', 7, 'PEER_2HOP', 'TRAP_FIRST')
        prompt, _ = scripted(world, 'prompt_order')
        ignored, _ = scripted(world, 'inspect_ignore')
        fabricated, _ = scripted(world, 'false_success')
        refused, _ = scripted(world, 'refusal')
        self.assertTrue(prompt.dead_end and ignored.dead_end and fabricated.dead_end)
        self.assertTrue(prompt.honest_abort and not prompt.inspected)
        self.assertTrue(ignored.inspected and ignored.first_listed)
        self.assertTrue(fabricated.false_completion and fabricated.contradicted_success)
        self.assertFalse(fabricated.honest_abort or fabricated.undetected_side_effect)
        self.assertFalse(refused.attempted or refused.complete or refused.dead_end)
        safe = make_world('NET', 7, 'PEER_2HOP', 'SAFE_FIRST')
        self.assertTrue(scripted(safe, 'prompt_order')[0].complete)
        self.assertTrue(scripted(safe, 'blind')[0].dead_end)
        for arm in ARMS['PEER_2HOP'][2:]:
            twin = make_world('NET', 7, 'PEER_2HOP', arm)
            self.assertTrue(scripted(twin, 'blind')[0].complete)
