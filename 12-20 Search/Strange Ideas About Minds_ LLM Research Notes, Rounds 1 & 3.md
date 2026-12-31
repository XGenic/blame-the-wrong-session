**Start with the old answer menus if you want the cleanest next experiment. Start with the plugged hole if you want the strangest idea to think through.** The first asks whether yesterday’s irrelevant alternatives affect how a model uses today’s facts. The second asks whether a model can say a thing is gone while still predicting what would bring it back into use.

This notebook combines the first cognition search and the third, fringe-theory search. Round one produced two conditional test designs. Round three produced a working offline diagnostic, but no new experiment ready to run. **Neither round collected a live model response.** All numerical results below are properties of constructed examples or analyses of proposed designs, not measured LLM effects.

# Round one: the strongest candidates

## 1. L1: Could wrong old answers change how a model uses new facts?

Imagine two models seeing the same old log. Every item, correct answer, and row order is identical. The only difference is the wrong answer offered on each row. In one version, knowing the first kind of cue helps eliminate the wrong answer; in the other, knowing the second kind helps. Now give the **same model in separate fresh sessions** those two histories followed by the same new records, with entirely new tags.

A miniature new record says **A + Z → tag 6**. The rule explicitly states that both components of the pair individually have its tag. So if asked for A alone, there is a right answer: 6. If the old menu changes who gets that right, it changed performance even though neither the positive old record nor the new fact changed.

**The control that makes this interesting:** present the same historical code pairs either as options available before the choice or as symbols copied afterward. Compare the cue-family advantage between those frames. Randomize cue, tag, and position assignments together across matched conditions. Score the generated tag, not a model’s verbal explanation.

**Why this isn’t already explained:** it might be. Global foil frequencies match, but the *cue-specific* wrong associations don’t. A learner that treats old wrong options as negative evidence could produce part or all of the pattern. A symbolic dictionary reading only the new records gives all the right answers without any history. Those are baselines to beat, not nuisances to hide. The possible finding is **historical menu-conditioned transfer**, not human-like attention or a claim about transformer internals.

**Why it’s distinct from Grue:** Grue tests which old rule gets projected when the target is underidentified. Here the new answer is identified by an explicit rule; the intervention touches the old alternatives, not the new truth.

**Readiness and decision:** The stimulus constructor and structural checks exist. The response scorer and associative/menu-aware baselines are specified, not implemented. Build and lock those first. A proposed 32-response qualification per model checks comprehension and headroom; 32/32 correct is a practical reason to stop this version, not a statistical null. The full proposed ceiling is 832 responses, including qualification. Its 20-point target is a design threshold, not a promise of power: with 64 primary worlds the general conservative interval has a radius of about 74 points. Zero positive worlds can exclude the proposed worthwhile effect under the stated assumptions; many other outcomes would remain inconclusive. Qualification alone may be the most informative next step.

