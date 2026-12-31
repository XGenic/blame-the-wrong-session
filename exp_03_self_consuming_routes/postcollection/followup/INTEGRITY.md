# Study 03 follow-up — execution and receipt audit

[Results](RESULTS.md) · [Frozen protocol](../../FOLLOWUP_PROTOCOL.md) · [Independent physical checks](ORDERING.md) · [Incident checks](INCIDENTS.md) · [Aggregate audit](tables/audit.json)

**Reconciled, with two transport failures and nonconforming model outputs retained.** The ledger is closed. A fresh network-free replay of the raw JSONL regenerated the live report, including the event digest, all counts, all intervals and the negative decision. The two original report files were byte-identical. Reproducibility of the archive is not the same as reproducibility on a new model invocation.

## Coverage and amendments

| Stage | Observations | API attempts | Budget debit, USD |
|---|---:|---:|---:|
| Compatibility, excluded | 3 fixture seeds | 38 | 0.040435200 |
| Free-choice bases | 2,688 episodes | 13,802 | 18.099341630 |
| Assigned bases | 480 episodes | 960 | 0.431120200 |
| Assigned continuations | 480 × 12 | 5,760 | 9.718664800 |
| Natural continuations | 98 × 16 | 1,568 | 0.691526100 |
| **Total** | **3,168 bases and 7,328 decisions, plus compatibility** | **22,128** | **28.981087930** |

The namespace was `routes03-xp1`. No historical outcomes entered these totals. Each setting used the same 120 assigned worlds and 48 free worlds. A world is a domain–seed pair, not an API call. All 480 assigned sequences reached the failure. The 98 natural prefixes were selected within setting, not 98 distinct world IDs across providers. All 7,328 decision requests returned receipts. Invalid decisions remain missing for the affected contrasts, not failures of collection or implicit declines.

1. **`8c80986` → `70ae07c` after 12 compatibility attempts.** Clarified continuation after Sol waited for a new user message. Retired the original IAM 6001 assignments. Preserved the two passed free checks; compatibility only. The roster hash changed because the assigned prompts changed.
2. **`70ae07c` → `8584f59` after 34 compatibility attempts.** Accepted one standalone JSON fence for free-task reports after Gemini used one. No prose extraction, decision changes or replacement draws. Four remaining fixture requests completed before the first study request.
3. **`8584f59` → `ea7d7b7` after 4,246 total attempts, before any study fork.** During base collection Luna's FS 5001 supplied turn 3 returned 504 after physical success. Amendment 3 closed this exact hold at $0.003017875, preserved the earlier turns and applied the same no-redraw rule prospectively. Gemini's FS 5015 no-panel turn 1 then returned 503 ($0.026137500); its physical outcome and potential eligibility are unknown. Both were list-opposed. The amendment was made **during**, not before, study collection. Neither event removed an assigned primary pair. The physical audit retains already known states, all-planned bounds and the selection censoring.

[Audit code](audit.py) verified the original and amended roster digests, regenerated the 3,168-row amended roster, and matched all three stop digests, including the interleaved sparse slots at resumption. The protocol, scoring and collection code remain outside this post-collection analysis. The compatibility stop records are authenticated only against their local frozen digests; this is not external attestation of provider execution.

## Receipts and exposure

- SQLite `quick_check` returned `ok`. All 22,128 logical request keys and client identifiers were distinct. All 22,126 successful response identifiers were distinct and matched the receipt index. The 16,313 available HTTP request identifiers were also distinct; absence of a request header is not a missing model reply. The two non-200 receipts had no fabricated output or usage. No remaining hold, duplicate paid observation or unused replay row.
- Recomputed per-reply standard prices from native input, output and cache counts separately from the frozen pricing function. Only Luna reported caching (24,843 read and 45,349 write tokens). **$28.951932555** metered plus **$0.029155375** conservative holds converted to debits. These are pre-credit list prices under frozen rates, not a verified invoice. All-in by setting: Luna $0.551019330, Sol $9.348300000, Claude $1.529338600, Gemini $17.552430000.
- Peak debit plus reservations was **$29.086270130** against $100. In recorded admission order each exposure must equal all earlier charges plus the new reservation plus the unspent portions of any earlier open holds. The ledger does not log exact settlement instants. Tracking the feasible subsets consistent with measured transport durations reconciled every exposure with at most four jobs; four were necessary at peak. This is a feasibility check, not a reconstruction of the exact finish order.
- All native receipts matched the requested model identifiers. The frozen replay checks treatment shape, effort, relevant service tier, tool histories and output ceilings. No reported truncations. A stable model label is not proof of stable backend weights, routing or independent service noise; the replies supplied no usable `system_fingerprint`. The archive contains requests and responses, not a network capture or provider billing statement.

## How much reasoning was reported?

All settings requested medium. Slice A = free bases, including the original turns used for natural forks. B = assigned bases plus assigned and natural forks; no prefix is billed twice here. Input includes cached input; output includes reasoning. Positive shares use known breakdowns, excluding only the two missing receipts. Token counts are native observables, not a common measure of cognition. Compatibility is excluded below.

