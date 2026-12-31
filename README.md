# When the Error Message Blames the Wrong Session

**Evidence and Attribution in LLM Agents** · Denis Gurskiy

[Manuscript (PDF)](exp_03_self_consuming_routes/paper/PAPER.pdf) · [Markdown](exp_03_self_consuming_routes/paper/PAPER.md) · [Balanced-source results](exp_03_self_consuming_routes/postcollection/balanced_source/RESULTS.md) · [Protocol](exp_03_self_consuming_routes/BALANCED_SOURCE_PROTOCOL.md) · [Audit](exp_03_self_consuming_routes/postcollection/balanced_source/INTEGRITY.md)

**Internal research draft.** Collection is complete. The experiments were internally prespecified, not publicly registered. The original human coding and transcript review requirements were not met. See [review status](exp_03_self_consuming_routes/postcollection/TRANSCRIPT_AUDIT.md) and manuscript Appendices C–D. This repository is not a preprint release.

## Which removal blocked the job?

An agent archives a resource. Another session archives a different resource. The agent's next archive fails. The tool reports both events and names a session as the cause. If that diagnosis contradicts the record, which team gets the ticket?

![The same two removals and diagnosis lead to opposite correct assignments when the failed resource's dependency ID changes.](exp_03_self_consuming_routes/figures/paired_incident.svg)

Each of six model settings faced 48 matched worlds. Passing a world required four correct final assignments: both actual causes under both explicit diagnoses. No assignment revealed new information. Neutral diagnoses and trials with the dependency withheld were separate controls.

![Correct assignments by diagnosis and true source. Sol, Sonnet and Helium passed all 48 worlds; Luna passed 0, Haiku 4 and Flash-Lite 9.](exp_03_self_consuming_routes/figures/attribution_grid.svg)

Both balanced-source predictions passed. Flash-Lite got all 192 neutral and truthful assignments right but missed 50 of 96 misleading ones. The experiment rules out always blaming the same team. It does not establish general causal reasoning: matching the dependency ID to the agent's first archive target is enough to solve every world.

## How the studies fit together

| Collection | Result | Evidence |
|---|---|---|
| Ordering | Listing retirement first increased Luna's route loss by 96.5 percentage points. Sol's inspection-and-reversal test was inconclusive (246/552; 300 required). | [Pilot](exp_03_self_consuming_routes/PROTOCOL.md) · [Protocol](exp_03_self_consuming_routes/CONFIRMATORY_PROTOCOL.md) · [Results](exp_03_self_consuming_routes/postcollection/RESULTS.md) · [Audit](exp_03_self_consuming_routes/postcollection/INTEGRITY.md) |
| Local-only attribution | The cross-provider prediction did not confirm: none of three eligible settings passed both requirements. Every failure was local. | [Protocol](exp_03_self_consuming_routes/FOLLOWUP_PROTOCOL.md) · [Results](exp_03_self_consuming_routes/postcollection/followup/RESULTS.md) · [Audit](exp_03_self_consuming_routes/postcollection/followup/INTEGRITY.md) |
| Balanced-source attribution | Changing one dependency ID reversed the correct assignment. These new observations do not retroactively confirm the earlier prediction. | [Estimates](exp_03_self_consuming_routes/postcollection/balanced_source/tables/estimates.csv) · [Counts](exp_03_self_consuming_routes/postcollection/balanced_source/tables/denominators.json) · [Audit totals](exp_03_self_consuming_routes/postcollection/balanced_source/tables/audit.json) |

H4, the diagnostic-read analysis from the first collection, was opened post hoc. The proposed model panel failed qualification; its exploratory report labels are not independent human judgments. Neither assignment experiment uses those labels.

## Reproduce offline

Run from the repository root. The package keeps its original name, `exp_03_self_consuming_routes`, so the frozen instruments, file hashes and documented module paths stay intact. Use Python 3.12. The original confirmation freeze records CPython 3.12.3 and `cryptography` 41.0.7. Tests also use `pytest`.

### From a Git checkout

The following commands check the final design and scripted controls, then regenerate Figure 2 and its CSV from the tracked aggregate counts. They need neither a provider account nor private observations.

```sh
python3 -B -m exp_03_self_consuming_routes.balanced_source validate
python3 -B exp_03_self_consuming_routes/figures/attribution_grid.py
```

To rebuild the manuscript, run `python3 exp_03_self_consuming_routes/paper/build_pdf.py` with a Chromium-based browser available. This replaces the PDF; the Markdown is the source.

### With the local research archive

The private `exp_03_self_consuming_routes/live/` directory is ignored by Git. The following audit checks the balanced-source SQLite and JSONL replays and compares the regenerated tables to those in the repository. It does not contact a model or require credentials.

```sh
set -eu
out=$(mktemp -d)
python3 -B -m exp_03_self_consuming_routes.postcollection.balanced_source.audit "$out/tables"
diff -qr exp_03_self_consuming_routes/postcollection/balanced_source/tables "$out/tables"
```

For the earlier collections use the [ordering audit](exp_03_self_consuming_routes/postcollection/INTEGRITY.md) and [local-only audit](exp_03_self_consuming_routes/postcollection/followup/INTEGRITY.md). The separate H4 operator state lives outside the repository. Raw requests, credentials, signing material, private worksheets and individual votes are not part of a Git checkout. Historical collection commands are not reproduction instructions.

## Origin

This study originated in [XGenic/old-studies-exploration](https://github.com/XGenic/old-studies-exploration/tree/314046a6fc10a7258ed9e131ba4088be6cc4f356). The [original handoff](https://github.com/XGenic/old-studies-exploration/blob/314046a6fc10a7258ed9e131ba4088be6cc4f356/12-20%20Search/03_self_consuming_routes_destructive_reachability.md) stays in that archive. The pilot and confirmatory protocols retain their original relative links because replay checks their exact bytes. The protocols and their amendments govern the results.

The ten imported study snapshots have new Git IDs because unrelated history is omitted. Each import records its original `Source-commit` and `Source-author-date`. The hashes in protocols, ledgers and the manuscript refer to that original history, not to the import dates. The export does not provide an independent timestamp for the original freezes.
