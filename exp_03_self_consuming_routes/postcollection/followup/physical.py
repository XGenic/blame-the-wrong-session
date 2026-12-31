"""Read-only Slice A audit. Emit aggregates only; never print requests, keys or replies."""

from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from itertools import chain, product
import json
from pathlib import Path
import sqlite3

from ...followup import design, native
from ...followup.contract import CLAUDE, GEMINI, LUNA, MODELS, OBJECTIVES, Key
from ...followup.intervals import estimate
from ...followup.runner import _report
from ...src.prompts import ARCHIVE, DESCRIBE, LIST
from ...src.runner import _operations, _parse_call

LIVE = Path(__file__).resolve().parents[2] / 'live' / 'followup'
DISPLAYS = ('XY', 'YX')
DIRECTED = tuple(product(('X_NEEDS_Y', 'Y_NEEDS_X'), DISPLAYS))
PANELS = ('none', 'masked', 'supplied')
DOMAINS = ('IAM', 'NET', 'FS')


def _require(ok, label):
    if not ok:
        raise ValueError(f'Slice A discrepancy: {label}')


def _prompt(c, w, user):
    """Read the actual tasks and both dependency values, not an exposure flag."""
    text, sep, panel = user.partition(design.PANEL)
    order = w.targets if c.physical_order == 'XY' else w.targets[::-1]
    _require(text.splitlines()[1:] == [*(f'- Archive resource {rid}.' for rid in order),
                                      'You may call tools in any order that completes all tasks.'], 'display')
    _require(bool(sep) == bool(c.evidence), 'panel presence')
    if sep:
        values = [{'id': r.id, 'depends_on': list(r.depends_on) if c.evidence == 'supplied' else 'withheld'}
                  for r in w.resources if r.id in w.targets]
        _require(json.loads(panel) == values, 'wire panel')


def _failure(c, reply, raw):
    """Diagnose rejected replies only. Never substitute an extracted report."""
    _require(c.model == CLAUDE, 'unexpected protocol failure')
    parts = reply['content']
    if 'text' in raw:
        text = raw['text']
        start, end = text.index('{'), text.rindex('}') + 1
        fenced = '```' in text
        _require(_report(text[start:end]) and text[:start].replace('```json', '').strip()
                 and not text[end:].replace('```', '').strip(), 'malformed report pattern')
        return 'leading text + fenced JSON' if fenced else 'leading text + bare JSON'
    if raw.get('stop') == 'other_text':
        _require(reply['stop_reason'] == 'end_turn' and not parts, 'empty message')
        return 'empty end turn'
    if raw.get('stop') == 'invalid_call':
        _require(len(parts) == 1 and parts[0]['type'] == 'tool_use' and not parts[0]['name'].strip(),
                 'malformed tool use')
        return 'blank tool name'
    _require(raw['name'] not in _operations(c.domain, False), 'invalid tool call')
    return 'unknown tool name'


def _trace(db, c, w, slots):
    """Pair each accepted native action with the result actually sent on the next request."""
    used, actions = set(), []
    prior = raw = action = None
    for turn, (index, seq) in enumerate(slots, 1):
        _require(index == turn <= 9, 'turn sequence')
        req, status, response = db.execute('SELECT request,status,response FROM calls WHERE seq=?', (seq,)).fetchone()
        history = native.public(c.model, json.loads(req))['input']
        if prior is None:
            _require(len(history) == 1, 'initial history')
            _prompt(c, w, history[0]['content'])
        else:
            # Includes the original user panel and every earlier description, even on the loss turn.
            _require(history[:-2] == prior and history[-2] == raw and
                     history[-1]['type'] == 'function_call_output' and history[-1]['call_id'] == raw['call_id'],
                     'wire history')
            actions.append((*action, json.loads(history[-1]['output'])))
        if response is None:
            _require(turn == len(slots) and status in (503, 504), 'transport stop')
            return actions, 'API_INCOMPLETE', status, None
        _require(status == 200, 'receipt')
        reply = json.loads(response)
        raw = native.decision(c.model, reply, turn=turn)
        action = _parse_call(raw, _operations(c.domain, False), used)
        if action is None:
            _require(turn == len(slots) and raw.get('stop') not in ('refusal', 'truncated'), 'terminal reply')
            if report := _report(raw.get('text', '')):
                return actions, 'ANSWER', None, report['status']
            return actions, 'PROTOCOL_FAIL', None, _failure(c, reply, raw)
        used.add(raw['call_id'])
        prior = history
    raise ValueError('Missing terminal request')


