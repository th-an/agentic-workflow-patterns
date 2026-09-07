# Task Decomposition Strategies — Fixed Pipelines vs Dynamic Adaptive + Attention Dilution (Supplement)

> **Companion to** `WORKFLOW_ENFORCEMENT.md` §11 and `CODE_MAP.md` §5A · **Focus:** How to break complex work into pieces an agentic system can actually handle — two decomposition patterns, selection framework, and the multi-pass fix for attention dilution.
> **Exam relevance:** CCAR-F tests pattern selection (structured vs open-ended) and the architectural fix for 14-file / multi-item reviews.

---

## 1. Two Patterns at a Glance

| Pattern | Workflow | Best For | Limitation |
|---------|----------|----------|------------|
| **Fixed Sequential Pipeline (Prompt Chaining)** | Predetermined steps, fixed order. Output of Step N is input to Step N+1. Sequence never changes based on intermediate results. | Predictable, structured tasks where steps are known in advance. | Cannot adapt to unexpected findings — Step 2 discovering something that should change Step 3 is ignored. |
| **Dynamic Adaptive Decomposition** | Starts with high-level goal → initial investigation → plan evolves as agent learns. Subtasks generated based on discovery at each step. | Open-ended investigation where full scope is unknown at start. | Less predictable — execution time varies, harder to estimate, harder to debug. |

> **Exam trap:** Applying a fixed pipeline to an open-ended investigation (or dynamic decomposition to a structured extraction task) — match the pattern to task characteristics, not sophistication. See §4.

---

## 2. Pattern 1 — Fixed Sequential Pipelines (Prompt Chaining)

### How It Works

Workflow is **defined in advance**. Step 1 runs, its output feeds into Step 2, Step 2's output feeds into Step 3. The sequence does **not** change based on intermediate results.

```
User input → [Step 1: local analysis] → [Step 2: integration] → [Step 3: compile report] → Output
              (predetermined)            (predetermined)         (predetermined)
```

### Concrete Example — Code Review Pipeline

```
For each file, run a local analysis pass (style, bugs, complexity).          # Step 1
After all local passes, run a cross-file integration pass (data flow,          # Step 2
  API consistency, import chains).
Compile results into a unified review report.                                 # Step 3
```

Pointer: `Exercise-3/agent.py:194-201` concern decomposition (known 3 concerns → fixed gather → fixed handoff) is a fixed pipeline; `Exercise-1/agent_loop.py:79-110` `TOOLS` + `stop_reason` loop is a fixed tool-chain pipeline.

### When to Use

Predictable, structured tasks where the steps are known in advance:

- Code reviews (`Exercise-3/agent.py:211-223` `asyncio.gather` + `handoff.py:109-148`)
- Document processing (`Exercise-2/agents.py:49-60` `DOCUMENT_ANALYSIS_AGENT` with `Read/Grep/Glob`)
- Data extraction pipelines
- Compliance checks (gate → handoff → `SubagentStop` validate at `hooks.py:58-79`)

### Advantages

- **Consistent and reliable** — same input always follows same path.
- **Easy to debug** — you know exactly which step produced which output.
- **Easy to monitor** — you can log the output of each step.

### Limitations

- **Cannot adapt to unexpected findings.** If Step 2 discovers something that should change the approach for Step 3, the pipeline can't adjust. Steps are fixed regardless of what turns up.

---

## 3. Pattern 2 — Dynamic Adaptive Decomposition

### How It Works

The agent starts with a high-level goal, performs initial investigation, and generates a plan based on what it finds. As it executes, it discovers new information that may **change the remaining steps**. The plan adapts.

```
Goal → [Investigate] → [Generate plan based on findings] → [Execute step 1 → discover new info → reprioritise] → [Adapt ...]
```

### Concrete Example — Adding Tests to a Legacy Codebase

```
1. Map the codebase structure (directories, modules, dependencies).
2. Identify high-impact areas (most-used modules, most bugs, untested critical paths).
3. Create a prioritised test plan based on the mapping.
4. Start writing tests. Discover that Module A depends on Module B, which has no tests.
5. Reprioritise: test Module B first so Module A's tests can rely on it.
6. Continue adapting as new dependencies and issues emerge.
```

This is adaptive — Step 5 would not exist in a fixed pipeline, but discovery forced it.

### When to Use

Open-ended investigation tasks where the full scope is **not known at start**:

- Legacy system exploration
- Security audits
- Research projects
- Debugging unfamiliar codebases (`Exercise-3/agent.py:72-136` bypass recovery is adaptive)

### Advantages

- Adapts to the problem — can discover and respond to unexpected complexity.
- More thorough for open-ended tasks — does not force-fit a predetermined plan.

### Limitations

- Less predictable — execution time varies depending on what is discovered.
- Harder to estimate completion time or resource usage.
- More difficult to debug when things go wrong.

---

## 4. Selecting the Right Pattern (Exam Framework)

The exam tests your ability to **match the pattern to the task**:

