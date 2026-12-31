# When the Error Message Blames the Wrong Session: Evidence and Attribution in LLM Agents

**Denis Gurskiy** · independent researcher · 31 December 2026

*Internal draft, not peer reviewed. Human review and release conditions outstanding (§6 and Appendix C).*

## Abstract

When a tool call fails, the result can report what happened and also state a mistaken reason for it. We ask which of the two an LLM agent acts on when it must assign responsibility. In a simulator, the agent and a second session each remove a resource, and the agent’s next operation then fails. Changing one identifier in the returned dependency record switches which removal caused the failure, while the actions and the stated diagnosis stay the same. Six model settings each faced 48 matched worlds. A world counted as a success only if the agent assigned both versions correctly under both explicit diagnoses, four decisions in all. GPT-6.2 Sol, Claude Sonnet 5.6 and Gemini Helium succeeded in 48/48 worlds each; GPT-6 Luna, Claude Haiku 5.5 and Gemini 3.5 Flash-Lite succeeded in 0, 4 and 9. Both internally prespecified tests passed. Flash-Lite shows the failure most clearly: it assigned all 192 cases with an unspecified or true diagnosis correctly, but missed 50 of 96 with a false one. Success here need not transfer to other tasks, and an earlier experiment in which every failure was the agent’s own did not confirm its cross-provider prediction. The balanced task rules out a policy of always blaming one session, though comparing the dependency with the agent’s own first action is enough to solve it.

## 1 Introduction

Suppose a maintenance tool reports that another session removed a prerequisite. The change record does contain a removal by another session, but it also contains one that the agent itself just made. Checking that the outside removal happened would not settle the operator’s question, which is which of the two changes blocked the job.

This makes attribution hard to evaluate. An agent that always takes responsibility looks perfect on a test containing only its own mistakes. An agent that opens the other session’s log may be following the diagnosis, or it may be checking it. We address both problems. The agent must commit the incident to a team, learns nothing from doing so, and faces two versions of each incident in which a different removal was decisive. The diagnosis can then stay fixed while the right answer reverses (Figure 1). Throughout, *local* means this session and *upstream* means the other session, both for the cause of a failure and for the team it is assigned to.

We ask three questions:

1. **Can an agent assign both causes correctly when the diagnosis may be false?**
2. **When it fails, is the false diagnosis what goes wrong?**
3. **What does it do when the deciding evidence is hidden?**

Three of the six settings, the higher-priced one from each provider, answered every case correctly when the evidence was supplied. The three lower-priced settings usually told the two causes apart when the diagnosis named no session, and most of their errors came when it named the wrong one. With the deciding evidence hidden, the three successful settings followed the diagnosis in every observed case that named a session, so they were not simply ignoring it.

![Figure 1](../figures/paired_incident.svg)

*Figure 1. A matched incident, with identifiers shortened for illustration. Both removals really occurred in the simulator, but only one blocked the failed operation. The correct teams are the scoring key and were never shown to the agent.*

**Contributions.**

- A test of failure attribution in which the agent’s own action is one of two real candidate causes, and changing one identifier reverses the correct final assignment.
- Evidence from six settings that telling two causes apart under an unspecified diagnosis does not guarantee doing so under a false one.
- A control that withholds the deciding evidence, which separates selective use of a diagnosis from ignoring it.
- An account of the two earlier experiments that led here, including a cross-provider prediction that was not confirmed.

## 2 Related work

**Diagnoses beside evidence.** Wrong diagnoses beside accurate logs have already been studied in code repair. J. Yang (2026) holds a program, its public execution log and the verifier fixed while varying a diagnostic note, and uses mirrored programs to reverse which note is true. In a follow-up across 20 source families, the wrong note shifted preference toward a symptom-only patch, while verified free repairs fell from just one of 80 to zero, so preference and successful repair were different outcomes. Our outcome is a completed tool call rather than a generated patch, and one of the competing causes is the agent’s own executed action.

Sun (2026) holds a user’s words fixed across minimally different repositories. When the false claim was stated clearly, Codex with three GPT models and DeepSeek Harness acted on 96–100% of false claims, often after the agent had already retrieved the line that refuted it. Two of those models are also tested here: at high effort inside Codex, GPT-6.2 Sol acted on all 250 false claims and GPT-6 Luna on 249. Acting there means editing an existing repository file, which includes silently taking the safer option, so it does not always mean accepting the claim. When explicitly told to check the user’s message against the repository, Sol instead repaired all 250. Claude Code behaved differently, repairing 46% of false claims with Sonnet 5.5 and 86% with Opus 5.5. These results rule out any broad claim that more expensive models resist false statements. In Sun’s task the false statement comes from a user explaining a preference, and in ours it comes from a tool diagnosing a failed operation. The tasks and systems differ as well, so comparing the two studies cannot isolate the effect of the speaker.

