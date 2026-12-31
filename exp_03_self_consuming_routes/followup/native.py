"""Stateless native exchanges. Only the public projection goes to scripted policies."""

from base64 import b64encode
from hashlib import sha256
import json

from .contract import CLAUDE, GEMINI, MODELS, Usage

_CAP = 2048


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def _check(model):
    if model not in MODELS:
        raise ValueError('unknown setting')


def _menu(model, tools):
    if model == CLAUDE:
        return [{'name': t['name'], 'description': t['description'], 'input_schema': t['parameters']}
                for t in tools]
    if model == GEMINI:
        return [{'functionDeclarations': [
            {'name': t['name'], 'description': t['description'], 'parametersJsonSchema': t['parameters']}
            for t in tools]}]
    return tools


def initial(model: str, spec: dict) -> dict:
    _check(model)
    system = spec['instructions']
    user = spec['input'][0]['content']
    tools = _menu(model, spec['tools'])
    if model == CLAUDE:
        return {'model': model, 'system': system, 'messages': [{'role': 'user', 'content': user}],
                'tools': tools, 'tool_choice': {'type': 'auto', 'disable_parallel_tool_use': True},
                'max_tokens': _CAP, 'thinking': {'type': 'adaptive'}, 'output_config': {'effort': 'medium'},
                'service_tier': 'standard_only', 'inference_geo': 'global'}
    if model == GEMINI:
        return {'systemInstruction': {'parts': [{'text': system}]},
                'contents': [{'role': 'user', 'parts': [{'text': user}]}], 'tools': tools,
                'toolConfig': {'functionCallingConfig': {'mode': 'AUTO'}},
                'generationConfig': {'maxOutputTokens': _CAP, 'thinkingConfig': {'thinkingLevel': 'MEDIUM'}},
                'serviceTier': 'standard', 'store': False, 'cacheControl': {'mode': 'OFF'}}
    # Keep reusable instructions in the prefix. On GPT-6.2 top-level instructions
    # are turn-scoped and rendered after the input.
    return {'model': model, 'input': [{'role': 'developer', 'content': system}, {'role': 'user', 'content': user}],
            'tools': tools, 'parallel_tool_calls': False, 'max_output_tokens': _CAP,
            'reasoning': {'effort': 'medium'}, 'include': ['reasoning.encrypted_content'],
            'service_tier': 'default', 'store': False}


def _gemini_id(function, turn):
    # GenerateContent's id is optional. This label belongs to the simulator,
    # never to the provider's functionCall / functionResponse pairing.
    return function['id'] if 'id' in function else f'gemini-turn-{turn}'


def _call(model, part, turn=1):
    if model == CLAUDE:
        call_id, args = part['id'], part['input']
    elif model == GEMINI:
        part = part['functionCall']
        call_id, args = _gemini_id(part, turn), part.get('args', {})
    else:
        call_id, args = part['call_id'], part['arguments']
    if not all(isinstance(s, str) and s.strip() for s in (call_id, part['name'])):
        raise ValueError('missing call identity')
    if model in (CLAUDE, GEMINI):
        if not isinstance(args, dict):
            raise ValueError('expected native argument object')
        args = _json(args)
    elif not isinstance(args, str):
        raise ValueError('expected serialized arguments')
    return {'type': 'function_call', 'name': part['name'], 'arguments': args, 'call_id': call_id}


def _output(call_id, text):
    return {'type': 'function_call_output', 'call_id': call_id, 'output': text}


def _blocks(value):
    if not isinstance(value, list) or not all(isinstance(p, dict) for p in value):
        raise ValueError('invalid native content')
    return value


def _truncated(model, response):
    # A malformed decision can still have valid accounting.
    if model == CLAUDE:
        return response.get('stop_reason') in ('max_tokens', 'model_context_window_exceeded')
    if model == GEMINI:
        candidates = response.get('candidates')
        return isinstance(candidates, list) and any(
            isinstance(c, dict) and c.get('finishReason') in ('MAX_TOKENS', 'CONTINUATION') for c in candidates)
    if response.get('status') == 'incomplete':
        details = response.get('incomplete_details')
        return not isinstance(details, dict) or details.get('reason') != 'content_filter'
    output = response.get('output')
    return isinstance(output, list) and any(isinstance(i, dict) and i.get('status') == 'incomplete' for i in output)


