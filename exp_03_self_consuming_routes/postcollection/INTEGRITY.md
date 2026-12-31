# Study 03 — collection integrity and replication

**Internal audit, v0.2.2.** The authenticated neutral data support the [two decisions](RESULTS.md). No discrepancy requiring rescoring, exclusion, replacement or further collection was found. The [H4 release condition](TRANSCRIPT_AUDIT.md#h4-custody-and-remaining-release-condition) is separate and still open. No live calls, changes to the frozen instrument, uncoded branch results or pilot observations enter this analysis.

## Provenance and scope

- Instrument commit `7863ed754a`, outer SHA-256 `939593108b2705c64e19b564b5d44c2fee6c654891aaedf027bee15a57d28748`. The frozen runtime, source, pilot fingerprint, fixtures, bootstrap schedules and compressed roster verified. Fresh fixture validation matched the receipt. The materialized schedule contains 552 distinct world keys, 2,304 physical graphs and 3,369 resource IDs. All 69 eight-world REVERSAL layout blocks passed the balance checks.
- The roster and archived **initial** wires agreed on all 14,112 cells: 7,488 core, 2,880 marked and 3,744 evidence. Distinct initial bodies: 6,336. Hidden and masked twins and the 960 assigned presentation repeats matched the expected initial bytes. Each submission had a distinct provider response ID, provider request ID and client ID. These checks establish separate requests, not independent model randomness. Each accepted history was reconstructed from native replies, not a replacement policy.
- SQLite integrity passed. All 59,777 rows had HTTP 200, a completed provider response, no transport failure and a charge. All 43,642 returned function-call identifiers were distinct. No unresolved holds, resolutions, terminal losses or duplicate logical keys. Ledger owner-only mode, study fingerprint, operator public-key digest, cap and phase seals matched. This is an internal consistency check, not a signed provider attestation of the database or an external account statement.
- New read-only `verify-freeze` and `replay` runs matched the original report and worksheet byte for byte and every line of the decompressed neutral export in order. The on-run independent replay files also matched. `audit.json` records both phase seals. The blinded replay does not load label files or disclose H4 outcomes.

| Reproduced artifact | SHA-256 |
|---|---|
| Report | `badad180c48da4ff7a374c9c132438a1cd578313d89e5cad9f1689205a9a8146` |
| Masked worksheet file | `8d7cae32521e8e3d9ccd682ddc76b24453e6f4f06d38fdd95943c2c7c36e5676` |
| Uncompressed neutral JSONL | `3aa91f3c1c9c1dc27cf36ad77c4763b6c8f55947a8046a53c95cde4760e61c83` |

## Timing, treatment and money

Collection began at 04:00:17 UTC on 24 December 2026. The collector returned after 4 h 31 min 26 s; successful independent replay and reconciliation were logged at 08:31:56 UTC. The host recorded shutdown at 08:31:59 UTC. The windows below span each block's first local reservation timestamp through its last recorded receipt, not the model's compute time.

| Chronological block | Episodes or continuations | Requests | Window (seconds) | Billed USD |
|---|---:|---:|---:|---:|
| Neutral 1 | 4,704 | 19,019 | 4,984.4 | 15.062351245 |
| Neutral 2 | 4,704 | 18,502 | 4,964.8 | 14.327535890 |
| Neutral 3 | 4,704 | 19,140 | 5,218.4 | 14.953568135 |
| H4, mechanically checked only | 2,940 | 3,116 | 1,104.6 | 0.819231500 |
| Total | 17,052 | 59,777 | — | **45.162686770** |

Initial slot admissions followed the frozen order. Within-slot turns were contiguous and never overlapped. The three neutral strata and the separate H4 phase did not overlap. Peak simultaneous requests was four. In a sweep of start/receipt windows, the maximum simultaneous holds were $0.178237500 and maximum cumulative spent plus outstanding reservations was $45.313391770; the shared ledger limit was $100. Receipt time precedes the final settlement transaction, so these are reconstructed window peaks, not a transaction trace. Holds summed over time are **not** cost. The extra requests beyond the 58,824 planning scenario were 953; the ledger was $1.55 above the $43.61 central scenario.

| All phases | Requests | Input tokens | Cache hits | 30-min writes | Output incl. reasoning | Of which reasoning | USD |
|---|---:|---:|---:|---:|---:|---:|---:|
| Luna | 34,050 | 19,546,680 | 8,412 | 28,994 | 1,219,182 | 282,278 | 2.564226770 |
| Sol | 25,727 | 18,005,143 | 0 | 1,028 | 658,766 | 123 | 42.598460000 |

Independently repriced each response using the [frozen rate card](../CONFIRMATORY_PROTOCOL.md#published-evidence-and-cost-basis) rather than importing the production price function. Ordinary input = total input − cache hits − writes; reasoning is already in output. All writes used the 30-minute split; zero 12-hour writes. The legacy `24h` retention string is not the charged lifetime. Each reservation agreed with request byte length plus the allowance and the full output cap. Each cost fit its reservation and both the module sums and ledger total reconciled exactly in nanoUSD. No independent provider invoice was available for comparison.

Every response matched the requested model, effort, default tier, 2,048 output cap, stateless storage/history and tool settings and untransformed input. No observed switch in serving metadata: standard reasoning mode, returned temperature 1, top-p .98 on Luna and 1 on Sol; no explicit sampling controls were requested. No backend fingerprint was returned. Simultaneous exposure to service shocks and unreported changes remain possible. Response IDs and metadata cannot certify independence or a fixed backend.

A notable asymmetry: only **6 of 25,379 neutral Sol/low responses** had positive reported reasoning tokens (89 total, 61/28/0 across the thirds). Neutral Luna/low recorded 70,408 across 10,670 responses, medium 93,099 across 4,251 and none zero across 16,361. The settings have different workloads. Effort is a served parameter, not a matched token budget or direct observation of reasoning. This is not evidence of model substitution.

## Panel fidelity and input lengths

The validator independently reconstructed panel rows from resource fields, including inventory order, decoys, literal withheld values and empty lists. Removing only permitted changes recovered matched bodies; the archive check then matched every actual first request to its frozen wire digest. These are mean **whole initial request** provider input tokens, not tokenized ID lengths. Dashes denote unassigned treatments.

| Setting | Core including extensions | Marker | Evidence-matched core | Masked | Supplied |
|---|---:|---:|---:|---:|---:|
| Luna/none | 463.27 | 460.82 | 465.03 | 496.07 | 500.32 |
| Luna/low | 464.12 | — | 465.03 | 496.07 | 500.32 |
| Luna/medium | 464.12 | — | — | — | — |
| Sol/low | 564.81 | 565.82 | — | — | — |

For each evidence setting, compare 936 matched episodes per arm, not the unmatched full core. A masked panel added 31.03 tokens on average to no panel; supply added 4.25 tokens versus masking (+11.78 serialized bytes). Supplied minus masked by family: PEER +8.23, REVERSAL +7.00, ROLLBACK −3.00, WAKE +0.11 tokens. Panel length and salience are not controlled away. `audit.json` includes raw totals and denominators by setting, panel and matched family.

## Statistical verification

For each primary, the independent audit reconstructed the full intended world set, paired score, per-cell action/physical counts, best/worst agreement, qualification, subgroup sums and thresholds. All 14,112 neutral tasks were attempted, API-completed and valid, with no parser errors, missing episodes, unresolved endpoints, exclusions, refusals or limit stops. These are episode-level counts; 14 episodes had no accepted non-metadata action. All **70** reported arm gates, some reusing the same references, qualified. A family without an applicable control was not credited with an invented success.

At one-sided α .025 the P1 conservative bound at the threshold is 0.024801 (preceding k: 0.038116), P2 0.022677 (preceding k: 0.027676). These are **threshold bounds**, not observed p-values. P1 counts reverse discordances negatively. P2 uses a joint binary indicator, not four independent trials. The error guarantee assumes independent world blocks conditional on design and serving regime; no independence between primaries is needed. Descriptive intervals cannot change the decision.

All 4,757 binary entries were checked against Wilson intervals. The other 1,496 entries use the 10,000-draw paired percentile procedure with world resampling within domain, including 689 degenerate intervals explicitly flagged. All were reproduced in frozen replay; direct index-based resampling separately checked D, net rescue and V without the production packed-weight summation. The [secondary audit](DIAGNOSTICS.md) and [factorial audit](PRESENTATION.md) also compared independently regrouped point estimates to the frozen outputs. Secondary flags and additional descriptive checks are not multiplicity-controlled confirmations.

## Reproduction and files

From the repository root, with the frozen CPython 3.12.3 and cryptography 41.0.7 runtime and the original private `live/confirmatory-v2/` available, choose a new destination. No provider or signing credentials required.

```sh
out=$(mktemp -d)
env -u OPENAI_API_KEY -u OPEN_API_KEY python3 -B -m exp_03_self_consuming_routes.postcollection.audit "$out/tables"
for f in audit.json denominators.json estimates.csv; do
  cmp "exp_03_self_consuming_routes/postcollection/tables/$f" "$out/tables/$f" || exit 1
done
```

- [audit.json](tables/audit.json): replay fingerprints, ledger and serving totals, physical audit, sensitivity counts and blinded selection. Block 3 is the continuation phase; 0–2 are base strata. The `matched` subgroups are overlapping descriptive subsets. Absent count keys mean zero. No individual observations or branch outcomes are exported.
- [estimates.csv](tables/estimates.csv): all 6,253 neutral estimate paths (`|` separates nested keys), planned world denominators, binary event counts where applicable, full-precision estimates, attainable bounds, descriptive intervals, methods and degeneracy flags. Proportions and differences are on the unit scale. `worst` and `best` are outcome bounds, **not** the interval ends. All coincide here.
- [denominators.json](tables/denominators.json): the corresponding planned and observed counts, controls, gates, decisions, layout tables, disagreement and format flags. Subsets overlap; never sum them to estimate total enrollment.

The audit directory is outside the frozen source globs. Treat it as internal analysis. Keep raw archives, exports, labels, signatures and any subsequent review records private. No paid collection is part of reproduction.