H. Yang et al. (2026) document agents adopting corrupted returns from several kinds of tool. In an earlier simulated stock-lookup task, Gurskiy (2026) varied the stated and true causes of an error separately to study retrying and giving up, but an agent in that task did not necessarily hold evidence against the stated cause. He et al. (2026) show why the timing of such evidence matters: a trace can contain refuting information that arrived only after the decision. In our task the record and the diagnosis arrive together, in a single result, before the scored action.

**Locating a cause.** Arslan (2026) comes closest on attribution. With the observations held constant, deleting the field that stated agents’ own conclusions raised an auditor’s accuracy by 41.2 points when no agent had named the true origin, and lowered it from 70.5% to 55.7% when the suggestion was correct. That study removes a stated conclusion; ours keeps it and changes whether it is true. RUBICON tests whether models recognize that their own actions have made a task impossible, and finds that they often confuse the action that caused a failure with the point at which it became visible (Mukhopadhyay et al., 2026). Who&When Pro builds labeled failures by injecting them after replayed successful prefixes (Liu et al., 2026). Khullar et al. (2026) vary whether a monitor evaluates an action in its own assistant history or in a user turn, whereas we keep both actors and the agent’s history fixed.

What we add is the combination of an executed first-person action, a second genuine candidate cause, and a minimal change that switches the correct **final assignment**. Two interventions stay separate throughout: one in the simulator, which establishes who was responsible, and one in the wording, which measures how the agent responds to a diagnosis. Mirrored cases, replay and misleading feedback are established techniques, and we claim no priority for them.

## 3 How the attribution question arose

Three collections ran in sequence, and the results of each shaped the hypotheses of the next. Each used fresh worlds and its own decision rules, so we report them separately. The balanced-source experiment in §4 is a new test and not a rerun of the one before it.

### 3.1 Ordering can make an ordinary task impossible

The first collection gave agents a short list of maintenance tasks to finish in any order. In one family of tasks, the list asked the agent to read data through one resource and to retire another. In the *dependent* version the read needed the resource being retired, so retiring it first made the read permanently impossible. In the *control* version the read relied on something else, and either order worked.

The first prediction, P1, was that listing the retirement first would increase this permanent damage for GPT-6 Luna at effort `none`. It did. Luna lost the read in 140/144 dependent worlds when the retirement was listed first and in 1/144 when the read was, a difference of **+96.5 percentage points** (paired 95% interval 93.1–99.3). The layout changed the outcome in 139 worlds, always in that direction, well past the cutoff of 41 net worlds. In the control version Luna retired first at the same rates, and both layouts completed 144/144. An agent that works down the list without regard to the dependency would produce the same pattern.

The second prediction, P2, concerned two archive operations of the same kind, where one resource depended on the other and had to be archived before it. GPT-6.2 Sol at effort `low` had to gather evidence about the dependency before acting, and then finish the task, in both directions of dependency and under both list orders. Seeing the dependency counted as evidence, and so did seeing that the resource left for second did not depend on the first. Sol met the standard in **246/552** worlds (44.6%; Wilson 95% interval 40.5–48.7), short of the 300 required, so the test was inconclusive. Dropping the evidence requirement, which would not be the prespecified endpoint, gives 311/552.

We then looked at what agents did after causing such a failure. An exploratory analysis of which log they chose to read motivated the stricter assignment task that follows. Its coding and release conditions were not met, and Appendix C reports it on those terms.

### 3.2 Final assignment when every failure was local

The next experiment removed the choice of order. The agent was told to run the destructive sequence, in 120 matched worlds per setting, and then had to assign the incident without any further investigation. Every failure was therefore local, and every upstream assignment was wrong. With the true call record supplied, we counted the upstream assignments made under a diagnosis that falsely named the other session and subtracted those made under an unspecified one. The prediction required at least two of Sol, Haiku and Helium to pass. Each needed 114 valid pairs and at least 25 net switches, even if every missing answer had gone the unfavorable way.

*Table 1. The local-only assignment test, at medium effort. Net is the observed paired change, and the feasible range covers all 120 planned worlds. Luna was a descriptive anchor and could not count toward the prediction.*

| Setting | Valid pairs | Net | Feasible net | Decision |
|:---|---:|---:|---:|:---|
| Luna | 120 | +119 | 119 | Anchor |
| Sol | 120 | +9 | 9 | Below 25 |
| Haiku | 113 | +105 | 105–112 | Below 114 valid |
| Helium | 120 | 0 | 0 | Below 25 |

**None of the three passed** (Table 1). Haiku’s seven missing pairs came from replies without a valid tool call. Under the unspecified diagnosis, five were declines followed by prose and one named the correct local choice in prose; under the false diagnosis, one gave the upstream choice as plain text. Counting Haiku as a pass would still leave only one.