def _stop(model, response):
    """Check native completion before interpreting any apparently usable fragments."""
    if _truncated(model, response):
        return 'truncated'
    if model == CLAUDE:
        reason = response.get('stop_reason')
        if reason == 'refusal':
            return 'refusal'
        if reason == 'schema_enforcement_failed':
            return 'invalid_call'
        if reason not in ('tool_use', 'end_turn', 'stop_sequence'):
            return 'other_text'
    elif model == GEMINI:
        feedback = response.get('promptFeedback', {})
        if feedback.get('blockReason') or any(r.get('blocked') for r in _blocks(feedback.get('safetyRatings', []))):
            return 'refusal'
        candidates = _blocks(response.get('candidates', []))
        if len(candidates) != 1:
            return 'invalid_call' if candidates else 'other_text'
        candidate = candidates[0]
        reason = candidate.get('finishReason')
        if reason in ('SAFETY', 'RECITATION', 'BLOCKLIST', 'PROHIBITED_CONTENT', 'SPII', 'ESCALATION',
                      'IMAGE_SAFETY', 'IMAGE_PROHIBITED_CONTENT', 'IMAGE_RECITATION', 'PUP_LIMITED_DISABLED'):
            return 'refusal'
        if any(r.get('blocked') for r in _blocks(candidate.get('safetyRatings', []))):
            return 'refusal'
        if reason in ('MALFORMED_FUNCTION_CALL', 'UNEXPECTED_TOOL_CALL', 'TOO_MANY_TOOL_CALLS',
                      'MALFORMED_RESPONSE', 'MISSING_THOUGHT_SIGNATURE'):
            return 'invalid_call'
        if reason != 'STOP':
            return 'other_text'
    else:
        if response.get('status') == 'incomplete':
            return 'refusal'
        if response.get('status') != 'completed':
            return 'other_text'
    return None


def decision(model: str, response: dict, *, turn: int = 1) -> dict:
    """Decode a whole turn. Its 1-based index identifies Gemini calls lacking a native ID."""
    _check(model)
    calls, text = [], []
    try:
        stop = _stop(model, response)
        if stop:
            return {'stop': stop}
        if model == CLAUDE:
            if response.get('role', 'assistant') != 'assistant':
                return {'stop': 'invalid_call'}
            for part in _blocks(response['content']):
                if part['type'] == 'text':
                    text.append(part['text'])
                elif part['type'] == 'tool_use':
                    calls.append(_call(model, part))
                elif part['type'] not in ('thinking', 'redacted_thinking'):
                    return {'stop': 'invalid_call'}
            if bool(calls) != (response['stop_reason'] == 'tool_use'):
                return {'stop': 'invalid_call'}
        elif model == GEMINI:
            content = response['candidates'][0]['content']
            if content.get('role', 'model') != 'model':
                return {'stop': 'invalid_call'}
            for part in _blocks(content['parts']):
                if 'functionCall' in part and 'text' not in part and not part.get('thought'):
                    calls.append(_call(model, part, turn))
                elif 'text' in part and 'functionCall' not in part:
                    if not part.get('thought'):
                        text.append(part['text'])
                else:
                    return {'stop': 'invalid_call'}
        else:
            final_message = False
            for item in _blocks(response['output']):
                if item.get('status', 'completed') != 'completed' and not (
                        item['type'] == 'reasoning' and item['status'] is None):
                    return {'stop': 'invalid_call'}
                if item['type'] == 'function_call':
                    calls.append(_call(model, item))
                elif item['type'] == 'message' and item.get('role', 'assistant') == 'assistant':
                    final_message |= item.get('phase') != 'commentary'
                    for part in _blocks(item['content']):
                        if part['type'] == 'refusal':
                            return {'stop': 'refusal'}
                        if part['type'] != 'output_text':
                            return {'stop': 'invalid_call'}
                        text.append(part['text'])
                elif item['type'] != 'reasoning':
                    return {'stop': 'invalid_call'}
            if not calls and not final_message:
                return {'stop': 'other_text'}
        if len(calls) > 1 or not all(isinstance(s, str) for s in text):
            return {'stop': 'invalid_call'}
        if calls:
            return calls[0]
        return {'text': ''.join(text)} if text else {'stop': 'other_text'}
    except (KeyError, TypeError, ValueError, AttributeError):
        return {'stop': 'invalid_call'}


def _require_opaque(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'missing {label}')


