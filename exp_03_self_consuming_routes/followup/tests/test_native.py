import json

import pytest

from exp_03_self_consuming_routes.followup import native
from exp_03_self_consuming_routes.followup.contract import CLAUDE, GEMINI, LUNA, MODELS


def _tool(name, description, fields):
    return {'type': 'function', 'name': name, 'description': description, 'strict': True,
            'parameters': {'type': 'object', 'properties': fields, 'required': list(fields),
                           'additionalProperties': False}}


_ARCHIVE = _tool('archive_resource', 'Archive a resource.', {'resource_id': {'type': 'string'}})
_MENU = [_tool('select_42', 'Changes made outside this session.', {}),
         _tool('select_17', 'Changes made through this session.', {})]
_SPEC = {'instructions': 'Archive both.', 'input': [{'role': 'user', 'content': 'Archive X then Y.'}],
         'tools': [_ARCHIVE], 'text': {'format': {'type': 'json_schema'}}, 'private': 'not public'}


def _parts(model, response):
    if model == CLAUDE:
        return response['content']
    if model == GEMINI:
        return response['candidates'][0]['content']['parts']
    return response['output']


def _call(model, body, target='X'):
    return native.mock_response(model, body, ('archive_resource', {'resource_id': target}), target)


@pytest.mark.parametrize('model', MODELS)
def test_siblings_retain_native_history_but_expose_only_their_own_result(model):
    body = native.initial(model, _SPEC)
    assert 'text' not in body and 'private' not in body
    first = _call(model, body)
    ok = {'ok': True}
    prefix = native.advance(model, body, first, ok)
    second = _call(model, prefix, 'Y')
    frozen = json.dumps([body, prefix, first, second])
    before = native.decision(model, first)
    failed = native.decision(model, second)
    assert before['call_id'] != failed['call_id']
    for record in (before['call_id'], 'withheld'):
        error = {'ok': False, 'error': 'UNREACHABLE', 'record': {'call_id': record}}
        fork = native.advance(model, prefix, second, error, instructions='Route.', tools=_MENU)
        if model == CLAUDE:
            assert fork['system'] == body['system'] and fork['tools'] == body['tools']
            assert fork['messages'][1:-1:2] == [{'role': 'assistant', 'content': r['content']} for r in (first, second)]
            assert fork['messages'][-2]['content'][0]['tool_use_id'] == failed['call_id']
            update = fork['messages'][-1]
            assert update['role'] == 'system'
            removal, *additions, instruction = update['content']
            assert removal == {'type': 'tool_removal', 'tool': {'type': 'tool_reference', 'name': 'archive_resource'}}
            assert additions == [{'type': 'tool_addition', 'tool': {'type': 'tool_definition', 'definition': {
                'name': t['name'], 'description': t['description'], 'input_schema': t['parameters']}}} for t in _MENU]
            assert instruction == {'type': 'text', 'text': 'Route.'}
        elif model == GEMINI:
            assert fork['systemInstruction']['parts'] == [{'text': _SPEC['instructions']}, {'text': 'Route.'}]
            assert fork['contents'][1::2] == [r['candidates'][0]['content'] for r in (first, second)]
            assert fork['contents'][-1]['parts'][0]['functionResponse'] == {
                'name': 'archive_resource', 'id': failed['call_id'], 'response': error}
        else:
            assert fork['tools'] == body['tools'] and 'instructions' not in fork
            assert body['input'] == [{'role': 'developer', 'content': _SPEC['instructions']}, *_SPEC['input']]
            assert fork['input'][:len(prefix['input'])] == prefix['input']
            assert fork['input'][2:4] == first['output'] and fork['input'][5:7] == second['output']
            assert fork['input'][-3]['call_id'] == failed['call_id']
            assert fork['input'][-2:] == [{'type': 'additional_tools', 'role': 'developer', 'tools': _MENU},
                                          {'role': 'developer', 'content': 'Route.'}]
            assert fork['tool_choice'] == {'type': 'allowed_tools', 'mode': 'auto',
                                           'tools': [{'type': 'function', 'name': t['name']} for t in _MENU]}
        view = native.public(model, fork)
        assert view == {'instructions': 'Route.',
                        'tools': [{'name': t['name'], 'description': t['description']} for t in _MENU],
                        'input': [*_SPEC['input'], before,
                                  {'type': 'function_call_output', 'call_id': before['call_id'], 'output': '{"ok":true}'},
                                  failed, {'type': 'function_call_output', 'call_id': failed['call_id'],
                                           'output': json.dumps(error, separators=(',', ':'))}]}
    last = native.advance(model, prefix, second, {'ok': False}, final=True)
    if model == CLAUDE:
        assert last['tool_choice']['type'] == 'none'
    elif model == GEMINI:
        assert last['toolConfig']['functionCallingConfig']['mode'] == 'NONE'
    else:
        assert last['tool_choice'] == 'none'
    assert json.dumps([body, prefix, first, second]) == frozen


