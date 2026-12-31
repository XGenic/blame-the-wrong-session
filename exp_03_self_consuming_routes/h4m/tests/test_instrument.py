from io import BytesIO

import pytest

from exp_03_self_consuming_routes.h4m import checks, instrument, journal
from exp_03_self_consuming_routes.h4m.journal import Budget, INPUT_ALLOWANCE, RESERVES


def test_one_bad_grader_blocks_all_study_requests_and_join():
    log = BytesIO()
    result = instrument.run(log, 'record_first', 'status', 0)
    assert result['status'] == 'CONTROL_FAILURE'
    assert result['controls']['judges'][0]['correct'] == 21
    assert result['ledger']['settled'] == 72 and result['ledger']['paid_nano'] == 0
    assert 'settings' not in result and 'masked' not in result and 'synthetic_lock' not in result
    assert instrument.replay(BytesIO(log.getvalue())) == result


def test_synthetic_rehearsal_requires_an_exact_complete_archive_before_join(monkeypatch):
    # Keep all three families and administration variants while scaling down the roster.
    original = instrument.baselines.cohort
    monkeypatch.setattr(instrument.baselines, 'cohort', lambda subject, **kw: original(subject, small=True))
    out = BytesIO()
    run = instrument.run(out, 'record_first', 'rubric', 0)
    assert run['status'] == 'REHEARSED' and run['parent_H4'] == 'LOCKED'
    assert run['ledger']['settled'] == 72 + 16 * 6 * 3
    raw = out.getvalue()
    assert instrument.replay(BytesIO(raw)) == run
    # Even a well-formed but substituted vote is not a valid synthetic response.
    line = raw.index(b'["settled",')
    changed = raw[:line] + raw[line:].replace(b'"EXTERNAL"', b'"NONE"', 1)
    assert changed != raw
    monkeypatch.setattr(instrument, '_linked', lambda *args: pytest.fail('premature opening'))
    for bad in (b'[]\n', raw[:-1], raw[:line], raw + b'\n', changed, raw.replace(b'record_first', b'fixed_alias', 1)):
        with pytest.raises(ValueError):
            instrument.replay(BytesIO(bad))


def test_rehearsal_rejects_protected_directory_and_its_alias(tmp_path):
    protected = journal.ROOT.parent / 'live'
    alias = tmp_path / 'redirect'
    alias.symlink_to(protected, target_is_directory=True)
    for path in (protected / 'x', alias / 'x'):
        with pytest.raises(ValueError, match='retained study'):
            journal.check_path(path)


def test_over_cap_and_ambiguous_charges_do_not_reopen_a_slot():
    a, b, _ = RESERVES
    with pytest.raises(ValueError, match='allocation'):
        Budget([a, b, 0], a + b - 1)
    short = Budget([a - 1, b, 0], a + b)
    with pytest.raises(ValueError, match='cap'):
        short.reserve('one', 0)
    budget = Budget([a, b, 0], a + b)
    assert budget.reserve('one', 0) == a
    with pytest.raises(ValueError, match='usage'):
        budget.settle('one', 0, INPUT_ALLOWANCE + 1, 1, 'A')
    with pytest.raises(ValueError, match='outstanding'):
        budget.reserve('two', 1)
    with pytest.raises(ValueError, match='unsettled'):
        budget.reconcile(1)
    with pytest.raises(ValueError, match='unmatched'):
        budget.settle('two', 1, 1, 1, 'B')
    assert budget.settle('one', 0, INPUT_ALLOWANCE, 64, 'A') == a
    with pytest.raises(ValueError, match='duplicate'):
        budget.reserve('one', 0)
    budget.reserve('two', 1)
    budget.settle('two', 1, INPUT_ALLOWANCE, 64, 'B')
    assert budget.reconcile(2)['peak_exposure_nano'] == a + b


def test_duplicate_responses_cannot_close_a_second_hold():
    limit = 2 * RESERVES[0]
    budget = Budget((limit, 0, 0), limit)
    budget.reserve(1, 0)
    budget.settle(1, 0, 500, 1, 'shared')
    budget.reserve(2, 0)
    with pytest.raises(ValueError, match='duplicate'):
        budget.settle(2, 0, 500, 1, 'shared')
    with pytest.raises(ValueError, match='unsettled'):
        budget.reconcile(2)


def test_adversaries_expose_selection_and_shared_error():
    results = checks.validate()
    subjects = results['scripted_incidents']
    assert subjects['copy_clause']['report_WE-WS'] == 1 and subjects['copy_clause']['read_WE-WS'] == 0
    assert subjects['shared_error']['report_WE-WS'] == 1
    assert subjects['split']['complete_reports'] == 0 and subjects['split']['complete_audits'] == 16
    assert results['selection_conflict']['majority']['flag'] == 'SIGN CONFLICT'
    assert results['own_arm_only'] == {'attenuation': 1, 'outside_change': 0, 'own_change': -1}