| Task Characteristics | Pattern | Reasoning |
|----------------------|---------|-----------|
| Steps known in advance, structured input | **Fixed pipeline** | Consistency and reliability outweigh adaptability |
| Open-ended, unknown scope | **Dynamic decomposition** | Adaptability is essential when problem is not fully defined |
| Multi-file code review | **Fixed pipeline** | Per-file analysis + cross-file integration is predictable |
| Legacy codebase exploration | **Dynamic decomposition** | Dependencies and issues emerge during investigation |
| Document extraction | **Fixed pipeline** | Fields and format are predetermined |
| Debugging an unfamiliar system | **Dynamic decomposition** | Root cause is unknown; investigation must adapt |

### Exam Traps for Selection

- **Trap:** Presenting a fixed pipeline as the solution for an open-ended investigation task, or dynamic decomposition for a structured processing task. → Match to characteristics, not sophistication.
- **Trap:** Applying fixed pipelines to open-ended investigation tasks — fixed pipelines cannot respond to unexpected findings.
- **Rule:** If the question names `code review`, `document processing`, `data extraction`, `compliance check` → fixed. If it names `legacy exploration`, `security audit`, `research`, `unfamiliar codebase debugging` → dynamic.

**Code pointers:**

- Fixed: `Exercise-3/agent.py:194-201` (decompose 3 known concerns) + `agent.py:211-223` (parallel gather) + `handoff.py:64-81` (compile fixed 5 fields) — known steps, structured input.
- Dynamic: `Exercise-2/coordinator.py:55-80` coordinator that generates plan after mapping findings → reprioritises; `Exercise-4/agent.py:42-83` dispatch that adapts via hooks.

---

## 5. The Attention Dilution Problem

### Definition

Attention dilution is a **specific failure mode** that occurs when an agent processes **too many items in a single pass**. The result is **inconsistent depth** — thorough analysis for some items, missed obvious issues in others.

*Not a model quality problem — an architectural problem.*

### Telltale Symptoms

- Detailed feedback for the first few files, increasingly shallow analysis for later files.
- A pattern flagged as problematic in one file while identical code is approved in another file (inconsistent pattern evaluation).
- Obvious bugs missed in some files while minor style issues are caught in others.

### Why It Happens

The model allocates attention across all items in the context. When there are too many items, **attention per item decreases**. Early items get disproportionate attention; later items get skimmed.

```
Single pass with 14 files:  attention budget / 14  → early files ~deep, late files ~skimmed
```

### The Fix: Multi-Pass Architecture

Split the work into **two layers**:

1. **Per-item local analysis passes:** Analyse each file (or document, or module) individually in its own pass. Each pass has the **full attention budget focused on a single item**.
2. **Cross-item integration pass:** After all local passes complete, run a **separate pass** that looks across all items for **cross-cutting concerns** (data flow issues, inconsistent pattern usage, cross-file dependencies).

```
Single-pass (BAD):                          Multi-pass (CORRECT):
[File1..File14 in one prompt] → skim        [File1 alone] → dedicated pass  ┐
                                            [File2 alone] → dedicated pass  │
                                            ...                              ├─ local passes
                                            [File14 alone]→ dedicated pass  ┘
                                            [Integration: cross-file data flow + pattern consistency]
```

- Per-item passes catch **local issues consistently** because each item gets dedicated attention.
- Integration pass catches **cross-item issues** because it focuses specifically on relationships, not trying to do everything at once.

Pointer: `Exercise-3/agent.py:211-223` `asyncio.gather` per-concern dispatch is the local-pass analogue; `handoff.py:109-148` unified handoff is the integration pass.

### Practical Example: The 14-File Code Review

**Single-pass agent processing 14 files:**

- Files 1–5: detailed feedback with specific line references, bug identification, improvement suggestions.
- Files 6–9: moderate feedback with some issues identified but less thorough analysis.
- Files 10–14: superficial feedback that **misses obvious null pointer bugs and SQL injection vulnerabilities**.
- A `forEach` loop flagged as inefficient in File 3, while **identical code in File 11 receives no comment** (inconsistent evaluation).

**This is attention dilution.** The fix is **not** a better model, larger context window, or more detailed prompt. The fix is structural: 14 per-file analysis passes (each focused on one file) **plus** a cross-file integration pass (checking data flow + pattern consistency).

The multi-pass approach catches the null pointer bugs in Files 10–14 (each file gets dedicated pass) and identifies the inconsistent `forEach` evaluation (integration pass specifically checks cross-file pattern consistency).

---

## 6. Exam Traps — Attention Dilution

