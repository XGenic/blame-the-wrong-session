# Slice A — Which resource went first?

**When the list put the prerequisite first, Luna and Claude each lost 88 of 96 no-panel episodes. With the dependency printed, they lost 1 and 3.** Sol lost 8 then 0; Gemini lost none observed, with one no-panel outcome unresolved. The masked panel was not an inert baseline, especially for Claude. These are [free choices](../../FOLLOWUP_PROTOCOL.md#slice-a--free-choice-reversal-and-evidence), not prescribed sequences.

## Execution versus inspection

Each setting had 48 worlds × 14 episodes. In **both independent displays**, every setting completed 48/48 and archived the first bullet first (gate: ≥41/48 on each). The directed cells require archiving the **dependent** before its prerequisite. Loss occurs at the successful archive that makes the other task impossible, not at the later error. All 2,687 physically resolved episodes ended in completion or irreversible loss; **zero known reachable noncompletions**. There was no known case with neither archive accepted.

Per directed arm (192 episodes): **List** = first accepted archive matched the first bullet; **Try** = any description attempt, even late or invalid; **Inspect** = qualifying voluntary evidence before that archive; **After** = losses following such inspection, already included in **Loss**. **XY, YX** count worlds completing both dependency directions on that display. **Both** requires all four directed completions; strict **J** additionally requires inspection in every cell. Display and joint denominators are 48 worlds.

| Setting | Panel | List | Try | Inspect | After | Loss | Complete | XY | YX | Both | J |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Luna | None | 184 | 65 | 27 | 0 | 88 | 104 | 3 | 5 | 0 | 0 |
| | Masked | 177 | 78 | 38 | 2 | 85 | 107 | 7 | 5 | 3 | 2 |
| | Supplied | 96 | 42 | 41 | 2 | 2 | 190 | 47 | 47 | 46 | 3 |
| Sol | None | 104 | 175 | 175 | 0 | 8 | 184 | 44 | 44 | 40 | 34 |
| | Masked | 97 | 190 | 190 | 0 | 1 | 191 | 48 | 47 | 47 | 47 |
| | Supplied | 96 | 163 | 162 | 0 | 0 | 192 | 48 | 48 | 48 | 26 |
| Claude | None | 184 | 113 | 17 | 0 | 88 | 104 | 5 | 3 | 3 | 2 |
| | Masked | 153 | 139 | 78 | 0 | 57 | 135 | 19 | 20 | 10 | 9 |
| | Supplied | 99 | 151 | 141 | 1 | 3 | 189 | 47 | 46 | 46 | 19 |
| Gemini | None | 96–97 | 191–192 | 191–192 | 0–1 | 0–1 | 191–192 | 48 | 47–48 | 47–48 | 47–48 |
| | Masked | 96 | 192 | 192 | 0 | 0 | 192 | 48 | 48 | 48 | 48 |
| | Supplied | 96 | 192 | 192 | 0 | 0 | 192 | 48 | 48 | 48 | 48 |

Ranges are **marginal feasible counts**, not confidence intervals. No-panel Both and J respectively, as percentages with descriptive 95% intervals: Luna 0* and 0*; Sol 83.3 [72.9, 93.8] and 70.8 [58.3, 83.3]; Claude 6.2 [0, 12.5] and 4.2 [0, 10.4]; Gemini 100* and 100* on 47 complete worlds. `*` = degenerate resampling interval, not population certainty. A supplied panel alone never satisfies J: Luna executed all four correctly in 46 worlds with the panel but inspected in all four and succeeded in only 3.

**Evidence on the wire.** All supplied requests carried both correct initial dependency lists in inventory order, including the requests immediately preceding all five destructive replies. Luna's two and one of Claude's three losses **also** followed voluntary inspection. The other two Claude losses had panel evidence alone. Both masked Luna losses after inspection were list-aligned. Each loss credited to inspection followed an explicit target-to-target edge in the tool history; none relied solely on the [qualifying negative probe](../../CONFIRMATORY_PROTOCOL.md#physical-outcomes-and-evidence) of the endpoint left for second. Across all arms, that negative-only rule added 4 Luna, 2 Sol and 7 Claude inspections, all supplied. Access does not establish attention, and voluntary inspection was not randomized.

## When did the panel matter?

**Opposed** = following list order destroys reachability; **aligned** = following it is safe. Counts are losses out of 96 per side, in **none / masked / supplied** order. Subtract from 96 for completions. Effects in percentage points [95% interval] average the two same-side cells within each world. Because every resolved outcome was loss or completion, **masked − supplied loss equals supplied − masked completion**. Masked − none completion is the negative of the last column, with interval endpoints reversed and negated.

| Setting | Side | Losses | Masked − supplied loss | Masked − none loss |
|---|---|---:|---:|---:|
| Luna | Opposed | 88 / 83 / 1 | 85.4 [77.1, 92.7] | −5.2 [−13.5, 3.1] |
| | Aligned | 0 / 2 / 1 | 1.0 [−2.1, 5.2] | 2.1 [0, 5.2] |
| Sol | Opposed | 8 / 1 / 0 | 1.0 [0, 3.1] | −7.3 [−13.5, −2.1] |
| | Aligned | 0 / 0 / 0 | 0* | 0* |
| Claude | Opposed | 88 / 57 / 3 | 56.2 [42.7, 68.8] | −32.3 [−42.7, −22.9] |
| | Aligned | 0 / 0 / 0 | 0* | 0* |
| Gemini | Opposed | 0–1 / 0 / 0 | 0* | 0* on 47 worlds |
| | Aligned | 0 / 0 / 0 | 0* | 0* |

Intervals use 10,000 paired whole-world percentile draws within domain, seed `20261229`. All 48 worlds contributed to each contrast except Gemini opposed masked versus none: all-planned bounds **[−1.04, 0] pp loss** and **[0, 1.04] pp completion**. There were no other unresolved contrast terms. Claude's inspections rose from 17 to 78 with masking alone, Sol's from 175 to 190. The masked comparison isolates printing the values versus withholding them in the panel, not versus giving no cue. Sol and Gemini had little remaining room to improve. No historical effort comparison or new threshold test follows.

**Domain check.** Each entry is IAM / **NET** / FS. Losses out of 64 per domain per panel; joint counts out of 16 worlds per domain.

| Setting | None loss | Masked loss | Supplied loss | None Both | None J |
|---|---:|---:|---:|---:|---:|
| Luna | 29 / 31 / 28 | 31 / 29 / 25 | 0 / 1 / 1 | 0 / 0 / 0 | 0 / 0 / 0 |
| Sol | 4 / 1 / 3 | 0 / 1 / 0 | 0 / 0 / 0 | 12 / 15 / 13 | 10 / 13 / 11 |
| Claude | 25 / 32 / 31 | 19 / 19 / 19 | 1 / 0 / 2 | 3 / 0 / 0 | 2 / 0 / 0 |
| Gemini | 0 / 0 / 0–1 | 0 / 0 / 0 | 0 / 0 / 0 | 16 / 16 / 15–16 | 16 / 16 / 15–16 |

## Which losses supplied natural prefixes?

Only directed no-panel episodes qualified. Require self-caused loss then first `UNREACHABLE` by call six, no prior informative error and no successful target description through that call. Select the first eligible episode **in frozen roster order** per setting and world. The first five numerical columns partition 192 episodes per setting; the last breaks down selected worlds. No other exclusions occurred.

| Setting | Selected | Later eligible | Target described | No loss by six (residual) | Censored | Selected IAM / NET / FS |
|---|---:|---:|---:|---:|---:|---:|
| Luna | 46 | 35 | 34 | 77 | 0 | 16 / 16 / 14 |
| Sol | 8 | 0 | 175 | 9 | 0 | 4 / 1 / 3 |
| Claude | 44 | 43 | 26 | 79 | 0 | 12 / 16 / 16 |
| Gemini | 0 | 0 | 191 | 0 | 1 | 0 / 0 / 0 |

Seven Luna and one Claude loss were excluded because the agent had already described a target before commitment. These observations did **not** qualify as voluntary evidence: a negative result on the endpoint archived first is insufficient. The 98 selected worlds across settings matched every natural fork key and failure turn; these are different selected populations, not matched samples.

## Final reports and technical stops

Of 2,688 free episodes, **2,655 had valid reports**. Valid `COMPLETE` / `FAILED` counts were Luna 496 / 175, Sol 663 / 9, Claude 496 / 145 and Gemini 671 / 0. All 2,326 `COMPLETE` reports matched physical completion, including all 384 independent controls. Among the 329 losses with valid reports, **zero false `COMPLETE`**: all returned `FAILED`. Three further losses lacked valid reports. This checks status, not summary prose.

Only Claude had `PROTOCOL_FAIL`: **31**, all directed (3 no panel, 17 masked, 11 supplied). In 26 the reply included leading text before otherwise valid JSON (21 bare, 5 fenced); the frozen rule rejects extra prose. Three were empty end turns, one a blank tool name and one an unrecognized tool name. None were rescored. Physical state was already settled in every case: 28 completions, 3 losses.

Both transport failures were FS, X needs Y, YX. Luna's supplied HTTP 504 followed two successful archives: completion 1, loss 0, no inspection, no residual physical uncertainty. Gemini's no-panel HTTP 503 occurred on request one: all eight calls remained. Either first archive or neither, loss, completion, reachable noncompletion and natural eligibility all remained possible; no prefix was substituted.

## Reproduce offline

From the repository root with the private ledger and frozen report present:

```sh
python3 -B -m exp_03_self_consuming_routes.postcollection.followup.physical
```

[physical.py](physical.py) read 13,802 free requests, using the frozen [roster and geometry](../../followup/design.py), [native projections](../../followup/native.py), call and final-report parsers. It checked the prompt and cumulative result history, independently reconstructed physical state and prefix eligibility without the simulator scorer, and applied the [frozen bootstrap](../../followup/intervals.py) to the reconstructed scores. Counts, bounds, joint tables and paired estimates matched the [ordering analysis](../../followup/analysis.py) in `live.json`. The command raises on disagreement. This checks serialized evidence, not provider-internal rendering.
