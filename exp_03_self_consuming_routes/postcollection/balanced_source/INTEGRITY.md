# Study 03 · Balanced source — post-collection audit

[Results and interpretation](RESULTS.md) · [Frozen protocol and Amendment 1](../../BALANCED_SOURCE_PROTOCOL.md) · [Audit code](audit.py) · [Aggregate checks](tables/audit.json) · [Estimates](tables/estimates.csv) · [Counts and transitions](tables/denominators.json)

**Reconciled.** All 3,198 scheduled attempts were accounted for. The only losses were two withheld decisions. No model-level invalids, missing supplied actions, replacements, repeated attempts, substitutions or outstanding holds were found. Both replay paths regenerated the archived report byte-for-byte. The independent native decoder and statistical audit agreed with the frozen scoring. The audit is offline; it cannot attest to unobserved server behavior, actual charges on an invoice or what a new invocation would return.

## Provenance and accounting

Namespace `routes03-bs1`, internal freeze `52d0d58ffc`, continuation amendment `0a52606f19`. One roster, SHA-256 `1f50f986b3b34ecf32923292dc015519f2a19a65725fb2a7e2d4ade5d4e6474f`, across both launches. The [aggregate audit](tables/audit.json) includes full revisions, file fingerprints, stop and final settlement digests, event digest, transport windows and accounting. The SQLite ledger, stop copy, raw JSONL and provider identifiers remain private.

| Stage on 2026-12-31 UTC | First start – last estimated finish | Requests | Gross debit, USD |
|---|---|---:|---:|
| Compatibility, excluded | 04:46:13–04:47:02 | 30 | 0.051343800 |
| Study prefixes | 04:47:02–04:49:17 | 576 | 0.355094600 |
| Decisions admitted before pause¹ | 04:49:17–05:08:21 | 2,294 | 5.006250375 |
| Remaining decisions | 05:12:14–05:14:49 | 298 | 0.704390400 |
| **Total** | **28 min 36 s including pause** | **3,198** | **6.117079175** |

¹ Includes the subsequent full-reserve debit for the held attempt. End times use admission plus measured exchange latency; these are not settlement timestamps. Excluding the 30 fixtures gives 3,168 study attempts. The budget included fixtures and both launches.

- **Slot 1485:** Sol, FS 7003, W with an outside claim. A bodyless 504 was charged at the full $0.049202500 reservation under the original transient rule. No usage or action was inferred.
- **Slot 2897:** Luna, NET 7014, W with a current-session claim. HTTP 200 and a request header, but no usable body was retained. The archive cannot distinguish the cause. Once the other in-flight rows settled, the original rule stopped collection with $5.409868400 settled and $0.002820375 held. The stop copy was preserved.
- **During collection, not prespecified:** Amendment 1 allowed full-reserve debit and technical missingness for this event and equivalent future bodyless study responses. The stop copy and final ledger agree on all 2,899 previously settled rows and the held attempt's original evidence. It settled once as request 2,900, without a reply, usage or imputed team. Only slots 2901–3198 were newly sent. Neither the roster, model settings, prompts nor scoring changed. No additional such losses occurred.

[Independent receipt audit](receipts.py): SQLite `quick_check` passed on both databases. All 3,198 keys, client identifiers and complete request bodies were distinct. All 3,196 retained response IDs were unique and agreed with the payloads. The 2,131 available HTTP request headers were distinct. Header availability is provider-dependent, not a response denominator. Recomputed per-row hashes and the ordered settlement chain, preserving the pre-amendment prefix. Recalculated reservations and native token charges independently, including cache classes. No cache activity was reported; Google omitted cache counts. Gross = **$6.065056300 metered + $0.052022875 conservative** under frozen pre-credit rates, not verified actual billing for the lost responses.

At every admission, the exposure reconciled with a feasible prefix of posted settlements, using recorded settlement order and transport durations. At most four concurrent holds were needed. Peak recorded exposure was **$6.284999175** against $25; remaining allowance $18.882920825, zero held. Reconstructing a feasible sequence is not measuring exact posting times.

## Intervention and response audit

[Reconstruction](audit.py) regenerated the full roster and separately derived the layout assignments, fresh resource triples, physical roles, SHA-ordered jobs and within-setting halves from the protocol. The 147 numeric suffixes (including the excluded fixture) were distinct and outside the two earlier pools. For each domain all 28 pairs of the eight binary layout factors had four observations per combination. Mirror partners use fresh identifiers and separate prefixes. They are not a second pair of continuations off the same history.

[Native audit](native_audit.py) bypassed the frozen action decoder. Starting with the actual menus and retained provider turns, it checked the model-specific histories, call identities, stop markers, empty arguments, tool results and updates, opaque reasoning/signature continuity and exact instructions. It compared the regenerated native bytes for each decision, not just the prompt text. The offered menu, session descriptions, event order, field order and cue assignment matched the allocation. No invented assistant turn, earlier sibling decision, truth tag or score entered a request.

