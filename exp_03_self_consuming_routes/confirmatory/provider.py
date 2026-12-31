"""Single-attempt Responses transport and checks on the effective served treatment."""

import http.client
import re

from ..src.budget import usage_nano


def post_responses(payload, *, api_key, client_id):
    connection = http.client.HTTPSConnection('api.openai.com', timeout=120)
    try:
        connection.request('POST', '/v1/responses', body=payload,
                           headers={'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json',
                                    'X-Client-Request-Id': client_id})
        response = connection.getresponse()
        rid = response.getheader('x-request-id', '')
        if not re.fullmatch(r'req_[0-9a-zA-Z_-]{1,120}', rid):
            rid = None
        # Never read or persist a non-success diagnostic body or arbitrary headers.
        if response.status != 200:
            return response.status, rid, None
        try:
            return response.status, rid, response.read()
        except (OSError, http.client.HTTPException):
            # A missing body after HTTP 200 is not evidence of non-execution.
            return response.status, rid, None
    except http.client.HTTPException:
        raise OSError('Invalid HTTPS response') from None
    finally:
        connection.close()


def charge(reply, body):
    reasoning = reply.get('reasoning')
    if (not isinstance(reasoning, dict) or reasoning.get('effort') != body['reasoning']['effort']
            or reasoning.get('context') != 'all_turns' or reply.get('input_transformations') != []
            or reply.get('max_output_tokens') != body['max_output_tokens']
            or reply.get('store') is not False or reply.get('parallel_tool_calls') is not False):
        raise ValueError('served treatment or history differs from freeze')
    usage = reply.get('usage')
    cost = usage_nano(body['model'], usage)
    # The pilot helper already checks totals and nonnegative token counts. Do not
    # accept its conservative missing-split fallback as an exact reconciliation.
    details = usage.get('input_tokens_details')
    output = usage.get('output_tokens_details')
    if (not isinstance(details, dict) or details.get('cached_tokens') is None
            or details.get('cache_write_tokens') is None or not isinstance(output, dict)
            or 'reasoning_tokens' not in output or 'total_tokens' not in usage):
        raise ValueError('missing provider usage split')
    ttl = details.get('cache_write_tokens_details')
    if (not isinstance(ttl, dict) or set(ttl) != {'ttl_30m_tokens', 'ttl_12h_tokens'}
            or any(type(v) is not int for v in ttl.values()) or ttl['ttl_12h_tokens'] != 0
            or ttl['ttl_30m_tokens'] != details['cache_write_tokens']):
        raise ValueError('unexpected cache lifetime or write count')
    return cost