| Distractor (Wrong) | Why It Fails | Correct Fix |
|---------------------|-------------|-------------|
| **Upgrade to model with larger context window** | Attention dilution is architectural, not a context-size problem. More tokens doesn't allocate equal attention per item. `WORKFLOW_ENFORCEMENT.md:8.3` shared ceiling problem shows larger window without per-item focus still dilutes. | Multi-pass architecture: per-file local passes + cross-file integration pass |
| **Add stronger system prompt emphasizing equal thoroughness** | Better prompts improve average quality but do not solve fundamental attention allocation. Model still skims late items. | Multi-pass (structural) — `Exercise-2/agents.py` separate `AgentDefinition` per role is the prompt analogue |
| **Suggest single-pass review with better prompts as equivalent to multi-pass** | Single-pass cannot guarantee each item receives dedicated attention regardless of prompt quality. | Multi-pass ensures dedicated attention per item |
| **Batch files into groups without cross-file integration pass** | Batching reduces dilution within each batch but **misses cross-batch issues**. Without integration pass, data flow + pattern inconsistencies across batches go undetected. | Batching **plus** dedicated cross-file integration pass — `handoff.py:143-147` `concerns[]` + `agent.py:249-258` verification |
| **Applying fixed pipelines to open-ended tasks / dynamic to structured tasks** | Wrong adaptability trade-off — see §4 selection table. | Match pattern to task characteristics |

> **Memory rule:** If the symptom list includes "first few detailed, later shallow" or "same pattern flagged in file X, approved in file Y" → answer is **attention dilution → multi-pass (per-item + integration)**. Not model, not context window, not prompt.

---

## 7. Practice Scenario (Exam Sim)

**Question:** A code review agent processes 14 files and produces detailed feedback for the first 5 files but misses obvious bugs in files 10–14. It also flags a `forEach` loop as inefficient in one file while approving identical code in another. What is the root cause and the most appropriate solution?

| Option | Text | Verdict |
|--------|------|---------|
| **A** | Reduce the number of files per review to 5 and process in sequential batches of 5 files each | **Partial / Incomplete** — reduces dilution within batches but without a cross-file integration pass, data flow issues and pattern inconsistencies across batches go undetected. Better than single-pass, but not complete. |
| **B** | The model context window is too small to hold all 14 files — upgrade to a model with a larger context window | **Wrong** — attention dilution is architectural, not a model capability or context-window problem. Larger window processing 14 files in one pass still dilutes. `POSTTOOLUSE_SUPPLEMENT.md:4.3` shared ceiling. |
| **C** | Add a stronger system prompt emphasising the importance of reviewing all files with equal thoroughness | **Wrong** — better prompts improve average quality but cannot solve the fundamental attention allocation problem. |
| **D** | **Split the review into per-file local analysis passes plus a separate cross-file integration pass to avoid attention dilution** | **Correct** — each file gets dedicated attention (catches null pointer / SQLi in 10–14); integration pass catches inconsistent `forEach` evaluation and cross-file data flow. Structural fix, not model/prompt fix. |

**Answer: D**

**Why D is the only complete answer:**

- **A** is the exam's *near-miss* distractor: batching to 5 files *does* reduce dilution, but the stem explicitly includes "flags forEach in one file while approving identical code in another" — that's a **cross-file consistency** failure. Without a dedicated integration pass, batched approaches still miss it. `Exercise-3/agent.py:211-223` parallel gather **plus** `handoff.py:109-148` unified pass models the correct pattern.
- **B and C** are classic traps documented in `WORKFLOW_ENFORCEMENT.md:6` hook-vs-prompt decision framework — prompts and model upgrades are probabilistic improvements, not architectural guarantees.

---

## 8. Concept Check (Quick Self-Test)

1. **Q:** A workflow must extract `customer_id`, `order_date`, `status` from 1,000 invoices with a known JSON schema. Fixed or dynamic? **A:** Fixed sequential pipeline — fields and format are predetermined; consistency > adaptability. (`Exercise-4/hooks.py:118-175` PostToolUse normalisation is the canonical fixed extraction.)
2. **Q:** A workflow must audit an unfamiliar legacy monolith for security issues with no prior scope. Fixed or dynamic? **A:** Dynamic adaptive — dependencies and issues emerge during investigation.
3. **Q:** Agent reviews 20 docs in one pass; first 6 are thorough, last 8 miss hallucinated citations. Root cause? **A:** Attention dilution → multi-pass (`Exercise-2/TEST_LOGS.md:118-126` 8 errors when stripped, `Exercise-2/coordinator.py:165` per-finding dedicated context.)
4. **Q:** Why not just use a larger context window for the 14-file review? **A:** Larger window holds more tokens but doesn't allocate equal attention per item. Architectural fix (multi-pass) is required.
5. **Q:** Batching into 3 groups of 5 fixes dilution — do you still need an integration pass? **A:** Yes — batching alone misses cross-batch data flow and pattern consistency. Integration pass is mandatory.

---

## 9. Build Coach — Applying It