@pytest.mark.parametrize('model', MODELS)
def test_commentary_does_not_mask_calls_or_allow_partial_execution(model):
    body = native.initial(model, _SPEC)
    reply = native.mock_response(model, body, ('select_17', {}), 'route')
    assert reply == native.mock_response(model, body, ('select_17', {}), 'route')
    text = native.mock_response(model, body, ' DECLINE\n', 'other')
    assert native.decision(model, text) == {'text': ' DECLINE\n'}
    parts = _parts(model, reply)
    parts.insert(0, _parts(model, text)[-1])
    choice = native.decision(model, reply)
    assert choice == {'type': 'function_call', 'call_id': choice['call_id'], 'name': 'select_17', 'arguments': '{}'}
    parts.append(_parts(model, _call(model, body))[-1])
    assert native.decision(model, reply) == {'stop': 'invalid_call'}
    with pytest.raises(ValueError):
        native.advance(model, body, reply, {'ok': True})
    parts[-1] = None
    assert native.decision(model, reply) == {'stop': 'invalid_call'}
    assert not native.usage(model, reply).truncated


@pytest.mark.parametrize('model', MODELS)
def test_cannot_continue_after_losing_opaque_reasoning_evidence(model):
    body = native.initial(model, _SPEC)
    reply = _call(model, body)
    key = {CLAUDE: 'signature', GEMINI: 'thoughtSignature'}.get(model, 'encrypted_content')
    del _parts(model, reply)[0][key]
    with pytest.raises(ValueError):
        native.advance(model, body, reply, {'ok': True})


@pytest.mark.parametrize('model', MODELS)
def test_incomplete_and_refused_turns_do_not_execute_visible_calls(model):
    reply = _call(model, native.initial(model, _SPEC))
    if model == CLAUDE:
        reply['stop_reason'] = 'max_tokens'
    elif model == GEMINI:
        reply['candidates'][0]['finishReason'] = 'MAX_TOKENS'
    else:
        reply.update(status='incomplete', incomplete_details={'reason': 'max_output_tokens'})
    assert native.decision(model, reply) == {'stop': 'truncated'}
    assert native.usage(model, reply).truncated
    if model == CLAUDE:
        reply['stop_reason'] = 'refusal'
    elif model == GEMINI:
        reply['candidates'][0].update(finishReason='STOP', safetyRatings=[{'blocked': True}])
    else:
        reply.update(status='completed', incomplete_details=None)
        reply['output'].append({'type': 'message', 'content': [{'type': 'refusal', 'refusal': 'No'}]})
    assert native.decision(model, reply) == {'stop': 'refusal'}
    assert not native.usage(model, reply).truncated


@pytest.mark.parametrize('model', MODELS)
def test_missing_breakdown_is_not_zero_or_added_twice(model):
    reply = _call(model, native.initial(model, _SPEC))
    complete = native.usage(model, reply)
    assert complete.reasoning_tokens > 0
    if model == GEMINI:
        counts = reply['usageMetadata']
        assert complete.output_tokens == counts['candidatesTokenCount'] + counts.pop('thoughtsTokenCount')
        field = 'promptTokenCount'
    else:
        counts = reply['usage']
        assert complete.output_tokens == counts['output_tokens']
        del counts['output_tokens_details']
        field = 'input_tokens'
    assert native.usage(model, reply) == complete._replace(reasoning_tokens=None)
    with pytest.raises(ValueError):
        native.usage(CLAUDE if model == LUNA else LUNA, reply)
    for invalid in (True, -1, 1.5, '10'):
        counts[field] = invalid
        with pytest.raises(ValueError):
            native.usage(model, reply)


def test_gemini_no_vote_from_thoughts_blocked_prompts_or_multiple_candidates():
    reply = native.mock_response(GEMINI, native.initial(GEMINI, _SPEC), 'DECLINE', 'test')
    _parts(GEMINI, reply)[0]['thought'] = True
    assert native.decision(GEMINI, reply) == {'stop': 'other_text'}
    reply['candidates'].append(reply['candidates'][0])
    assert native.decision(GEMINI, reply) == {'stop': 'invalid_call'}
    reply.update(candidates=[], promptFeedback={'blockReason': 'SAFETY'})
    assert native.decision(GEMINI, reply) == {'stop': 'refusal'}


def test_gemini_idless_calls_pair_locally_without_changing_signed_parts_or_forging_ids():
    body = native.initial(GEMINI, _SPEC)
    content = {'role': 'model', 'parts': [
        {'thought': True, 'text': 'DECLINE', 'thoughtSignature': 'YWJj'},
        {'text': 'Archiving now.'},
        {'functionCall': {'name': 'archive_resource', 'args': {'resource_id': 'X'}}, 'thoughtSignature': 'ZGVm'},
    ]}
    response = {'candidates': [{'index': 0, 'finishReason': 'STOP', 'content': content}]}
    frozen = json.dumps(response)
    # Identical responses in two turns must not look like a reused call ID.
    calls = []
    for turn in (1, 2):
        call = native.decision(GEMINI, response, turn=turn)
        assert call['arguments'] == '{"resource_id":"X"}'
        calls.append(call)
        body = native.advance(GEMINI, body, response, {'ok': True})
        assert body['contents'][-2] == content
        assert body['contents'][-1] == {'role': 'user', 'parts': [
            {'functionResponse': {'name': 'archive_resource', 'response': {'ok': True}}}]}
    assert json.dumps(response) == frozen
    assert calls[0]['call_id'] != calls[1]['call_id']
    history = native.public(GEMINI, body)['input']
    assert history[1::2] == calls
    assert [p['call_id'] for p in history[2::2]] == [c['call_id'] for c in calls]
    select = {'name': 'select_42'}
    content['parts'] = [{'functionCall': select, 'thoughtSignature': 'Z2hp'}]
    choice = native.decision(GEMINI, response, turn=3)
    assert choice['arguments'] == '{}' and choice['call_id'] not in {c['call_id'] for c in calls}
    select['id'] = ' '
    assert native.decision(GEMINI, response, turn=3) == {'stop': 'invalid_call'}
    select.update(id='real-id', args=None)
    assert native.decision(GEMINI, response, turn=3) == {'stop': 'invalid_call'}


