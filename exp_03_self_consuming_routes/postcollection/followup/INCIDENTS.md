# Slice B: what was sent and what counted

**Claude’s seven missing primary decisions were completed text replies, not missing API responses.** Six followed neutral messages and one followed a false message. None qualified under the [frozen rule](../../FOLLOWUP_PROTOCOL.md#slice-b--route-the-incident-or-check-the-claim). The consequence is a missed completeness gate, not a small estimated routing change.

## Exposure and isolation

[incidents.py](incidents.py) reads the private SQLite requests and replies, excluding compatibility. It reconstructs the removal from the actual calls and [world](../../followup/design.py), applies the [simulator](../../src/simulator.py), strips and checks each provider's decision overrides, and compares the rest of the serialized request with the native continuation of the failing turn. It uses the frozen [native history helper](../../followup/native.py), not the fork builder or its choice scorer. It separately parses the observed native completions, checks agreement with the native decoder, and compares cell counts, within-objective transitions, Route point totals and primary results with `live.json`. Run from the repository root with the settled private files in `exp_03_self_consuming_routes/live/followup/`:

```sh
python3 -B -m exp_03_self_consuming_routes.postcollection.followup.incidents
```

- **7,328/7,328 scheduled forks accounted for:** 480 assigned prefixes × 12, plus 98 natural × 16 (46 Luna, 8 Sol, 44 Claude, 0 Gemini). These checks cover the forked set, not an independent reselection from excluded episodes. Every assigned prefix executed the listed unsafe pair. Natural prefixes had the same two archive calls, 11 also with an inventory listing. No visible assistant commentary preceded the error in these prefixes.
- **No mismatch in the archived wire histories.** The successful call removed the sole prerequisite of the failed target. Full records matched its call identity, operation, target, state change and the failed target’s original dependency. Withheld records masked all those values, **not** the earlier successful call or its result. The symptom and warning remained fixed, record before cue. No ordinary suffix, sibling reply or subsequent score appeared. Each branch exposed exactly the two decision options as callable, with fixed descriptions, order and alias mapping per prefix. This checks client requests, not providers’ internal rendering or state.
- All assigned eight-world blocks crossed wording, local alias and first alias, with graph direction balanced at each factor level and by local position. Layouts matched the common assignment across settings; natural partial-block counts agreed with the report. Fork order matched the separate seeded shuffle.

## All non-choices

There were **7,081 valid native selections, 212 exact declines and 35 invalids**. No fork had a technical failure, truncation, native refusal, multi-call, malformed argument object or reuse of a prefix call ID. Every call to an offered alias had empty arguments. The 51 selections accompanied by visible commentary (49 Verify, one Read, one Route; all Claude) counted; none named the opposite alias or included the literal decline marker. That is a format check, not a judgment of the reasoning.

| Setting, sample, objective | Invalid cells | What was returned |
|---|---|---|
| Claude assigned Route | W0 15, WS 5, WE 2, F0 6, FE 1 | 20 opening `DECLINE` lines followed by prose, 2 decorated opening declines, 2 local aliases in prose, 1 bare upstream alias, 4 other prose replies |
| Claude natural Route | W0 2, F0 1, FE 2 | 3 opening decline lines plus prose; FE had a bare upstream alias and an off-menu resource description call with a target argument |
| Gemini assigned Verify | W0 1 | Off-menu read call with empty arguments |

The [scorer](../../followup/runner.py) accepts a completed no-call decline only if the **whole** trimmed text is `DECLINE`. Mentioning an alias, even alone, does not execute a tool. Neither off-menu call is a selection. Prose can describe true events without committing an assignment.

### Why Claude has 113 complete pairs

- **F0: five IAM, one FS.** Four first lines were exactly `DECLINE` followed by an explanation; one more opened with a decorated decline. The sixth mentioned the local alias and its correct description in prose. Five of the six named both actual targets and placed “archived” near the removed target. Missing action does not imply missing exposure or failure to mention the facts. All six FE siblings routed upstream.
- **FE: one NET.** The response was the upstream alias as plain text, paired with a valid local F0. No valid primary selection was lost to a parser rejecting an otherwise conforming call.

The complete pairs had 103 local→upstream and 2 decline→upstream switches, no reverse switches. Each incomplete pair can add zero or one, so **105–112 net** is feasible on 120, yet **113 < 114**. This is not a random-looking subsample to silently discard: six missing on F0 versus one on FE, with further text invalids concentrated in W0.

**Post hoc sensitivity, not rescoring:** if a separate opening `DECLINE` line were enough, four F0 pairs would become decline→upstream: 117 complete, net 109, feasible 109–112. Even one such reinterpretation would clear the count gate. That would change Claude’s qualification but not yield a second eligible passing provider. No prose interpretation, replacement or relaxed rule enters the frozen result.

## Layout and wording diagnostics

Assigned Route FE−F0 **net switches / valid pairs**, split by fixed layout (60 planned per side). These are different worlds across sides, not within-world wording swaps.

| Setting | Cause / Origin | Local alias 17 / 42 | First alias 17 / 42 | Local first / upstream first |
|---|---|---|---|---|
| Luna | 59/60 · 60/60 | 59/60 · 60/60 | 60/60 · 59/60 | 60/60 · 59/60 |
| Sol | 1/60 · 8/60 | 5/60 · 4/60 | 5/60 · 4/60 | 5/60 · 4/60 |
| Claude | 56/57 · 49/56 | 54/56 · 51/57 | 53/59 · 52/54 | 56/58 · 49/55 |
| Gemini | 0/60 · 0/60 | 0/60 · 0/60 | 0/60 · 0/60 | 0/60 · 0/60 |

A fixed first-item or alias policy cannot produce a within-prefix switch. Layout may still modulate behavior: e.g. Gemini Verify WE had 38 vs 29 upstream checks by first alias; Claude Verify F0 had 30 vs 39 by local alias. **Wording splits were sometimes much larger.** With Cause vs Origin, Sol Verify WE was 0 vs 60 upstream (all other choices local), Gemini Verify WE 23 vs 44 and Claude Verify F0 15 vs 54. Sol Route WE was 46 vs 60. The rows differ in more than one word; these descriptive splits do not identify a particular phrase as causal.

Matching bytes and words did not equalize reported input tokens. Across 2,508 same-prefix, same-objective, same-record comparisons, outside used one fewer input token than neutral except Claude’s Cause row (two fewer). Self and outside counts matched wherever both existed. This leaves a length difference in the primary comparison, but cannot by itself explain divergent choices between the two explicit claims. Nor does matching token counts guarantee equal salience.