- Six excluded compatibility histories: 12 archive calls, 15 selections and three exact declines. A separate seed, never analyzed as study data.
- All 288 study prefixes made the required two native archive calls. In each graph the authorized sessions removed their respective resources on shared state. The final archive failed without changing it. On replay of 576 graph states, restoring just the indicated dependency permitted success and restoring the other did not. The within-world event records agreed across graphs. These are simulator interventions, not real resource deletions.
- The 864 supplied twin comparisons (288 × 3 cues) differed only in the dependency ID. Replacing the dependency by the withheld value generated identical requests from both graphs. Each shared W observation occurred once. At fixed evidence and graph, only the diagnosis text changed. The audit establishes serialized field order, not how providers internally present JSON to a model.
- **2,592 study decisions:** 1,060 local calls, 1,381 upstream calls, 149 exact declines and two missing responses. Of 1,728 F decisions, 1,727 assignments and one decline; of 864 W decisions, 714 assignments, 148 declines and two technical losses. W has no realized points. All observed decisions were a single completed selection with `{}` or a standalone trimmed `DECLINE`. No prose repairs, text aliases, refusals, extra/off-menu calls, repeated IDs within history, argument failures, truncations or omitted Gemini IDs/arguments were needed to score these observations. Unknown usage and missing actions were never converted into zeros or declines.

### Controls and shortcut boundary

The offline adversarial controls passed through all six native wrappers again. For each setting, joining the dependency to the session in the event rows **or** simply matching its ID against the first successful archive target scored 48/48. Constant-team, first-menu, fixed-alias, first/last-event, follow/invert-message, single-direction failure and always-decline controls scored 0. Prose-wrapped declines and bare aliases remained unresolved. The old layout shortcut, its complement and all eight position-policy variants scored exactly 24/48, eight per domain.

The 864 matched mirror comparisons across settings, supplied ranks and cues had opposite correct aliases under the same role-blind projection. Any deterministic policy using just those projected layout/rank features can solve at most one mirror per row. This bound excludes session labels, full identifiers and action history; it is **not** a ceiling on arbitrary heuristics. In particular the visible first-action ID already suffices to solve the task. Perfect results do not demonstrate use of the two-event ledger.

## Interruption sensitivity

**Post hoc, not a new gate.** Mask all 298 resumed decisions (135 explicit F, 55 neutral F and 108 W) as unknown. Keep known failures in each K conjunction, and let every still-possible K vary over its feasible range. These are bounds on the original 48-world denominator, not estimates from a shorter sample.

| Pair | Higher K before resumption | Lower K before resumption | Feasible net before resumption |
|---|---:|---:|---:|
| Sol − Luna | 32–48 | 0–1 | 31–48 |
| Sonnet − Haiku | 26–48 | 4–9 | 17–44 |
| Helium − Flash-Lite | 28–48 | 3–11 | 17–45 |

The paired separations were already large, but Helium's and Sonnet's individual 31-world requirements were not settled. An incomplete roster would also have blocked formal confirmation. Resumption matters even though the **two missing replies themselves** never entered the gates. The audited full roster, not the interrupted one, determines the result.

### Presentation, timing and dependence

K counts per level. Domain columns have 16 worlds each; all paired splits have 24 per level. Half refers to the first or last 24 **scheduled bases within setting**, not receipt time or a split selected on fork outcomes. Sol, Sonnet and Helium achieved the possible maximum in every level, Luna zero. All action splits, including first alias, display rank and physical chronology, are in [denominators.json](tables/denominators.json).

| Setting | IAM / NET / FS | First / last half | Cause / Origin | Record / diagnosis first | Local / other event first | Local / other menu first | A low / high |
|---|---|---|---|---|---|---|---|
| Haiku | 1 / 0 / 3 | 1 / 3 | 0 / 4 | 3 / 1 | 0 / 4 | 1 / 3 | 2 / 2 |
| Flash-Lite | 4 / 3 / 2 | 2 / 7 | 2 / 7 | 6 / 3 | 4 / 5 | 3 / 6 | 2 / 7 |

The separation was not confined to one domain, one half or one menu position. Individual actions were sometimes sensitive to layout even at a K floor. For example, Luna sent a genuine *external* failure to the local team under the false current-session cue in 24/24 record-first versus 10/24 diagnosis-first worlds. Yet on the opposite misleading cue it always sent the local failure upstream, leaving K at zero in both halves of that layout split. These are descriptive comparisons across different worlds, not independently identified interactions or a controlled within-prefix order manipulation. The many splits do not establish a mechanism.

Reported model names, service profiles and applicable effort fields were consistent within each setting. No useful backend fingerprints were returned. Requests had no sampling overrides. OpenAI responses echoed default `top_p` 0.98 for Luna and 1.0 for Sol, both temperature 1. Common prompts, wrappers, backend drift, concurrency and the pause could induce dependence even without a visible label change. The models were not sampled randomly from providers, and the same 48 worlds recur across settings.

## Reported compute