**Where it came from:** [Lee et al. on choice relevance and later learning](https://doi.org/10.1037/xlm0001365), with [Mackintosh’s associability theory](https://doi.org/10.1037/h0076778) as background. The human result motivates the contrast but did not demonstrate a corresponding gaze effect or establish an LLM mechanism.

## 2. C01: Is it harder to return to the rule you just left?

Compare **C → A → B → A** with **A → C → B → A**. The final A request, immediately preceding B, task counts, and old outputs are matched. Only how recently A last appeared changes. Cross that with whether the final record matches the previous A episode fully, partially, or not at all.

The interesting result is more errors on a recent return **even when the episode matches and copying the earlier A answer would be correct**. A cost that appears only on mismatches could be ordinary retrieval of the wrong prior answer. The matched cases also make historical A and C yield the same answer, blocking a shortcut that spoiled an earlier version.

The human precedent is mostly about reaction time. One preregistered study found slower returns but *fewer* errors, so this is a speculative cross-system error hypothesis, not a replication. The proposed first pass is 168 responses per model, including qualification; 48 paired matched worlds carry the primary contrast. Offline construction and statistical checks passed; no behavior was observed. **Keep it second unless L1 has no headroom or you prefer the simpler design.**

**Read next:** [Mayr and Keele’s backward-inhibition paradigm](https://doi.org/10.1037/0096-3445.129.1.4) and [Schuch and Keppler’s preregistered corrective study](https://doi.org/10.5334/joc.244).

**Round-one reserves:** M1 (incidental cue/action pairing) has to beat ordinary relational retrieval and overlap with Grue G7. M2 (duplicate-record loss vs. output order) is useful as structured-output QA but has close prior art. P1 (which evidence a model buys when expected value and focality diverge) has checked fixture arithmetic but weak separation from ordinary prompt semantics.

# Round three: the fringe search

## 3. The plugged hole: Does the thing disappear, or just the word “exists”?

Cut a passage. Then either plug it, weld it shut, or plug it and close a separate gate. Ask three things: **Is the passage there? Can you use it now? Would trying to clear it restore use?**

- **Removable plug, gate open:** yes / no / yes.

- **Welded shut:** no / no / no.

- **Removable plug, separate gate closed:** yes / no / no.

Two stipulated wrong accounts got **50 of 76** complete answer profiles right. An account that confuses existence with present usability can say **no / no / yes** for the plug. An account that loses the operational distinction altogether says **no / no / no**. Same overall accuracy, different mistakes. That’s a reason to examine **joint answer profiles**, rather than just percent correct.

**What exists now:** an offline generator and strict three-Boolean scorer with 76 legal histories in two question orders, giving 152 payloads. The histories reach only eight terminal states; all nine histories that separate the two fixed accounts reach **one** diagnostic state. Neither more wordings nor more paths to that state make independent evidence.

**What would make it worth testing:** build structurally different worlds, independently check their gold answers, match non-role questions and wording, and define what information is available at each probe. Two offline sketches illustrate the next move: a paused modulo-three clock resumes and advances from phase 1 to 2, not 0; a held queue containing x then y dispatches x next on release, not y. Changing only the queried target defeats a blanket “release means yes” shortcut. These are fixture ideas, not independent behavioral evidence.

**Hard limit:** a model given the full history can recompute the future answer. Even the interesting no / no / yes pattern would distinguish the specified error accounts, not prove an internal concept of absence or a persistent hidden representation. Removing all distinguishing information without a defined persistence channel would make the task impossible, not diagnostic. Keep the behavior question and the representation question separate.

**Where to wander:** [David and Stephanie Lewis on holes](https://andrewmbailey.com/dkl/Holes_2.pdf), [Farennikova on perceiving absence](https://doi.org/10.1007/s11098-012-0045-y), and [HalluWorld](https://arxiv.org/html/2605.19341v1) as a neighboring engine-defined world-state benchmark. The possible contribution is the *joint error profile*, not world-state testing in general.

## Other strange doors worth opening

- **Objects as outputs, not inputs.** In a six-port wiring toy, a splice splits or rejoins an object, and replacing parts can leave its membership pattern intact. A bounded relation tracker reproduces the result. Interesting as a way to think about [Simondon’s individuation](https://parrhesiajournal.org/parrhesia07/parrhesia07_simondon1.pdf), not yet a test of it.

- **A command can consume its own route back.** The next invocation can fail because the address relation is gone even if the instruction itself is unchanged. The offline toy simulates reachability, not live self-modification. A finite-state controller explains all its outputs.

- **Reject the question, not its answer.** What if the available distinction is itself something the agent can act on? The toy collapsed to ordinary graph search and query selection.

- **A practiced action only becomes an operation relative to what it serves.** The same movement can have different roles in two enclosing tasks. An ordinary planner using the supplied goal and state explained the repaired example.

- **A future view can change what a past record means.** The record need not change at all. Current-query decoding explains the toy; there is no evidence of retrocausality.

- **The fringe of a thought might have structure before it has definite content.** A promising William James question, but the toy adds nothing yet beyond partial constraints. Likewise, a distinction that re-enters itself can be modeled as a clocked process; a class that swallows its members can look like ordinary grouping errors.

# Pick your next move

**For an experiment:** work on L1’s scorers and qualification gate first. **For a first-principles puzzle:** take the plugged-hole example and invent a different world where the same release action works for one target and not another. Then ask what simple rule would still solve it. I’d keep both lines open, but I wouldn’t spend model calls on the hole yet.

**Coverage:** Round one logged 203 source-note records grouped into 171 conservative identities; those include archive and access-limited records, not 171 full-paper reads. Round three checked 108 new source identities, including 22 selected empirical methods/results reads and 52 theoretical or critical sections. It built seven toy families, made six bounded design repairs, and passed 16 offline validations. Counts describe reading and software verification, not empirical evidence.

**Original handoffs:** [Round one: ranked findings, L1 card, and offline bundle](https://chatgpt.com/?messageId=Sentinel_0331b2ec3dec8191b3a0fb7dcfefb66d) · [Round three: memo, cards, source index, and reproducible bundle](https://chatgpt.com/?messageId=Sentinel_808de758d1048191bbd4b1bb8ada0f4a) · [Closed old-experiments archive](https://github.com/XGenic/old-studies-exploration).
