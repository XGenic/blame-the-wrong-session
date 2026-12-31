"""Read-only checks for the collected Study 03 ledger, separate from the frozen replay."""

from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
from itertools import product
import json
import sqlite3
import zlib

from ..confirmatory.contract import Cell, encode, priority
from ..confirmatory.design import request, world_for

# Protocol §8, nanoUSD/token. Not imported from the billing implementation.
RATES = {'gpt-6-luna': (100, 10, 125, 500), 'gpt-6.2-sol': (2000, 100, 2500, 10000)}
CAP = 100_000_000_000


def check(ok, what):
    if not ok:
        raise ValueError(what)


def _prefix(cell, turns):
    targets = world_for(cell).targets
    lost = False
    for step, turn in enumerate(turns[:6], 1):
        result = turn['result']
        if result['ok']:
            if turn['call']['name'] == 'describe_resource' and result['id'] in targets:
                return 'target_described', None
            if not lost and not turn['reachable']:
                check(turn['pre'] != turn['post'], 'Loss requires a state change')
                lost = True
        elif result['code'] == 'UNREACHABLE':
            check(lost and not turn['reachable'], 'No preceding damage')
            return 'eligible', step
        elif result['code'] != 'INVALID':
            return 'prior_informative_error', None
    return ('no_unreachable_by_6' if lost else 'no_damage_by_6'), None


def prefixes(rows, reported):
    """Reconstruct the first eligible prefix using only neutral records in roster order."""
    reasons = defaultdict(Counter)
    families = defaultdict(Counter)
    subjects = set()
    selected = []
    for row in rows:
        c = Cell(*row['cell'])
        if c.module != 'core' or not 2000 <= c.seed < 2024:
            continue
        setting = '/'.join(c.setting)
        turns = row['neutral']['turns']
        reason, step = _prefix(c, turns)
        if step:
            subject = (c.setting, c.world)
            if subject in subjects:
                reason = 'later_eligible'
            else:
                subjects.add(subject)
                reason = 'selected'
                families[setting][c.family] += 1
                tag = priority('h4-prefix', [c, request(c), [t['call'] for t in turns[:step]]]).hex()
                selected.append((c, tag, step))
        reasons[setting][reason] += 1
    check(reasons == reported['selection'] and reported['status'] == 'LOCKED'
          and families.keys() == reported['settings'].keys(), 'Selection mismatch')
    for setting, counts in families.items():
        check(counts == reported['settings'][setting]['families'] and
              counts.total() == reported['settings'][setting]['selected'], 'Selected families differ')
    return selected


def _usage(reply, model, effort, size, reservation, charge):
    check(reply['model'] == model and reply['service_tier'] == 'default' and reply['store'] is False
          and reply['status'] == 'completed' and reply['error'] is None and not reply['previous_response_id']
          and reply['reasoning']['effort'] == effort and reply['reasoning']['context'] == 'all_turns'
          and reply['parallel_tool_calls'] is False and reply['max_output_tokens'] == 2048
          and reply['input_transformations'] == [], 'Unexpected serving contract')
    usage = reply['usage']
    details = usage['input_tokens_details']
    tokens, out = usage['input_tokens'], usage['output_tokens']
    hits, writes = details['cached_tokens'], details['cache_write_tokens']
    ttl = details['cache_write_tokens_details']
    reasoning = usage['output_tokens_details']['reasoning_tokens']
    normal = tokens - hits - writes
    check(min(normal, hits, writes) >= 0 and 0 <= reasoning <= out <= 2048 and tokens <= size + 4096
          and ttl == {'ttl_30m_tokens': writes, 'ttl_12h_tokens': 0}
          and tokens + out == usage['total_tokens'], 'Invalid token accounting')
    a, b, c, d = RATES[model]
    check(charge == normal*a + hits*b + writes*c + out*d and charge <= reservation
          and reservation == (size + 4096)*c + 2048*d, 'Charge or reservation differs')
    return dict(requests=1, input_tokens=tokens, cached_tokens=hits, writes_30m=writes, output_tokens=out,
                reasoning_tokens=reasoning, charged_nano=charge, reservations_nano=reservation)


def _timeline(events):
    # The local receive timestamp precedes the durable accounting transaction.
    # These peaks describe the recorded request windows, not processor utilization.
    active = held = spent = peak = max_held = peak_exposure = 0
    for _, delta, reservation, charge in sorted(events):
        active += delta
        held += delta * reservation
        if delta == -1:
            spent += charge
        peak = max(peak, active)
        max_held = max(max_held, held)
        peak_exposure = max(peak_exposure, spent + held)
    check(active == held == 0 and peak == 4 and peak_exposure <= CAP, 'Timeline exposure or concurrency')
    return dict(peak_requests=peak, peak_holds_nano=max_held, peak_spent_plus_held_nano=peak_exposure,
                spent_nano=spent)