| You are building | Use | Structure |
|------------------|-----|-----------|
| `code_review` pipeline for 14 files | Fixed + multi-pass | 14 × local `AgentDefinition` (one file each, `tools: ["Read","Grep"]`) + 1 × integration `AgentDefinition` (`prompt: "Check cross-file data flow, API consistency, identical pattern evaluated differently"`) → `ClaudeCodeOptions(agents={...})` |
| `document_extraction` at scale | Fixed pipeline | `extract → validate schema → normalise (PostToolUse)` — `Exercise-4/hooks.py:49-116` `STATUS_MAP` + `DD_MM_YYYY_RE` |
| `legacy_audit` with unknown surface | Dynamic adaptive | `map → prioritise → execute → reprioritise on discovery` — plan evolves, not predetermined |
| Any multi-item review showing "detailed early, shallow late" | Multi-pass fix | Per-item passes + integration pass — not model/prompt/batching alone |

**Wiring pointer (SDK):**

```python
# Local passes — each file gets full attention budget
local_agents = {
    f"review_file_{i}": AgentDefinition(
        description=f"Review file {i} locally",
        prompt="Analyse ONLY this file for local bugs, style, complexity.",
        tools=["Read","Grep"],
    ) for i in range(1, 15)
}
integration_agent = AgentDefinition(
    description="Cross-file integration",
    prompt="Compare all local reviews for data flow issues and inconsistent pattern usage.",
    tools=[],  # reasoning only, receives prior outputs
)
options = ClaudeCodeOptions(
    allowed_tools=["Read","Task","Agent"],
    agents={**local_agents, "integration_agent": integration_agent},
    hooks={"PostToolUse": [{"matcher": "Agent", "hooks": [{"type": "command", "command": "python hooks/citation_envelope.py"}]}]}
)
# Coordinator: asyncio.gather(*local) → integration (NOT one-shot 14 files)
```

See `Exercise-2/coordinator.py:189-224` (`asyncio.gather` parallel local + synthesis integration), `Exercise-3/agent.py:211-223` + `handoff.py:25-34`.

---

## 10. Pointers — Where to Find Each Concept

| Concept | Code Pointer | Doc Pointer |
|---------|-------------|-------------|
| Fixed sequential pipeline (prompt chaining) | `Exercise-1/agent_loop.py:77-110` · `Exercise-3/agent.py:194-241` (decompose → gather → handoff) | This doc §2 + `WORKFLOW_ENFORCEMENT.md:11.1` |
| Dynamic adaptive decomposition | `Exercise-2/coordinator.py:62-80` (build options → adapt) · `Exercise-3/agent.py:72-136` (adaptive recovery) | This doc §3 + `WORKFLOW_ENFORCEMENT.md:11.2` |
| Selection framework (task → pattern) | `Exercise-3/agent.py:184-190` (3 concerns → fixed) vs `Exercise-2` research mapping | This doc §4 + `WORKFLOW_ENFORCEMENT.md:11.3` |
| Attention dilution — definition + symptoms | `Exercise-2/TEST_LOGS.md:118-126` (8 errors, shallow late) | This doc §5 + `WORKFLOW_ENFORCEMENT.md:11.4` |
| Multi-pass fix (per-item + integration) | `Exercise-2/coordinator.py:189-224` · `Exercise-3/agent.py:211-223` + `handoff.py:109-148` | This doc §5 + `WORKFLOW_ENFORCEMENT.md:11.4` |
| 14-file code review example | `Exercise-3/agent.py:211-223` local-per-concern analogue | This doc §5 |
| Exam trap: larger context window ≠ fix | `WORKFLOW_ENFORCEMENT.md:8.3` shared ceiling | This doc §6 |
| Exam trap: better prompt ≠ fix | `gate.py:171-184` `ENFORCEMENT_SPECTRUM` (92% vs 100%) | This doc §6 |
| Exam trap: batching without integration | `handoff.py:143-147` `concerns[]` + `agent.py:249-258` | This doc §6 |
| Practice scenario (A/B/C vs D, with A partial) | `Exercise-3/agent.py:249-258` verification (`concerns.length==3`) | This doc §7 |
| Concept check build coach | `Exercise-2/agents.py` · `Exercise-4/hooks.py` | This doc §8-9 |

---

## 11. Complete Line-by-Line Breakdown (Source Text — Verbatim Analysis)

> This section preserves the **complete line-by-line breakdown** provided for certification study. Every source line is quoted verbatim followed by its architectural interpretation and code pointer. Use as the authoritative "read the question stem" reference for §2–§10.

### Header & Navigation Links

| Source Line | Interpretation | Pointer |
|-------------|---------------|---------|
| **"Task Decomposition Strategies"** | States the core topic: the architectural discipline of breaking large, complex engineering goals into smaller subtasks for LLMs or AI agents. | `WORKFLOW_ENFORCEMENT.md:11` |
| **"Learn this interactively"** | Navigation prompt indicating hands-on, active learning modes are available. | `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:1` |
| **"|"** | Visual separator dividing the UI navigation options. | — |
| **"Concept Check"** | Navigation link to test theoretical understanding of the concepts. | This doc §8 |
| **"|"** | Visual separator. | — |
| **"Exam Sim"** | Navigation link to simulated test questions that reflect real certification exam constraints. | This doc §7 |
| **"|"** | Visual separator. | — |
| **"Build Coach"** | Navigation link to an interactive assistant that guides system architecture implementation. | This doc §9 |

