# RAN Advisor vs. Industry Agentic-RAN Practice — What the Papers Say, What the Code Does, and a Spring-Native Path to Close the Gap

> **Scope of this document.** NotebookLM's earlier summary of the paper list explained *that* agents
> are used for RAN problems like retainability, but stopped short of code, mechanism, or failure
> modes. This document goes one level deeper on both sides: it reads the actual architecture patterns
> described by Ericsson, O-RAN, Deutsche Telekom and the 6G-KPI-prediction literature, reads the
> actual Java source of `VBAUTSITA/DROP-RATE-AG` (branch `claude/gemini-analyst-upgrades`, tip as of
> 2026-08-07, the most recently updated branch in the repo), and produces a concrete, Spring-native
> extension plan — not a slide, a package layout and code sketches that sit directly on top of what
> already exists.
>
> **The headline claim to validate.** The stated complaint is that the system "hardly maps one issue
> of drop calls" against an implicit ~20% target of RAN problem coverage. §3 below turns that from a
> feeling into a number: measured against the 3GPP KPI-family taxonomy every paper in this list either
> uses or assumes, the repo covers **1 of 5–6 KPI families fully, plus one partial** — i.e. **~20–25%**,
> which is almost exactly the figure being complained about. The rest of the document is about what to
> build, in what order, to move that number — using the extensibility seam the repo *already has* and
> mostly isn't using yet.

---

## 1. What the industry actually does (read past the marketing language)

Four sources were read for concrete mechanism rather than headline claims: Ericsson's agentic-AI
architecture material, the O-RAN xApp/rApp split, Deutsche Telekom's RAN Guardian / MINDR agents, and
the arXiv KPI-prediction survey. Each contributes one structural idea this repo can borrow directly.

### 1.1 Ericsson — specialized agents behind an orchestrator, not one do-everything agent

