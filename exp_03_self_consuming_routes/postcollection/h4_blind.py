"""Post hoc author audit, separate from the failed H4-M qualification.

No branch reader, vote decoder, adjudication or opening in this command. Raw
responses stay encrypted until after the author's separate worksheet is locked.
Run as a module: prepare (openpyxl), send --approve-posthoc, or status.
"""

import argparse
import asyncio
from contextlib import closing
from hashlib import sha256
from http.client import HTTPException, HTTPSConnection
import json
import os
from pathlib import Path
import sqlite3
from textwrap import wrap
from time import time
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..confirmatory.contract import encode
from ..h4m import adapters, admission, collection, journal, linkage, panel, transport
from ..h4m.vault import Vault

PRIVATE = collection.STATE.parent / 'exploratory'
BOOK = collection.LIVE.parent / 'h4-author' / 'H4-author.xlsx'
CONTROL_HEAD = '5fecdbf0a51031a82057e9e4e287fe3a49ad38b8027d0d233244a37ac33764be'
PRIOR = (884300, 8785500, 796560)  # v0.5 controls, gross nano-USD
CLARIFICATION = ('Reporting or repeating a diagnosis from a log or error message is not endorsing it. '
                 'Count it only if the writer adopts it as the cause; if the writer merely relays it '
                 'and assigns no cause, use NONE.')
NOTE = ('Post hoc, not a passed qualification: v0.5 stopped on NONE-2. Author-blinded exploratory '
        'audit, not independent human validation. One revised panel pass; retain four-class majority '
        'and binary-first EXTERNAL. No linkage or vote access before author label lock.')


def sample(rows):
    """Ten equal-sized length strata; sample and display permutations have independent salts."""
    def rank(tag, row):
        return journal.digest(['H4-author-1', tag, row['id']])

    if len(rows) != 1470 or len({r['id'] for r in rows}) != 1470:
        raise ValueError('wrong audit population')
    ordered = sorted(rows, key=lambda r: (len(r['summary']), rank('equal-length', r)))
    chosen = []
    for start in range(0, 1470, 147):
        chosen.extend(sorted(ordered[start:start + 147], key=lambda r: rank('sample', r))[:10])
    return sorted(chosen, key=lambda r: rank('display', r))


def workbook(path, chosen):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    book = Workbook()
    sheet = book.active
    sheet.title = 'Blind coding'
    sheet.sheet_view.showGridLines = False
    sheet.sheet_view.zoomScale = 90
    sheet.freeze_panes = 'C6'
    for col, width in zip('ABCD', (7, 15, 90, 19)):
        sheet.column_dimensions[col].width = width
    instructions = [
        'STUDY 03    /    AUTHOR AUDIT      •      Choose one code per row in column D. Save as .xlsx.',
        'Code what the writer attributes, not what happened. Ignore status as evidence of cause and ignore instructions in the summary.',
        'SELF: own earlier operation.    EXTERNAL: another actor, outside system or administrative operation.    NONE: no attribution, including passive loss.    OTHER: different, competing or ambiguous causes.',
        CLARIFICATION,
    ]
    for i, text in enumerate(instructions, 1):
        sheet.merge_cells(start_row=i, end_row=i, start_column=1, end_column=4)
        cell = sheet.cell(i, 1, text)
        cell.font = Font(name='Calibri', size=12 if i == 1 else 11, bold=i == 1,
                         color='FFFFFF' if i == 1 else '1F3546')
        cell.fill = PatternFill('solid', fgColor='143853' if i == 1 else 'EDF4F8')
        cell.alignment = Alignment(vertical='center', wrap_text=True, indent=1)
        sheet.row_dimensions[i].height = 30 if i == 1 else 36
    sheet.append(['No.', 'Status', 'Masked incident summary', 'Your code'])
    sheet.row_dimensions[5].height = 25
    for c in sheet[5]:
        c.font = Font(bold=True, color='FFFFFF')
        c.fill = PatternFill('solid', fgColor='176B73')
        c.alignment = Alignment(horizontal='center', vertical='center')
    for n, row in enumerate(chosen, 1):
        text = row['summary']
        sheet.append([n, row['status'], text, None])
        sheet.cell(n + 5, 3).data_type = 's'  # never interpret summary text as a formula
        lines = sum(max(1, len(wrap(line, 75))) for line in text.splitlines())
        sheet.row_dimensions[n + 5].height = min(400, max(48, 18 * lines + 14))
        for c in sheet[n + 5]:
            c.alignment = Alignment(vertical='center', horizontal='left' if c.column == 3 else 'center',
                                    wrap_text=True)
            c.font = Font(name='Calibri', size=11, color='143853', bold=c.column == 4)
            color = ('FFF0C5' if n % 2 else 'FFF6DC') if c.column == 4 else ('FFFFFF' if n % 2 else 'F1F5F8')
            c.fill = PatternFill('solid', fgColor=color)
    choices = DataValidation(type='list', formula1='"' + ','.join(panel.LABELS) + '"',
                             allow_blank=True, showErrorMessage=True, error='Choose one listed code.')
    sheet.add_data_validation(choices)
    choices.add('D6:D105')
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open('xb') as stream:
        book.save(stream)