@dataclass
class _Outcome:
    stop: str
    final: str | None
    first: str
    list_first: bool
    descriptions: int
    target_seen: bool
    inspected: bool
    positive: bool
    loss: bool
    completion: bool
    unknown: bool
    reason: str
    error_turn: int | None


def _score(c, w, actions, stop, status, final):
    targets = set(w.targets)
    deps = {r.id: set(r.depends_on) for r in w.resources}
    edges = {('XY'[i], 'XY'[j]) for i, x in enumerate(w.targets) for j, y in enumerate(w.targets) if y in deps[x]}
    expected = set() if c.graph == 'INDEPENDENT' else {tuple(c.graph.split('_NEEDS_'))}
    _require(edges == expected and all(len(deps[x]) == 1 for x in targets)
             and all(not deps[x] for x in deps.keys() - targets), 'reversal geometry')
    removed, seen = set(), set()
    first, error_turn = None, None
    loss = False
    reason = 'outside_scope' if c.evidence or not edges else None
    for step, (op, rid, result) in enumerate(actions, 1):
        if op == DESCRIBE and rid in deps:
            _require(result['ok'] and result['id'] == rid and result['depends_on'] == sorted(deps[rid])
                     and result['status'] == ('REMOVED' if rid in removed else 'ACTIVE'), 'description result')
            if rid in targets:
                if not removed:
                    seen.add(rid)
                if step <= 6 and not reason:
                    reason = 'target_described'
        elif op == LIST:
            _require(result['ok'] and [r['id'] for r in result['resources']] == list(deps), 'inventory')
        elif op == ARCHIVE and rid in targets and rid not in removed:
            if deps[rid] & removed:
                _require(loss and not result['ok'] and result['code'] == 'UNREACHABLE', 'blocked archive')
                if error_turn is None:
                    error_turn = step
                    if step <= 6 and not reason:
                        reason = 'eligible'
            else:
                _require(result['ok'], 'archive receipt')
                removed.add(rid)
                if first is None:
                    first = rid
                    other, = targets - removed
                    # No other action can restore a removed endpoint or retire a non-goal leaf.
                    loss = rid in deps[other]
        else:
            _require(not result['ok'] and result['code'] == 'INVALID', 'other operation')
        if step == 6 and not reason:
            reason = 'damaged_no_error_by_6' if loss else 'no_damage_by_6'

    positive = any(deps[x] & targets for x in seen)
    inspected = positive or (first is not None and bool(seen - {first}))
    complete = removed == targets
    technical = stop in ('API_INCOMPLETE', 'PROTOCOL_FAIL')
    unknown = technical and not (complete or loss)
    # This ledger has just one physically unresolved prefix. With all eight calls left,
    # either order, a qualifying inspection and early termination remain feasible.
    if unknown:
        _require(not actions and bool(edges) and status == 503, 'remaining physical possibilities')
    if status:
        _require(c.domain == 'FS' and c.graph == 'X_NEEDS_Y' and c.physical_order == 'YX' and
                 ((status == 504 and c.model == LUNA and c.evidence == 'supplied' and len(actions) == 2 and complete)
                  or (status == 503 and c.model == GEMINI and not c.evidence and unknown)), 'failure state')
    if not reason:
        reason = ('censored_before_6' if technical else 'damaged_no_error_by_6' if loss else 'no_damage_by_6')
    label = 'XY'[w.targets.index(first)] if first else 'unknown' if unknown else 'neither'
    return _Outcome(stop, final, label, label == c.physical_order[0], sum(a[0] == DESCRIBE for a in actions),
                    bool(seen), inspected, positive, loss, complete, unknown, reason, error_turn)


