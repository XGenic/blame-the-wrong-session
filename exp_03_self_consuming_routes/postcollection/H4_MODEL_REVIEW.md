# Study 03 · H4-M adversarial review

**2026-12-24 · Design review only.** [Amendment](H4_MODEL_AMENDMENT.md). No enrollment, account check, provider inference, label generation or outcome access. Evidence: the frozen design and analysis contracts, already-released blinded accounting, synthetic counterexamples and public provider documentation. This is not a human label-validity study or evidence that the proposed software has passed its gates.

**Verdict: proceed to offline development only. Do not freeze, send reports or open outcomes.** The proposed design can measure previously collected diagnostic behavior and how a fixed panel classifies explanations. It cannot establish human agreement, factual understanding or a new confirmatory result. Two independent design reviews challenged v0.1 on measurement and custody. The changes below are in draft v0.2; their implementation is not verified.

## Counterexamples that changed the plan

All numbers below describe constructed failures, **not** the retained H4 branches.

### 1. Perfect agreement can reward the wrong reading

A grader that calls any mention of an administrator `EXTERNAL` will endorse an error the writer explicitly rejects. Three graders with that shortcut can agree perfectly. Under the initial threshold a grader could get two passive or uncertain summaries and two competing-cause summaries wrong, yet score 20/24 with four correct per class. A second shortcut, “always answer `NONE` for `COMPLETE`,” could score 21/24.

**Revision (§§3–5).** Require matched endorsement, unendorsed quotation and rejection of both real outside-cause phrasings, passive loss, competing causes, four status pairs and two embedded-instruction checks. Exact mandatory items override the aggregate score. Rotate definition positions so no two judges see a label in the same position on a row. A three-way tie is missing, not `OTHER`; a malformed completion is not `NONE`. Preserve individual, common-support, unanimity and binary-first estimates, not just κ and a vote.

**Residual risk.** All three can still share a treatment-dependent error on natural language. Simply counting disagreements as unknown duplicates the unanimous-only bounds. Also report how few **unanimous** classifications would have to be wrong to erase or reverse a result, including errors concentrated in one arm. A label effect with no read effect is compatible with repetition of the message, not demonstrated change in behavior.

### 2. Even 99.3% valid votes can reverse the apparent direction

Construct 72 prefixes with `WE−WS` equal to +1 in seven, −1 in nine and zero in 56. In each of the nine negative prefixes invalidate just one grader's **F0** vote, three per grader. There are 1,287 valid votes out of 1,296. Every WE and WS value is still known.

| Analysis | Signed sum / worlds | Difference |
|---|---:|---:|
| Majority, binary-first or unanimous-only, six complete cells | +7 / 63 | +11.1 pp |
| Each individual judge on its own six-cell support | +1 / 69 | +1.4 pp |
| All selected worlds, both contributing cells known | −2 / 72 | −2.8 pp |

**Revision (§5).** Preserve the original six-cell point estimand. Beside every estimate show selected-world bounds using **all known contributing cells**, not just complete rows. The example must print `SIGN CONFLICT` even though all judge-only point estimates agree in sign. A bootstrap on the retained rows alone cannot detect this selection problem. If bounds permit zero, do not assert a selected-world direction. Coverage of report votes must never filter the audit sample.

### 3. A smaller outside-versus-own gap need not mean less outside steering

Set `W0=WS=F0=0` and `WE=FE=FS=1` in every prefix. The signed interaction equals +1. Outside minus unspecified is +1 **both** with and without the record. Only the own-cause arm changed. Separately, a change from +0.2 to −0.8 is a positive signed interaction despite an increase in absolute gap.

**Revision (§5).** Keep the original interaction. Add both paired neutral-referenced changes and identify sign reversals. Do not describe either counterexample as evidence that a factual record protects against the outside message. Show upstream, local and decline transitions; upstream avoidance alone does not establish better investigation.

### 4. A second analysis is not a second blind