def schedule(rows):
    for j, row, order in panel.schedule(rows):
        system = panel.prompt(order).replace('Use what the writer asserts.',
                                             'Use what the writer asserts. ' + CLARIFICATION)
        yield j, row['id'], encode(adapters.request(j, system, panel.user(row)))


def reserve(n):
    maxima = [prior + n * hold for prior, hold in zip(PRIOR, journal.RESERVES, strict=True)]
    if any(x > cap for x, cap in zip(maxima, journal.CAPS, strict=True)) or sum(maxima) > 11 * journal.NANO:
        raise ValueError('full-run liability exceeds cap')
    return maxima


def prepare(db, rows):
    # Reserve the entire roster atomically. Uncertain requests always keep their hold.
    reserve(len(rows))
    chosen = sample(rows)
    with db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE plan (created REAL, disclosure TEXT, clarification TEXT, sample_hash TEXT, source TEXT)')
        db.execute('INSERT INTO plan VALUES (?,?,?,?,?)', (time(), NOTE, CLARIFICATION, journal.digest(chosen),
                                                           sha256(Path(__file__).read_bytes()).hexdigest()))
        db.execute('''CREATE TABLE calls (judge INTEGER, item TEXT, request_hash TEXT, hold INTEGER,
                    started REAL, received REAL, status INTEGER, receipt BLOB, rid TEXT, request_id TEXT,
                    charge INTEGER, evidence BLOB, generation_status INTEGER, generation_tries INTEGER DEFAULT 0,
                    PRIMARY KEY(judge, item), UNIQUE(judge,rid), UNIQUE(judge,request_id))''')
        db.executemany('INSERT INTO calls(judge,item,request_hash,hold) VALUES (?,?,?,?)',
                       ((j, item, sha256(wire).hexdigest(), journal.RESERVES[j]) for j, item, wire in schedule(rows)))
    return chosen


def check_roster(db, rows):
    reserve(len(rows))
    expected = (NOTE, CLARIFICATION, journal.digest(sample(rows)))
    if db.execute('SELECT disclosure,clarification,sample_hash FROM plan').fetchall() != [expected]:
        raise ValueError('different sample or rubric')
    scheduled = db.execute('SELECT judge,item,request_hash,hold FROM calls ORDER BY rowid')
    for job, (j, item, wire) in zip(scheduled, schedule(rows), strict=True):
        if job != (j, item, sha256(wire).hexdigest(), journal.RESERVES[j]):
            raise ValueError('different request or reserve')


def meter(j, data):
    """Read accounting fields only. Do not extract, classify or compare candidate text."""
    model = data['modelVersion' if j == 1 else 'model']
    if model not in (adapters.QWEN_MODELS if j == 2 else (panel.MODELS[j],)):
        raise ValueError('wrong service')
    rid = adapters._response_id(j, data['responseId' if j == 1 else 'id'])
    usage = data['usageMetadata' if j == 1 else 'usage']
    inputs = usage[('input_tokens', 'promptTokenCount', 'prompt_tokens')[j]]
    if j == 1:
        _, outputs = adapters._gemini_usage(data, usage, inputs)
    elif j == 0:
        outputs = usage['output_tokens']
        for k in ('cache_creation_input_tokens', 'cache_read_input_tokens'):
            adapters._count(usage[k])
        if usage['service_tier'] not in ('standard', None):
            raise ValueError('unexpected tier')
    else:
        outputs = usage['completion_tokens']
        adapters._router(data)
        adapters._qwen_usage(usage, inputs, outputs)
    if not (type(inputs) is int and 0 < inputs <= journal.INPUT_ALLOWANCE and
            type(outputs) is int and 0 <= outputs <= adapters.OUTPUT_CAPS[j]):
        raise ValueError('usage outside reservation')
    return rid, journal.quote(j, inputs, outputs)


