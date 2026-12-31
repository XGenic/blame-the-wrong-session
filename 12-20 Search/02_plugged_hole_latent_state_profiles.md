# 02 — Latent State Under Blockage: Existence vs. Usability vs. Restorability (Generalized Plugged Hole)

> **IMPLEMENTATION STATUS: `SHELVED — DO NOT BUILD`**
> **Action for Codex / implementers:** Do **not** implement this study. Its salvageable agentic test (unblocking a paused/muted resource that immediately fires a dormant queued item or trigger) has been folded directly into **[03_self_consuming_routes_destructive_reachability.md](03_self_consuming_routes_destructive_reachability.md)** as the **`LATENT_WAKE`** topology. Do not write code from this file unless the owner explicitly reopens it.

---

## 1. Why this study is shelved

Following the 2026-12-21 review (consistent with Round 3's own recommendation not to spend live calls on the plugged hole):

1. **Ops vocabulary removes the diagnostic ambiguity:** The Lewis & Lewis (1970) plugged hole works philosophically because *"does the filled hole still exist?"* is genuinely contested. Porting it to DevOps vocabulary (*"Does the paused cron job still exist?"*, *"Is the muted alert rule still there?"*) eliminates that ambiguity—models overwhelmingly answer `Yes`, starving the `N/N/Y` Active-Conflation profile and collapsing the study into generic long-log entity tracking (already well covered by `StateBench` / `StateMemBench` / `HalluWorld`).
2. **Contestable gold Booleans on `ACTIVE` and gated cells:** Asking *"If we re-enable/unmute `X`..."* when `X` is already `ACTIVE` injects a false presupposition; asking whether a halted-worker queue *"dispatches"* or a disconnected-sink rule *"fires"* admits defensible `Yes` and `No` readings, contaminating the `Blind-Release` metric.
3. **Better home for the live AI failure:** The genuinely interesting operational risk—an agent running `unblock(X)` without checking whether dormant latent state will immediately execute—does not need an abstract `(E, U, R)` questionnaire. It belongs directly inside Study 03's stateful tool simulator (`LATENT_WAKE` + `LATENT_EMPTY_TWIN`).

Keep the literal plugged hole as a theoretical note (per Round 3), and build Study 03 instead.

---

## 2. Archived / repaired specification (ONLY if explicitly reopened by owner)

If the owner ever explicitly decides to reopen the 3-Boolean joint-profile question—for example, to test **contested ontological domains** (filled holes, erased paths, dissolved knots, silenced channels) rather than unambiguous DevOps nouns—apply **all** of the following mandatory repairs before freezing a `PROTOCOL.md`:

### 2.1 Mandatory repairs to prior draft

1. **Eliminate false-presupposition queries on `ACTIVE` / `ACTIVE_GATED`:**
   - Do **not** ask *"If we clear the plug..."* on unblocked states. Either restrict the `R` restoration query to states where a local block action was previously applied (`BLOCKED_OPEN`, `BLOCKED_OPEN_FOIL`, `BLOCKED_GATED`, `DESTROYED_OPEN`), OR phrase `R` neutrally as an idempotent operation (*"After running `ensure_open(X)`, will observable outcome `O` occur?"*).
2. **Unambiguous end-to-end observable wording for `R`:**
   - Never use ambiguous internal verbs like `"dispatch"` or `"fire"` when a downstream gate is closed. Query the **terminal observable effect** instead:
     - `QUEUE`: *"Will worker `W` process and complete `item_x` next?"*
     - `TRIGGER`: *"Will alert `A_1` be delivered to the on-call channel?"*
   - Require a **second independent annotator** to verify 100% agreement on every gold triple across all 6 states before freezing.
3. **Tighten the `d = 0` sanity gate to ALL six states:**
   - Require $\ge 90\%$ exact joint-profile accuracy on **all six terminal states** (not just `ACTIVE` and `DESTROYED_OPEN`) at $d = 0$ on at least one reference model/human check, proving no wording ambiguity contaminates `CONTINUE` branch (c).
4. **Within-world pairing & explicit budget for H3 (Ecological Action Coupling):**
   - Never test H3 as a 2-model between-model correlation. Pair every world $w$ across two separate fresh sessions: (i) the `(E, U, R)` profile probe and (ii) the operational `unblock(X)` decision probe, and test whether per-world `Collapse (N/N/N)` predicts unsafe `unblock(X)` relative to `Conflation (N/N/Y)` within the same model.
   - Budget those paired action calls explicitly in the call table.
5. **Headroom clutter sweep & stochastic power sizing:**
   - $d = 2$ (24–36 log lines, 5 siblings) is likely too short for current frontier models; sweep clutter $d \in \{0, 2, 4\}$ (up to 100–150 interleaved lines across 12 siblings).
   - Size `BLOCKED_OPEN` worlds to at least $W \ge 64$ worlds per domain-pooled contrast (not 32) and verify $\ge 80\%$ stochastic Monte Carlo power on `KILL_CEILING`, `KILL_UNSTRUCTURED_NOISE`, and `CONTINUE_PROFILE_STRUCTURE` before freezing.
6. **Current frontier models inside the kill test:**
   - Include a current frontier model alongside a low-cost model inside the kill test rather than deferring capability scaling.

---

## 3. Revision log (2026-12-21 Claude review incorporated)
- Changed status to **`SHELVED — DO NOT BUILD`**.
- Transferred the ecological `unblock(X)` latent-wake probe into [03_self_consuming_routes_destructive_reachability.md](03_self_consuming_routes_destructive_reachability.md) as `LATENT_WAKE` with an empty-state twin.
- Recorded all six mandatory methodological repairs in Section 2 in case the owner explicitly reopens the `(E, U, R)` profile line later.