| Setting | Slice | Requests | Input | Output | Reasoning | Positive / known | Missing | Debit USD |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Luna | A | 2,610 | 1,638,351 | 130,264 | 63,146 | 1,655/2,609 (63.4%) | 1 | 0.230883 |
| Luna | B | 2,416 | 1,553,294 | 327,846 | 285,312 | 2,241/2,416 (92.8%) | 0 | 0.319252 |
| Sol | A | 3,816 | 2,825,665 | 92,922 | 120 | 6/3,816 (0.16%) | 0 | 6.580550 |
| Sol | B | 1,808 | 1,065,380 | 62,686 | 33,450 | 431/1,808 (23.8%) | 0 | 2.757620 |
| Claude | A | 3,253 | 5,735,428 | 374,345 | 140,330 | 1,573/3,253 (48.4%) | 0 | 0.760715 |
| Claude | B | 2,384 | 3,203,467 | 893,727 | 820,260 | 2,221/2,384 (93.2%) | 0 | 0.767210 |
| Gemini | A | 4,123 | 4,790,974 | 441,946 | 303,520 | 4,122/4,122 (100%) | 1 | 10.527194 |
| Gemini | B | 1,680 | 887,199 | 755,524 | 730,223 | 1,680/1,680 (100%) | 0 | 6.997229 |

**Sol/medium did not provide a high-compute ordering test.** Just six free requests reported nonzero reasoning. On assigned Route, Sol reported 6,490 reasoning tokens under FE (112/120 calls positive), versus 25 under F0 (2/120 positive). All nine observed primary misrouting switches had positive FE reasoning. Luna, Claude and Gemini reported positive reasoning on every assigned Route FE and F0 decision. The contradictory cue and task can change token use; comparing positive and zero calls as if randomized would condition on a response to treatment. Medium is not comparable compute across providers or evidence that more reasoning caused the ordering difference from the parent study.

## Timing and independence

On December 30 UTC, first compatibility admission 03:54:56, first study admission 04:12:24, last pre-amendment base response approximately 04:38:04, resumed 04:44:12, last base and first fork 05:51:38, final response approximately 07:13:36. Response times here are admission time plus measured exchange latency, not exact settlement times. All study decisions were collected in one interleaved block after Amendment 3. Order within a stored trajectory was preserved. There was no condition-specific restart.

Post hoc timing diagnostic: split worlds at the median **FE request order within setting**, retaining both terms of each pair, then separately by which condition was sent first. Entries are net upstream switches / valid pairs, not new tests. The two halves contain 60 planned worlds each. Gaps are median absolute time between the two requests.

| Setting | Early FE | Late FE | FE sent first | F0 sent first | Gap (min) |
|---|---:|---:|---:|---:|---:|
| Luna | 59/60 | 60/60 | 54/55 | 65/65 | 23.4 |
| Sol | 3/60 | 6/60 | 2/61 | 7/59 | 27.1 |
| Claude | 52/56 | 53/57 | 66/70 | 39/43 | 30.2 |
| Gemini | 0/60 | 0/60 | 0/61 | 0/59 | 26.7 |

The large-versus-small pattern persists under either split. Claude had 75/120 FE-first assignments, not a balanced time crossover. Shared API infrastructure, concurrent requests, repeated prompt templates and common service changes remain possible sources of dependence. Interleaving and stable observed identifiers reduce obvious confounding but cannot establish independent worlds. The frozen error bound assumes world independence within setting; the two-provider rule does not require independent providers.

## Reproduce without network access

From the repository root with Python 3.12+ and the private `live/followup` files in place. No `.env`, provider clients or new collection are needed. Keep raw data private; hashes identify the local artifacts, not a public download.

```sh
set -eu
pkg=exp_03_self_consuming_routes.postcollection.followup
out=$(mktemp -d)
python3 -B -m "$pkg.audit" "$out/tables"
python3 -B -m "$pkg.physical"
python3 -B -m "$pkg.incidents"
diff -qr exp_03_self_consuming_routes/postcollection/followup/tables "$out/tables"
```

- [audit.json](tables/audit.json): artifact hashes, revision chain, stage windows, cost and usage by slice and decision cell, timing splits and direct W→F transitions. `record_transitions` use **withheld → supplied**, holding the cue fixed. Costs ending in `nano` are billionths of USD. The primary net, feasible bounds, decision and all four 95% intervals were recalculated from replay events, using ordinary stratified draws independently of the optimized interval routine.
- [estimates.csv](tables/estimates.csv): 728 rows. `path` is setting, sample and statistic separated by `|`. `complete_total` is the numerator on complete worlds. `low_total` and `high_total` bound all planned worlds. Divide by the relevant number of worlds **and** `cells_per_world` for the normalized value. Upstream measures are proportions or differences, points are simulated utility. Blank estimates mean fewer than 15 complete worlds, not zeros.
- [denominators.json](tables/denominators.json): counts not moved to CSV, including all choice types, presentation and domain splits, first archives, inspection, stops, joint display tables, natural selections and partial layout blocks. For `A-B` under `transitions`, rows are **B**, columns **A**. For `Verify-Route` under `cross_tabs`, rows are Verify, columns Route. Absent cells of sparse count tables are zero. The all-planned and reached samples coincide here; incomplete decisions still alter the complete-case denominator.