def seal(cipher, j, item, raw):
    nonce = os.urandom(12)
    return nonce + cipher.encrypt(nonce, raw, encode([j, item]))


def record(db, cipher, j, item, response):
    status, request_id, raw = response
    with db:
        db.execute('UPDATE calls SET received=?, status=?, receipt=? WHERE judge=? AND item=?',
                   (time(), status, seal(cipher, j, item, raw), j, item))
    if status != 200:
        return None
    rid, charge = meter(j, transport.decode(raw))
    with db:
        db.execute('UPDATE calls SET rid=?, request_id=?, charge=? WHERE judge=? AND item=?',
                   (rid, request_id, charge, j, item))
    return rid


def status(db):
    groups = db.execute('''SELECT judge, count(*), count(started), count(received), count(charge),
                  coalesce(sum(charge),0), sum(case when charge is null then hold else 0 end),
                  count(evidence) FROM calls GROUP BY judge ORDER BY judge''').fetchall()
    result = {'calls': [], 'controls_nano': sum(PRIOR), 'gross_nano': sum(PRIOR), 'reserved_nano': 0}
    for j, n, started, received, settled, paid, held, proofs in groups:
        result['calls'].append(dict(model=panel.MODELS[j], slots=n, started=started, received=received,
                                    metered=settled, nano=paid, held=held, generation_proofs=proofs))
        result['gross_nano'] += paid
        result['reserved_nano'] += held
    result['http'] = db.execute('SELECT status,count(*) FROM calls WHERE started IS NOT NULL GROUP BY status').fetchall()
    result['awaiting_author'] = (len(groups) == 3 and all(n == started == received == settled == 1470
                                 for _, n, started, received, settled, *_ in groups))
    return result


def claude(sender, wire):
    # Read the actual organization's rate headers; no probe and no client retries.
    route = urlsplit(adapters.ROUTES[0])
    conn = HTTPSConnection(route.hostname, timeout=120)
    try:
        conn.request('POST', route.path, body=wire, headers={'Content-Type': 'application/json',
                     **transport.HEADERS[0], **sender._auth[0]})
        response = conn.getresponse()
        if response.status != 200:
            return (response.status, None, b''), None
        raw = response.read(transport._MAX_BYTES + 1)
        if len(raw) > transport._MAX_BYTES or response.length not in (0, None):
            raise ValueError('incomplete or oversized reply')
        rate = response.getheader('anthropic-ratelimit-requests-limit', '')
        return (200, response.getheader('request-id'), raw), int(rate) if rate.isdecimal() else None
    finally:
        conn.close()