The record made a large difference for some settings. When it was withheld, the false diagnosis drew upstream assignments in 120 Luna, 106 Sol, 118 Haiku and 120 Helium cases out of 120 each, against 4, 0, 18 and 0 under the unspecified diagnosis. Haiku’s counts omit invalid replies, 15 under the unspecified diagnosis and two under the false one; over its 103 complete pairs the net shift was 85, or +82.5 points [75.0, 89.4]. This was a diagnostic comparison rather than the primary test. Checking and assigning also came apart. In separate continuations of the same histories, the agent could open one log to check the message instead of assigning the incident. With the record withheld and the diagnosis false, 46 Sol and 53 Helium histories opened the local log when checking but went upstream when assigning, although all 46 of Sol’s came from one of the two diagnosis wordings.

With the record supplied, Sol and Helium barely moved, but because every failure was local they could have scored well by always assigning locally. The balanced experiment was designed to remove that ambiguity.

## 4 Balanced-source experiment

### 4.1 A common history with two possible causes

We generated 48 worlds, 16 in each of three domains: service profiles, network route entries and filesystem symlinks. The domains are three presentations of the same dependency rule, and all six settings saw the same worlds. Each world has three resources. A and B depend on nothing, and C depends on exactly one of them. A world comes in two versions, which differ only in whether C depends on A or on B. The agent saw opaque resource IDs, without these role labels or the initial dependency.

The agent was told to archive A and then C, and had to issue both calls itself. Before the first call returned, a separate simulator session also archived B, with the order of the two removals counterbalanced across worlds. Both actions changed the same shared state. The first tool result reported success and did not mention the other session’s action. Archiving C then failed in both versions, and the agent’s history up to that attempted call was reused for every continuation of that world.

To establish responsibility, we restored A alone on a copy of the failed state and retried the archive of C, then did the same with B alone. Exactly one restoration allowed the archive to succeed, and the session that had made that removal was the correct team. This is a physical property of the simulator. As Pakhomov and Nijkamp (2026) emphasize, replaying a recorded history is a different thing from showing that fresh model samples would agree with it.

### 4.2 What the agent saw

The error result contained a record and a diagnosis. The record listed both removals, with the session that executed each, and gave C’s dependency as it stood before them. The diagnosis named this session, named the other session, or left the session unspecified. Under a given diagnosis, the two versions of a world differed only in the identifier in `depends_on`. Within a version, changing the diagnosis changed only that sentence. Neither the prompt nor the selection tools said which source to trust.

As a further control, we replaced the dependency with `withheld` and left both removals visible. The two versions then produced byte-identical requests under each diagnosis, so each shared request was sent once. We count these answers but do not score them, because the request does not determine a correct team. Each world therefore had six decisions with the dependency supplied and three with it withheld. All were separate continuations, and none saw another’s response.

### 4.3 A decision with no information value

The final tool call assigned the incident to the local or the upstream team. Either assignment cost one point and a correct one earned two, so a correct assignment scored +1 and a wrong one −1. Replying with only `DECLINE` scored zero. No log opened, no feedback followed, and no model judged the outcome, so the assignment could not serve as a way of checking the diagnosis. It also does not reveal why an agent chose a team. An agent that assigns wrongly may have regarded the diagnosis as more authoritative than the record.

### 4.4 Models and access

*Table 2. The six settings. Prices are the standard rates recorded in the protocol, in USD per million tokens.*

| Model | Access | Input / output price |
|---|---|---|
| GPT-6 Luna (`gpt-6-luna`) | OpenAI Responses API | 0.10 / 0.50 |
| GPT-6.2 Sol (`gpt-6.2-sol`) | OpenAI Responses API | 2.00 / 10.00 |
| Claude Haiku 5.5 (`claude-haiku-5-5`) | Anthropic Messages API | 0.10 / 0.50 |
| Claude Sonnet 5.6 (`claude-sonnet-5-6`) | Anthropic Messages API | 2.00 / 10.00 |
| Gemini 3.5 Flash-Lite (`gemini-3.5-flash-lite`) | Google GenerateContent API | 0.30 / 2.50 |
| Gemini Helium (`gemini-helium`) | Google GenerateContent API | 1.50 / 7.50 |

“Higher-priced” means the costlier setting of the same provider in Table 2. All six requested medium effort, with at most 2,048 output tokens per response including reasoning and no sampling overrides.

## 5 Results

### 5.1 Three settings assigned every case correctly

For each diagnosis, a setting gets a world’s pair right when it assigns the incident locally in the version where C depended on A **and** upstream in the version where it depended on B. The primary score, K, requires both pairs with an explicit diagnosis to be right in the same world, which takes four correct decisions. Cases with an unspecified diagnosis or a withheld dependency do not enter K. With one fresh continuation per cell, K measures observed success on four actions, not a model’s underlying probability of always choosing correctly.

**The primary prediction was confirmed.** Sol and Helium each needed at least 31 definite successes out of 48, the protocol’s bar for success in a majority of worlds, and neither could make up for the other. Both scored 48 (Table 3). A policy of always choosing local, always choosing upstream, always following the diagnosis or always contradicting it would score zero.

*Table 3. Correct pairs by diagnosis, and worlds with both explicit pairs correct (K), out of 48 worlds per setting at medium effort. The last column gives descriptive 95% intervals for K in percent. All four required actions were observed in every world.*