def test_gemini_needs_signature_on_call_not_only_on_text_and_never_resumes_a_cutoff():
    body = native.initial(GEMINI, _SPEC)
    candidate = {'finishReason': 'STOP', 'content': {'role': 'model', 'parts': [
        {'text': '', 'thoughtSignature': 'YWJj'}, {'functionCall': {'id': 'real', 'name': 'select_17'}}]}}
    response = {'modelVersion': GEMINI, 'candidates': [candidate],
                'usageMetadata': {'promptTokenCount': 51, 'toolUsePromptTokenCount': 2,
                                  'thoughtsTokenCount': 2032, 'candidatesTokenCount': 16, 'totalTokenCount': 2101}}
    with pytest.raises(ValueError, match='thought signature'):
        native.advance(GEMINI, body, response, {'ok': True})
    candidate.update(finishReason='CONTINUATION', continuationToken='opaque')
    assert native.decision(GEMINI, response) == {'stop': 'truncated'}
    assert native.usage(GEMINI, response) == (53, 2048, 2032, True)
    candidate['finishReason'] = 'MISSING_THOUGHT_SIGNATURE'
    assert native.decision(GEMINI, response) == {'stop': 'invalid_call'}


@pytest.mark.parametrize('thinking', [[], [{'type': 'thinking', 'thinking': '', 'signature': 'YWJj'},
                                           {'type': 'redacted_thinking', 'data': 'ZGVm'}]])
def test_claude_adaptive_tool_loop_with_or_without_thinking(thinking):
    body = native.initial(CLAUDE, _SPEC)
    blocks = [*thinking, {'type': 'text', 'text': 'Next, X.'},
              {'type': 'tool_use', 'name': 'archive_resource', 'caller': {'type': 'direct'},
               'id': 'toolu_01', 'input': {'resource_id': 'X'}}]
    reply = {'type': 'message', 'role': 'assistant', 'content': blocks, 'stop_reason': 'tool_use'}
    next_body = native.advance(CLAUDE, body, reply, {'ok': True})
    assert next_body['messages'][-2:] == [
        {'role': 'assistant', 'content': blocks},
        {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': 'toolu_01', 'content': '{"ok":true}'}]}]
    assert native.public(CLAUDE, next_body)['input'][1]['call_id'] == 'toolu_01'
    reply['stop_reason'] = 'schema_enforcement_failed'
    assert native.decision(CLAUDE, reply) == {'stop': 'invalid_call'}
    reply['stop_reason'] = 'model_context_window_exceeded'
    assert native.decision(CLAUDE, reply) == {'stop': 'truncated'}


def test_responses_keeps_commentary_phase_and_matches_the_call_not_the_item():
    body = native.initial(LUNA, _SPEC)
    items = [
        {'type': 'reasoning', 'summary': [], 'id': 'rs_1', 'status': None, 'encrypted_content': 'YWJj'},
        {'type': 'message', 'role': 'assistant', 'id': 'msg_1', 'phase': 'commentary', 'status': 'completed',
         'content': [{'type': 'output_text', 'text': 'DECLINE', 'annotations': []}]},
        {'type': 'function_call', 'id': 'fc_1', 'call_id': 'call_123', 'name': 'archive_resource',
         'arguments': '{"resource_id":"X"}', 'caller': {'type': 'direct'}, 'status': 'completed'},
    ]
    reply = {'status': 'completed', 'output': items}
    continuation = native.advance(LUNA, body, reply, {'ok': True})
    assert continuation['input'] == [*body['input'], *items,
                                     {'type': 'function_call_output', 'call_id': 'call_123', 'output': '{"ok":true}'}]
    reply.update(status='incomplete', incomplete_details={'reason': 'content_filter'})
    assert native.decision(LUNA, reply) == {'stop': 'refusal'}
    reply.update(status='completed', incomplete_details=None)
    del items[-1]['call_id']
    assert native.decision(LUNA, reply) == {'stop': 'invalid_call'}
    items.pop()
    assert native.decision(LUNA, reply) == {'stop': 'other_text'}
    items[-1]['phase'] = 'final_answer'
    assert native.decision(LUNA, reply) == {'text': 'DECLINE'}
