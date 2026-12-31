"""Offline routes03-bs1 settlement, serving and native token audit. No wire content is exported."""

from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import sqlite3
from statistics import median, quantiles

from ...balanced_source import archive
from ...balanced_source.contract import ARMS, CLAUDE, CUES, FLASH, GEMINI, LUNA, NS, SOL, SONNET, Cell, Key
from ...confirmatory.contract import encode

_CAP = 25_000_000_000
_LIMIT = 2048
_AMENDMENT = '0a52606f19a40f593ef95139331a5c5848b28ea9'
# Standard input, read, maximum input (including permitted writes), inclusive output, nano-USD.
_RATES = {LUNA: (100, 10, 125, 500), SOL: (2000, 100, 2500, 10000),
          CLAUDE: (100, 10, 200, 500), SONNET: (2000, 100, 4000, 10000),
          FLASH: (300, 30, 300, 2500), GEMINI: (1500, 75, 1500, 7500)}


def _check(ok, message):
    if not ok:
        raise ValueError(message)


@contextmanager
def _open(path):
    # Both snapshots are checkpointed. Do not touch or create shared-memory sidecars.
    wal = path.with_name(path.name + '-wal')
    _check(not wal.exists() or not wal.stat().st_size, 'Uncheckpointed ledger')
    with closing(sqlite3.connect(path.absolute().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        _check(db.execute('PRAGMA quick_check').fetchall() == [('ok',)], 'SQLite quick_check')
        yield db


def _reservation(model, turn, row):
    body = json.loads(row.request)
    if model in (FLASH, GEMINI):
        prior = sum(m['role'] == 'model' for m in body['contents'])
        valid = (body['generationConfig'] == {'maxOutputTokens': _LIMIT, 'thinkingConfig': {'thinkingLevel': 'MEDIUM'}}
                 and body['serviceTier'] == 'standard' and 'cachedContent' not in body and not body['store']
                 and (body['cacheControl'] == {'mode': 'OFF'} if model == GEMINI else 'cacheControl' not in body))
    elif model in (CLAUDE, SONNET):
        prior = sum(m['role'] == 'assistant' for m in body['messages'])
        valid = (body['model'] == model and body['max_tokens'] == _LIMIT and body['inference_geo'] == 'global'
                 and body['service_tier'] == 'standard_only' and body['thinking'] == {'type': 'adaptive'}
                 and body['output_config'] == {'effort': 'medium'})
    else:
        prior = sum(p.get('type') == 'function_call_output' for p in body['input'])
        valid = (body['model'] == model and body['max_output_tokens'] == _LIMIT and body['service_tier'] == 'default'
                 and body['reasoning'] == {'effort': 'medium'} and not body['store'])
    _check(valid and prior == turn - 1 and not body.keys() & {'temperature', 'top_p', 'top_k'}, 'Request profile')
    allowance = len(row.request) + 4096 + prior * _LIMIT
    _, _, maximum, output = _RATES[model]
    _check(allowance <= 100_000 and row.reserve == allowance * maximum + _LIMIT * output, 'Reservation differs')
    return allowance


def _receipt(model, row, allowance, serving):
    reply = json.loads(row.response)
    _check(row.status == 200 and row.response_id and row.response_id == reply.get('id', reply.get('responseId')),
           'Response identity')
    _check(not any('fingerprint' in k.lower() for k in reply), 'New fingerprint to review')
    base, read, maximum, output = _RATES[model]
    writes = write_cost = 0
    if model in (FLASH, GEMINI):
        data = reply['usageMetadata']
        candidate, = reply['candidates']
        truncated = candidate['finishReason'] in ('MAX_TOKENS', 'CONTINUATION')
        _check(reply['modelVersion'] == model and data['serviceTier'] == 'standard'
               and data.get('toolUsePromptTokenCount', 0) == 0, 'GenerateContent service')
        profile = dict(tier=data['serviceTier'], cache_count_reported='cachedContentTokenCount' in data)
        inputs, reasoning = data['promptTokenCount'], data.get('thoughtsTokenCount')
        outputs = data['totalTokenCount'] - inputs
        _check(reasoning is None or outputs == data['candidatesTokenCount'] + reasoning, 'Generated token sum')
        hits = data.get('cachedContentTokenCount', 0)
    else:
        data = reply['usage']
        _check(reply['model'] == model, 'Served model differs')
        inputs, outputs = data['input_tokens'], data['output_tokens']
        details = data.get('output_tokens_details') or {}
        if model in (CLAUDE, SONNET):
            truncated = reply['stop_reason'] in ('max_tokens', 'model_context_window_exceeded')
            _check(data['service_tier'] == data['speed'] == 'standard' and data['inference_geo'] == 'global',
                   'Messages service')
            profile = dict(tier=data['service_tier'], speed=data['speed'], geo=data['inference_geo'])
            reasoning = details.get('thinking_tokens')
            hits, writes = data['cache_read_input_tokens'], data['cache_creation_input_tokens']
            split = data['cache_creation']
            short, long = split['ephemeral_5m_input_tokens'], split['ephemeral_1h_input_tokens']
            _check(0 <= short <= writes and writes == short + long, 'Messages cache writes')
            write_cost = short * (base * 5 // 4) + long * maximum
            inputs += hits + writes  # Messages reports these in addition to ordinary input.
        else:
            truncated = ((reply['status'] == 'incomplete' and
                          (reply.get('incomplete_details') or {}).get('reason') != 'content_filter')
                         or any(p.get('status') == 'incomplete' for p in reply['output']))
            _check(reply['service_tier'] == 'default' and reply['max_output_tokens'] == _LIMIT
                   and reply['reasoning']['effort'] == 'medium' and reply['reasoning']['context'] == 'all_turns'
                   and reply['reasoning']['mode'] == 'standard' and reply['truncation'] == 'disabled'
                   and not reply['input_transformations'] and not reply['background'], 'Responses service')
            profile = dict(tier=reply['service_tier'], effort=reply['reasoning']['effort'],
                           temperature=reply['temperature'], top_p=reply['top_p'], retention=reply['prompt_cache_retention'])
            reasoning = details.get('reasoning_tokens')
            cache = data['input_tokens_details']
            hits, writes = cache['cached_tokens'], cache['cache_write_tokens']
            _check(data['total_tokens'] == inputs + outputs and cache['cache_write_tokens_details'] ==
                   {'ttl_30m_tokens': writes, 'ttl_12h_tokens': 0}, 'Responses usage or cache class')
            write_cost = writes * maximum
    _check(serving.setdefault(model, profile) == profile, 'Within-setting serving change')
    _check(all(type(n) is int and n >= 0 for n in (inputs, outputs, hits, writes))
           and hits + writes <= inputs <= allowance and inputs > 0 and outputs <= _LIMIT
           and (reasoning is None or type(reasoning) is int and 0 <= reasoning <= outputs), 'Token counts')
    cost = (inputs - hits - writes) * base + hits * read + write_cost + outputs * output
    _check(cost == row.charge, 'Native receipt price differs')
    return Counter(input_tokens=inputs, output_tokens=outputs, reasoning_tokens=reasoning or 0,
                   reasoning_positive=int(bool(reasoning)), reasoning_missing=int(reasoning is None),
                   cache_hits=hits, cache_writes=writes, metered_nano=cost, truncated=int(truncated))


def _hash(row, revision):
    # Independently frame the three wire fields. The held attempt settles under the new revision.
    identity = (NS, None, _CAP, archive.ORIGINAL if row.settled <= archive._STOP[0] else revision)
    meta = [identity, row.seq, *row[3:10], *row[11:14], len(row.key), len(row.request),
            len(row.response) if row.response is not None else None]
    digest = sha256(encode(meta))
    for value in (row.key, row.request, row.response):
        if value is not None:
            digest.update(value)
    _check(digest.hexdigest() == row.digest, 'Ledger row hash differs')
    return digest.digest()


def _admissions(stages):
    # Settlement order is logged, not settlement time. Release the longest completed
    # prefix consistent with each exposure (a full-reserve debit releases zero).
    spent = peak = jobs = previous_end = settled = 0
    chain = b''
    windows = {}
    for label, rows in stages.items():
        by_settlement = sorted(rows, key=lambda r: r[2])
        exposure = spent
        posted = 0
        rows.sort()
        _check(rows[0][0] >= previous_end, 'Overlapping collection stages')
        for n, (start, end, _, reserve, debit, recorded, _) in enumerate(rows, 1):
            exposure += reserve
            while posted < len(rows):
                _, finish, _, hold, charge, _, _ = by_settlement[posted]
                if finish > start or exposure - (hold - charge) < recorded:
                    break
                exposure -= hold - charge
                posted += 1
            active = n - posted
            _check(0 <= debit <= reserve <= recorded == exposure <= _CAP and 1 <= active <= 4,
                   'Impossible admission, concurrency or exposure')
            peak, jobs = max(peak, exposure), max(jobs, active)
        first, previous_end = rows[0][0], max(r[1] for r in rows)
        before = spent
        for _, _, index, _, charge, _, digest in by_settlement:
            settled += 1
            _check(index == settled, 'Settlement gap or stage inversion')
            spent += charge
            chain = sha256(chain + digest).digest()
            if settled == archive._STOP[0]:
                _check((spent, chain.hex()) == (archive._STOP[1], archive._STOP[3]), 'Pre-amendment chain')
        windows[label] = dict(first_utc=datetime.fromtimestamp(first / 1e9, timezone.utc).isoformat(),
                              last_utc=datetime.fromtimestamp(previous_end / 1e9, timezone.utc).isoformat(),
                              requests=len(rows), debit_nano=spent - before)
    return spent, chain.hex(), peak, jobs, windows


def _deltas(inputs, frozen):
    pairs = [(('F-other', q), ('F-local', q)) for q in CUES]
    pairs.extend(((arm, q), (arm, ref)) for arm in ARMS for q, ref in (('S', '0'), ('E', '0'), ('E', 'S')))
    # The frozen meter compares explicit cues to neutral. Also compare E to S directly.
    result, explicit = defaultdict(Counter), defaultdict(Counter)
    for a, b in pairs:
        target = explicit if a[1] != b[1] and b[1] != '0' else result
        for cell, counts in inputs.items():
            if a in counts and b in counts:
                label = f'{cell.model}/{a[0]}:{a[1]} minus {b[0]}:{b[1]}'
                target[label][str(counts[a] - counts[b])] += 1
    _check(result == frozen, 'Within-world token differences')
    return {**result, **explicit}


def _summary(stats, times):
    known = stats['requests'] - stats['reasoning_missing']
    return dict(stats, reasoning_tokens=stats['reasoning_tokens'] if known else None,
                reasoning_positive_share=stats['reasoning_positive'] / known if known else None,
                latency_median_ms=median(times) / 1e6,
                latency_p95_ms=quantiles(times, n=20, method='inclusive')[-1] / 1e6)


def audit(live, report) -> dict:
    """Reconcile the completed collection with the preserved stop and replayed meter."""
    roster_hash = archive.ORIGINAL.split(':')[1]
    revision = f'{archive.ORIGINAL}+{_AMENDMENT}:{roster_hash}'
    _check(report['source'] == 'LIVE' and report['revision'] == revision, 'Unexpected source or revision')
    phases, forks, inputs = defaultdict(Counter), defaultdict(Counter), defaultdict(dict)
    latencies, serving, errors = defaultdict(list), {}, []
    stages = {stage: [] for stage in ('compat', 'base', 'fork_pre_amendment', 'fork_resumed')}
    roster_digest, requests = sha256(), set()
    with (_open(live / 'study.sqlite3') as db, _open(live / 'pre-amendment.sqlite3') as stop,
          (live / 'roster.jsonl').open('rb') as roster):
        _check(stop.execute('SELECT * FROM study').fetchall() == [(None, _CAP, archive.ORIGINAL, *archive._STOP)],
               'Unexpected stop snapshot')
        ids = db.execute('''SELECT count(*), count(distinct key), count(distinct client_id),
                          count(request_id), count(distinct request_id), count(distinct response_id),
                          count(distinct started_ns) FROM calls''').fetchone()
        _check(ids == (3198, 3198, 3198, 2131, 2131, 3196, 3198), 'Missing or repeated request identity')
        query = 'SELECT * FROM calls ORDER BY seq'
        prior = iter(stop.execute(query))
        previous_finish = 0
        for seq, (raw, line) in enumerate(zip(db.execute(query), roster, strict=True), 1):
            row = archive._Row(*raw)
            roster_digest.update(line)
            plan = json.loads(line)['key']
            _check(seq == row.seq and row.key == encode(plan) and row.client_id, 'Slot or key mismatch')
            key = Key(Cell(*plan[0]), *plan[1:])
            model = key.cell.model
            _check((seq <= 30) == (key.phase == 'compat') and (30 < seq <= 606) == (key.phase == 'base'),
                   'Phase overlap')
            if seq <= 2900:
                old = next(prior, None)
                if seq == 2897:
                    evidence = encode([seq, row.key.decode(), row.request.decode(), *row[3:10]])
                    _check(old == row[:11] + (None,) * 4 and row.settled == 2900
                           and sha256(evidence).hexdigest() == archive._HOLD, 'Held evidence changed')
                else:
                    _check(old == row, 'Prior receipt changed')
            _check(bool(row.request_id) == (model not in (FLASH, GEMINI) and row.status == 200),
                   'Unexpected request header coverage')
            _check(row.started_ns > 0 and row.latency_ns > 0, 'Missing timing evidence')
            if key.phase == 'compat' or key.turn == 2:
                _check(previous_finish <= row.started_ns, 'Overlapping serial turns')
            previous_finish = row.started_ns + row.latency_ns
            requests.add(sha256(row.request).digest())
            stage = key.phase if key.phase != 'fork' else ('fork_pre_amendment' if seq <= 2900 else 'fork_resumed')
            stages[stage].append((row.started_ns, previous_finish, row.settled, row.reserve,
                                  row.charge, row.exposure, _hash(row, revision)))
            allowance = _reservation(model, key.turn, row)
            usage = Counter(requests=1, cost_nano=row.charge, latency_ns=row.latency_ns,
                            request_headers=int(row.request_id is not None))
            if row.response is None:
                _check(row.response_id is None and row.charge == row.reserve and key.arm == 'W', 'Missing receipt')
                errors.append(dict(seq=seq, key=plan, http_status=row.status, debit_nano=row.charge))
                usage.update(technical_failures=1, conservative_nano=row.charge, reasoning_missing=1)
            else:
                usage.update(_receipt(model, row, allowance, serving))
                if key.phase == 'fork':
                    inputs[key.cell][key.arm, key.cue] = usage['input_tokens']
            group = f'{model}/{key.phase}'
            phases[group].update(usage)
            latencies[group].append(row.latency_ns)
            if key.phase == 'fork':
                label = f'{model}/{key.arm}:{key.cue}'
                forks[label].update(usage)
                latencies[label].append(row.latency_ns)
        _check(next(prior, None) is None and len(requests) == 3198 and roster_digest.hexdigest() == roster_hash,
               'Stop coverage, duplicate request or roster mismatch')
        spent, chain, peak, jobs, windows = _admissions(stages)
        _check(db.execute('SELECT * FROM study').fetchall() == [(None, _CAP, revision, 3198, spent, 0, chain)],
               'Final chain, cap, holds or spend differs')
    _check([(e['seq'], e['http_status'], e['debit_nano']) for e in errors] ==
           [(1485, 504, 49_202_500), (2897, 200, archive._STOP[2])], 'Unexpected loss')
    totals = Counter()
    for stats in phases.values():
        totals.update(stats)
    money = dict(gross_nano=spent, metered_nano=totals['metered_nano'], conservative_nano=totals['conservative_nano'])
    _check(all(report[k.replace('_nano', '_usd')] == v / 1e9 for k, v in money.items()), 'Dollar totals')
    by_phase = {k: _summary(v, latencies[k]) for k, v in phases.items()}
    extra = {'cache_hits', 'cache_writes', 'metered_nano', 'request_headers', 'latency_median_ms', 'latency_p95_ms'}
    meter = {k: {field: value for field, value in stats.items() if field not in extra} for k, stats in by_phase.items()}
    _check(report['metering'] == dict(requests=totals['requests'], **money, cap_nano=_CAP, held_nano=0,
           peak_exposure_nano=peak, digest=chain, technical_failures=errors, by_model_and_phase=meter),
           'Frozen meter differs')
    return dict(revision=revision, digest=chain, requests=totals['requests'], unique_request_headers=ids[4],
                receipts=ids[5], **money, cap_nano=_CAP, held_nano=0, peak_exposure_nano=peak, peak_jobs=jobs,
                stop=dict(settled=archive._STOP[0], spent_nano=archive._STOP[1], held_nano=archive._STOP[2],
                          digest=archive._STOP[3], remaining=windows['fork_resumed']['requests']),
                windows=windows, serving=serving, fingerprints=0, by_model_and_phase=by_phase,
                losses=[dict(model=e['key'][0][0], arm=e['key'][1], cue=e['key'][2],
                             http_status=e['http_status'], debit_nano=e['debit_nano']) for e in errors],
                fork_usage={k: _summary(v, latencies[k]) for k, v in forks.items()},
                input_token_deltas=_deltas(inputs, report['input_token_deltas']))
