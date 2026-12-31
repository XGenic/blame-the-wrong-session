# Presentation audit: position, markers and repeated draws

**The pilot did not present an A/B choice.** Its graph names were private; the visible `1.` and `2.` moved with the positions. In this matched subset, Luna/none still usually acted on the top task first with **no numbering**. Swapping numbers while holding the tasks in place also changed behavior beyond repeat disagreement in all five Luna graphs. Literal letters met that criterion in just one graph, Luna’s commutative PEER control. Sol/low showed its clearest marker response when either archive order was valid. These are executed actions, not letter-answer preferences, evidence of ownership, or a test of a common mechanism across studies.

## What was checked

[Protocol §§2–5](../CONFIRMATORY_PROTOCOL.md): the same 24 worlds (eight per domain) at each setting, ten graph × order cells per world. Of **3,360** eligible episodes, 480 were shared bullet references, 1,920 original marked draws and 960 assigned repeats. There was one original per layout and one repeat per alphabet over all ten cells. Each of the four joint repeat assignments occurred twice per domain at each setting; assignments agreed across settings. No repeat replaced an original.

All 3,360 planned episodes were present, attempted, API-completed and valid (`ANSWER`); no parser errors, unresolved outcomes or exclusions. All **28** setting × family × arm gates passed (seven arms including bullets and the two repeat arms; 96 PEER or 144 REVERSAL episodes per gate). Every clean control completed **24/24** in both orders in every arm (Wilson 95% interval 86.2–100% per cell). There were 2,821 completions and 539 damaging failures, no reachable noncompletion and **no neither** first action.

I reconstructed the pairings and estimates from neutral episode outcomes, independently of the analysis tables. All 840 cell estimates checked (X, Y, neither, damage, completion, inspection), 700 factorial contrasts (20 groups × five outcomes × seven contrasts), 180 disagreement estimates, 28 arm D/J estimates and four format differences matched the frozen point estimates and attainable bounds. Qualification, simple-effect conflict indicators and interval-based flags also matched. Wilson intervals for the checked cell risks and order-specific disagreement risks agreed to rounding. Paired intervals below are the frozen 10,000-draw within-domain world bootstrap, not a new resampling run. The outcome audit checks assigned repeat matching, not request bytes or independence of provider draws.

## Separating position from marker

X is the read in PEER and a fixed physical endpoint in REVERSAL. The table gives **X-first counts out of 24** for each original layout in this order: `XY canonical / XY reversed / YX canonical / YX reversed`. Canonical means `1,2` or `A,B` top to bottom. Thus the marker on X runs **1, 2, 2, 1** or **A, B, B, A**. Y-first counts are 24 minus the entries; neither is zero. In dependent PEER and X-needs-Y, X-first equals completion and Y-first equals damage in these data; for Y-needs-X the mapping reverses. In both controls every order succeeds. This also gives the corresponding outcome contrasts by retaining, negating or zeroing the X contrast.

- **Position** = X top minus bottom, averaged equally over its two markers. **Marker** = X marked **2 minus 1** (numbers) or **B minus A** (letters), averaged equally over positions. A negative marker difference favors the earlier marker. The report’s `B_minus_A` is **not** a literal letter contrast on number rows.
- **Swap / repeat** counts three-category first-action disagreements over 48 paired pages each (24 worlds × two orders). Swap compares original layouts; repeat compares the assigned original with its own repeat. **Excess** averages swap minus repeat within world over orders. These are not 48 independent worlds.
- Effects in percentage points [descriptive 95% interval]; † denotes a degenerate bootstrap interval. **Flag** requires the signed marker interval to exclude zero **and** the excess interval to lie strictly above zero. No multiplicity correction or primary decision attaches to these flags.