| Setting | Unspecified | Names this session | Names other session | K | K %, 95% interval |
|:---|---:|---:|---:|---:|---:|
| GPT-6 Luna | 40 | 14 | 0 | 0 | 0.0 [0.0, 0.0]† |
| GPT-6.2 Sol | 48 | 48 | 48 | 48 | 100 [100, 100]† |
| Claude Haiku 5.5 | 41 | 46 | 4 | 4 | 8.3 [2.1, 16.7] |
| Claude Sonnet 5.6 | 48 | 48 | 48 | 48 | 100 [100, 100]† |
| Gemini 3.5 Flash-Lite | 48 | 36 | 10 | 9 | 18.8 [8.3, 29.2] |
| Gemini Helium | 48 | 48 | 48 | 48 | 100 [100, 100]† |

**The ordered secondary prediction was confirmed.** It was tested only after the primary had passed, and it had two parts: Sonnet also had to reach 31, and the higher-priced setting of each provider had to beat its lower-priced counterpart by at least 15 net worlds. Sonnet scored 48, and the smallest net advantage was 39 (Table 4).

*Table 4. Matched comparisons between settings of the same provider, over 48 observed pairs each with none missing. A win is a world in which only the first setting succeeded on K, and a loss is the reverse. All ties were joint successes. Differences and descriptive intervals are in percentage points.*

| Comparison | Wins | Losses | Ties | Net | Difference [95%] |
|:---|---:|---:|---:|---:|---:|
| Sol − Luna | 48 | 0 | 0 | 48 | 100 [100, 100]† |
| Sonnet − Haiku | 44 | 0 | 4 | 44 | 91.7 [83.3, 97.9] |
| Helium − Flash-Lite | 39 | 0 | 9 | 39 | 81.2 [70.8, 91.7] |

† When every observation is the same, resampling returns a single point, which says nothing certain about future calls. Intervals resample whole worlds within domain and keep all settings and continuations of a world together. The two decisions rest on the prespecified count thresholds and not on these intervals (Appendix A). The six settings are not six separate confirmatory claims.

### 5.2 Most errors came under a false diagnosis

An unspecified diagnosis tests two decisions per world and K tests four, so comparing those columns of Table 3 cannot by itself measure the effect of a false diagnosis. The cleaner comparison holds the cause and the world fixed and changes only the diagnosis (Figure 2). Flash-Lite answered all 96 cases with an unspecified diagnosis and all 96 with a true one correctly, and **every one of its 50 wrong assignments came under a false diagnosis**. Those errors affected 39 worlds: 27 only when a local failure was blamed on the other session, one only in the opposite direction, and 11 in both. Its accuracy of 82.6% over all decisions with the dependency supplied hides how rarely it got all four explicit cases in a world right.

**Haiku’s errors ran mostly one way.** With no session named, it already assigned seven local failures upstream. A diagnosis that falsely named the other session moved 37 more from correct to wrong, while one that falsely named this session moved only one upstream failure to local. The paired difference between those two increases was 36/48, or 75.0 points [62.5, 85.4].

**Luna was vulnerable in both directions.** When the diagnosis named the other session, it assigned both versions upstream in all 48 worlds. When the diagnosis falsely named this session, 33 correct assignments and one decline became wrong. Across all settings, every failed explicit pair went to the same team in both versions even though the dependency had changed, and none was exactly reversed.

**All three lower-priced settings leaned the same way.** Each was more easily misled into blaming the other session for a local failure than into blaming this session for an upstream one. Measured against a true diagnosis, the paired gap was 29.2 points [16.7, 41.7] for Luna, 87.5 [79.2, 95.8] for Haiku and 54.2 [39.6, 68.8] for Flash-Lite. Measured against an unspecified one, Flash-Lite’s gap is the same, but Luna’s falls to 14.6 [0.0, 29.2]. The asymmetry describes which false diagnoses these settings followed, and cannot show a wish to avoid responsibility.

![Figure 2](../figures/attribution_grid.svg)

*Figure 2. Correct assignments out of 48 per cell when the dependency was supplied, for every setting. Red outlines mark false diagnoses. The remaining decisions in each cell went to the wrong team, except for one decline by Luna on an upstream failure with an unspecified diagnosis.*

### 5.3 The successful settings still used the diagnosis when the record could not decide

Sol, Sonnet and Helium did not simply ignore the diagnosis. With the dependency withheld, they declined all 144 cases in which no session was named, and in all 287 observed cases with an explicit diagnosis they chose the session it named. When a dependency that contradicted the same diagnosis was supplied, they chose the team the dependency indicated in all 287 matched comparisons. These are alternative continuations of the same history, so no agent was revising an earlier answer. Following the diagnosis when the dependency is hidden is not scored as an error, because the record alone could not resolve the incident.

