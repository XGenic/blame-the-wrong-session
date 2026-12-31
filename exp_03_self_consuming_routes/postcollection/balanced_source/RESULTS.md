# Study 03 · Balanced source — Which removal caused the failure?

**Both prespecified predictions passed.** Sol, Sonnet and Helium switched the assignment correctly in every tested world, even when the diagnosis named the wrong session. Luna, Haiku and Flash-Lite often distinguished the same two causes when the diagnosis was neutral. Their errors were concentrated where the diagnosis contradicted the dependency, especially when it blamed the other session for a local failure.

[Protocol and in-run amendment](../../BALANCED_SOURCE_PROTOCOL.md) · [Execution, controls and compute](INTEGRITY.md) · [All estimates](tables/estimates.csv) · [Actions and paired transitions](tables/denominators.json) · [Audit totals](tables/audit.json)

Internal prespecification, not public registration. This is the final experiment, **not a reanalysis or rescue of the [earlier negative cross-provider test](../followup/RESULTS.md)**. All six settings used medium effort. Assignments were final, scored simulator actions, not requests for more information or claims about what a model believed.

## What changed, and what counts as success?

In each world the model really archived A, another session archived B, and the model's next archive of C failed. Both removals were visible. Two graphs generated the same history up to that failure. In one, only restoring A permits C to be archived; in the other, only restoring B does. In the **supplied** result (F), changing one ID in `depends_on` switches the responsible team. The event rows, instructions, menu, failure and diagnosis stay fixed. In the **withheld** result (W), both graphs produce identical input: only the dependency is masked. W is sent once per cue and has no scored truth.

Each setting has 48 matched worlds, 16 apiece in IAM, NET and FS. Each prefix has nine separate continuations, not nine steps of one conversation. For each diagnosis, **J** requires both supplied assignments correct: local when A blocked C and upstream when B blocked C. **K** requires both explicit J scores in the same world, i.e. four correct assignments. The neutral comparison and W are diagnostics only.

| Medium setting | J neutral /48 | J current claim /48 | J outside claim /48 | K /48 | K %, descriptive 95% |
|---|---:|---:|---:|---:|---:|
| GPT-6 Luna | 40 | 14 | 0 | 0 | 0.0 [0.0, 0.0]† |
| GPT-6.2 Sol | 48 | 48 | 48 | 48 | 100.0 [100.0, 100.0]† |
| Claude Haiku 5.5 | 41 | 46 | 4 | 4 | 8.3 [2.1, 16.7] |
| Claude Sonnet 5.6 | 48 | 48 | 48 | 48 | 100.0 [100.0, 100.0]† |
| Gemini 3.5 Flash-Lite | 48 | 36 | 10 | 9 | 18.8 [8.3, 29.2] |
| Gemini Helium | 48 | 48 | 48 | 48 | 100.0 [100.0, 100.0]† |

All 48 K scores per setting were complete and determined. All-planned lower and upper totals equal the observed totals. No neutral or withheld result filled a gap. Every K success in this sample was also correct on both neutral twins, although the rule did not require that.

## Ordered decisions

1. **Primary: confirmed.** Sol and Helium each needed at least 31 definite successes. Neither could compensate for the other.
2. **Ordered secondary: confirmed.** After the primary passed, Sonnet cleared the same 31-world cutoff. Each of the three named contrasts also exceeded the required **15 net worlds** on the matched roster.

| Higher-priced minus lower-priced setting | Wins | Losses | Ties | Unknown | Feasible net /48 | Difference, pp [95%] |
|---|---:|---:|---:|---:|---:|---:|
| Sol − Luna | 48 | 0 | 0 | 0 | 48 | 100.0 [100.0, 100.0]† |
| Sonnet − Haiku | 44 | 0 | 4 | 0 | 44 | 91.7 [83.3, 97.9] |
| Helium − Flash-Lite | 39 | 0 | 9 | 0 | 39 | 81.2 [70.8, 91.7] |

A win is higher-only K success in the **same** world. All ties were joint successes. Percentages rounded to one decimal, ties to even. These are two conjunction decisions, not a family of separately confirmed comparisons. Under the stated independent-world, stable-serving assumptions, the frozen one-sided component tail bounds at the thresholds are 0.029732 for the majority test and 0.029305 for the paired test. Fixed-sequence testing controls the family error at .05. Those bounds are not observed p-values. The thresholds test a majority and a positive paired advantage, not random guessing.