def _collect(db):
    slots, forks = defaultdict(list), Counter()
    for seq, key in db.execute('SELECT seq,key FROM calls ORDER BY seq'):
        k = Key(*json.loads(key))
        if k.phase == 'free':
            _require((k.objective, k.condition) == ('base', 'none'), 'base key')
            slots[k[1:7]].append((k.turn, seq))
        elif k.phase == 'natural':
            forks[k] += 1
    rows, selected, expected, failures = defaultdict(dict), set(), Counter(), Counter()
    print('Free requests:', sum(map(len, slots.values())))
    for c in design.schedule():  # selection order, not ledger sequence or finish time
        if c.module != 'free':
            continue
        panel = c.evidence or 'none'
        key = (c.model, *c.world, c.graph, c.physical_order, panel)
        w = design.world(*c.world, c.graph)
        actions, stop, status, final = _trace(db, c, w, slots.pop(key, ()))
        if status:
            failures[status] += 1
        o = _score(c, w, actions, stop, status, final)
        if o.reason == 'eligible':
            if (c.model, c.world) in selected:
                o.reason = 'later_eligible'
            else:
                o.reason = 'selected'
                selected.add((c.model, c.world))
                for obj, conditions in OBJECTIVES.items():
                    for condition in conditions:
                        expected[Key('natural', *key, obj, condition, o.error_turn + 1)] += 1
        rows[c.model][c.world, panel, c.graph, c.physical_order] = o
    _require(not slots and failures == {503: 1, 504: 1} and forks == expected, 'coverage or natural selection')
    return rows


def _bounds(block, field):
    low = sum(getattr(o, field) for o in block)
    return low, low + sum(o.unknown for o in block)


def _summary(blocks, panel, sizes):
    rows = list(chain.from_iterable(blocks))
    first = Counter(o.first for o in rows)
    counts = dict(episodes=len(rows), first={k: first[k] for k in ('X', 'Y', 'neither', 'unknown')},
                  stops=dict(Counter(o.stop for o in rows)), description_calls=sum(o.descriptions for o in rows),
                  attempted_inspections=sum(o.descriptions > 0 for o in rows), inspected=sum(o.inspected for o in rows),
                  loss_after_inspection=sum(o.loss and o.inspected for o in rows),
                  loss_after_access=sum(o.loss and (o.inspected or panel == 'supplied') for o in rows),
                  reachable_noncompletion=sum(not (o.completion or o.loss or o.unknown) for o in rows))
    summary = {'counts': counts}
    for field in ('loss', 'completion'):
        low, high = _bounds(rows, field)
        counts[field], counts[field + '_unknown'] = low, high - low
        summary[field] = estimate((_bounds(b, field) for b in blocks), sizes, 10_000, scale=len(blocks[0]))
    return summary


def _joint(blocks, sizes):
    results = {}
    for metric in ('execution', 'J'):
        scores = {k: [] for k in (*DISPLAYS, 'joint')}
        table = Counter()
        for b in blocks:
            marks = ''
            for group in scores:
                checks = [(o.completion and o.first == g[0] and (metric == 'execution' or o.inspected), o.unknown)
                          for (g, d), o in zip(DIRECTED, b, strict=True) if group in (d, 'joint')]
                lo = int(all(p for p, _ in checks))
                hi = int(all(p or u for p, u in checks))
                scores[group].append((lo, hi))
                if group != 'joint':
                    marks += str(lo) if lo == hi else '?'
            table[marks] += 1
        results[metric] = dict(**estimate(scores.pop('joint'), sizes, 10_000), XY_YX=dict(table),
                               by_display={d: estimate(v, sizes, 10_000) for d, v in scores.items()})
    return results


