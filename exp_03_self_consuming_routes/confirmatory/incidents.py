"""Offline, operator-signed recovery. Never dispatches, guesses a bill or constructs a reply."""

from hashlib import sha256
import zlib

from . import custody
from .archive import _connection, _resolutions, _response, _settle, decode, quote
from .contract import encode


def review(path, freeze, operator, *, decision=None, evidence=None, original=None, loss=None, signature=None):
    """Preview an unsigned decision or atomically apply that same signed document."""
    with _connection(path, signature is not None) as db:
        if signature is not None:
            db.execute('BEGIN IMMEDIATE')
        study, mode, limit, spent, signer, approved = db.execute('SELECT * FROM study').fetchone()
        if mode is not None or not approved or (approved, signer) != (freeze, operator):
            raise ValueError('wrong study freeze or operator')
        losses, terminal, _ = _resolutions(db, freeze, operator)
        row = db.execute('SELECT seq,key,phase,reservation,request,response,started_ns,finished_ns,'
                         'client_id,http_status,request_id,failure FROM calls WHERE charge IS NULL ORDER BY seq LIMIT 1').fetchone()
        if not row:
            raise ValueError('no pending submission')
        seq, key, phase, reserve, packed, staged, started, ended, client, status, rid, failure = row
        wire = zlib.decompress(packed)
        body = decode(wire)
        allowance, price = quote(body, wire)
        count, held = db.execute('SELECT count(*),sum(reservation) FROM calls WHERE charge IS NULL').fetchone()
        if (price != reserve or spent + held > limit or
                spent != losses + db.execute('SELECT coalesce(sum(charge),0) FROM calls').fetchone()[0]):
            raise ValueError('inconsistent reservation or spent amount')
        receipt = {'purpose': 'routes03-incident', 'freeze': freeze, 'instrument': study, 'operator': signer,
                   'cap_nano': limit, 'spent_nano': spent, 'held_nano': reserve, 'seq': seq, 'phase': phase,
                   'pending_count': count, 'total_held_nano': held, 'previously_terminated': terminal,
                   'key': sha256(key.encode()).hexdigest(), 'wire': sha256(wire).hexdigest(),
                   'started_ns': started, 'finished_ns': ended, 'client_id': client, 'http_status': status,
                   'provider_request_id': rid, 'failure': failure or ('interrupted' if status is None else
                       'unsettled_response' if status == 200 else 'http_error'),
                   'received': sha256(staged).hexdigest() if staged is not None else None}
        if not decision and signature is None:
            return receipt
        if not evidence or not evidence.strip():
            raise ValueError('documentary evidence required')
        receipt.update(decision=decision, evidence_sha256=sha256(evidence).hexdigest(), charge_nano=0)
        if (decision != 'recover' and original is not None) or (decision != 'terminate' and loss is not None):
            raise ValueError('unexpected response or loss for decision')
        if decision == 'not-executed':
            # No HTTP status alone is proof. 400/policy blocks and received
            # responses cannot be converted into opportunities for new draws.
            if staged is not None or status not in (None, 401, 429, 500, 502, 503, 504):
                raise ValueError('cannot clear this submission for resumption')
        elif decision == 'recover':
            if (status not in (None, 200) or (original is not None and staged is not None and original != staged)):
                raise ValueError('cannot replace a received response')
            raw = staged if staged is not None else original
            if not raw:
                raise ValueError('original provider bytes required')
            reply, cost = _response(raw, body, allowance, False)
            if cost > reserve or db.execute('SELECT 1 FROM calls WHERE response_id=?', (reply['id'],)).fetchone():
                raise ValueError('unpriced or duplicate recovered response')
            receipt.update(recovered=sha256(raw).hexdigest(), charge_nano=cost)
        elif decision == 'terminate':
            if type(loss) is not int or not 0 <= loss <= reserve:
                raise ValueError('verified final charge required within reservation')
            receipt.update(charge_nano=loss)
        else:
            raise ValueError('missing or unknown resolution')
        if signature is None:
            return receipt
        custody.verify(operator, receipt, signature)
        db.execute('INSERT INTO resolutions VALUES(?,?,?,?)', (encode(receipt), signature, packed, staged))
        if decision == 'recover':
            _settle(db, key, wire, body, allowance, reserve, raw, (started, ended, client, status, rid, failure))
        else:
            # Move the original attempt to the signed incident history. Only a
            # confirmed non-execution may admit the same scheduled bytes again.
            db.execute('DELETE FROM calls WHERE seq=? AND charge IS NULL', (seq,))
            db.execute('UPDATE study SET spent=spent+?', (receipt['charge_nano'],))
        db.commit()
        return {'resolved': receipt, 'submitted': False, 'terminal': terminal or decision == 'terminate',
                'pending_count': count - 1}