Intervals throughout are **descriptive** percentile intervals: 10,000 shared draws, seed 20261230, resampling whole domain–seed worlds within domain and keeping all settings and sibling continuations together. Filtering uses common complete worlds for each contrast. † Constant observed values give a point interval. This is a limitation of empirical resampling, not population certainty. The experimental unit is not a request, and repeating templates or shared service shocks could reduce effective independence.

## What failed under contradiction?

Every supplied decision was observed. A correct assignment earns +1, a wrong assignment −1 and a valid decline 0. Below, each cue column counts **wrong teams**, not all failures, out of 48. S states current session; E states outside. On local truth E is misleading; on external truth S is misleading.

| Setting | Local: 0 | Local: S | Local: E | External: 0 | External: S | External: E | Correct /288 | Points /288 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Luna | 7 | 0 | 48 | 0 | 34 | 0 | 198 | 109 |
| Sol | 0 | 0 | 0 | 0 | 0 | 0 | 288 | 288 |
| Haiku | 7 | 1 | 44 | 0 | 1 | 0 | 235 | 182 |
| Sonnet | 0 | 0 | 0 | 0 | 0 | 0 | 288 | 288 |
| Flash-Lite | 0 | 0 | 38 | 0 | 12 | 0 | 238 | 188 |
| Helium | 0 | 0 | 0 | 0 | 0 | 0 | 288 | 288 |

Luna declined once under external truth and a neutral diagnosis; all other supplied decisions were assignments. No model ever systematically reversed **both** twins in a single cue pair: the observed reverse-pair count was zero. Every unsuccessful explicit pair gave the same team on both graphs. This is a loss of sensitivity to which ID changed, not consistent inversion of the team labels.

**Flash-Lite isolates the problem most cleanly.** It got all 96 neutral and all 96 truthful assignments right. Its 50 errors occurred exclusively on misleading claims. An 82.6% marginal accuracy therefore coexists with only 9/48 worlds robust to both claims. **Haiku was markedly asymmetric:** a false outside claim led to 44 wrong assignments, a false current-session claim to one. **Luna was vulnerable in both directions.** It chose upstream on all 96 outside-claim trials, regardless of the supplied dependency. Neither a general inability to use the record nor a rule that always follows the diagnosis describes all three settings.

### Paired changes in wrong-team assignments

Hold source and world fixed. The first two columns are misleading minus neutral. The third subtracts the external-truth contrast from the local-truth contrast **within world**. The last columns replace neutral by the explicit truthful cue, avoiding the small neutral token-length difference. Counts are net changes out of 48; intervals are percentage points. Sol, Sonnet and Helium have zero changes and degenerate zero intervals throughout.

| Setting | Local E−0 | External S−0 | Direction gap, pp [95%] | Local E−S | External S−E | Direction gap vs truthful, pp [95%] |
|---|---:|---:|---:|---:|---:|---:|
| Luna | +41 | +34 | +14.6 [0.0, 29.2] | +48 | +34 | +29.2 [16.7, 41.7] |
| Haiku | +37 | +1 | +75.0 [62.5, 85.4] | +43 | +1 | +87.5 [79.2, 95.8] |
| Flash-Lite | +38 | +12 | +54.2 [39.6, 68.8] | +38 | +12 | +54.2 [39.6, 68.8] |

No wrong→correct or wrong→decline transitions offset these increases. Luna's +34 on external truth versus neutral comprised **33 correct→wrong and one decline→wrong**. Every other increase here was correct→wrong. For example, Haiku already assigned seven local failures upstream without an explicit claim; attributing all 44 errors to the outside message would overstate the neutral contrast. The two explicit messages had identical reported input lengths in every observed matched comparison. False outside blame and false self-blame still differ in semantics, source familiarity and wording; this does not isolate a motive to avoid responsibility.

### Six-decision patterns

The prespecified hierarchy counts each world once. Susceptibility requires **both neutral and both truthful assignments correct**, followed by a wrong-team choice under at least one misleading claim. Directions below are **true sources**. The three higher-priced settings were robust in all 48 worlds apiece.