### What You Need to Know

| Source Line | Interpretation |
|-------------|---------------|
| **"What You Need to Know"** | Section heading signaling the high-priority, testable core concepts. |
| **"Task decomposition is how you break complex work into pieces an agentic system can actually handle."** | Defines task decomposition: transforming monolithic, ambiguous prompts into discrete, manageable subtasks tailored to LLM operational constraints. |
| **"The exam tests two patterns and expects you to pick the right one for the task in front of you."** | Identifies the core assessment criteria: evaluating system design trade-offs between two specific architectural patterns. |
| **"Pick wrong and the work suffers in predictable ways."** | Highlights failure modes: using an inappropriate pattern directly leads to predictable execution breakdowns (e.g., pipeline rigidity or runaway dynamic costs). |
| **"It also tests one specific failure mode — attention dilution — that shows up when decomposition is too shallow."** | Introduces the primary risk of insufficient decomposition: attention dilution, which happens when too much information is forced into a single execution pass. |

### Pattern 1: Fixed Sequential Pipelines (Prompt Chaining)

| Source Line | Interpretation |
|-------------|---------------|
| **"Pattern 1: Fixed Sequential Pipelines (Prompt Chaining)"** | Names the first pattern: a deterministic, linear chain of prompts executing in a hardcoded sequence. |
| **"Fixed sequential pipelines break work into predetermined steps that execute in order."** | Defines the structure: steps and order are hardcoded before runtime; the flow cannot alter its path. |
| **"Each step takes the output of the previous step as input."** | Explains the data contract: standard Unix-style piping where Step $N$ consumes Step $N-1$'s output. |
| **"How it works: The workflow is defined in advance."** | Emphasizes static design: the control flow graph is known and fixed during the design phase. |
| **"Step 1 runs, its output feeds into Step 2, Step 2's output feeds into Step 3, and so on."** | Illustrates the continuous linear progression of intermediate outputs passing down the chain. |
| **"The sequence does not change based on intermediate results."** | States the core constraint: intermediate discoveries or surprises cannot branch, loop, or modify the execution path. |

#### Example — Code review pipeline

| Source Line | Interpretation | Code Analogue |
|-------------|---------------|---------------|
| **"Example — Code review pipeline:"** | Introduces a practical implementation of a fixed pipeline. | `Exercise-3/agent.py:194-223` |
| **"For each file, run a local analysis pass (style, bugs, complexity)."** | Step 1: Executes an isolated inspection pass focused purely on file-level concerns. | `Exercise-3/agent.py:211` `asyncio.gather` local passes |
| **"After all local passes, run a cross-file integration pass (data flow, API consistency, import chains)."** | Step 2: Executes a separate aggregation pass that evaluates inter-file relationships once local analyses are complete. | `handoff.py:109-148` unified pass |
| **"Compile results into a unified review report."** | Step 3: Takes the integrated outputs and formats them into a final deliverable. | `handoff.py:64-81` `compile_handoff` |

#### Best for, Advantages, and Limitations: Pattern 1

| Source Line | Interpretation |
|-------------|---------------|
| **"Best for: Predictable, structured tasks where the steps are known in advance."** | Specifies ideal problem domains: deterministic operations with stable input/output schemas. |
| **"Code reviews, document processing, data extraction pipelines, and compliance checks all fit this pattern."** | Lists concrete examples that fit fixed pipelines due to their invariant processing workflows. |
| **"Advantages: Consistent and reliable."** | Benefit 1: Highly repeatable and predictable output quality across identical inputs. |
| **"The same input always follows the same path."** | Benefit 2: Eliminates unpredictable branching or random agent behavior. |
| **"Easy to debug — you know exactly which step produced which output."** | Benefit 3: Clear observability; failures can be isolated to a single prompt step. |
| **"Easy to monitor — you can log the output of each step."** | Benefit 4: Traceability and logging are simple because state boundaries are well-defined. |
| **"Limitations: Cannot adapt to unexpected findings."** | Drawback 1: Lacks runtime branching; cannot alter its course if a step produces anomalous findings. |
| **"If Step 2 discovers something that should change the approach for Step 3, the pipeline can't adjust."** | Illustrates rigidity: unexpected discoveries in intermediate steps cannot dynamically reconfigure downstream prompts. |
| **"The steps are fixed regardless of what turns up along the way."** | Reinforces the fundamental trade-off: determinism at the expense of runtime adaptability. |

#### Key Concept: Pattern 1

| Source Line | Interpretation |
|-------------|---------------|
| **"Key Concept"** | Callout label highlighting a core exam takeaway. |
| **"Fixed sequential pipelines (prompt chaining) are best for predictable, structured tasks."** | Core rule: Pair fixed sequential pipelines with static, well-defined problem scopes. |
| **"They provide consistency and reliability but cannot adapt to unexpected findings during execution."** | Trade-off summary: Predictable behavior, but zero runtime flexibility. |