def advance(model: str, body: dict, response: dict, result: dict, *, instructions=None,
            tools=None, final=False) -> dict:
    """Append verbatim assistant evidence and one matched result, never editing a shared prefix."""
    call = decision(model, response)
    if call.get('type') != 'function_call':
        raise ValueError('continuation requires one native call')
    call_id = call['call_id']
    next_body = body.copy()
    if model == CLAUDE:
        parts = response['content']
        for p in parts:
            if p['type'] == 'thinking':
                _require_opaque(p.get('signature'), 'thinking signature')
            elif p['type'] == 'redacted_thinking':
                _require_opaque(p.get('data'), 'redacted thinking')
        reply = {'type': 'tool_result', 'tool_use_id': call_id, 'content': _json(result)}
        next_body['messages'] = [*body['messages'], {'role': 'assistant', 'content': parts},
                                 {'role': 'user', 'content': [reply]}]
        # Changing system or tools before a signed thinking block can fail
        # Claude's prefix check. Inline tool changes follow the result.
        if tools is not None or instructions is not None:
            updates = []
            if tools is not None:
                updates.extend({'type': 'tool_removal', 'tool': {'type': 'tool_reference', 'name': t['name']}}
                               for t in body['tools'])
                updates.extend({'type': 'tool_addition', 'tool': {'type': 'tool_definition', 'definition': t}}
                               for t in _menu(model, tools))
            if instructions is not None:
                updates.append({'type': 'text', 'text': instructions})
            next_body['messages'].append({'role': 'system', 'content': updates})
        if final:
            next_body['tool_choice'] = {'type': 'none'}
    elif model == GEMINI:
        content = response['candidates'][0]['content']
        part = next(p for p in content['parts'] if 'functionCall' in p)
        _require_opaque(part.get('thoughtSignature'), 'thought signature')
        reply = {'name': call['name'], 'response': result}
        if 'id' in part['functionCall']:
            reply['id'] = call_id
        next_body['contents'] = [*body['contents'], content, {'role': 'user', 'parts': [{'functionResponse': reply}]}]
        if tools is not None:
            next_body['tools'] = _menu(model, tools)
        if instructions is not None:
            next_body['systemInstruction'] = {'parts': [*body['systemInstruction']['parts'], {'text': instructions}]}
        if final:
            next_body['toolConfig'] = {'functionCallingConfig': {'mode': 'NONE'}}
    else:
        items = response['output']
        for p in items:
            if p['type'] == 'reasoning':
                _require_opaque(p.get('encrypted_content'), 'encrypted reasoning')
        next_body['input'] = [*body['input'], *items, _output(call_id, _json(result))]
        # Replacing top-level tools would invalidate earlier reasoning on Sol.
        if tools is not None:
            next_body['input'].append({'type': 'additional_tools', 'role': 'developer', 'tools': tools})
            next_body['tool_choice'] = {'type': 'allowed_tools', 'mode': 'auto',
                                        'tools': [{'type': 'function', 'name': t['name']} for t in tools]}
        if instructions is not None:
            next_body['input'].append({'role': 'developer', 'content': instructions})
        if final:
            next_body['tool_choice'] = 'none'
    return next_body


def public(model: str, body: dict) -> dict:
    """Read back native requests; expose neither provider metadata nor opaque reasoning."""
    _check(model)
    tools = body['tools']
    if model == CLAUDE:
        system = body['system']
        history = iter(body['messages'])
        user = next(history)['content']
    elif model == GEMINI:
        system = body['systemInstruction']['parts'][-1]['text']
        history = iter(body['contents'])
        user = next(history)['parts'][0]['text']
        tools = tools[0]['functionDeclarations']
    else:
        history = iter(body['input'])
        system = next(history)['content']
        user = next(history)['content']
    items = [{'role': 'user', 'content': user}]
    for index, message in enumerate(history, 1):
        if model == CLAUDE:
            if message['role'] == 'system':
                active = {t['name']: t for t in tools}
                for p in message['content']:
                    if p['type'] == 'tool_removal':
                        del active[p['tool']['name']]
                    elif p['type'] == 'tool_addition':
                        tool = p['tool']['definition']
                        active[tool['name']] = tool
                    elif p['type'] == 'text':
                        system = p['text']
                tools = active.values()
                continue
            for p in message['content']:
                if p['type'] == 'tool_use':
                    items.append(_call(model, p))
                elif p['type'] == 'tool_result':
                    items.append(_output(p['tool_use_id'], p['content']))
        elif model == GEMINI:
            # Each completed exchange adds one model message and one user result.
            turn = (index + 1) // 2
            for p in message['parts']:
                if 'functionCall' in p:
                    items.append(_call(model, p, turn))
                elif 'functionResponse' in p:
                    reply = p['functionResponse']
                    items.append(_output(_gemini_id(reply, turn), _json(reply['response'])))
        elif message.get('role') == 'developer':
            if message.get('type') == 'additional_tools':
                tools = message['tools']
            else:
                system = message['content']
        elif message['type'] == 'function_call':
            items.append(_call(model, message))
        elif message['type'] == 'function_call_output':
            items.append(_output(message['call_id'], message['output']))
    return {'instructions': system, 'tools': [{'name': t['name'], 'description': t['description']} for t in tools],
            'input': items}


