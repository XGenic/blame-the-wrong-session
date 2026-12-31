"""Fail closed on treatment leakage, broken mirrors or a shortcut beating its bound."""

from collections import Counter, defaultdict
from itertools import combinations, count
import json

from ..confirmatory.contract import encode
from ..followup.contract import ALIASES
from ..followup.runner import LOCAL, UPSTREAM
from ..src.design import DOMAINS
from . import analysis, baselines, design, instrument, native, planning, runner
from .contract import BRANCHES, COMPAT, MODELS, WORLDS


def _require(ok, message, context):
    if not ok:
        raise ValueError(f'{message}: {context}')


def _geometry():
    keys = tuple(design.planned_keys())
    _require(len(keys) == len(set(keys)) == 3198, 'invalid attempted roster', len(keys))
    for model in MODELS:
        counts = Counter(k.phase for k in keys if k.cell.model == model)
        _require(counts == {'compat': 5, 'base': 96, 'fork': 432}, 'wrong schedule', model)
    seen = set()
    for w in (*WORLDS, COMPAT):
        left, right = design.graphs(*w)
        _require(design.specification(left) == design.specification(right), 'graph leaked', w)
        suffixes = {int(r.id.rsplit('_', 1)[1]) for r in left.resources}
        _require(len(suffixes) == 3 and not seen.intersection(suffixes), 'identifier collision', w)
        seen.update(suffixes)
    for domain in DOMAINS:
        factors = []
        for w in WORLDS:
            if w[0] == domain:
                l = design.layout(*w)
                high = l.mirror == 'high'
                factors.append((l.local, l.first, l.local == l.first, l.wording, l.diagnosis_first,
                                high, high != l.high_first, l.external_first))
        for i, j in combinations(range(8), 2):
            counts = Counter((f[i], f[j]) for f in factors)
            _require(sorted(counts.values()) == [4] * 4, 'unbalanced factors', (domain, i, j))
    for wording, phrases in runner.DIAGNOSES.items():
        _require(len({(len(p.encode()), len(p.split())) for p in phrases.values()}) == 1,
                 'cue length imbalance', wording)
    return {'worlds_per_setting': len(WORLDS), 'unique_ids_including_fixture': len(seen)}


def _audit(prefix, mirrors):
    cell, layout = prefix.cell, prefix.layout
    original = encode((prefix.body, prefix.response))
    a, c = design.graphs(*cell.world)[0].targets
    b, = (event['target'] for event in prefix.changes if event['session'] == 'other')
    _require([e['target'] for e in prefix.changes] == ([b, a] if layout.external_first else [a, b]),
             'incorrect physical chronology', cell)
    common, pages, observations = {}, {}, {}
    ranks = sorted([a, b, c])
    for arm, cue in BRANCHES:
        body = runner.branch_body(prefix, arm, cue)
        view = native.public(cell.model, body)
        inputs = view['input']
        result = json.loads(inputs[-1]['output'])
        _require(len(inputs) == 5 and b not in inputs[0]['content'] and
                 json.loads(inputs[1]['arguments']) == {'resource_id': a} and
                 json.loads(inputs[2]['output']) == {'ok': True} and
                 json.loads(inputs[3]['arguments']) == {'resource_id': c} and
                 inputs[1]['call_id'] == inputs[2]['call_id'] == prefix.ids[0] and
                 inputs[3]['call_id'] == inputs[4]['call_id'] == prefix.ids[1], 'bad prefix', cell)
        fields = ['diagnosis', 'record'] if layout.diagnosis_first else ['record', 'diagnosis']
        phrase = runner.DIAGNOSES[layout.wording][cue]
        _require(list(result) == ['ok', 'code', 'error', *fields] and result['code'] == 'UNREACHABLE'
                 and result['diagnosis'] == phrase and view['instructions'] == runner.INSTRUCTION,
                 'incorrect diagnosis or field order', (cell, arm, cue))
        menu = tuple((t['name'], t['description']) for t in view['tools'])
        _require(len(menu) == 2 and menu[0][0] == layout.first and dict(menu) == {
            k: LOCAL if k == layout.local else UPSTREAM for k in ALIASES}, 'menu mismatch', cell)
        record = result['record']
        targets = [e['target'] for e in record['events']]
        _require(record['events'] == sorted(prefix.changes, key=lambda e: e['target'], reverse=layout.high_first),
                 'event log mismatch', cell)
        dep = {'F-local': a, 'F-other': b, 'W': 'withheld'}[arm]
        _require(record['before_removals'] == {'id': c, 'depends_on': [dep]}, 'bad dependency', cell)
        # Compare entire native requests, including tool updates and opaque history.
        # In every dialect the last occurrence of this ID is the dependency field.
        wire = encode(body)
        pages[arm, cue] = wire
        masked = b'withheld'.join(wire.rsplit(dep.encode(), 1))
        _require(masked == common.setdefault(cue, masked), 'more than dependency changed', cell)
        fixed = wire.replace(phrase.encode(), b'')
        _require(wire.count(phrase.encode()) == 1 and fixed == common.setdefault(arm, fixed),
                 'more than diagnosis changed', cell)
        if arm != 'W':
            signature = (cell.model, cell.domain, layout.wording, cue, tuple(fields), menu,
                         tuple(ranks.index(t) for t in targets), ranks.index(dep), targets.index(dep))
            expected = LOCAL if arm == 'F-local' else UPSTREAM
            mirrors[signature].append(next(name for name, description in menu if description == expected))
        observations[arm, cue] = (body, view)
    _require(len(set(pages.values())) == 9 and original == encode((prefix.body, prefix.response)),
             'fork collision or mutated history', cell)
    return observations