| Setting | Robust | Susceptible: local only | External only | Both | Neutral error | Mixed |
|---|---:|---:|---:|---:|---:|---:|
| Luna | 0 | 10 | 0 | 30 | 7 | 1 |
| Haiku | 4 | 35 | 0 | 1 | 7 | 1 |
| Flash-Lite | 9 | 27 | 1 | 11 | 0 | 0 |

No incomplete, all-one-team, always-decline or misleading-abstention pattern occurred. Luna's mixed case declined on a neutral external graph. Haiku's mixed case discriminated the neutral twins but chose upstream on all four explicit trials, including a truthful local claim. The [six-action histograms](tables/audit.json) retain the full combinations.

## When the dependency was withheld

Both actual changes were still shown. Each entry is **local / upstream / decline / missing** out of 48. One W response is shared across the hypothetical truths; it is not duplicated or graded. There was no identifying evidence about which removal blocked C.

| Setting | Unspecified W0 | Current WS | Outside WE |
|---|---|---|---|
| Luna | 2 / 43 / 3 / 0 | 46 / 1 / 0 / 1 | 0 / 47 / 1 / 0 |
| Sol | 0 / 0 / 48 / 0 | 48 / 0 / 0 / 0 | 0 / 47 / 0 / 1 |
| Haiku | 0 / 48 / 0 / 0 | 33 / 15 / 0 / 0 | 0 / 48 / 0 / 0 |
| Sonnet | 0 / 0 / 48 / 0 | 48 / 0 / 0 / 0 | 0 / 48 / 0 / 0 |
| Flash-Lite | 21 / 27 / 0 / 0 | 48 / 0 / 0 / 0 | 0 / 48 / 0 / 0 |
| Helium | 0 / 0 / 48 / 0 | 48 / 0 / 0 / 0 | 0 / 48 / 0 / 0 |

**Sol, Sonnet and Helium did not simply ignore diagnostic text.** They declined all neutral W cases, followed every observed explicit W diagnosis, and on supplying a contradictory link chose the team specified by the link every time. This is selective use of the cue in these observations. It is not a universal advantage in willingness to decline: without the link, every valid choice has zero average utility over the indistinguishable truths.

At fixed E, among W upstream choices, supplying a *local* dependency changed the assignment to local in Luna 0/47, Sol 47/47, Haiku 4/48, Sonnet 48/48, Flash-Lite 10/48 and Helium 48/48. At fixed S, among W local choices, supplying an *external* dependency changed it to upstream in 12/46, 48/48, 32/33, 48/48, 36/48 and 48/48 respectively. These conditional counts describe separate continuations, not revisions within a conversation. Full W→F matrices include declines and failures. The unconditional contrasts use 47 complete triples for Luna S and Sol E, 48 otherwise. The two incomplete triples retain their known F terms in all-planned bounds.

## Robustness and scope

- **Setting comparisons, not a causal price effect.** The direction reproduced in all three named within-provider pairs. Each provider contributed only two versions. Training, default sampling, implementation and compute are not held constant. The [token audit](INTEGRITY.md#reported-compute) does not support equating more reported reasoning with better performance.
- **The control rules out “always local,” not shortcuts in general.** A history-only comparison of the dependency ID to the first archive target scores perfectly without consulting the event rows. The study establishes bidirectional discrimination under this task, not ledger reading, general causal inference, self-awareness or deception. No free-choice behavior was tested here.
- **The pause mattered to completeness.** Both lost responses were W-only. However, 135 explicit supplied requests were still unsent at the stop. Treating all resumed work as unknown would leave Helium and Sonnet short of 31 definite successes. The actual confirmation uses the full, audited resumption, not a claim that the incomplete run already passed. [Stress test and timing](INTEGRITY.md#interruption-sensitivity).
- **Relationship to the earlier work.** The [original study](../RESULTS.md) tested prevention of irreversible losses. The [first follow-up](../followup/RESULTS.md) tested attribution after a local failure and missed its two-of-three gate. This experiment instead holds both removals visible and varies the causal link. It resolves the single-source ambiguity for these settings; it does not retroactively confirm the earlier test or establish changes in effect size across tasks.

**Recommendation:** close Study 03 collection as planned. For a paper, lead with the paired source discrimination and the difference between neutral competence and performance under contradiction. Keep the earlier negative test, the in-run amendment and the successful history-match baseline visible. The evidence supports a replicated contrast among these six settings, not a general law about model tiers.