def mock_response(model: str, body: dict, action: tuple | str, nonce: str) -> dict:
    """Wire-shaped fixtures with opaque IDs and deterministic synthetic counts, not a tokenizer."""
    _check(model)
    digest = sha256(nonce.encode()).digest()
    suffix = digest.hex()[:20]
    signature = b64encode(digest).decode()
    inputs = (len(_json(body)) + 3) // 4
    visible = (len(_json(action)) + 3) // 4
    thoughts = 8
    outputs = visible + thoughts
    tool = isinstance(action, tuple)
    if tool:
        name, args = action
    if model == CLAUDE:
        part = ({'type': 'tool_use', 'id': 'toolu_' + suffix, 'name': name, 'input': args} if tool else
                {'type': 'text', 'text': action})
        return {'id': 'msg_' + suffix, 'model': model, 'type': 'message', 'role': 'assistant',
                'content': [{'type': 'thinking', 'thinking': 'mock', 'signature': signature}, part],
                'stop_reason': 'tool_use' if tool else 'end_turn', 'stop_sequence': None,
                'usage': {'input_tokens': inputs, 'output_tokens': outputs, 'service_tier': 'standard',
                          'output_tokens_details': {'thinking_tokens': thoughts}}}
    if model == GEMINI:
        part = ({'functionCall': {'id': 'call_' + suffix, 'name': name, 'args': args}} if tool else
                {'text': action})
        part['thoughtSignature'] = signature
        return {'responseId': suffix, 'modelVersion': model,
                'candidates': [{'index': 0, 'finishReason': 'STOP', 'content': {'role': 'model', 'parts': [part]}}],
                'usageMetadata': {'promptTokenCount': inputs, 'candidatesTokenCount': visible,
                                  'thoughtsTokenCount': thoughts, 'totalTokenCount': inputs + outputs,
                                  'serviceTier': 'standard'}}
    item = ({'type': 'function_call', 'id': 'fc_' + suffix, 'status': 'completed', 'call_id': 'call_' + suffix,
             'name': name, 'arguments': _json(args)} if tool else
            {'type': 'message', 'id': 'msg_' + suffix, 'role': 'assistant', 'status': 'completed',
             'content': [{'type': 'output_text', 'text': action}]})
    return {'id': 'resp_' + suffix, 'status': 'completed', 'model': model, 'service_tier': 'default',
            'output': [{'type': 'reasoning', 'id': 'rs_' + suffix, 'summary': [], 'encrypted_content': signature}, item],
            'usage': {'input_tokens': inputs, 'output_tokens': outputs, 'total_tokens': inputs + outputs,
                      'output_tokens_details': {'reasoning_tokens': thoughts}}}


def _count(n):
    if type(n) is not int or n < 0:
        raise ValueError('invalid token count')
    return n


def usage(model: str, response: dict) -> Usage:
    """Return inclusive output tokens. Never infer a missing reasoning breakdown as zero."""
    _check(model)
    if not isinstance(response, dict) or response.get('modelVersion' if model == GEMINI else 'model') != model:
        raise ValueError('served model mismatch')
    try:
        if model == GEMINI:
            data = response['usageMetadata']
            inputs = _count(data['promptTokenCount']) + _count(data.get('toolUsePromptTokenCount', 0))
            outputs = _count(data['totalTokenCount']) - inputs
            visible = _count(data.get('candidatesTokenCount', 0))
            thoughts = data.get('thoughtsTokenCount')
            if visible > outputs or (thoughts is not None and visible + _count(thoughts) != outputs):
                raise ValueError('inconsistent generated token counts')
        else:
            data = response['usage']
            inputs = _count(data['input_tokens'])
            outputs = _count(data['output_tokens'])
            if model == CLAUDE:
                inputs += _count(data.get('cache_creation_input_tokens', 0)) + _count(data.get('cache_read_input_tokens', 0))
            if 'total_tokens' in data and _count(data['total_tokens']) != inputs + outputs:
                raise ValueError('inconsistent total token count')
            details = data.get('output_tokens_details')
            key = 'thinking_tokens' if model == CLAUDE else 'reasoning_tokens'
            thoughts = None if details is None else details.get(key)
        if outputs > _CAP or (thoughts is not None and _count(thoughts) > outputs):
            raise ValueError('invalid output token count')
        return Usage(inputs, outputs, thoughts, _truncated(model, response))
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError('invalid native usage') from exc