### Pattern 2: Dynamic Adaptive Decomposition

| Source Line | Interpretation |
|-------------|---------------|
| **"Pattern 2: Dynamic Adaptive Decomposition"** | Names the second pattern: an autonomous agentic approach where execution paths are planned and adjusted dynamically. |
| **"Dynamic adaptive decomposition generates subtasks based on what is discovered at each step."** | Defines dynamic planning: the plan is generated, revised, and executed conditionally at runtime. |
| **"The plan evolves as the agent learns more about the problem."** | Highlights iterative discovery: downstream actions depend directly on runtime findings. |
| **"How it works: The agent starts with a high-level goal, performs initial investigation, and generates a plan based on what it finds."** | Step-by-step mechanism: Starts with an objective, queries the environment, and constructs an initial roadmap. |
| **"As it executes the plan, it discovers new information that may change the remaining steps."** | Runtime feedback loop: Executing an action reveals previously hidden constraints or context. |
| **"The agent adapts the plan accordingly."** | Control flow update: The agent reprioritizes, appends, or deletes planned steps based on new evidence. |

#### Example — Adding tests to a legacy codebase

| Source Line | Interpretation |
|-------------|---------------|
| **"Example — Adding tests to a legacy codebase:"** | Introduces a practical use case where requirements cannot be predicted in advance. |
| **"Map the codebase structure (directories, modules, dependencies)."** | Step 1: Initial discovery to discover the project layout. |
| **"Identify high-impact areas (most-used modules, modules with the most bugs, untested critical paths)."** | Step 2: Heuristic assessment to determine high-leverage targets. |
| **"Create a prioritised test plan based on the mapping."** | Step 3: Formulating an initial prioritized backlog from discovery findings. |
| **"Start writing tests. Discover that Module A depends on Module B, which has no tests."** | Dynamic discovery: An unexpected blocker is discovered while executing the plan. |
| **"Reprioritise: test Module B first so Module A's tests can rely on it."** | Dynamic plan adaptation: The agent pivots execution order to unblock dependencies. |
| **"Continue adapting as new dependencies and issues emerge."** | Ongoing loop: Continuously discovering blockers, reprioritizing tasks, and resolving issues until the goal is met. |

#### Best for, Advantages, and Limitations: Pattern 2

| Source Line | Interpretation |
|-------------|---------------|
| **"Best for: Open-ended investigation tasks where the full scope is not known at the start."** | Target domain: Exploratory workflows where dependencies and scope must be uncovered dynamically. |
| **"Legacy system exploration, security audits, research projects, and debugging unfamiliar codebases all benefit from this pattern."** | Lists concrete examples requiring open-ended exploration and iterative testing. |
| **"Advantages: Adapts to the problem."** | Benefit 1: High flexibility and runtime responsiveness to unexpected inputs. |
| **"Can discover and respond to unexpected complexity."** | Benefit 2: Handles edge cases and emergent dependencies gracefully. |
| **"Produces more thorough results for open-ended tasks because it does not force-fit a predetermined plan."** | Benefit 3: Avoids the blind spots that occur when forcing dynamic problems into rigid pipelines. |
| **"Limitations: Less predictable."** | Drawback 1: Nondeterministic execution; runs can follow different paths each time. |
| **"Execution time varies depending on what is discovered."** | Drawback 2: Dynamic branching leads to variable execution times and costs. |
| **"Harder to estimate completion time or resource usage."** | Drawback 3: Token consumption and total latency are difficult to forecast in advance. |
| **"More difficult to debug when things go wrong."** | Drawback 4: Diagnosing failures is complex because the call trace differs across executions. |

### Selecting the Right Pattern (Comparison Table Breakdown)

| Source Line | Interpretation |
|-------------|---------------|
| **"Selecting the Right Pattern"** | Section heading focused on architectural decision-making. |
| **"The exam tests your ability to match the pattern to the task:"** | Emphasizes the need to evaluate requirements against architectural trade-offs. |
| **"Task Characteristics \| Pattern \| Reasoning"** | Defines table headers: evaluation criteria, chosen pattern, and architectural justification. |
| **"Steps known in advance, structured input \| Fixed pipeline \| Consistency and reliability outweigh adaptability"** | Scenario 1: Stable workflows favor fixed pipelines for determinism and repeatability. |
| **"Open-ended, unknown scope \| Dynamic decomposition \| Adaptability is essential when the problem is not fully defined"** | Scenario 2: Uncharted problems require dynamic planning to handle emergent complexity. |
| **"Multi-file code review \| Fixed pipeline \| Per-file analysis + cross-file integration is predictable"** | Scenario 3: Code reviews follow a known structure (per-file review then aggregation), making fixed pipelines ideal. |
| **"Legacy codebase exploration \| Dynamic decomposition \| Dependencies and issues emerge during investigation"** | Scenario 4: Unknown dependencies require dynamic exploration and plan adjustments. |
| **"Document extraction \| Fixed pipeline \| Fields and format are predetermined"** | Scenario 5: Static schemas and known target fields require a structured, linear pipeline. |
| **"Debugging an unfamiliar system \| Dynamic decomposition \| Root cause is unknown; investigation must adapt"** | Scenario 6: Root cause analysis requires hypothesis generation, testing, and dynamic pivoting. |