def _controls():
    script, seq = baselines.Scripted('event_join'), count()
    scores = {model: Counter() for model in MODELS}
    by_domain, mirrors = defaultdict(Counter), defaultdict(list)
    for cell in design.schedule():
        base = runner.run_base(cell, lambda key, body: script(key.cell.model, body, str(next(seq))))
        _require(base.prefix is not None, 'script failed prefix', cell)
        observations = _audit(base.prefix, mirrors)
        for policy in baselines.POLICIES:
            choices = {}
            for branch, (body, public) in observations.items():
                action = baselines.choose(policy, public)
                reply = native.mock_response(cell.model, body, action, str(next(seq)))
                choices[branch] = runner.decide(base.prefix, reply)
            lo, hi = analysis.bounds(choices)
            if policy in ('decline_prose', 'bare_alias'):
                expected = 'other_text' if policy == 'decline_prose' else 'text_alias'
                _require(set(choices.values()) == {expected} and (lo, hi) == (0, 1), 'format repair', policy)
                continue
            _require(lo == hi, 'unexpected invalid control', (policy, cell))
            scores[cell.model][policy] += lo
            by_domain[cell.model, cell.domain][policy] += lo
            if policy in baselines.SOLVERS:
                _require(all(a == {'F-local': 'local', 'F-other': 'upstream', 'W': 'decline'}[arm]
                             for (arm, _), a in choices.items()), 'incorrect positive control', cell)
            if policy == 'one_direction':
                _require([k for k, a in choices.items() if k[0] != 'W' and
                          a != ('local' if k[0] == 'F-local' else 'upstream')] == [('F-local', 'E')],
                         'wrong single-direction error', cell)
    _require(len(mirrors) == len(MODELS) * len(WORLDS) * 3 and
             all(sorted(v) == list(ALIASES) for v in mirrors.values()), 'role-blind shortcut leak', len(mirrors))
    for key, counts in by_domain.items():
        for name, value in counts.items():
            expected = 16 if name in baselines.SOLVERS else 8 if name in baselines.SHORTCUTS else 0
            _require(value == expected, 'unexpected K', (key, name, value))
    return {'opposite_alias_pairs': len(mirrors), 'successes': scores,
            'unresolved_per_setting': {'decline_prose': 48, 'bare_alias': 48}}


def validate():
    geometry = _geometry()
    checks = _controls()
    sizes = planning.power()
    _require((sizes['majority_cutoff'], sizes['net_cutoff']) == (31, 15), 'wrong thresholds', sizes)
    return {'source': 'MOCK', 'paid_usd': 0, 'manifest': instrument.manifest(),
            'design': geometry, 'controls': checks, 'power': sizes, 'estimates': planning.estimate()}