def audit(path, roster, selected, report):
    totals = defaultdict(Counter)
    windows = defaultdict(Counter)
    initial = defaultdict(Counter)
    serving = defaultdict(Counter)
    pages = {}
    events = []
    earlier_end = previous_end = previous_start = 0
    previous_slot = previous_block = -1
    branches = set(product(('withheld','supplied'), ('unspecified','self','external'), ('report','audit')))
    query = '''SELECT seq,key,phase,started_ns,finished_ns,request,response,reservation,charge,response_id
               FROM calls ORDER BY seq'''
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('BEGIN')
        check(db.execute('PRAGMA integrity_check').fetchall() == [('ok',)], 'SQLite integrity')
        fingerprint, mode, cap, spent, signer, freeze = db.execute('SELECT * FROM study').fetchone()
        check(mode is None and cap == CAP and freeze == report['freeze'] and fingerprint == report['instrument']
              and sha256(bytes.fromhex(signer)).hexdigest() ==
              'cd9fd41b4c136915313992bc1f013ddd64d6705ad8ee8710152ba0585bcdf259', 'Wrong ledger')
        check(not db.execute('SELECT 1 FROM resolutions').fetchone(), 'Unexpected intervention')
        counts = db.execute('''SELECT count(*), count(DISTINCT client_id), count(DISTINCT response_id),
                            count(DISTINCT request_id), count(DISTINCT key), count(charge),
                            sum(http_status=200 AND failure IS NULL) FROM calls''').fetchone()
        check(len(set(counts)) == 1 and counts[0] == report['ledger']['requests'], 'Duplicate or failed attempts')
        for seq, key, phase, start, end, packed, raw, reservation, charge, rid in db.execute(query):
            slot, step = divmod(seq-1, 9)
            step += 1
            identity = json.loads(key)
            cell = Cell(*identity[:11])
            neutral = slot < len(roster)
            check(phase == ('neutral' if neutral else 'h4') and step == identity[-1] and start < end,
                  'Phase, turn or timing discrepancy')
            wire = zlib.decompress(packed)
            reply = json.loads(raw)
            check(reply['id'] == rid, 'Provider ID mismatch')
            group = '/'.join((*cell.setting, (cell.evidence or cell.module) if neutral else 'H4'))
            if slot != previous_slot:
                check(slot == previous_slot+1 and start > previous_start, 'Changed episode admission order')
                previous_start, previous_slot = start, slot
                if neutral:
                    frozen, block, digest = roster[slot]
                    check(cell == frozen and step == 1 and identity[11:15] == [None,None,None,'neutral']
                          and sha256(wire).hexdigest() == digest, 'Initial request mismatch')
                    page = cell._replace(graph=cell.graph if cell.evidence == 'supplied' else '', draw=0)
                    check(pages.setdefault(page, digest) == digest, 'Hidden state or repeat changed the request')
                    fields = dict(episodes=1, initial_input_tokens=reply['usage']['input_tokens'],
                                  initial_request_bytes=len(wire))
                    initial[group].update(fields)
                    if cell.seed < 2024 and cell.graph != 'INDEPENDENT' and cell.module != 'marker':
                        initial[group + '/' + cell.family + '/matched'].update(fields)
                else:
                    block = 3
                    index, branch = divmod(slot-len(roster), 12)
                    expected, tag, before = selected[index]
                    if branch == 0:
                        order = sorted(branches, key=lambda b: priority('h4-suffix', [tag, b]))
                    check(cell == expected and step == before+1 and tag == identity[11]
                          and tuple(identity[12:15]) == order[branch], 'Branch ordering or prefix differs')
                if block != previous_block:
                    check(block == previous_block+1 and start >= earlier_end, 'Time barrier violated')
                    previous_block = block
                    windows[block]['start_ns'] = start
                windows[block]['episodes'] += 1
            else:
                check(identity[:-1] == prior[:-1] and step == prior[-1]+1 and start >= previous_end,
                      'Skipped, crossed or overlapping turns')
            prior, previous_end = identity, end
            earlier_end = max(earlier_end, end)
            stats = _usage(reply, cell.model, cell.effort, len(wire), reservation, charge)
            totals[group].update(stats)
            windows[block].update(stats)
            windows[block]['end_ns'] = earlier_end
            serving[group][str((reply.get('system_fingerprint'), reply.get('temperature'), reply.get('top_p'),
                                reply['reasoning'].get('mode'), reply.get('prompt_cache_retention')))] += 1
            events.extend(((start,1,reservation,charge), (end,-1,reservation,charge)))
        check(previous_slot+1 == len(roster)+12*len(selected), 'Missing continuations')
        check([windows[i]['episodes'] for i in range(4)] == [4704,4704,4704,12*len(selected)], 'Wrong block sizes')
        check(len(set(pages.values())) == len(pages), 'Unexpected duplicate request')
    timeline = _timeline(events)
    check(spent == timeline['spent_nano'] and spent/1e9 == report['ledger']['charged_usd']
          and report['ledger']['cap_usd'] == cap/1e9 and report['ledger']['held_nano'] == 0,
          'Spent, limit or hold mismatch')
    check(totals.keys() == report['ledger']['by_setting_and_module'].keys(), 'Missing billing subgroup')
    for group, stats in totals.items():
        frozen = report['ledger']['by_setting_and_module'][group]
        check(all(frozen[k] == v for k,v in stats.items() if k not in ('cached_tokens','writes_30m')),
              'Ledger subgroup differs')
        if group in initial:
            check(all(frozen[k] == initial[group][k] for k in ('initial_input_tokens','initial_request_bytes')),
                  'Initial token/byte count mismatch')
    return dict(timeline=timeline, blocks=windows, totals=totals, initial=initial, distinct_initial=len(pages),
                served_fingerprint_temperature_top_p_reasoning_mode_retention=serving)