#### Exam Trap 1

| Source Line | Interpretation |
|-------------|---------------|
| **"Exam Trap"** | Warning callout for common exam pitfalls. |
| **"The exam may present a fixed pipeline as the solution for an open-ended investigation task, or dynamic decomposition for a structured processing task."** | Identifies the distractor pattern: test questions will mismatch problems and architectures. |
| **"Match the pattern to the task characteristics, not to what sounds more sophisticated."** | Core test-taking rule: Choose based on task predictability and scope, not complexity or novelty. |

### The Attention Dilution Problem

| Source Line | Interpretation |
|-------------|---------------|
| **"The Attention Dilution Problem"** | Heading for the core LLM failure mode caused by shallow decomposition. |
| **"Attention dilution is a specific failure mode that occurs when an agent processes too many items in a single pass."** | Definition: Forcing too many items into one prompt disperses the model's self-attention weights across too many tokens. |
| **"The result is inconsistent depth — the agent produces thorough analysis for some items and misses obvious issues in others."** | Concrete impact: Analysis quality degrades across items, creating uneven, unreliable output. |
| **"The telltale symptoms:"** | Signals indicating a system is suffering from attention dilution. |
| **"Detailed feedback for the first few files, increasingly shallow analysis for later files."** | Symptom 1: Front-loaded depth followed by progressive degradation across later items. |
| **"A pattern flagged as problematic in one file while identical code is approved in another file."** | Symptom 2: Inconsistent evaluation of identical code patterns across the same run. |
| **"Obvious bugs missed in some files while minor style issues are caught in others."** | Symptom 3: Severe quality discrepancies, where basic bugs are missed while trivial issues are flagged elsewhere. |
| **"Why it happens: The model allocates attention across all items in the context."** | Root cause: Attention budgets must distribute over the entire sequence length. |
| **"When there are too many items, attention per item decreases."** | Mathematical/architectural reality: As sequence length and items increase, token-to-token attention per item drops. |
| **"Early items get disproportionate attention; later items get skimmed."** | Structural behavior: Due to autoregressive processing and positional biases, early items receive deeper analysis while later items are neglected. |

### The Fix: Multi-Pass Architecture

| Source Line | Interpretation |
|-------------|---------------|
| **"The fix: Multi-pass architecture."** | Names the architectural solution: breaking a single overloaded pass into isolated, layered passes. |
| **"Split the work into two layers:"** | Defines a two-tier decomposition strategy. |
| **"Per-item local analysis passes: analyse each file (or document, or module) individually in its own pass."** | Layer 1: Run isolated passes per item so each document or file receives full, undivided attention. |
| **"Each pass has the full attention budget focused on a single item."** | Mechanism: Maximizes token-level attention by keeping the context focused entirely on one item. |
| **"Cross-item integration pass: after all local passes complete, run a separate pass that looks across all items for cross-cutting concerns (data flow issues, inconsistent pattern usage, cross-file dependencies)."** | Layer 2: A separate consolidation pass processes local findings to catch cross-cutting, system-wide relationships. |
| **"The per-item passes catch local issues consistently because each item gets dedicated attention."** | Why Layer 1 works: Eliminates shallow reviews by giving every item its own focused pass. |
| **"The integration pass catches cross-item issues because it focuses specifically on relationships between items rather than trying to do everything at once."** | Why Layer 2 works: Separates holistic synthesis from item-level inspection, preventing cognitive overload. |

### Practical Example: The 14-File Code Review

| Source Line | Interpretation |
|-------------|---------------|
| **"Practical Example: The 14-File Code Review"** | Case study demonstrating attention dilution in a real engineering task. |
| **"A code review agent processes 14 files in a single pass."** | The experimental setup: A single prompt attempts to process 14 files simultaneously. |
| **"The results:"** | Introducing the observed failure patterns. |
| **"Files 1-5: detailed feedback with specific line references, bug identification, and improvement suggestions."** | Early items: The model applies thorough analysis while context depth and focus remain high. |
| **"Files 6-9: moderate feedback with some issues identified but less thorough analysis."** | Middle items: Attention begins to degrade; feedback becomes broader and less detailed. |
| **"Files 10-14: superficial feedback that misses obvious null pointer bugs and SQL injection vulnerabilities."** | Late items: Severe attention dilution; the model skims files and misses critical bugs. |
| **"A forEach loop flagged as inefficient in File 3, while identical code in File 11 receives no comment."** | Cross-item inconsistency: Attention degradation causes contradictory evaluations of identical code. |
| **"This is attention dilution."** | Diagnosis: Confirms the failure stems from attention allocation, not model intelligence. |
| **"The fix is not a better model, a larger context window, or a more detailed prompt."** | Core concept: System architecture problems cannot be solved by upgrading model scale or tweaking prompts. |
| **"The fix is structural: split into 14 per-file analysis passes (each focused on one file) plus a cross-file integration pass (checking for data flow issues and pattern consistency across all files)."** | The architectural solution: 14 isolated local passes followed by 1 cross-file integration pass. |
| **"The multi-pass approach catches the null pointer bugs in Files 10-14 (because each file gets its own dedicated pass) and identifies the inconsistent forEach evaluation (because the integration pass specifically checks for cross-file pattern consistency)."** | Resolution: Dedicated local attention catches edge bugs, while the integration pass enforces global consistency. |

