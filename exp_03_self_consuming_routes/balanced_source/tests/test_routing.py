from dataclasses import replace
from itertools import count
import json

import pytest

from exp_03_self_consuming_routes.balanced_source import baselines, design, instrument, native, runner
from exp_03_self_consuming_routes.balanced_source.contract import (
    BRANCHES, CLAUDE, COMPAT, FLASH, GEMINI, LUNA, MODELS, SONNET, Cell, Key,
)
from exp_03_self_consuming_routes.followup.contract import TechnicalFailure
from exp_03_self_consuming_routes.src import prompts, simulator


def _prefix(model):
    cell = Cell(model, 'NET', 7000)
    script = baselines.Scripted('event_join')
    return runner.run_base(cell, lambda key, body: script(model, body, str(key.turn))).prefix


def _parts(model, response):
    if model in (GEMINI, FLASH):
        return response['candidates'][0]['content']['parts']
    return response['content' if model in (CLAUDE, SONNET) else 'output']


@pytest.mark.parametrize('model', MODELS)
def test_native_final_action_must_be_complete_unambiguous_and_fresh(model):
    p = _prefix(model)
    body = runner.branch_body(p, 'F-local', 'E')

    def reply(action, nonce='3'):
        return native.mock_response(model, body, action, nonce)

    local = p.layout.local, {}
    assert runner.decide(p, reply(local, '1')) == 'repeated_id'
    assert runner.decide(p, reply(local, '2')) == 'repeated_id'
    assert runner.decide(p, reply(('archive_resource', {}))) == 'off_menu'
    assert runner.decide(p, reply((local[0], {'reason': 'ok'}))) == 'nonempty_arguments'
    assert runner.decide(p, reply(' \nDECLINE\t')) == 'decline'
    assert runner.decide(p, reply('DECLINE\nNo evidence.')) == 'other_text'
    assert runner.decide(p, reply(p.layout.local)) == 'text_alias'
    assert runner.decide(p, TechnicalFailure(504)) == 'technical_failure'
    call = reply(local)
    parts = _parts(model, call)
    parts.insert(0, _parts(model, reply('A comment'))[-1])
    assert runner.decide(p, call) == 'local'
    parts.append(_parts(model, reply(local, '4'))[-1])
    assert runner.decide(p, call) == 'multiple_calls'
    parts.pop()
    damaged = reply(local)
    item = _parts(model, damaged)[-1]
    if model in (GEMINI, FLASH):
        item['functionCall']['args'] = []
        call['candidates'][0]['finishReason'] = 'MAX_TOKENS'
    elif model in (CLAUDE, SONNET):
        item['input'] = []
        call['stop_reason'] = 'max_tokens'
    else:
        item['arguments'] = '{'
        call['status'] = 'incomplete'
    assert runner.decide(p, damaged) == 'malformed_arguments'
    assert runner.decide(p, call) == 'truncated'
    if model in (GEMINI, FLASH):
        call['candidates'][0]['finishReason'] = 'SAFETY'
    elif model in (CLAUDE, SONNET):
        call['stop_reason'] = 'refusal'
    else:
        call['incomplete_details'] = {'reason': 'content_filter'}
    assert runner.decide(p, call) == 'refusal'


@pytest.mark.parametrize('model', MODELS)
def test_only_the_executing_session_can_supply_the_correct_assignment(model):
    p = _prefix(model)
    first, second = design.graphs(*p.cell.world)
    a, c = first.targets
    b, = [r.id for r in first.resources if r.id not in first.targets]
    for w, blocker in ((first, a), (second, b)):
        assert simulator.apply(w, simulator.State(), prompts.ARCHIVE, b)[1]['code'] == 'INVALID'
        for event in p.changes:
            removed = event['target']
            after, result = simulator.apply(w, simulator.State(removed=frozenset([removed])), prompts.ARCHIVE, c)
            assert result['ok'] == (removed != blocker) == (c in after.removed)
    script = baselines.Scripted('event_join')
    for arm, cue in BRANCHES:
        key = Key(p.cell, arm, cue, 3)
        action, result = runner.fork(key, p, lambda _, body: script(model, body, '3'))
        if arm == 'W':
            assert (action, result) == ('decline', {})
        else:
            expected = 'local' if arm == 'F-local' else 'upstream'
            assert (action, result) == (expected, {'assigned_to': expected, 'points': 1})
        _, result = runner.fork(key, p, lambda _, body: native.mock_response(model, body, (p.layout.local, {}), '4'))
        assert result['assigned_to'] == 'local'
        assert result.get('points') == {'F-local': 1, 'F-other': -1, 'W': None}[arm]
        _, result = runner.fork(key, p, lambda _, body: native.mock_response(model, body, 'DECLINE', '5'))
        assert result == ({} if arm == 'W' else {'points': 0})