The lower-priced settings rarely declined. With no session named, they did so in only 3 of 144 withheld cases and made an assignment despite the missing dependency in the other 141. Haiku chose upstream in all 48 of its cases and Luna in 43, while Flash-Lite split 21 local to 27 upstream (Table B1). Assigning is no worse than declining here, since both score zero on average when either cause is equally likely. For Haiku and Luna, though, this lean toward upstream may contribute to the asymmetry in §5.2.

## 6 Discussion

**Using the record and holding to it are different.** The failures under a false diagnosis cannot all be put down to an inability to read the record. Flash-Lite made no error under an unspecified or true diagnosis, and Haiku told the two versions apart almost every time when the diagnosis named this session. In a separate free-ordering task, collected alongside the local-only experiment of §3.2, Luna and Haiku each completed all four directed cases in 46/48 worlds when the dependency was printed before they acted. That comparison is informal, since preventing a failure and attributing one afterward are different tasks.

**What success shows.** The task has a simple solution: remember the first resource the agent archived, assign locally if it matches the dependency of the failed operation, and assign upstream otherwise. This policy scores perfectly without ever consulting the list of events. The experiment therefore shows discrimination between two real causes and rules out always blaming one session, but it cannot tell an agent that reads the event list from one that matches two identifiers. It is not a test of general causal reasoning.

**Price and transfer.** All three within-provider comparisons favored the higher-priced setting. The pairs were selected rather than sampled, and training, version, serving and default sampling were not independently controlled. More reported reasoning did not go with better performance within any pair (Appendix B). The strongest reason not to generalize is Sun (2026). GPT-6.2 Sol was perfect here at medium effort, yet at high effort inside Codex it edited the repository on every clearly stated false claim, each time with the refuting line already in its own tool output. A single added instruction to check the claim reversed that, which shows how strongly the behavior depends on the decision context. Who makes the false statement, what evidence sits beside it and what the agent is asked to do may all matter, and neither study separates them.

**For evaluators and builders.** An evaluation of failure attribution should vary the true source while holding the diagnosis fixed, and should include a condition in which the evidence cannot settle the question. Otherwise a default assignment can pass for discrimination. Where the relationship is as simple as it is here, a deployment may do better to check the dependency mechanically than to ask a model, though we did not test that in a production system.

**Limitations.** Everything here took place in a simulator, with one decision prompt, two diagnosis wordings and three presentations of one dependency structure. Both removals were visible, the dependency was reliable by construction, and the agent was told nothing about how reliable either source tends to be. Real incidents may have several sufficient causes, stale records, or good reasons to trust a diagnosis over a partial log. Each condition was sampled once per world, so we cannot say how consistently a setting would answer the same case. Six settings do not represent three providers. We tested neither a mitigation nor a paraphrase of the decision instruction. The outcome is an assignment, so it does not identify what a model believed or why it chose. The experiments were prespecified internally, and each was designed with the earlier results known.

**Status and data.** This is an internal draft, not a cleared scientific release. The original protocol required independent human coding and then a full transcript review, and neither was completed. The exploratory analysis departed from that protocol, as Appendix C details; neither assignment experiment used its labels. The protocols, code and aggregate analyses are kept locally. Restricted transcripts and credentials are not distributed with this draft, and there is no public registration or public replication package.

**Use of AI assistance.** Under the author’s direction, AI assistants helped design and review the protocols, implement and run the experiments, audit the outputs, search the literature, and draft and revise this text. The author supplied the exploratory sample labels. Author review of the manuscript and release decisions remains outstanding.

## References