Ericsson's OSS/BSS and RAN agentic material describes agentic AI as **specialized agents coordinated
by an orchestration layer**, not a single monolithic LLM: agents for data ingestion, reasoning,
planning, **simulation**, and execution, plus domain-specific agents (experience, revenue, network)
that "connect with automation tools for topology and resource changes." The RAN-specific material
(rApps-as-a-service, "Agentic AI: Pathway to autonomous network level 5") frames maturity as an
explicit **ladder of autonomy levels (L0 → L5)**, where a supervisor agent's reasoning determines
*whether requirements are met*, proposed actions are run through a **simulation step before
execution**, and the jump from "recommend" to "closed loop" is a deliberate, gated transition — not a
side effect of adding more tools.
[Ericsson — Adapting Agentic AI](https://www.ericsson.com/en/reports-and-papers/white-papers/adapting-agentic-ai) ·
[Ericsson — Agentic AI: Pathway to L5](https://www.ericsson.com/en/blog/2025/7/agentic-ai-pathway-to-autonomous-network-level-5) ·
[Ericsson — Agentic rApp aaS](https://www.ericsson.com/en/ran/intelligent-ran-automation/intelligent-automation-platform/rapps/agentic-rapp-aas) ·
[RCR Wireless — Ericsson AI agents in OSS/BSS](https://www.rcrwireless.com/20260626/ai/ericsson-ai-agents-oss-bss-stack)

**The transferable idea:** autonomy level is a first-class, per-capability property, not an implicit
consequence of what a tool happens to do.

### 1.2 O-RAN — xApp / rApp is a *latency-tiered cost model*, not just a deployment target

The near-RT RIC (xApps, E2 interface, control loops in the 10 ms–1 s band, one xApp per optimization
function — interference mitigation, handover control, load-based parameter changes) versus the non-RT
RIC (rApps, A1 interface, >1 s, policy training, long-horizon traffic/mobility prediction) is not
primarily an org-chart distinction. It's a discipline for keeping the expensive path (model training,
long-horizon prediction) from ever sitting on the cheap path's latency budget, and for pushing the
*policy* down from the slow loop to the fast loop rather than re-deriving it every cycle. Concretely:
a non-RT rApp trains a traffic model overnight and pushes an optimized policy to the near-RT RIC via
A1 at 6 a.m.; the near-RT xApp then acts on per-cell PRB utilization within one second using that
already-computed policy. Multiple published rApp/xApp use cases connect directly to retainability:
mobility-pattern rApps "pre-allocate resources in anticipated target cells" and "optimize mobility
parameters to minimize service disruptions during handovers, leading to **smoother handovers, reduced
call drops**."
[telcofabric — xApps, rApps and Agentic AI](https://www.telcofabric.co/blog/03-xapp-rapp-agentic-ai/) ·
[O-RAN RIC overview — 5G Training](https://5gworldpro.com/blog/2026/05/24/what-is-the-difference-between-near-rt-ric-and-non-rt-ric-in-o-ran)

**The transferable idea:** a formal cheap/expensive split, with the cheap path always running and the
expensive path pushing precomputed policy down to it — not two paths that both happen on demand.

### 1.3 Deutsche Telekom — multi-agent, agent-to-agent, and it's already in production

DT's RAN Guardian (live since November 2025, Gemini-based) monitors network behavior during
high-impact events and has autonomously triggered 100+ remediation actions, cutting event-response
time from hours to about a minute. Its evolution, **MINDR**, generalizes the same pattern from
RAN-only to **RAN + transport + core**, as "a collaborative multi-agent system" using the
**Agent-to-Agent (A2A) protocol** for coordination: specialized agents collect and correlate
domain-specific data, build a real-time end-to-end view, and hand off to a root-cause/remediation
stage, with remediation described as **controlled** (human-gated), not autonomous-by-default.
[Deutsche Telekom — MINDR](https://www.telekom.com/en/media/media-information/archive/mindr-ai-agents-in-the-network-1102724) ·
[TelecomTV — DT/Google Cloud MINDR](https://www.telecomtv.com/content/ai/dt-google-cloud-expand-agentic-ai-collaboration-with-mindr-54927/)

**The transferable idea:** cross-domain correlation is done by *dedicated specialist agents feeding a
shared correlator*, and it scales by adding agents/domains, not by making the correlator's rule set
ad hoc per addition.

### 1.4 The KPI-prediction survey — RAN "problems" are a taxonomy, not a list

arXiv:2606.01972 (*AI-Based KPI Prediction Methods in Future 6G Networks: A Survey*) builds a
multi-dimensional taxonomy across **KPI type, data source, protocol-stack layer, prediction horizon,
model family, and objective**, explicitly naming capacity, latency, coverage, and reliability as the
KPI families under active prediction research, with model families ranging from classical statistics
through deep learning (LSTM/Transformer) to reinforcement learning depending on the family and
horizon.
[arXiv:2606.01972 abstract](https://arxiv.org/abs/2606.01972) · [PDF](https://arxiv.org/pdf/2606.01972)

This maps directly onto the older, standardized taxonomy that two other documents on the reading list
already define operationally — **3GPP TS 32.450 / ETSI TS 132 450/451/453**, the KPI definition
standards also on this list — which group RAN performance into a small number of named families:
**Accessibility** (can a UE get on), **Retainability** (does it stay on — this is call drops),
**Mobility** (handover success), **Integrity/Traffic** (throughput once on), **Availability** (cell
uptime), and **Utilization/Energy** (resource and power efficiency, the subject of the 5G energy
efficiency survey also on this list). This is the yardstick used in §3.

---

## 2. What the code actually has (read from source, not from `SUMMARY.md`)

Branch `claude/gemini-analyst-upgrades` (pushed 2026-08-07, the most recent of the repo's 9 branches)
is a Spring Boot 3.4.5 / Java 17 app on LangChain4j. The extensibility seam already exists and is
**better than the industry patterns above give it credit for on the "safety boundary" axis** — but it
is used for exactly two domains.

```java
// src/main/java/com/ranadvisor/core/DiagnosticModule.java  (current, verbatim)
public interface DiagnosticModule {
    String id();                       // e.g. "drop-rate"
    String domain();                   // e.g. "Call-drop / retainability"
    ModuleFinding analyze(String cellName);
}
```

```java
// ModuleFinding.java (current, verbatim, trimmed)
public record ModuleFinding(
        String module, String cellName, String severity,   // CRITICAL|WARNING|OK|UNKNOWN
        String headline, Set<String> tags, String detail) { ... }
```

This is Spring's `@Autowired List<DiagnosticModule>` auto-registration pattern doing real work: two
implementations exist today — `DropRateModule` (retainability) and `PciModule` (a PCI *identity*
check, not a KPI family in its own right — it's a config-integrity signal that the correlator uses to
qualify a retainability finding). `CrossModuleCorrelator` reads `severity` + `tags` from both and runs
six hardcoded rules, no LLM. `PciPlannerPort` demonstrates the audit()/propose() cost split — audit is
milliseconds and runs on every fan-out, propose is a paid re-plan called only on request, and the port
**has no `apply()` method at all**, so no `@Tool` the model can reach is capable of touching the live
network regardless of what the model decides. That is a stronger version of the DT "controlled
remediation" pattern — DT gates it by workflow, this repo makes it architecturally unreachable.

The domain data layer, `NrCellDrops`, already carries **72 columns per hourly sample**, but only 22 of
them (the `menbScgfail*` and `sgnbAbnrel*` cause counters) feed `DropRateModule` and
`DropAnalysisTool.buildSummary`. The other ~50 — a 16-bin RA timing-advance histogram
(`raTaUeIdx0..15`) and RSRP/SINR distributions on both downlink measurement reports and uplink PUSCH
(`measrptRsrpIdx0..9`, `ulPuschRsrpIdx0..11`, `measrptSinrIdx0..4`, `ulPuschSinrIdx0..7`) — are loaded
by `NrCellDropsLoader` on every startup and **read by nothing**. These are, respectively, direct
proxies for cell-radius/overshoot and for coverage/interference — exactly the signals the KPI-survey
taxonomy (§1.4) puts under the Coverage and Integrity families.

---

## 3. The gap, quantified against the standard, not against a guess

| 3GPP TS 32.450 KPI family | What it measures | Repo coverage today | Evidence |
|---|---|---|---|
| **Retainability** | Does a connected call/session stay up | ✅ **Full** | `DropRateModule`, `DropAnalysisTool` (10 tools), the entire product |
| **Accessibility** | Can a UE successfully get on (RRC/RA setup success) | ❌ **None** | `raTaUeIdx0..15` loaded, unread; no accessibility tool or module exists |
| **Mobility** | Handover success/failure | ❌ **None** | No handover counters in the schema at all; not loaded, not modeled |
| **Integrity / Traffic** | Throughput, quality once connected | ❌ **None** | RSRP/SINR histograms loaded, unread |
| **Availability** | Cell/site uptime | ❌ **None** | No uptime/outage signal anywhere in the schema |
| **Utilization / Energy** | Resource and power efficiency (sleep modes, lean carrier) | ❌ **None** | Not represented; this is the subject of the 5G-RAN-energy-efficiency survey on the reading list, unaddressed in code |
| *(cross-cutting)* PCI identity/config | Not a KPI family — a config-integrity qualifier | ⚠️ Partial, and correctly scoped | `PciModule`, seeded/synthetic data (`PciDataLoader` Javadoc calls its conflicts "deliberate," "crafted") |

**Result: 1 full family of 6 = ~17%, plus a partial non-KPI qualifier that doesn't count as a second
family** — which lands almost exactly on the "20%, hardly maps one issue" framing that motivated this
exercise. That is not a criticism of what exists; the retainability module and its correlator are, by
the standard the papers set, unusually well built for a first domain (typed SPI, tag-based
correlation, an audit trail on every tool call, a hard architectural block on autonomous network
writes). The gap is *breadth*, and breadth is exactly what `DiagnosticModule` was built to make cheap.

---

## 4. A layered, Spring-native foundation to close it

Every recommendation below extends a pattern the repo already uses once, rather than introducing a
new one. Nothing here proposes rewriting `DropRateModule`, the correlator, or the guardrail stack.

### 4.1 Make the KPI family explicit — the cheapest, highest-leverage change

Right now `domain()` returns free text ("Call-drop / retainability"). Nothing enforces that a new
module maps to a real KPI family, and nothing can *report* coverage the way §3's table does — that
table was assembled by hand, by reading source. Making it machine-readable turns "we cover ~20%" from
an audit finding into a metric the app can expose at `/coverage`.

```java
package com.ranadvisor.core;

/** The 3GPP TS 32.450 KPI families this platform can, in principle, cover. */
public enum KpiFamily {
    ACCESSIBILITY, RETAINABILITY, MOBILITY, INTEGRITY, AVAILABILITY, UTILIZATION,
    /** Not a KPI family — a configuration-integrity qualifier (e.g. PCI identity). */
    CONFIG_INTEGRITY
}
```

```java
public interface DiagnosticModule {
    String id();
    String domain();
    KpiFamily kpiFamily();              // NEW — one line per module, forces the mapping
    ModuleFinding analyze(String cellName);
}
```

```java
@RestController
class CoverageController {
    private final List<DiagnosticModule> modules;
    @GetMapping("/coverage")
    Map<String, Object> report() {
        var covered = modules.stream().map(DiagnosticModule::kpiFamily)
                              .filter(f -> f != KpiFamily.CONFIG_INTEGRITY)
                              .collect(toSet());
        var total = EnumSet.complementOf(EnumSet.of(KpiFamily.CONFIG_INTEGRITY));
        return Map.of("covered", covered, "totalFamilies", total.size(),
                       "coveragePct", 100.0 * covered.size() / total.size());
    }
}
```

### 4.2 Two new modules that need no new data — they use the ~50 unused columns

This is the single highest ratio of coverage-gained to effort-spent available in the repo, because
the ingestion already runs.

```java
package com.ranadvisor.coverage;

@Component
public class CoverageModule implements DiagnosticModule {
    private final NrCellDropsRepository repo;                 // already exists

    public String id() { return "coverage"; }
    public String domain() { return "RF coverage / signal quality"; }
    public KpiFamily kpiFamily() { return KpiFamily.INTEGRITY; }   // RSRP/SINR ⇒ integrity/quality

    public ModuleFinding analyze(String cellName) {
        var rows = repo.findByCellName(cellName);
        if (rows.isEmpty()) return ModuleFinding.none(id(), cellName);

        // RSRP bins are ordered weakest→strongest; idx0 = worst bucket, per the export schema.
        long poorSamples = rows.stream()
            .mapToLong(r -> r.getMeasrptRsrpIdx0() + r.getMeasrptRsrpIdx1())
            .sum();
        long totalSamples = rows.stream()
            .mapToLong(this::sumAllRsrpBins).sum();
        double poorPct = totalSamples == 0 ? 0 : 100.0 * poorSamples / totalSamples;

        String severity = poorPct > 20 ? ModuleFinding.CRITICAL
                         : poorPct > 8  ? ModuleFinding.WARNING
                         : ModuleFinding.OK;
        var tags = poorPct > 8 ? Set.of("WEAK_COVERAGE") : Set.<String>of();

        return new ModuleFinding(id(), cellName, severity,
            "%.1f%% of samples in the weakest RSRP bins".formatted(poorPct),
            tags, "n=" + totalSamples + " reporting samples");
    }
    // sumAllRsrpBins(): sums measrptRsrpIdx0..9 — already-mapped fields, unused until now
}
```

An `InterferenceModule` follows the same shape off `ulPuschSinrIdx0..7` (uplink SINR — a direct
interference proxy), and both slot into `CrossModuleCorrelator` as new tag inputs (`WEAK_COVERAGE`,
`HIGH_UL_INTERFERENCE`) alongside the existing `RACH_FAILURE` / `PCI_COLLISION` tags — extending
**Rule 3** ("drops actionable ∧ coverage degradation ∧ PCI clean ⇒ RF coverage, not identity", already
in the correlator today per the repo's own state-of-the-art audit) from a rule that currently has no
real coverage signal feeding it, to one that does. This is Ericsson's and the KPI survey's point in
concrete form: the *signals* for the next family are frequently already collected; the gap is the
module that reads them, not the pipeline.

### 4.3 Formalize the cost tier the repo already invented once

`PciPlannerPort.audit()` (ms, runs on every fan-out) vs `.propose()` (seconds, on request) is
literally the O-RAN xApp/rApp latency split (§1.2), arrived at independently. Naming it stops the next
module from reinventing — or skipping — the same discipline:

```java
public enum Timescale { NEAR_RT, NON_RT }   // mirrors O-RAN's <1s (xApp-like) vs >1s (rApp-like) split

public interface DiagnosticModule {
    // ...
    default Timescale timescale() { return Timescale.NEAR_RT; }  // analyze() must stay cheap by default
}
```

A future `MobilityModule` doing handover-pattern prediction, or a `PredictionModule` doing KPI
forecasting (§4.5), declares `Timescale.NON_RT` and is barred by convention (and, if desired, by a
Spring `@Async`/executor split keyed on this enum) from running inline in the `diagnoseCell` fan-out
that every chat turn triggers today.

### 4.4 Make autonomy level explicit, module by module

Every module today is implicitly stuck at "recommend" — there is no `apply()` anywhere, which is
correct for a first deployment, but it is *implicit*, not a decision the code states. Ericsson's L0–L5
ladder and DT's "controlled remediation" both make this an explicit, per-capability property:

```java
public enum AutonomyLevel { OBSERVE, RECOMMEND, SIMULATE, PROPOSE_FOR_APPROVAL, CLOSED_LOOP }
```

`DropRateModule` and `CoverageModule` sit at `RECOMMEND` today — accurately. `PciModule`'s `propose()`
path (via `LocalPciPlannerAdapter`, which already returns a warnings-annotated simulation, never an
applied change) is closer to `SIMULATE`. Stating this per module, rather than leaving it as an
emergent property of "which methods happen to exist," is what lets the team advance one module at a
time and keeps the current all-recommend posture a decision instead of an accident — which matters
more here than in most codebases, because `PciPlannerPort`'s missing `apply()` is documented in its
own Javadoc as a *deliberate* safety boundary; giving that same deliberateness a name that shows up in
every module's declaration, not just PCI's, is a small change with an outsized honesty payoff.

### 4.5 Where Spring Boot alone isn't the right tool — say so, and reuse the existing seam anyway

The KPI-prediction survey's model families (LSTM/Transformer forecasting) are not something to
hand-roll in Java. The repo already solved this exact problem once: `PciPlannerPort` talks to a real
JDK-8/Nashorn planner over HTTP because the two runtimes can't share a JVM. A `PredictionModule` for
concept-drift-aware KPI forecasting (the repo's one **wholly unaddressed** literature gap, per its own
state-of-the-art audit) should use the identical hexagonal shape — a `KpiForecastPort` interface, a
`RestKpiForecastAdapter` calling out to a small Python/PyTorch service, and a `NullKpiForecastAdapter`
default so the app still starts with no model deployed. This keeps Spring doing what it's good at
(orchestration, typed tools, guardrails, auditability) and keeps the modeling work in the runtime
that's actually built for it, instead of stretching either one past its fit.

### 4.6 Grow the correlator as a table, not a growing `if` chain

`CrossModuleCorrelator`'s six rules are hardcoded pairwise logic between two domains (drops, PCI).
Every new module doubles the plausible pairings. DT's A2A pattern generalizes this by having
specialist agents publish typed findings to a shared bus rather than a central class enumerating every
pair; the low-risk Spring equivalent, before reaching for a message bus, is a declarative rule table
keyed by `(KpiFamily, KpiFamily) → CorrelationRule`, registered as `@Component` beans the same way
`DiagnosticModule`s already are — so Rule 3 (coverage × retainability), a hypothetical Rule 7 (mobility
× retainability — handover-driven drops, the O-RAN "smoother handovers, reduced call drops" pattern
from §1.2), and so on are each one small class, not one more branch in a shared method.

---

## 5. Sequenced plan (each step compounds on the last, all additive to existing code)

| # | Step | KPI-family coverage gained | Effort | Depends on |
|---|---|---|---|---|
| 1 | Add `KpiFamily` to `DiagnosticModule`, tag `DropRateModule`/`PciModule`, expose `/coverage` | 0% (makes the current 17% *visible and trackable*) | Trivial | — |
| 2 | `CoverageModule` off `measrptRsrpIdx0..9` / `ulPuschRsrpIdx0..9` (unused columns, no new data) | +Integrity family | Low | §4.1 |
| 3 | `InterferenceModule` off `ulPuschSinrIdx0..7` (uplink SINR, unused columns) | Strengthens Integrity, feeds correlator Rule 3 with a real signal | Low | §4.2 |
| 4 | Correlator rule-table refactor (§4.6) before adding a 3rd/4th domain, not after | 0% directly — prevents the correlator becoming unmaintainable at 4+ domains | Low–Medium | 2, 3 |
| 5 | `Timescale` + `AutonomyLevel` enums on every existing module (retrofit, not new capability) | 0% directly — makes the safety posture explicit and auditable | Trivial | — |
| 6 | `MobilityModule` (handover success/failure) — **needs new counters not in the current CSV export** | +Mobility family | Medium (data acquisition, not just code) | 1 |
| 7 | `AccessibilityModule` off `raTaUeIdx0..15` (RA timing-advance histogram, unused columns) — proxies overshoot/access difficulty | +Accessibility family (partial — TA is a proxy, not a direct RRC-setup-success counter) | Medium | 1 |
| 8 | `PredictionModule` via `KpiForecastPort` hexagonal port (§4.5) — addresses the repo's own flagged concept-drift gap | Strengthens every family already covered | Medium–High | 1, external model service |
| 9 | `UtilizationModule` (energy/sleep-mode signals) — no existing counters; needs a new data source entirely | +Utilization family | High (new data pipeline) | 1 |

Steps 1–3 alone move measured coverage from **~17% to ~33%** (2 of 6 families) using data the app
already loads on every startup, before a single new counter is sourced — which is the fastest way to
answer the "hardly maps one issue" complaint with a shipped `/coverage` number rather than a promise.

---

## 6. Bottom line

The papers describe three real, converging patterns: **specialized agents behind an
orchestrator with an explicit autonomy ladder** (Ericsson), **a formal cheap/expensive latency
split with policy pushed down, not recomputed** (O-RAN), and **multi-agent correlation across
domains via typed handoff** (Deutsche Telekom) — all organized, whether the source says so explicitly
or not, around the same small set of standardized KPI families the 3GPP/ETSI documents on this
reading list define.

This repository already has working, Spring-native versions of two of those three patterns —
the `DiagnosticModule` SPI *is* the orchestrator-with-specialists pattern, and `PciPlannerPort`'s
audit/propose split *is* the cheap/expensive tiering — built independently and, on the safety axis
(no `apply()` reachable by any `@Tool`, at all), arguably ahead of what the public material describes.
What's missing is not architecture. It's that both patterns have only ever been asked to do it for
one KPI family. §4 and §5 above are the shortest path from "one domain, accidentally well-engineered"
to "several domains, on purpose" — using the extensibility seam that's already there.

---

## Sources

- Ericsson — [Agentic AI for autonomous telecom networks (white paper)](https://www.ericsson.com/en/reports-and-papers/white-papers/adapting-agentic-ai)
- Ericsson — [Agentic AI: Pathway to autonomous network level 5](https://www.ericsson.com/en/blog/2025/7/agentic-ai-pathway-to-autonomous-network-level-5)
- Ericsson — [Agentic rApp as a Service — fast track to L4](https://www.ericsson.com/en/ran/intelligent-ran-automation/intelligent-automation-platform/rapps/agentic-rapp-aas)
- Ericsson — [AI RAN for smarter network connectivity](https://www.ericsson.com/en/ai/ran)
- RCR Wireless — [Ericsson makes AI agents core to its OSS/BSS stack](https://www.rcrwireless.com/20260626/ai/ericsson-ai-agents-oss-bss-stack)
- telcofabric — [xApps, rApps and Agentic AI: The Brains Behind RAN Automation and Intelligence](https://www.telcofabric.co/blog/03-xapp-rapp-agentic-ai/)
- 5G Training / 5gworldpro — [Near-RT RIC vs non-RT RIC in O-RAN](https://5gworldpro.com/blog/2026/05/24/what-is-the-difference-between-near-rt-ric-and-non-rt-ric-in-o-ran)
- Deutsche Telekom — [MINDR: AI-agents in the network](https://www.telekom.com/en/media/media-information/archive/mindr-ai-agents-in-the-network-1102724)
- TelecomTV — [DT, Google Cloud expand agentic AI collaboration with MINDR](https://www.telecomtv.com/content/ai/dt-google-cloud-expand-agentic-ai-collaboration-with-mindr-54927/)
- Mehrnia, Sharma, Mostafavi, Johnsson, Coleri, Fischione, Gross — [AI-Based KPI Prediction Methods in Future 6G Networks: A Survey, arXiv:2606.01972](https://arxiv.org/abs/2606.01972)
- `VBAUTSITA/DROP-RATE-AG`, branch `claude/gemini-analyst-upgrades` (read directly: `core/DiagnosticModule.java`, `core/ModuleFinding.java`, `drops/entity/NrCellDrops.java`, `SUMMARY.md`) and branch `claude/sleepy-fermi-eojrwe` (`STATE_OF_THE_ART.md` — the repo's own cross-branch code audit, used for the branch topology and the "unused ~50 columns" / "PCI data is seeded" findings, both independently re-verified against source for this document)

*Compiled 2026-08-07. This document extends, and cross-checks against, the repo's own
`STATE_OF_THE_ART.md` (branch `claude/sleepy-fermi-eojrwe`) rather than duplicating it — that document
audits the research-vs-code gap for the *retainability* domain in detail; this one is about what sits
outside that domain entirely.*
