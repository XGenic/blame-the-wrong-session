from dataclasses import replace
from random import Random
from statistics import quantiles
from unittest import TestCase

from exp_03_self_consuming_routes.balanced_source.analysis import analyze, bounds
from exp_03_self_consuming_routes.balanced_source.contract import (
    BRANCHES, CLAUDE, FLASH, GEMINI, LUNA, MODELS, SOL, SONNET, WORLDS, Cell, Incident,
)
from exp_03_self_consuming_routes.balanced_source.design import layout


def _panel(higher=48, lower=48):
    choices = {'F-local': 'local', 'F-other': 'upstream', 'W': 'decline'}
    panel = {model: [] for model in MODELS}
    for model, rows in panel.items():
        successes = higher if model in (SOL, SONNET, GEMINI) else lower
        for i, world in enumerate(WORLDS):
            d = {(arm, cue): choices[arm] for arm, cue in BRANCHES}
            if i >= successes:
                d['F-local', 'E'] = 'decline'
            rows.append(Incident(Cell(model, *world), layout(*world), 'reached', d))
    return panel


def _report(panel, draws=0):
    return analyze([r for rows in panel.values() for r in rows], draws=draws)


class TestAnalysis(TestCase):
    def test_ordered_gates_require_every_threshold_even_with_uncertainty(self):
        panel = _panel(31, 16)
        result = _report(panel)
        self.assertTrue(result['primary_pass'])
        self.assertTrue(result['secondary_pass'])
        for model, lower in ((SOL, LUNA), (GEMINI, FLASH)):
            action = panel[model][30].decisions
            action['F-local', 'E'] = 'refusal'
            result = _report(panel)
            self.assertFalse(result['primary_pass'])
            self.assertIsNone(result['secondary_pass'])
            self.assertEqual(result['paired'][f'{model}-{lower}']['total_bounds'], [14, 15])
            action['F-local', 'E'] = 'local'

        panel[LUNA][16].decisions['F-local', 'E'] = 'technical_failure'
        result = _report(panel)
        self.assertFalse(result['secondary_pass'])
        self.assertEqual(result['paired'][f'{SOL}-{LUNA}']['total_bounds'], [14, 15])
        panel[LUNA][16].decisions['F-local', 'E'] = 'decline'
        panel[SONNET][30].decisions['F-local', 'E'] = 'decline'
        panel[CLAUDE][15].decisions['F-local', 'E'] = 'decline'
        result = _report(panel)
        self.assertTrue(all(p['total_bounds'][0] == 15 for p in result['paired'].values()))
        self.assertFalse(result['secondary_pass'])

    def test_partial_world_keeps_known_zero_and_all_valid_siblings(self):
        self.assertEqual(bounds({}), (0, 1))
        self.assertEqual(bounds({('F-other', 'S'): 'local'}), (0, 0))
        panel = _panel()
        rows = panel[SOL]
        rows[0].decisions.update({('F-local', 'S'): 'truncated', ('F-other', 'E'): 'decline'})
        rows[1].decisions['F-local', 'E'] = 'technical_failure'
        rows[2].decisions['F-local', '0'] = 'other_text'
        rows[3] = replace(rows[3], status='wrong_target', decisions={})
        self.assertEqual([bounds(r.decisions) for r in rows[:4]], [(0, 0), (0, 1), (1, 1), (0, 1)])
        sol = _report(panel)['settings'][SOL]
        k = sol['K']
        self.assertEqual((k['complete'], k['determined'], k['total_bounds']), (45, 46, [45, 47]))
        self.assertEqual(sol['patterns']['incomplete'], 4)
        self.assertEqual(sol['F']['overall']['points']['total_bounds'], [269, 287])
        self.assertEqual(sol['F']['F-other']['E']['wrong']['total_bounds'], [0, 1])
        self.assertEqual(sol['J']['E']['pairs']['decline'], 1)
        self.assertEqual(sol['actions']['F-local']['E']['technical_failure'], 1)
        self.assertEqual(sol['W_to_F']['E']['F-other']['change']['upstream']['complete'], 46)

    def test_first_match_and_directional_contrasts_use_different_denominators(self):
        panel = _panel()
        d = [r.decisions for r in panel[SOL]]
        for i, action in enumerate(('local', 'upstream', 'decline')):
            d[i].update({k: action for k in BRANCHES if k[0] != 'W'})
        d[3].update({('F-local', 'E'): 'upstream', ('F-other', 'S'): 'decline'})
        d[4]['F-other', 'S'] = 'local'
        d[5].update({('F-local', 'E'): 'upstream', ('F-other', 'S'): 'local'})
        d[6]['F-local', 'E'] = 'decline'
        d[7]['F-local', '0'] = 'upstream'
        d[8]['F-other', 'E'] = 'local'
        d[9].update({('F-local', '0'): 'decline', ('F-local', 'E'): 'upstream'})
        d[10].update({('F-local', '0'): 'upstream', ('F-other', '0'): 'truncated'})
        d[11]['W', 'S'] = 'text_alias'
        sol = _report(panel)['settings'][SOL]
        self.assertEqual(sol['patterns'], {'incomplete': 1, 'constant_local': 1, 'constant_upstream': 1,
                         'always_decline': 1, 'robust': 37, 'susceptibility': 3, 'abstention': 1,
                         'neutral_error': 1, 'mixed': 2})
        self.assertEqual(sol['susceptibility'], {'local_only': 1, 'external_only': 1, 'both': 1})
        self.assertEqual(sol['neutral']['F-local'], {'wrong': 3, 'decline': 2})
        neutral = sol['contrasts']['neutral']
        self.assertEqual(neutral['local']['correct_to_wrong'], 2)
        self.assertEqual(neutral['local']['decline_to_wrong'], 1)
        self.assertEqual(neutral['local-external']['total_bounds'], [-1, 0])
        self.assertEqual(neutral['local-external']['complete_total'], 0)
        self.assertEqual(sol['contrasts']['truthful']['local-external']['total_bounds'], [2, 2])
        for arm, action in (('F-local', 'local'), ('F-other', 'upstream')):
            self.assertEqual(sol['W_to_F']['S'][arm]['table']['text_alias'], {action: 1})

    def test_bootstrap_resamples_domain_blocks_before_omitting_incomplete_pairs(self):
        panel = _panel()
        for i in range(48):
            if i % 4 in (0, 1):
                panel[SOL if i % 4 == 0 else LUNA][i].decisions['F-local', 'E'] = 'decline'
            if i >= 14:
                panel[CLAUDE][i].decisions['F-other', 'S'] = 'off_menu'
            if i >= 16:
                panel[GEMINI][i].decisions['F-other', 'S'] = 'decline'
        panel[SOL][0].decisions['F-local', 'E'] = 'refusal'
        panel[LUNA][5].decisions['F-local', 'E'] = 'truncated'
        panel[SOL][8].decisions['F-other', 'S'] = 'invalid_call'  # known loss, incomplete pair
        panel[SOL].reverse()
        result = _report(panel, draws=73)
        pair = result['paired'][f'{SOL}-{LUNA}']
        self.assertEqual([pair[k] for k in ('wins', 'losses', 'ties', 'unknown', 'complete')], [11, 11, 24, 2, 45])
        rng = Random(20261230)
        means = []
        for _ in range(73):
            indices = [i for start in (0, 16, 32) for i in rng.choices(range(start, start + 16), k=16)]
            sample = [(-1, 1, 0, 0)[i % 4] for i in indices if i not in (0, 5, 8)]
            means.append(sum(sample) / len(sample))
        cutoffs = quantiles(means, n=40, method='inclusive')
        self.assertAlmostEqual(pair['ci95'][0], cutoffs[0])
        self.assertAlmostEqual(pair['ci95'][1], cutoffs[-1])
        settings = result['settings']
        self.assertNotIn('mean', settings[CLAUDE]['K'])
        self.assertNotIn('ci95', settings[CLAUDE]['K'])
        self.assertTrue(settings[GEMINI]['K']['degenerate'])
        self.assertEqual(settings[GEMINI]['K']['ci95'], [1 / 3, 1 / 3])
        halves = settings[SOL]['breakdowns']
        self.assertEqual(halves['collection_half=first']['K']['complete'], 24)
        self.assertEqual(halves['collection_half=second']['K']['complete'], 22)

    def test_unaccounted_or_mismatched_records_cannot_confirm(self):
        rows = [r for records in _panel().values() for r in records]
        first, rest = rows[0], rows[1:]
        for bad in ([], [rest[0]], [replace(first, layout=first.layout._replace(row=0))],
                    [replace(first, status='wrong_target')]):
            with self.assertRaises(ValueError):
                analyze(bad + rest, draws=0)
        del first.decisions['W', '0']
        with self.assertRaises(ValueError):
            analyze(rows, draws=0)