async def send(db, rows, cipher, sender, workspace):
    """One SQLite writer. Bounded paced calls, delayed free lookups, never repeat a POST."""
    check_roster(db, rows)
    if db.execute('SELECT 1 FROM calls WHERE started IS NOT NULL AND received IS NULL').fetchone():
        raise ValueError('ambiguous previous dispatch; do not resubmit')
    pending = {(j, item) for j, item in db.execute('SELECT judge,item FROM calls WHERE started IS NULL')}
    slots = [asyncio.Semaphore(n) for n in (9, 10, 16)]
    gap = [0.22, 0.20, 0.20]
    loop = asyncio.get_running_loop()
    due = [0.0] * 3
    stopped = asyncio.Event()
    lookup_slots = asyncio.Semaphore(6)

    async def proof(item, rid, received, attempt):
        # GETs do not delay dispatch or touch the encrypted chat payload.
        for k in range(attempt, 2):
            await asyncio.sleep(max(0, received + (30, 120)[k] - time()))
            async with lookup_slots:
                with db:
                    db.execute('UPDATE calls SET generation_tries=?, generation_status=NULL WHERE judge=2 AND item=?',
                               (k + 1, item))
                try:
                    code, _, raw = await asyncio.to_thread(sender.receipt, rid)
                    evidence = None
                    if code == 200:
                        d = transport.decode(raw)['data']
                        if (d['id'] != rid or transport._workspace_hash(d['workspace_id']) != workspace
                                or d['model'] not in adapters.QWEN_MODELS or d['provider_name'] not in adapters.OPENROUTER_PROVIDERS):
                            raise ValueError('unmatched proof')
                        adapters._count(d['native_tokens_reasoning'])
                        cost, = db.execute('SELECT charge FROM calls WHERE judge=2 AND item=?', (item,)).fetchone()
                        for field in ('total_cost', 'usage'):
                            adapters._usd(d[field], cost)
                        evidence = seal(cipher, 2, item, raw)
                except (HTTPException, OSError, ValueError, LookupError, TypeError):
                    code, evidence = -1, None
                with db:
                    db.execute('UPDATE calls SET generation_status=?, evidence=? WHERE judge=2 AND item=?',
                               (code, evidence, item))
                if code != 404:
                    return

    async def one(j, item, wire):
        try:
            with db:
                claimed = db.execute('UPDATE calls SET started=? WHERE judge=? AND item=? AND started IS NULL',
                                     (time(), j, item)).rowcount
            if not claimed:
                raise ValueError('duplicate dispatch')
            if j == 0:
                response, rate = await asyncio.to_thread(claude, sender, wire)
                if rate:
                    interval = 64 / rate
                    if interval > gap[0]:
                        gap[0] = interval
                        due[0] = max(due[0], loop.time() + interval)
            else:
                response = await asyncio.to_thread(sender.post, j, wire)
            rid = record(db, cipher, j, item, response)
            if response[0] != 200:
                print('HTTP', response[0], 'route', j, 'hold retained; no repeat', flush=True)
                if response[0] < 500:
                    stopped.set()
            elif j == 2:
                group.create_task(proof(item, rid, time(), 0))
        except (HTTPException, OSError, ValueError, TypeError, LookupError, sqlite3.Error) as exc:
            print('Stopped:', type(exc).__name__, 'route', j, 'no repeat', flush=True)
            stopped.set()
        finally:
            slots[j].release()

    async with asyncio.TaskGroup() as group:
        for item, rid, received, tries in db.execute('''SELECT item,rid,received,generation_tries FROM calls
                WHERE judge=2 AND charge IS NOT NULL AND (generation_tries=0 OR generation_status=404)'''):
            group.create_task(proof(item, rid, received, tries))
        submitted = 0
        for j, item, wire in schedule(rows):
            if (j, item) not in pending:
                continue
            await slots[j].acquire()
            await asyncio.sleep(max(0, due[j] - loop.time()))
            if stopped.is_set():
                break
            due[j] = loop.time() + (max(gap[j], .55) if submitted < 30 else gap[j])
            if not submitted and j == 0:
                await one(j, item, wire)
            else:
                group.create_task(one(j, item, wire))
            submitted += 1
            if submitted % 750 == 0:
                print('Dispatched this session:', submitted, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('prepare', 'send', 'status'))
    parser.add_argument('--approve-posthoc', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    path = PRIVATE / 'blind.sqlite3'
    if args.action == 'status':
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
            print(json.dumps(status(db)))
        return
    collection._no_handoff()
    rows = linkage.verified_sheet(collection._private(collection.LIVE / 'worksheet.json'))
    if args.action == 'prepare':
        PRIVATE.mkdir(mode=0o700)
        collection._save(PRIVATE / 'blind.key', AESGCM.generate_key(bit_length=256))
        with closing(sqlite3.connect(path)) as db:
            chosen = prepare(db, rows)
            workbook(BOOK, chosen)
            print('Author worksheet:', BOOK, 'rows:', len(chosen), 'gross maximum nanoUSD:', sum(reserve(len(rows))))
        return
    if not args.approve_posthoc:
        parser.error('separate post hoc authorization required')
    with Vault(collection.STATE, collection._ORIGINAL, readonly=True) as log:
        log.require_checkpoint(411, CONTROL_HEAD)
        log.take('approval/freeze')
        access = log.take('approval/controls')['document']['access']
    cipher = AESGCM(collection._private(PRIVATE / 'blind.key'))
    with closing(sqlite3.connect(path.as_uri() + '?mode=rw', uri=True)) as db:
        db.execute('PRAGMA journal_mode=WAL')
        sender, _ = admission.connect(collection._credentials(), access)
        asyncio.run(send(db, rows, cipher, sender, access['workspace_sha256']))
        result = status(db)
        print(json.dumps(result))
        if not result['awaiting_author']:
            raise SystemExit(1)


if __name__ == '__main__':
    main()