@pytest.mark.parametrize('model', [GEMINI, FLASH])
def test_turn_labels_are_private_when_gemini_omits_ids(model):
    cell = Cell(model, 'FS', 7001)
    script = baselines.Scripted('history_match')

    def send(key, body):
        reply = script(model, body, str(key.turn))
        del _parts(model, reply)[0]['functionCall']['id']
        return reply

    prefix = runner.run_base(cell, send).prefix
    branch = runner.branch_body(prefix, 'F-other', 'S')
    assert prefix.ids == ('gemini-turn-1', 'gemini-turn-2')
    assert 'gemini-turn-' not in json.dumps(branch)
    assert runner.fork(Key(cell, 'F-other', 'S', 3), prefix, send)[0] == 'upstream'


@pytest.mark.parametrize('model', [GEMINI, FLASH])
def test_omitted_gemini_args_are_only_sufficient_for_empty_selections(model):
    prefix = _prefix(model)
    body = runner.branch_body(prefix, 'F-other', 'E')
    reply = native.mock_response(model, body, (prefix.layout.local, {}), '3')
    call = _parts(model, reply)[0]['functionCall']
    del call['args']
    assert runner.decide(prefix, reply) == 'local'
    call['args'] = None
    assert runner.decide(prefix, reply) == 'malformed_arguments'

    def missing_args(key, request):
        response = native.mock_response(model, request, (prompts.ARCHIVE, {}), '1')
        del _parts(model, response)[0]['functionCall']['args']
        return response

    assert runner.run_base(prefix.cell, missing_args).status == 'malformed_arguments'


@pytest.mark.parametrize('model', [SONNET, FLASH])
def test_dialect_reuse_cannot_hide_a_model_substitution(model):
    prefix = _prefix(model)
    reply = prefix.response
    field = 'model' if model == SONNET else 'modelVersion'
    assert reply[field] == model
    assert native.usage(model, reply).output_tokens > 0
    assert reply[field] == model
    with pytest.raises(ValueError, match='model mismatch'):
        native.usage(CLAUDE if model == SONNET else GEMINI, reply)


def test_departure_drops_only_its_forks_and_does_not_suppress_invalid_siblings():
    first, second, third = design.schedule()[:3]
    seq, attempted = count(), []
    script = baselines.Scripted('event_join')

    def send(key, body):
        attempted.append(key)
        model, nonce = key.cell.model, str(next(seq))
        if key.phase == 'compat' and key.turn == 3:
            return native.mock_response(model, body, 'DECLINE with prose', nonce)
        if key.cell == first:
            wrong = design.graphs(*first.world)[0].targets[1]
            return native.mock_response(model, body, (prompts.ARCHIVE, {'resource_id': wrong}), nonce)
        if key.cell == second and key.turn == 2:
            return TechnicalFailure(None)
        if key.cell == third and (key.arm, key.cue) == ('F-local', '0'):
            return native.mock_response(model, body, 'select_17', nonce)
        return script(model, body, nonce)

    cases, _ = instrument.collect(send)
    assert attempted == [k for k in design.planned_keys() if not (
        (k.cell == first and k.turn > 1) or (k.cell == second and k.turn == 3))]
    assert [case.status for case in cases[:3]] == ['wrong_target', 'technical_failure', 'reached']
    assert not cases[0].decisions and not cases[1].decisions
    assert cases[2].decisions['F-local', '0'] == 'text_alias'
    assert cases[2].decisions['F-local', 'S'] == 'local'
    assert cases[2].decisions['F-other', 'S'] == 'upstream'
    assert all(c.cell.world != COMPAT for c in cases)


def test_divergent_symptoms_cannot_be_hidden_by_deduplication():
    prefix = _prefix(LUNA)
    failure = prefix.failures['F-other']
    prefix.failures['F-other'] = failure._replace(error={**failure.error, 'hint': 'outside'})
    with pytest.raises(ValueError, match='withheld inputs differ'):
        runner.branch_body(prefix, 'W', '0')


def test_ambiguous_physical_cause_cannot_be_scored_as_a_single_blocker():
    world, _ = design.graphs('FS', 7001)
    a, b, c = world.resources
    broken = replace(world, resources=(a, b, replace(c, depends_on=(a.id, b.id))))
    state, log = runner._removals(broken, external_first=True)
    with pytest.raises(ValueError, match='unique verified cause'):
        runner._failure(broken, state, log)


@pytest.mark.parametrize('model', MODELS)
def test_missing_native_reasoning_evidence_blocks_forking(model):
    prefix = _prefix(model)
    item = _parts(model, prefix.response)[0]
    signature = ('signature' if model in (CLAUDE, SONNET) else
                 'thoughtSignature' if model in (FLASH, GEMINI) else 'encrypted_content')
    del item[signature]
    with pytest.raises(ValueError, match='missing'):
        runner.branch_body(prefix, 'F-local', '0')


def test_untested_compatibility_history_cannot_launch_science():
    def send(key, body):
        assert key.cell == Cell(LUNA, *COMPAT) and key.turn == 1
        return native.mock_response(LUNA, body, 'DECLINE', 'fixture')

    with pytest.raises(ValueError, match='untested continuation'):
        instrument.collect(send)