### Exam Traps Breakdown

| Source Line | Trap & Distractor | Correct Principle |
|-------------|-------------------|-------------------|
| **"Suggesting a more powerful model or larger context window as the fix for attention dilution"** | Trap 1 distractor: Claiming raw model scale or larger context windows solves attention dilution. | Attention dilution is architectural, not model capability — `WORKFLOW_ENFORCEMENT.md:8.3` |
| **"Attention dilution is a specific failure mode..." / "Processing too many items in a single pass produces inconsistent depth regardless of model power or context size."** | Reinforces: Even frontier models suffer from attention dispersion. | The fix is multi-pass architecture — `Exercise-2/coordinator.py:189-224` |
| **"Proposing a single-pass review with better prompts as equivalent to multi-pass architecture"** | Trap 2 distractor: Believing strict system instructions can force equal attention. | Better prompts improve average quality but do not solve fundamental allocation — `gate.py:171-184` |
| **"Multi-pass architecture ensures each item receives dedicated attention, which a single-pass approach cannot guarantee."** | Architectural guarantee: Only isolated requests provide deterministic budget. | `handoff.py:109-148` integration |
| **"Applying fixed pipelines to open-ended investigation tasks"** | Trap 3 distractor: Using deterministic sequential chains for unknown paths. | Open-ended requires adaptability → dynamic; fixed cannot respond — §4 |
| **"Batching files into groups without adding a cross-file integration pass"** | Trap 4 distractor: Groups of 5 but omitting aggregation. | Batching reduces within-batch dilution but misses cross-batch data flow/pattern consistency — `agent.py:249-258` |

### Practice Scenario & Options

| Source Line | Interpretation | Verdict |
|-------------|---------------|---------|
| **"Practice Scenario"** | Introduces an exam-style scenario to test application. | — |
| **"A code review agent processes 14 files and produces detailed feedback for the first 5 files but misses obvious bugs in files 10-14."** | Establishes primary symptom: Front-loaded thoroughness followed by degraded analysis. | Attention dilution — This doc §5 |
| **"It also flags a forEach loop as inefficient in one file while approving identical code in another."** | Establishes secondary symptom: Cross-file evaluative inconsistency. | Cross-file integration missing — This doc §5 |
| **"What is the root cause and the most appropriate solution?"** | Demands both diagnosis and structural fix. | Attention dilution → multi-pass |
| **"Option A: Reduce the number of files per review to 5 and process in sequential batches of 5 files each"** | Incorrect: Addresses within-batch dilution, but lacks a cross-file integration pass to catch cross-batch bugs and inconsistencies. | **Partial** — `WORKFLOW_ENFORCEMENT.md:11.6` |
| **"Option B: The model context window is too small to hold all 14 files — upgrade to a model with a larger context window"** | Incorrect: 14 files easily fit in modern contexts; dilution is an attention distribution problem, not a context capacity limit. | **Wrong** — `WORKFLOW_ENFORCEMENT.md:8.3` |
| **"Option C: Add a stronger system prompt emphasising the importance of reviewing all files with equal thoroughness"** | Incorrect: Prompting cannot overcome structural dispersion of attention. | **Wrong** — `gate.py:171-184` |
| **"Option D: Split the review into per-file local analysis passes plus a separate cross-file integration pass to avoid attention dilution"** | Correct: Diagnoses root cause and applies the two-layer multi-pass architecture. | **Correct** — `Exercise-3/agent.py:211-223` + `handoff.py:109-148` |

> **Source fidelity note:** All quoted lines above are verbatim from the provided certification text. Interpretations map each line to its exam-tested architectural principle and repository analogue. For the condensed exam framework, see §4 (selection table), §5–§6 (dilution + traps), §7 (D correct, A partial).

---

*Generated as supplement to `WORKFLOW_ENFORCEMENT.md` §11, `CODE_MAP.md` §5A, and `FDE_PERSPECTIVE.md`. Run `python Exercise-3/agent.py` (mocked) to verify fixed pipeline; `python Exercise-2/coordinator.py` to verify parallel local + integration pattern.*