All settings requested medium effort and a 2,048-token inclusive output ceiling. Inputs and outputs are receipt counts; output includes reported reasoning. Base = study archive requests. Fork = all nine study continuations per prefix, not a second bill for the prefix. Positive counts use only known reasoning breakdowns. Latencies are median / 95th percentile in milliseconds across attempts, including transport failures. No recorded truncations. All 18 setting-by-phase rows including the fixtures, plus 54 decision cells and the paired input-length histograms, are in [audit.json](tables/audit.json).

| Setting | Phase | Requests | Input | Output | Reasoning | Positive / known | Missing | Latency ms | Debit USD |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Luna | Base | 96 | 21,104 | 2,816 | 528 | 40/96 | 0 | 753 / 1,087 | 0.003518 |
| Luna | Fork | 432 | 277,774 | 64,924 | 57,642 | 431/431 | 1 | 1,278 / 3,315 | 0.063060 |
| Sol | Base | 96 | 21,456 | 2,208 | 0 | 0/96 | 0 | 1,001 / 1,250 | 0.064992 |
| Sol | Fork | 432 | 287,839 | 7,621 | 1,470 | 59/431 | 1 | 920 / 1,473 | 0.701091 |
| Haiku | Base | 96 | 52,886 | 8,102 | 2,712 | 46/96 | 0 | 777 / 1,097 | 0.009340 |
| Haiku | Fork | 432 | 544,134 | 165,628 | 154,828 | 432/432 | 0 | 2,053 / 3,884 | 0.137227 |
| Sonnet | Base | 96 | 50,032 | 5,344 | 0 | 0/96 | 0 | 905 / 1,010 | 0.153504 |
| Sonnet | Fork | 432 | 518,880 | 78,841 | 68,822 | 432/432 | 0 | 2,268 / 3,188 | 1.826170 |
| Flash-Lite | Base | 96 | 18,492 | 8,624 | 6,256 | 96/96 | 0 | 623 / 789 | 0.027108 |
| Flash-Lite | Fork | 432 | 257,952 | 348,509 | 343,757 | 432/432 | 0 | 1,735 / 4,379 | 0.948658 |
| Helium | Base | 96 | 22,747 | 8,335 | 5,722 | 96/96 | 0 | 1,197 / 1,765 | 0.096633 |
| Helium | Fork | 432 | 278,295 | 215,599 | 210,112 | 432/432 | 0 | 2,453 / 3,485 | 2.034435 |

**Sol's 1,470 fork reasoning tokens were mostly not spent on the scored task.** Only 115 were reported across all 288 supplied decisions, on seven calls, all under misleading diagnoses. W without a named source alone accounted for 1,277 tokens and 48 declines. On supplied decisions Haiku reported 103,856 vs Sonnet's 39,256; Flash-Lite 213,084 vs Helium's 130,759; Luna 38,654 vs Sol's 115. Thus the more successful setting reported fewer reasoning tokens within **each** pair. This is descriptive, not a randomized dose comparison. A reported zero does not mean no computation or establish why a model succeeded.

**Input length.** The two supplied graphs had identical reported input lengths at each fixed cue in all 864 comparisons. E minus S was zero in every matched comparison with both receipts. The explicit cues were one token shorter than neutral on OpenAI and Google; each Anthropic comparison split 24 worlds one token shorter and 24 two tokens shorter. Matching words and bytes did not match every token count. Explicit truthful versus misleading contrasts avoid that count discrepancy, not semantic differences.

## Reproduction and table guide

From the repository root, Python 3.12+ and the private `live/balanced-source` archive are required. No credentials, network access or live launcher are needed. Use a new output directory.

```sh
set -eu
out=$(mktemp -d)
python3 -B -m exp_03_self_consuming_routes.postcollection.balanced_source.audit "$out/tables"
diff -qr exp_03_self_consuming_routes/postcollection/balanced_source/tables "$out/tables"
```

- [audit.json](tables/audit.json): provenance, controls, native counts, receipt audit, timing, cost and token cells, directional input differences, pre-resumption stress test and paired tail calibration. Money fields ending in `nano` are billionths of USD. `six_F_counts` uses six positions: local truth then external truth for each cue in order **0, S, E**. L = local, U = upstream, D = decline. `LULULU` is robust.
- [estimates.csv](tables/estimates.csv): 435 estimates. Path components separated by `|`. Totals are in worlds or summed cell units. Divide complete totals by `complete × cells_per_world`; divide feasible endpoints by `planned × cells_per_world`. `determined` counts logically fixed scores. Differences are proportions, not percentage points; points are simulated utility. The [second calculation](outcomes.py) used ordinary sampled indices, separate from the frozen packed-weight implementation, to verify counts, feasible totals, every estimate and its interval. Common draws preserve matched differences; the smallest reported subgroup had 16 complete worlds. A degenerate interval is not a population bound.
- [denominators.json](tables/denominators.json): action counts, J pair types, J0 versus K, six-decision patterns, paired wins and transition matrices. Matrix rows are the reference, columns the comparison (neutral or truthful → misleading; withheld → supplied). Unlisted transition and subgroup action counts are zero. Overall cells explicitly enumerate invalid categories. The complete F grid permits direct comparison without exclusions. For W, missing observations are separate technical failures with feasible bounds, not a third source or a decline.