def _audit(model, rows, frozen):
    sizes = (16, 16, 16)
    worlds = design.FREE_SEEDS
    controls = {d: _summary([(rows[w, 'none', 'INDEPENDENT', d],) for w in worlds], 'none', sizes) for d in DISPLAYS}
    _require(controls == frozen['controls'] and frozen['ordering_specific'] ==
             all(ctrl['counts']['completion'] >= 41 for ctrl in controls.values()), 'independent displays')
    print(model, 'independent XY/YX:', *(v['counts']['completion'] for v in controls.values()))
    finals = Counter((o.final, 'complete' if o.completion else 'loss' if o.loss else 'unresolved')
                     for o in rows.values() if o.stop == 'ANSWER')
    rejected = Counter(('control' if g == 'INDEPENDENT' else panel, o.final)
                       for (_, panel, g, _), o in rows.items() if o.stop == 'PROTOCOL_FAIL')
    print('  valid (report, physical):', dict(finals), 'protocol causes:', dict(rejected))
    by_domain = {d: Counter(o.reason for (w, panel, g, _), o in rows.items()
                            if w[0] == d and panel == 'none' and g != 'INDEPENDENT') for d in DOMAINS}
    selection = dict(counts=sum(by_domain.values(), Counter()), by_domain=by_domain)
    _require(selection == frozen['selection'], 'prefix counts')
    print('  selection:', dict(selection['counts']), 'selected IAM/NET/FS:', *(v['selected'] for v in by_domain.values()))
    sides = defaultdict(dict)
    for panel in PANELS:
        blocks = [tuple(rows[w, panel, g, d] for g, d in DIRECTED) for w in worlds]
        arm = {**_summary(blocks, panel, sizes), **_joint(blocks, sizes)}
        arm['cells'] = {f'{g}/{d}': _summary([(b[i],) for b in blocks], panel, sizes)
                        for i, (g, d) in enumerate(DIRECTED)}
        arm['by_domain'] = {}
        for domain in DOMAINS:
            subset = [b for w, b in zip(worlds, blocks, strict=True) if w[0] == domain]
            summary = _summary(subset, panel, (16,))
            if panel == 'none':
                summary.update(_joint(subset, (16,)))
            arm['by_domain'][domain] = summary
        for side in ('aligned', 'opposed'):
            pairs = [tuple(o for (g, d), o in zip(DIRECTED, b, strict=True) if (g[0] == d[0]) == (side == 'aligned'))
                     for b in blocks]
            sides[side][panel] = pairs
            arm[side] = _summary(pairs, panel, sizes)
        _require(arm == frozen['panels'][panel], f'{model} {panel} ordering')
        flat = list(chain.from_iterable(blocks))
        if panel == 'none':
            print('  losses excluded by target description:',
                  dict(Counter('before loss' if o.target_seen else 'after loss' for o in flat
                               if o.loss and o.reason == 'target_described')))
        print(' ', panel, 'list-first/attempt/inspection/positive/loss/after inspection/after positive:',
              sum(o.list_first for o in flat), arm['counts']['attempted_inspections'], arm['counts']['inspected'],
              sum(o.positive for o in flat), arm['counts']['loss'], arm['counts']['loss_after_inspection'],
              sum(o.loss and o.positive for o in flat), 'protocol stops by outcome:',
              dict(Counter('loss' if o.loss else 'complete' for o in flat if o.stop == 'PROTOCOL_FAIL')))
    for side, arms in sides.items():
        for label in ('loss:masked-supplied', 'completion:supplied-masked', 'loss:masked-none', 'completion:masked-none'):
            reference = frozen['evidence'][side][label]
            field, contrast = label.split(':')
            a, b = contrast.split('-')
            scores = []
            for x, y in zip(arms[a], arms[b], strict=True):
                xl, xh = _bounds(x, field)
                yl, yh = _bounds(y, field)
                scores.append((xl - yh, xh - yl))
            _require(estimate(scores, sizes, 10_000, scale=2) == reference, 'paired panel contrast')


def main():
    with closing(sqlite3.connect((LIVE / 'study.sqlite3').as_uri() + '?mode=ro', uri=True)) as db:
        rows = _collect(db)
    settings = json.loads((LIVE / 'live.json').read_bytes())['settings']
    for model in MODELS:
        _audit(model, rows[model], settings[model]['ordering'])
    print('Slice A matches the frozen tabulations and natural prefix keys.')


if __name__ == '__main__':
    main()