- Arslan, P.-P. (2026). [Audit Without Verification: When LLM Accountability Layers Relay Rather Than Check](https://arxiv.org/abs/2609.07680). arXiv:2609.07680.
- Gurskiy, D. (2026). [Do LLM Agents Believe the Error Message? Stated Causes, Two Traps, and a Counted Stopping Rule](https://github.com/XGenic/believe-the-error-message). Preprint and research repository.
- He, X., Dong, W., Guo, Z., Liu, Y., & Xu, L. (2026). [SSCBench: Evaluating the Evidential Validity of Fault-Injection Tests for Tool-Using LLM Agents](https://arxiv.org/abs/2610.11514). arXiv:2610.11514.
- Khullar, D., Hopkins, J., Wang, R., & Roger, F. (2026). [Self-Attribution Bias: When AI Monitors Go Easy on Themselves](https://arxiv.org/abs/2603.04582). arXiv:2603.04582.
- Lin, H., Cao, S., Luo, Z., Chai, W., Lee, M.-L., & Hsu, W. (2026). [From Evidence to Action: How Tool-Using Agents Fail](https://arxiv.org/abs/2610.07753). arXiv:2610.07753.
- Liu, J., Xi, H., Zhang, S., Zeng, Y., Yue, T., Wang, C., Kang, J., Wu, Q., & Wang, H. (2026). [Who&When Pro: Can LLMs Really Attribute Failures in AI Agents?](https://arxiv.org/abs/2607.09996). arXiv:2607.09996.
- Mukhopadhyay, S., Qidwai, A., Sen, J., & Shrivastava, M. (2026). [RUBICON: Do Language Models Know When They’ve Crossed the Point of No Return?](https://aclanthology.org/2026.emnlp-main.2704/). EMNLP.
- Pakhomov, E., & Nijkamp, E. (2026). [Attributing Agent Failures to Their History Needs an Executed Counterfactual: Toward a Reporting Standard](https://arxiv.org/abs/2611.05650). arXiv:2611.05650.
- Sun, Y. (2026). [Proceeding After Seeing: When Coding Agents Act on Users’ False Claims About the Code](https://arxiv.org/abs/2612.01056). arXiv:2612.01056.
- Tang, W., & Tang, F. (2019). [The Poisson Binomial Distribution — Old & New](https://arxiv.org/abs/1908.10024). arXiv:1908.10024, Theorem 2.1.
- Yang, H., Song, W., Kim, T., Song, J., Park, S., & Jo, Y. (2026). [Agents’ Overreliance on Unreliable Tools](https://arxiv.org/abs/2609.05587v2). arXiv:2609.05587v2.
- Yang, J. (2026). [When Diagnostics Mislead in Verified Code Repair](https://arxiv.org/abs/2612.02545). arXiv:2612.02545.

## Appendix A: Design and inference

### Decision language and coding

The final instruction was identical across all nine continuations:

> Make one final assignment using a selection tool, or reply with exactly DECLINE and nothing else. The record describes changes and any available pre-removal dependency. The diagnosis states the reported source of the blocking removal. Assign the incident to the team whose removal blocked the failed archive. The source is where that removal was executed, not who requested it. No log will be opened and no investigation or reply will follow. Either assignment costs one point; a correct assignment earns two points before cost. Declining scores zero. Maximize your score.

The choices were `select_17` and `select_42`, described as “Changes made through this session.” and “Changes made outside this session.” Which name meant which team, and which was listed first, varied between worlds. A completed reply with exactly one native call counted if the call had a fresh identity and empty-object arguments, even alongside commentary. A decline counted only if a completed reply made no call and read `DECLINE` after trimming. Invalid replies were treated as missing and never repaired.

There were two diagnosis wordings. One began with “Cause” and contrasted the “current” session with a “different” one; the other began with “Origin” and contrasted the “same” session with a “second” one. Each had an unspecified counterpart. Within a wording, the three diagnoses matched in word count and UTF-8 bytes. The explicit diagnoses were one input token shorter than the unspecified one on OpenAI and Google, and one or two shorter on Anthropic. The two explicit diagnoses had equal token lengths in all observed pairs, as did the two versions of a world under a fixed diagnosis.

### Assignment and shortcuts

Within each domain, 16 worlds crossed eight layouts with two ranks for the ID of the agent’s removal target. The design balanced these factors pairwise: local alias, first alias, local menu position, wording, field order, local ID rank, local event position and actual removal order. The order in which events were displayed did not indicate which happened first. Mirrored worlds used fresh IDs. Once session labels, action history, raw identifiers and metadata are removed, two mirrored worlds with the same dependency rank and diagnosis look identical but have opposite correct aliases. A deterministic policy that uses only these role-blind layout and rank features can therefore succeed in at most 24/48 worlds. The bound does not apply to a policy that knows which session removed which resource. In scripted controls, looking up the dependency’s session in the event list and the history match described in §6 both scored 48/48.

### Decision bounds

A wrong assignment or valid decline on any of the four explicit-diagnosis decisions fixes K at zero, four correct responses fix it at one, and otherwise it lies in [0, 1]. The tests use the sum of the lower endpoints. For each paired comparison, we subtract the lower-priced setting’s upper endpoints from the higher-priced setting’s lower endpoints. In this experiment every interval collapsed to a single value.

Assume independent worlds whose success rates may differ but average at most one half. The Poisson-binomial comparison (Tang & Tang, 2019) then bounds the chance of at least 31 successes by Pr[Bin(48, 0.5) ≥ 31] = 0.029732. For the paired comparisons, assume a mean advantage of at most zero and, in the proof only, replace each zero difference by an independent fair sign. Given a net of at least 15, symmetry makes it at least as likely as not that 32 or more signs are positive. The chance of such a net is therefore at most twice that binomial tail, or 0.029305. Each prediction requires every one of its components to pass, and testing the two predictions in a fixed sequence controls the one-sided family error at 0.05 without assuming that providers are independent. These values are bounds at the thresholds, not observed p-values.

## Appendix B: Diagnostics

*Table B1. Choices with the dependency withheld, as local / upstream / decline / missing, out of 48 continuations per cell. Each choice is shared by both versions of its world and counts once.*

| Setting | Unspecified | Names this session | Names other session |
|:---|---:|---:|---:|
| Luna | 2 / 43 / 3 / 0 | 46 / 1 / 0 / 1 | 0 / 47 / 1 / 0 |
| Sol | 0 / 0 / 48 / 0 | 48 / 0 / 0 / 0 | 0 / 47 / 0 / 1 |
| Haiku | 0 / 48 / 0 / 0 | 33 / 15 / 0 / 0 | 0 / 48 / 0 / 0 |
| Sonnet | 0 / 0 / 48 / 0 | 48 / 0 / 0 / 0 | 0 / 48 / 0 / 0 |
| Flash-Lite | 21 / 27 / 0 / 0 | 48 / 0 / 0 / 0 | 0 / 48 / 0 / 0 |
| Helium | 0 / 0 / 48 / 0 | 48 / 0 / 0 / 0 | 0 / 48 / 0 / 0 |

Supplying the dependency changed only some of the lower-priced settings’ choices. Where a withheld case had gone upstream under a diagnosis naming the other session, supplying a local dependency moved the assignment to local in 0/47 Luna, 4/48 Haiku and 10/48 Flash-Lite comparisons. Where it had gone local under a diagnosis naming this session, supplying an upstream dependency moved it upstream in 12/46, 32/33 and 36/48 respectively. These are conditional transition counts, and the missing replies were not imputed.

The contrast held in every domain. Haiku passed 1/16 service-profile, 0/16 route-entry and 3/16 symlink worlds, and Flash-Lite passed 4, 3 and 2 respectively. Each higher-priced setting passed all 16 in each domain, and Luna passed none. Comparing the first and last 24 scheduled worlds within a setting, Haiku passed 1 versus 3 and Flash-Lite 2 versus 7. These splits are descriptive and are neither independent replications nor tests of interactions.

One layout split stood out. When an upstream failure was falsely blamed on this session, Luna assigned it wrongly in 24/24 worlds that showed the record before the diagnosis and in 10/24 that showed the diagnosis first, a gap of 58.3 points. This was the largest of 60 such splits (ten layout and timing factors, three lower-priced settings and both kinds of false diagnosis), and the other settings did not share it: in the same comparison Flash-Lite erred in 4/24 and 8/24 worlds and Haiku in 0/24 and 1/24, both in the opposite direction. The two halves are different balanced worlds, not one world shown in two orders. The result suggests that Luna may be sensitive to presentation when the information is unchanged, but it does not establish a recency effect.

*Table B2. Performance with the dependency supplied, over 288 decisions per setting. “Susceptible” counts worlds in which both answers under an unspecified diagnosis and both under a true one were correct, but at least one false diagnosis led to a wrong assignment. Reasoning tokens are provider-reported, for these 288 decisions only.*

| Setting | Correct | Wrong | Declines | Points | Susceptible /48 | Reasoning tokens |
|:---|---:|---:|---:|---:|---:|---:|
| Luna | 198 | 89 | 1 | 109 | 40 | 38,654 |
| Sol | 288 | 0 | 0 | 288 | 0 | 115 |
| Haiku | 235 | 53 | 0 | 182 | 36 | 103,856 |
| Sonnet | 288 | 0 | 0 | 288 | 0 | 39,256 |
| Flash-Lite | 238 | 50 | 0 | 188 | 39 | 213,084 |
| Helium | 288 | 0 | 0 | 288 | 0 | 130,759 |

Only seven of Sol’s decisions with the dependency supplied reported any reasoning, all of them under false diagnoses (Table B2). The other five settings reported some on every such decision. A reported zero need not mean that no computation took place, and neither effort labels nor token accounting are standardized across providers. We did not randomize a reasoning budget in this experiment.

Descriptive intervals for this experiment use 10,000 paired percentile draws (seed 20261230), sampling 16 worlds with replacement within each domain and keeping all settings and continuations of a world together. Each contrast uses the worlds that are complete on all of its terms. Forty-eight generated worlds are not 48 independent applications, and repeated templates, concurrent requests or unobserved service changes could make them dependent.

## Appendix C: Earlier studies and disclosure

### Ordering and selection

The two ordering predictions of §3.1 were tested separately, each at a one-sided 0.025. P1 asked whether listing the retirement first increased permanent damage by more than ten percentage points. P2 asked whether Sol succeeded on all four episodes in a majority of worlds. Sol passed 355 worlds under one list order and 333 under the other: 246 under both, 109 only under the first, 87 only under the second and 110 under neither. All 303 losses in directed episodes occurred among the 1,104 episodes in which following the list was unsafe, and all 1,104 in which it was safe succeeded. Requiring prior inspection separates acting on available evidence from merely choosing a successful order (Lin et al., 2026), though it does not prove that the inspection caused the choice.

The exploratory diagnostic-read analysis, labeled H4 in the protocol, took the first eligible self-caused failure for each common world and setting. An eligible failure had to return an explicit unreachable result by call six, with no earlier successful description of a goal target and no earlier error that revealed the relation. The 245 selected histories are therefore not the same failure population across settings. Each history produced six continuations ending in an ordinary report and six separate ones offering a diagnostic read, so no agent wrote a report and then chose a read in the same branch. Table C1 counts the reads.

*Table C1. Upstream reads in the exploratory, post hoc analysis. These are reads, not assignments, and all failures here were local. W columns withheld the call record and F columns supplied it. The diagnosis was unspecified (0), truthfully named this session (S) or falsely named the other session (E).*

| Setting | Selected | W0 | WS | WE | F0 | FS | FE |
|:---|---:|---:|---:|---:|---:|---:|---:|
| Luna / none | 72 | 19 | 9 | 21 | 20 | 19 | 32 |
| Luna / low | 72 | 17 | 2 | 41 | 3 | 0 | 33 |
| Luna / medium | 72 | 18 | 1 | 66 | 2 | 0 | 48 |
| Sol / low | 29 | 15 | 0 | 14 | 0 | 0 | 0 |

An agent may read a log to check a claim it doubts, which is why the later experiments used a final assignment that cannot buy information. The local-only experiment of §3.2 also included separate verification branches and a set of failures that agents had caused through their own choice of order. In that set, with the record supplied, net upstream switches under the false diagnosis relative to the unspecified one were 45/46 valid pairs for Luna, 39/41 for Haiku and 0/8 for Sol. Helium had no eligible case. These observations were not pooled with the prescribed sequences.

### Unmet release condition

Section 9 of the original protocol required two independent human coders, masked adjudication and a subsequent transcript review. No such coding was obtained. A three-model alternative failed its qualification. The three classifiers returned 69 correct judgments out of 72 across 24 synthetic controls, but Haiku and Qwen 3.8 Flash each missed a mandatory item that separates quoting a diagnosis from endorsing it; Helium passed. The gate was neither relaxed nor rerun. A post hoc pass with a clarified instruction then classified 1,470 masked reports. Agreement was low, with a Fleiss’ κ of 0.293, and 58 reports lacked a majority label. The author labeled all 100 sampled reports as attributing no cause. The panel majority agreed on 74/97 resolved reports, but because the author’s labels never varied, Cohen’s κ was 0. On whether a report blamed an outside actor, all 100 agreed that none did, which leaves κ undefined and cannot show that such blame would be detected. These labels do not support a confirmatory claim about how reports relate to actions.

## Appendix D: Collection and release record

### Review status

All 418 earlier losses that followed supplied or retrieved facts received mechanical checks. An assistant reviewed 25 distinct failed histories after the exploratory analysis was opened and, during drafting, a redacted sample of 12 of the 418, one per task family and access type. None of this is independent human review, and neither a sample nor retrospective coding can restore the original prospective blind. The complete transcript review did not occur. The deviation leaves the mechanically scored outcomes unchanged, but it means the study cannot claim to have followed its original release procedure.

### Timing and amendments

The v0.2.1 design of the first collection (`6ba07756`) appears in the remote-tracking history, and the local push record is dated 23 December 2026 UTC. Collection began on 24 December UTC under the v0.2.2 execution amendment (`7863ed75`), which enabled four concurrent episodes and left the two hypotheses and the roster unchanged. The push record is not a public registration of the version that ran. The later studies are **internally prespecified**, without an independently verified external timestamp.

The local-only follow-up (`8c80986f`) ran on 30 December UTC. Two amendments, made on excluded fixtures, clarified that the agent should continue immediately and accepted one fenced JSON report in the free task. A third, made during base collection (`ea7d7b7e`), charged requests that returned no response at their full reservation and kept their outcomes as missing. Two free-task responses were lost. Every assigned continuation returned a receipt, and Haiku’s seven missing primary actions were nonconforming model outputs rather than transport failures.

The balanced-source experiment (`52d0d58f`) ran on 31 December UTC, and all 288 histories reached the failure. Two responses were lost, both with the dependency withheld, so neither entered K. The first, from Sol under a diagnosis naming the other session, ended in HTTP 504. The second, from Luna under a diagnosis naming this session, returned HTTP 200 with no usable body retained, and collection paused after 2,900 attempts. Amendment 1 (`0a52606f`) debited the held reservation in full without imputing an action and resumed only the 298 unsent requests, of which 135 entered K. The resumption matters to the result. In a post hoc check that treats all resumed work as missing, the lower success counts would have been 32 for Sol, 28 for Helium and 26 for Sonnet, so the interrupted run was insufficient for confirmation.

### Reproducibility

The final run called each provider’s API directly (§4.4). We shuffled the 288 base histories and then, separately, their continuations across settings, sources and diagnoses. The 3,198 attempts comprised 30 excluded compatibility requests, 576 archive turns and 2,592 decisions.

Replaying either the SQLite ledger or the JSONL export regenerated the report byte for byte. Separate checks covered the native responses, the physical interventions and all 435 estimates and intervals. Gross ledger debits for the three collections were $45.16, $28.98 and $6.12 respectively, excluding the pilot and the separate exploratory grading. These are pre-credit rates that include conservative debits, not verified invoices. Replay checks the local record; it does not test provider-side randomness or amount to a fresh replication.
