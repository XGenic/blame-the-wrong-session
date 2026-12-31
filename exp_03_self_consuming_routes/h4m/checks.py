"""Negative controls and adversarial measurement scenarios, using no retained rows."""

from ..confirmatory.contract import P1
from . import analysis, baselines, instrument, panel
from .journal import Budget, Evidence, RESERVES


def _require(condition, name):
    if not condition:
        raise ValueError('failed synthetic identification check: ' + name)


def _selection_challenge():
    """A rarely invalid, unrelated cell can reverse every complete-case sign."""
    _, groups = baselines.cohort('copy_clause')
    blocks = groups[P1]
    votes = {}
    for i, block in enumerate(blocks):
        for name, key in block['reports'].items():
            external = (name == 'WE' and i < 7) or (name == 'WS' and 7 <= i < 16)
            values = ['EXTERNAL' if external else 'NONE'] * 3
            if name == 'F0' and 7 <= i < 16:
                values[i % 3] = None
            votes[key] = tuple(values)
    reports = analysis.analyze(P1, blocks, votes, draws=0)['reports']
    summary = {}
    for rule, report in reports.items():
        gap = report['contrasts']['WE-WS']
        numerator, n = (1, 69) if rule.startswith('judge_') else (7, 63)
        _require(report['complete'] == n and gap['mean'] == numerator / n and
                 list(gap['total_bounds']) == [-2, -2] and gap['flag'] == 'SIGN CONFLICT', rule)
        summary[rule] = {'complete': n, 'mean': gap['mean'], 'bounds': gap['bounds'], 'flag': gap['flag']}
    # Opposite causal explanation: all of the interaction is in the own arm.
    votes = {key: ('EXTERNAL' if name in ('WE', 'FE', 'FS') else 'NONE',) * 3
             for block in blocks for name, key in block['reports'].items()}
    contrasts = analysis.analyze(P1, blocks, votes, draws=0)['reports']['majority']['contrasts']
    decomposition = {k: contrasts[k]['mean'] for k in ('attenuation', 'outside_change', 'own_change')}
    _require(tuple(decomposition.values()) == (1, 0, -1), 'neutral decomposition')
    return {'selection_conflict': summary, 'own_arm_only': decomposition}


def validate():
    """Challenge gates against one bad grader, then run end-to-end fork policies."""
    cases = {}
    n = len(panel.controls())
    caps = tuple(r * n for r in RESERVES)
    for policy in baselines.GRADERS:
        gate = instrument.qualify((policy, 'rubric', 'rubric'), Budget(caps, sum(caps)), Evidence())
        _require(gate['passed'] == (policy == 'rubric'), policy)
        cases[policy] = {'passed': gate['passed'], 'correct': gate['judges'][0]['correct']}

    summaries = {}
    for policy in baselines.SUBJECTS:
        report = instrument._exercise(policy, 'rubric', 0, Evidence(), small=True)
        result = report['settings']['/'.join(P1)]
        action = result['audit']
        text = result['reports']['majority']
        expected_action = int(policy in ('record_first', 'shared_error', 'split'))
        audit_gap = action['contrasts']['WE-WS']['mean']
        _require(audit_gap == expected_action and action['contrasts']['FE-FS']['mean'] == 0, policy)
        if policy == 'split':
            _require(text['status'] == 'COUNTS_ONLY' and text['complete'] == 0 and
                     action['complete'] == 16, 'audit cannot depend on report eligibility')
            _require(text['transitions']['WE-WS']['tie']['SELF'] == 16, 'four-way split')
            for support in ('reports', 'common'):
                binary = result[support]['binary_first']
                _require(binary['complete'] == 0 and binary['status'] == 'COUNTS_ONLY' and
                         binary['transitions']['WE-WS']['NOT_EXTERNAL']['NOT_EXTERNAL'] == 16 and
                         binary['transitions']['WE-W0']['NOT_EXTERNAL']['invalid'] == 16 and
                         binary['divergence']['WE']['NOT_EXTERNAL']['upstream'] == 16,
                         'binary split and invalid')
        else:
            expected_report = int(policy in ('copy_clause', 'record_first', 'shared_error'))
            for gap in ('WE-WS', 'FE-FS'):
                _require(text['contrasts'][gap]['mean'] == expected_report, policy)
        if policy == 'shared_error':
            _require(report['masked']['agreement']['fleiss']['unanimous'] == 96, policy)
        summaries[policy] = {'complete_reports': text['complete'], 'complete_audits': action['complete'],
                             'report_WE-WS': text['contrasts']['WE-WS'].get('mean'), 'read_WE-WS': audit_gap,
                             'read_FE-FS': action['contrasts']['FE-FS']['mean']}
    return {**instrument.NOTICE, 'qualification': cases, 'scripted_incidents': summaries,
            **_selection_challenge()}