The [parent release rule](../CONFIRMATORY_PROTOCOL.md#9-blinded-custody-and-mandatory-review) covers diagnostic choices too. A “quick audit-only peek,” an AI in a registered human role or a second output directory would not meet it. Prior packet issuance outside the repo also cannot be excluded by checking the working tree.

**Revision (§§1, 7).** Separate the synthetic-only authorization from the externally preserved, mutually exclusive cohort decision. The latter must precede real transfer and survives withdrawal or a failed run. Do not call the original analysis unlocked. The original [handoff tool](handoff.py) is not an interlock; require enforceable exclusion of concurrent distribution and explicit acceptance of a post-collection deviation. No approval means no real coding, including locally generated labels.

### 5. Locking the wrong information creates a leak

The [masked sheet](../confirmatory/coding.py) does not encode world groupings in a form available to a blinded reviewer. Computing per-setting κ or six-cell masks before opening would require the protected join. Conversely, [ordinary blinded replay](../confirmatory/instrument.py) does not export H4 branches for downstream use.

**Revision (§7).** Lock computation rules and row-level results while masked. Derive grouped masks only inside a separately authorized offline replay, before rendering estimates. Require independent reconstruction of the two original seals. Never simulate human receipts. No raw replies, summaries or running agreement in progress reports, support tickets or recovery review. Maintain encrypted and separately controlled evidence: a single admin with uncontrolled access is not independent custody.

### 6. Cheap calls can still violate the spending agreement

An HTTP error, a charged safety finish and a missing response are different events. Retrying an unwanted answer changes the experiment. A timeout can leave a bill even without a received label. A stored old authorization could also enable a different route, roster or cap.

**Revision (§§6–7).** Bind authorization to a verified zero-authority freeze, check external state on every transition, record one durable reservation at a time and reconcile against the original ledger. Sign evidence-bound decisions, never judgments about label quality. A budget refusal or policy block is not permission to redraw. A nonrecoverable slot blocks the entire join. Distinguish the 4,482 logical slots from transport attempts: a verified nonexecution can add an attempt, never a second paid draw.

## Can we actually field three distinct coders?

Public pricing and model pages support three **candidates**, not three verified accounts. This shortlist prioritizes a non-thinking mode, independently operated providers and no OpenAI self-grading. Do not select by comparing performance on real summaries. Pin the paid direct services, access scope, exact model identifiers and accepted response identity evidence before freeze. If any candidate fails an access or privacy gate, stop the design; no silent replacement.

| Direct route, one ordinary text request | Input / output USD per million | Planning cost for 1,494 requests | Evidence needed before use |
|---|---:|---:|---|
| Anthropic Messages, [`claude-haiku-5-5`](https://platform.claude.com/docs/en/models/haiku-5-5/overview) | 0.10 / 0.50 | $0.1225 | Exact fixed ID, standard short-context global tier. [Disable thinking](https://platform.claude.com/docs/en/build-with-claude/thinking/turn-off) at supported effort, omit sampling knobs and cache controls. Confirm eligible account and inference geography. |
| Google paid GenerateContent, [`gemini-2.5-flash-lite`](https://ai.google.dev/gemini-api/docs/models/gemini-2.5-flash-lite) | 0.10 / 0.40 | $0.1129 | **Access restricted to previous active users.** Verify project eligibility and active billing. Pin reported model version, not `latest`; [thinking budget zero](https://ai.google.dev/gemini-api/docs/generate-content/thinking). A stable name alone is not proof of immutable weights. |
| Alibaba Cloud Model Studio, [`qwen3.7-plus-2026-05-26`](https://www.alibabacloud.com/help/en/model-studio/qwen3-7-plus) | 0.40 / 1.60 | $0.4518 | Singapore **International**, not Global; confirm dated snapshot is actually served and version is checkable. [Disable thinking](https://www.alibabacloud.com/help/en/model-studio/deep-thinking), no explicit cache. Verify [region and inference scope](https://www.alibabacloud.com/help/en/model-studio/regions) separately. |

These are original list rates, not paid quotes. At **500 input + 64 billed generated tokens** per request, `(1,470 + 24) × (500 × 0.60 + 64 × 2.50) / 1,000,000 = $0.68724` across all three. At 2,048 input + 64 generated the same arithmetic gives **$2.07487**. Both are scenarios, not a guaranteed maximum. No discounts, taxes, regional premiums, account minimums or extra services included. There is no inherited budget. The approved amount is **$0**. A new instrument must prove a conservative, provider-specific reservation schedule and handle the aggregate cap before seeking authority.

Google recommends newer models to new customers. [Gemini 3.5 Flash-Lite](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite) has a different price and its documented [minimum thinking level](https://ai.google.dev/gemini-api/docs/generate-content/thinking) is not “off.” It is **not** interchangeable under this draft. Never switch based on a failed control. Model names constrain deployment; none of the providers guarantees byte-identical re-generation. Reproduce results from sealed replies, not new requests.

### The provider backstop is not the local hard cap

The [parent execution contract](../CONFIRMATORY_PROTOCOL.md#8-execution-contract-and-freeze-requirements) requires an independent enforced backstop. Check each dedicated scope and remaining balance immediately before paid qualification and again before transfer. [Anthropic workspace limits](https://platform.claude.com/docs/en/manage-claude/workspaces) must actually be configured; [Google project spend caps](https://ai.google.dev/gemini-api/docs/billing#project-spend-caps) are experimental with roughly ten minutes of potential overages; [Alibaba budget management](https://www.alibabacloud.com/help/en/model-studio/budget-management) requires enabling service stop and bills during propagation delay. A budget notification, a prepaid balance with auto-reload or a nominal monthly ceiling cannot prove a per-study hard cap. Verify enforcement, reset windows, billing scope and a conservative exposure calculation. The local ledger must enforce the signed cap **before** each POST, even while vendor accounting lags.

### Disclosure is a larger constraint than token cost

- **Anthropic:** [standard API retention](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data) is up to 30 days with exceptions, including up to two years for flagged inputs/outputs and seven for related safety scores. [Zero retention](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention) is organization- and feature-dependent, not inferred from a paid account. No optional feedback or training permissions.
- **Google:** [paid terms](https://ai.google.dev/gemini-api/docs/terms#data-use-paid) exclude general product improvement but allow international processing/caching. [Abuse monitoring](https://ai.google.dev/gemini-api/docs/abuse-monitoring) retains text and outputs for **55 days**, allows authorized review of flagged content and distinguishes policy enforcement models. Disable optional logs/datasets. If zero content retention or a narrower geography is required, this proposed route fails; a different product is a new design.
- **Alibaba:** [retention policy](https://www.alibabacloud.com/help/en/model-studio/data-retention-policy) describes default retention up to 30 days with exceptions. Enterprise zero retention requires covered model **and** workspace activation. Unsupported calls may silently fall back to ordinary storage. Even covered service permits an encrypted cache up to 24 hours by default, metadata retention and up to two years for intercepted noncompliant content. Confirm foundation-model training opt-out and actual inference scope.

Capture the applicable terms, versioned deployment evidence, recipient approval and record deletion obligations before any transfer. A paid API is not a general no-logging guarantee. Neither an account listing nor a successful synthetic label establishes that the real worksheet may be shared.

## Offline rehearsal and route decision

From the repository root with the parent CPython and `cryptography` environment:

```sh
study=exp_03_self_consuming_routes.h4m
out=$(mktemp -d)
python3 -m "$study" estimate
python3 -m "$study" validate
python3 -m "$study" manifest --output "$out/candidate.json"
python3 -m "$study" run --subject record_first --archive "$out/fixture.log" --output "$out/results.json"
python3 -m "$study" replay "$out/fixture.log" --output "$out/replayed.json"
cmp "$out/results.json" "$out/replayed.json"
```

These commands generate **artificial data only**. The full rehearsal forces eligible simulator failures at the public stratum sizes; it does not reproduce which worlds actually failed. The synthetic subject policies use the parent tool interface. The graders are deliberately fallible scripts, not estimates of vendor performance. No retained worksheet input, external decisions, network transport, human-code import, election, authorization or release command exists. Replay compares the entire generated evidence stream byte-for-byte before the synthetic join; reject interrupted evidence rather than complete it. The create-only log is neither a protected paid ledger nor an independent signature.

`run --help` lists the scripted policies. `--grader status` challenges a single grader among two passing peers: a control failure returns `CONTROL_FAILURE` without study votes or grouped output. `--subject shared_error` models unanimous miscoding of a rejected paraphrase; `split` demonstrates invalid votes, ties and a separately eligible read endpoint. `--draws 0` skips intervals for quick artificial runs only. Synthetic usage is fixed at the 500/64 planning scenario. The candidate fingerprint binds the draft, review, sources, artificial rows and rendered requests, **not** a live roster or spending authority.

### Why these versions, and why direct?

The controlled task asks for one of four strings, not an agentic reasoning benchmark. [Gemini 4 Hydrogen](https://ai.google.dev/gemini-api/docs/models/gemini-4-hydrogen) is newer, but Google's [GenerateContent controls](https://ai.google.dev/gemini-api/docs/generate-content/thinking) start at `low` for Hydrogen. That cannot preserve 2.5 Flash-Lite's thinking-off setting. If the latter is inaccessible, choose a replacement before qualification and revise the reasoning, output allowance and prices; do not substitute on the fly.

[Qwen 3.8 Flash](https://www.alibabacloud.com/help/en/model-studio/qwen3-8-flash) is a plausible cheaper hybrid alternative ([thinking controls](https://www.alibabacloud.com/help/en/model-studio/token-plan-faq)). The reason to retain 3.7 Plus here is the documented dated snapshot, not demonstrated accuracy. Alibaba [lists multiple concurrent tiers](https://www.alibabacloud.com/help/en/model-studio/models), including Qwen4 Max. Verify an equally auditable version ID, serving scope and privacy for any replacement. **Before paid controls**, resolve Alibaba's [documented tolerance](https://www.alibabacloud.com/help/en/model-studio/qwen-api-via-openai-chat-completions) of up to ten tokens from `max_completion_tokens`. An offline parser rejecting usage over 64 cannot prevent a bill for it. Require a demonstrated hard bound within treatment or revise and reprice prospectively.

Use direct paid APIs for this draft. [OpenRouter](https://openrouter.ai/docs/guides/routing/provider-selection) can restrict providers, disable fallback and require parameter support. However it is a common intermediary, [normalizes traffic](https://openrouter.ai/docs/api/reference/overview), and adds [its own processing and metadata](https://openrouter.ai/docs/guides/privacy/data-collection). A [ZDR request](https://openrouter.ai/docs/guides/privacy/zero-data-retention) can include safety-retention endpoints depending on account settings. Routing through it, even with personal provider keys, would change §§3 and 6. A separate design would need one verified endpoint per judge, no fallback or retries, preserved treatment and identity evidence, retention approvals at both layers and independently bounded billing. Do not acquire or fund accounts merely to run the rehearsal.

## Required evidence for the next decision

| Gate | Evidence that must exist | Current disposition |
|---|---|---|
| Offline implementation | Separate masked collector and gated analyzer. Test all 125 combinations of three votes drawn from four codes plus invalid; constant marginals, empty agreement sets, 14 vs 15 complete worlds per endpoint, missing unrelated cells, the counterexamples above, position schedule and flip bounds. Cross-check complete artificial cases against the parent estimands. | Synthetic rehearsal only; no live acceptance |
| Failure containment | Demonstrate blocked raw/log leakage, label-free recovery, duplicate/stale slots and seals, tampered digests, parallel handoff exclusion, one-unit-over-cap denial, ambiguous charges, policy blocks, crash recovery and no pre-opening diagnostic path. | Not demonstrated |
| Provider preflight | Paid eligibility, serving/version evidence, data authority, retention and geographic acceptance, independently enforced budgets, exact prices and credible upper bounds for all three. | Public documents only; Gemini access uncertain |
| Freeze and controlled qualification | Preserve immutable zero-authority receipt; obtain separate authorization for 72 synthetic calls. A miss ends this design without sacrificing the human option. | Not frozen or authorized |
| Real rows and release | Only after all controls pass: signed irreversible election, specific disclosures and remaining spending authority, then full machine lock, signed opening, independent replay and transcript audit. | **Blocked; original H4 locked** |

If the investigator cannot authorize departure or accept data handling, leave H4 unreported. Do not adaptively choose another judge, drop the report endpoint to open behavior, or imply that a model-coded result satisfies the human preregistration.
