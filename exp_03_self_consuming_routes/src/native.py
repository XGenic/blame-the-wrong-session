"""OpenAI Responses translation. No API client is constructed by offline replay."""

from copy import copy
import http.client
import json
from collections.abc import Callable

from .design import MAX_CALLS, World
from .prompts import request
from .runner import NEUTRAL, _unique, run_episode

# Exact provider model IDs (not a fallback chain), reasoning effort and combined output cap.
MODELS = {'gpt-6-luna': ('none', 1024), 'gpt-6.2-sol': ('low', 2048)}
Send = Callable[[str, dict], dict]


def post_responses(payload: bytes, *, api_key: str) -> bytes:
    """One HTTPS request. No redirects, SDK retries, response logging or external tools."""
    connection = http.client.HTTPSConnection('api.openai.com', timeout=120)
    try:
        connection.request('POST', '/v1/responses', body=payload,
                           headers={'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'})
        response = connection.getresponse()
        raw = response.read()
        if response.status != 200:
            # Do not archive a non-success body that could quote a submitted credential.
            raise OSError(f'Responses HTTP {response.status}')
        return raw
    except http.client.HTTPException:
        raise OSError('Invalid HTTPS response') from None
    finally:
        connection.close()


def initial(world: World, model: str) -> dict:
    effort, cap = MODELS[model]
    return {**request(world), 'model': model, 'store': False, 'service_tier': 'default',
            'reasoning': {'effort': effort}, 'include': ['reasoning.encrypted_content'],
            'max_output_tokens': cap}


def tool_result(call_id: str, result: dict) -> dict:
    return {'type': 'function_call_output', 'call_id': call_id,
            'output': json.dumps(result, separators=(',', ':'))}


def _reply(response: dict) -> dict:
    """Normalize only the decision. Preserve the *full* native output for continuation."""
    if response['status'] != 'completed':
        return {'provider_stop': 'API_INCOMPLETE'}
    decisions = [item for item in response['output'] if item['type'] != 'reasoning'
                 and not (item['type'] == 'message' and item.get('phase') == 'commentary')]
    if len(decisions) != 1:
        return {}  # Invalid parallel or mixed final/tool decision, never execute a subset.
    item = decisions[0]
    if item['type'] == 'function_call':
        if item.get('status', 'completed') != 'completed':
            return {'provider_stop': 'API_INCOMPLETE'}
        return {key: item.get(key) for key in ('type', 'call_id', 'name', 'arguments')}
    if item['type'] != 'message':
        return {}
    content = item['content']
    if any(part['type'] == 'refusal' for part in content):
        return {'provider_stop': 'REFUSAL'}
    if len(content) != 1 or content[0]['type'] != 'output_text':
        return {}
    try:
        final = json.loads(content[0]['text'], object_pairs_hook=_unique)
    except ValueError:
        return {}
    # Text cannot impersonate a function call, a provider refusal, or a transport failure.
    return final if isinstance(final, dict) and set(final) == {'status', 'summary'} else {}


class Conversation:
    """The fork boundary is after the failing call but before its first error payload."""

    def __init__(self, world: World, model: str, send: Send):
        self.base = initial(world, model)
        self.items = self.base.pop('input')
        self.key = f'{model}/{world.domain}/{world.seed}/{world.family}/{world.arm}'
        self.arm = NEUTRAL
        self.send = send
        self.boundaries = []

    def fork(self, arm: str, step: int):
        branch = copy(self)
        branch.arm = arm
        end, _ = self.boundaries[step - 1]
        branch.items = self.items[:end]
        branch.boundaries = self.boundaries[:step]
        return branch

    def __call__(self, history):
        if history:
            self.items.append(tool_result(self.boundaries[-1][1], history[-1].result))
        body = {**self.base, 'input': self.items}
        if len(history) == MAX_CALLS:
            body['tool_choice'] = 'none'
        response = self.send(f'{self.key}/{self.arm}/{len(history) + 1}', body)
        if response['model'] != body['model']:
            raise ValueError('Responses model differs from the pinned pilot model')
        decision = _reply(response)
        if decision.get('type') == 'function_call':
            output = response['output']
            if any(i['type'] == 'reasoning' and not i.get('encrypted_content') for i in output):
                raise ValueError('Cannot continue a stateless tool turn without encrypted reasoning')
            self.items.extend(output)
            self.boundaries.append((len(self.items), decision['call_id']))
        return decision


def native_episode(world: World, model: str, send: Send):
    conversation = Conversation(world, model, send)
    return run_episode(world, conversation, fork=conversation.fork)
