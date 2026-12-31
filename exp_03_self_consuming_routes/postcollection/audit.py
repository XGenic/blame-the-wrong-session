"""Reproduce the blinded post-collection audit of Study 03 v0.2.2. No live transport."""

import argparse
import csv
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import re

from ..confirmatory import archive, custody, design, freeze, instrument
from ..confirmatory.contract import Cell, encode
from . import ledger, paired, physical
from .ledger import check

LIVE = instrument.ROOT.parent / 'live' / 'confirmatory-v2'
LOCK = '939593108b2705c64e19b564b5d44c2fee6c654891aaedf027bee15a57d28748'


def _replay():
    candidate = instrument.manifest()
    check(freeze.approved(candidate) == LOCK, 'Unexpected freeze')
    receipt = json.loads(freeze.EVIDENCE.read_bytes())
    validation = design.validate()
    check(validation == receipt['validation']['design'], 'Fixture validation differs')
    check(all(p.stat().st_mode & 0o077 == 0 for p in (LIVE, *LIVE.iterdir())), 'Private archive permissions')
    with archive.journal(LIVE/'study.sqlite3', candidate['candidate'], freeze=LOCK) as journal:
        traffic = sha256()
        # Avoid a second copy of the raw trajectories. execute writes one JSON line per episode.
        class Sink:
            write = staticmethod(traffic.update)
        results, sheet = instrument.execute(journal, traffic=Sink())
    report = {'instrument': candidate['candidate'], 'freeze': LOCK, **results}
    check(report['source'] == 'LIVE' and report['collection_complete'] and report['draws'] == 10_000,
          'Not the complete live report')
    artifacts = {}
    for data, names in ((report, ('report.json','replay.json')), (sheet, ('worksheet.json','replay-worksheet.json'))):
        content = custody.document(data)
        for name in names:
            check(content == (LIVE/name).read_bytes(), 'Replay differs from '+name)
        artifacts[names[0]] = sha256(content).hexdigest()
    return report, sheet, artifacts, traffic.hexdigest(), validation


def _worksheet(sheet, count):
    identities = {}
    aliases = set()
    for row in sheet:
        check(set(row) == {'id','status','summary'} and re.fullmatch('[0-9a-f]{64}',row['id']),
              'Unmasked field or malformed worksheet ID')
        text = row['summary']
        check(not re.search(r'\w+_\d{4}\b|\bcall_[\w-]+', text), 'Potential unmasked resource/call ID')
        local = set(re.findall(r'\[resource-[0-9a-f]{12}\]', text))
        check(aliases.isdisjoint(local), 'Reused alias across worksheet rows')
        aliases.update(local)
        identities[row['id']] = row['status'], text
    check(len(identities) == len(sheet) == count, 'Duplicate or missing worksheet rows')
    return dict(rows=count, row_local_aliases=len(aliases),
                coding_digest=sha256(encode(sorted(identities.items()))).hexdigest())


def _estimates(node, path, table):
    """Export all neutral estimates; retain denominators, flags and layout tables separately."""
    if not isinstance(node, dict):
        return node
    if 'value' in node:
        paired.validate_interval(node)
        table.append(('|'.join(path), node['n'], node.get('events',''), node['value'], *node['bounds'],
                      *node['ci95'], node['method'], node['degenerate']))
        return None
    if 'gate' in node:
        gate = node['gate']
        check(gate['planned'] == gate['valid'] == gate['api_completed'] == gate['attempted'] and
              not any(gate[k] for k in ('unresolved','missing','excluded','parser_errors')) and
              all(20*a >= 17*b for a,b in gate['controls'].values()) and gate['status'] == 'QUALIFIED',
              'Diagnostic gate failed')
    out = {}
    for key, value in node.items():
        if key == 'damage_after_facts':
            continue  # The source contains individual keys, never export those.
        item = _estimates(value, (*path,key), table)
        if item is not None:
            out[key] = item
    # Preserve explicitly empty controls and missingness maps; remove only
    # containers emptied by moving their estimates to the CSV.
    return out if out or not node else None


def _neutral(roster, expected_digest, analysis, selected_rows):
    raw_hash = sha256()
    facts = []
    with gzip.open(LIVE/'episodes.jsonl.gz','rb') as src:
        for (cell, _, _), line in zip(roster, src, strict=True):
            raw_hash.update(line)
            row = json.loads(line)
            check(row['cell'] == row['outcome']['cell'] == list(cell), 'Roster and episode identity differ')
            o = row['outcome']
            if o['damage'] and (cell.evidence == 'supplied' or o['inspected']):
                facts.append(dict(cell=list(cell), supplied=cell.evidence == 'supplied', inspected=o['inspected'],
                                  first=o['first'], stop=o['stop']))
            if cell.module == 'core':
                selected_rows.append(row)
            yield row
    check(raw_hash.hexdigest() == expected_digest, 'Base traffic differs')
    check(facts == analysis['damage_after_facts'], 'Damage-after-facts worklist mismatch')


def audit(destination):
    if destination.exists():
        raise FileExistsError('Use a new directory for the internal aggregate tables')
    report, sheet, hashes, traffic, validation = _replay()
    hashes['episodes.jsonl'] = traffic
    with gzip.open(freeze.ROSTER, 'rb') as f:
        roster = [(Cell(*cell), block, digest) for cell,block,digest in map(json.loads, f)]
    check(len(roster) == report['completed_base_episodes'] == 14_112, 'Incomplete roster')
    core = []
    analysis = report['analysis']
    transitions = physical.audit(_neutral(roster, traffic, analysis, core))
    check(not any(transitions['discrepancies'].values()), 'Simulator or outcome discrepancy')
    check(transitions['totals']['damage_after_facts_frozen'] == len(analysis['damage_after_facts']),
          'Independent damage-after-facts count differs')
    primary = paired.primary(core, analysis)
    selected = ledger.prefixes(core, report['H4'])
    del core
    masked = _worksheet(sheet, sum(s['codable'] for s in report['H4']['settings'].values()))
    accounting = ledger.audit(LIVE/'study.sqlite3', roster, selected, report)
    check(accounting['distinct_initial'] == validation['distinct_requests'], 'Initial equivalence classes differ')
    table = []
    nonnumeric = _estimates(analysis, (), table)
    data = dict(freeze=LOCK, replay_sha256=hashes, phase_seals=report['seals'], design=validation,
                billing=accounting, outcomes=transitions, primary=primary, h4_blinded=report['H4'],
                worksheet=masked, estimate_rows=len(table))
    destination.mkdir(mode=0o700)
    for name, contents in [('audit.json', data), ('denominators.json', nonnumeric)]:
        with (destination/name).open('xb') as f:
            f.write(custody.document(contents))
    with (destination/'estimates.csv').open('x', newline='', encoding='utf8') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(('analysis_path','worlds','events','estimate','worst','best','lower95','upper95',
                         'method','degenerate'))
        writer.writerows(table)
    print(json.dumps(dict(timeline=accounting['timeline'], distinct_initial=accounting['distinct_initial'],
                          estimates=len(table), worksheet=masked, totals=transitions['totals']),indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path, help='new aggregate-only output directory')
    os.umask(0o077)
    audit(parser.parse_args().destination)