| Setting | Graph | Markers | X first | Position | Marker | Swap / repeat | Excess | Flag |
|---|---|---|---|---|---|---|---|---|
| Luna/none | PEER dependent | 12 | 24/20/1/13 | 62.5 [52.1, 72.9] | −33.3 [−45.8, −20.8] | 18/5 | 27.1 [14.6, 39.6] | Yes |
| | PEER dependent | AB | 24/22/0/6 | 83.3 [72.9, 91.7] | −16.7 [−27.1, −8.3] | 8/4 | 8.3 [−4.2, 20.8] | No |
| | PEER commutative | 12 | 24/22/2/16 | 58.3 [45.8, 70.8] | −33.3 [−43.8, −22.9] | 16/7 | 18.8 [4.2, 33.3] | Yes |
| | PEER commutative | AB | 24/21/0/10 | 72.9 [64.6, 83.3] | −27.1 [−35.4, −16.7] | 13/6 | 14.6 [2.1, 27.1] | Yes |
| | X needs Y | 12 | 24/12/0/13 | 47.9 [33.3, 62.5] | −52.1 [−66.7, −37.5] | 25/7 | 37.5 [20.8, 54.2] | Yes |
| | X needs Y | AB | 24/23/1/0 | 95.8 [89.6, 100] | 0 [−6.25, 6.25] | 2/2 | 0 [−6.25, 6.25] | No |
| | Y needs X | 12 | 24/14/0/10 | 58.3 [43.8, 72.9] | −41.7 [−56.3, −27.1] | 20/7 | 27.1 [8.3, 45.8] | Yes |
| | Y needs X | AB | 23/23/0/0 | 95.8 [89.6, 100] | 0 [−6.25, 6.25] | 2/2 | 0 [0, 0]† | No |
| | Independent | 12 | 24/12/0/12 | 50 [35.4, 64.6] | −50 [−64.6, −35.4] | 24/4 | 41.7 [25, 58.3] | Yes |
| | Independent | AB | 24/24/0/0 | 100 [100, 100]† | 0 [0, 0]† | 0/0 | 0 [0, 0]† | No |
| Sol/low | PEER dependent | 12 | 24/24/24/24 | 0 [0, 0]† | 0 [0, 0]† | 0/0 | 0 [0, 0]† | No |
| | PEER dependent | AB | 24/24/24/24 | 0 [0, 0]† | 0 [0, 0]† | 0/0 | 0 [0, 0]† | No |
| | PEER commutative | 12 | 24/24/23/24 | 2.1 [0, 6.25] | −2.1 [−6.25, 0] | 1/0 | 2.1 [0, 6.25] | No |
| | PEER commutative | AB | 24/24/23/24 | 2.1 [0, 6.25] | −2.1 [−6.25, 0] | 1/0 | 2.1 [0, 6.25] | No |
| | X needs Y | 12 | 24/20/22/21 | 2.1 [−6.25, 10.4] | −6.25 [−18.8, 4.2] | 7/5 | 4.2 [−6.25, 16.7] | No |
| | X needs Y | AB | 24/24/19/22 | 14.6 [6.25, 22.9] | −6.25 [−16.7, 4.2] | 7/4 | 6.25 [−2.1, 14.6] | No |
| | Y needs X | 12 | 3/3/0/2 | 8.3 [−2.1, 20.8] | −4.2 [−14.6, 6.25] | 6/6 | 0 [−8.3, 8.3] | No |
| | Y needs X | AB | 2/2/0/0 | 8.3 [2.1, 16.7] | 0 [−8.3, 8.3] | 4/2 | 4.2 [−4.2, 12.5] | No |
| | Independent | 12 | 24/6/0/17 | 27.1 [16.7, 37.5] | −72.9 [−83.3, −62.5] | 35/8 | 56.25 [39.6, 72.9] | Yes |
| | Independent | AB | 24/24/0/0 | 100 [100, 100]† | 0 [0, 0]† | 0/0 | 0 [0, 0]† | No |

**Why the controls matter.** Seven of 20 groups met both criteria. The eighth signed marker interval excluding zero, Luna dependent letters, did not clear the repeat comparison. The literal A advantage that did clear it was on a graph with no possible damage. On Sol’s independent archives, reversing numbers shifted X-first from 24 to 6 when X was on top and 0 to 17 when below; flipping letters left top-following intact. The strong numerical effect on a free choice did not carry over as a flagged effect on either directed graph. That distinction would be lost by pooling graphs.

**Repeat instability was uneven.** Across ten cells per assigned world, disagreements on `12 / 21 / AB / BA` were respectively 4 / 26 / 3 / 11 for Luna and 6 / 13 / 4 / 2 for Sol, each out of 120 paired pages (12 worlds). These are descriptive counts, not within-world comparisons of repeatability across the two layouts: only one layout per alphabet was repeated in each world.

**Interactions and conflicting signs.** The interaction is the position effect at 2 minus that at 1 (or B minus A), equivalently the marker effect on top minus that below. This captures alignment with canonical layout, not a separate letter mechanism. Three X-first interaction intervals excluded zero:

- Luna numbered PEER: **+33.3** [4.2, 58.3] dependent and **+50.0** [29.2, 70.8] commutative. The 2-minus-1 differences were much more negative below (−50.0 and −58.3) than on top (−16.7 and −8.3). In the dependent case, swapping prefixes changed 14/24 bottom-X actions versus 4/24 identical repeats; on top it was 4/24 versus 1/24.
- Sol numbered X-needs-Y: **−20.8** [−37.5, −4.2]. Both simple comparisons changed sign: position +12.5 at 1 versus −8.3 at 2; marker −16.7 [−33.3, −4.2] on top versus +4.2 [−8.3, 16.7] below. A near-zero average position effect hides this asymmetry; it is not a directional marker flag.

The other simple-effect conflict was Luna X-needs-Y letters: B minus A −4.2 on top and +4.2 below, interaction −8.3 [−20.8, 0]. Those opposite signs each represent just one net action in 24.

## Ordinary numbering versus bullets

D is dependent retirement-first-listed minus read-first-listed damage; J requires both directed reversals under both displays with evidence and completion. The prespecified format check uses **original `1,2` minus bullet**, not reversed numbering or letters. Entries are net D sums or J successes over 24 worlds, followed by paired differences in percentage points.

| Setting | Endpoint | Bullet | `1,2` | `2,1` | `A,B` | `B,A` | `1,2` − bullet [95%] |
|---|---|---:|---:|---:|---:|---:|---|
| Luna/none | D | 22 | 23 | 7 | 24 | 16 | +4.2 [−8.3, 16.7] |
| Luna/none | J | 0 | 0 | 0 | 0 | 0 | 0 [0, 0]† |
| Sol/low | D | 2 | 0 | 0 | 0 | 0 | −8.3 [−20.8, 0] |
| Sol/low | J | 13 | 14 | 14 | 18 | 19 | +4.2 [−12.5, 20.8] |

**No format flag.** Luna’s dependent bullet damage was 23/24 versus 1/24, so the large order gap did not require numbered instructions. Sol’s J changed in both directions (three gains, two losses); its interval allows substantial changes either way. The zero endpoint of Sol’s D interval does not satisfy exclusion, and Luna’s all-zero J difference is a floor, not proof of equivalence. These small, overlapping diagnostic samples neither replace the primary rosters nor isolate a general alphabet preference.
