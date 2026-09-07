# Multi-Pass Code Review Pipeline — Attention Dilution Build Exercise

> **Exercise 5** · 60 minutes · CCAR-F Task — Task Decomposition Strategies (Fixed vs Dynamic + Attention Dilution)
> Demonstrates **why attention dilution produces inconsistent depth in single-pass reviews**, how **multi-pass architecture (per-item local + cross-item integration)** solves the structural attention allocation problem, and the **difference between fixed sequential pipelines and dynamic adaptive decomposition**.

---

## What you'll learn

| # | Concept | Exam angle |
|---|---------|------------|
| 1 | **Why 10+ files threshold matters** — dilution becomes observable at scale (exam uses 14 files: detailed early, superficial late) | Setup must replicate scale — `load_codebase` handles 14 files |
| 2 | **Single-pass baseline shows attention dilution** — thorough early, shallow middle, missed bugs + contradictory evaluation late | Recognise symptoms: early thorough vs late shallow + same pattern flagged/approved |
| 3 | **Per-file local analysis passes give each file full attention budget** — structural fix, not better prompts | Consistent depth across all files (last file ≈ first file) with structured output |
| 4 | **Cross-file integration pass catches what per-file cannot** — data flow, API consistency, pattern contradictions | Batching without integration still misses cross-cutting issues (exam trap) |
| 5 | **Quantitative comparison proves architectural fix** — same model, lower std dev + no drop-off in multi-pass | Calculate per-file std dev: single-pass high vs multi-pass low |
| 6 | **Contradictory pattern artefacts** — `forEach` flagged in File_03 but approved in File_11 (identical code) | Clearest symptom — document contradictions |

---

## Architecture

```
sample_codebase (14 .ts files) — mixed good/bugs + repeated patterns
         │
         ├─► load_codebase(dir) — Map<fileName, content> (10+ threshold)          Step 1
         │
         ├─► singlePassReview(codebase) — ONE prompt with all files concatenated   Step 2
         │       └─► produces ReviewResult[] — diluted: Files 1-5 detailed, 10-14 superficial,
         │           forEach flagged in early file only, null pointer + SQLi missed late
         │
         ├─► perFileReview(codebase) — ONE prompt per file (full attention each)   Step 3
         │       └─► produces FileReview[] — structured {fileName, issues[{line, severity, description}], bugCount}
         │           consistent depth: last file ≈ first file, bugCount 3 each
         │
         ├─► crossFilePass(codebase, perFile) — summaries + import graph           Step 4
         │       └─► CrossFileIssue[] — data_flow, api_consistency, pattern_inconsistency, import_chain
         │           (6 issues: forEach inconsistency, .value vs .data, silent catch vs throw, refund param order, db hotspot, null propagation)
         │
         ├─► compareResults(single, multi) — table + mean/std dev + early vs late  Step 5
         │       └─► multi-pass total 43 vs single-pass 25 (+72%), sd 0.26 vs 1.08, drop-off 2.2 → -0.2 (disappears)
         │
         └─► findContradictions(single, codebase) — artefacts                     Step 6
                 └─► forEach flagged in File_02/03 but approved in File_11/14; SQLi flagged early missed late
```

**Pattern mapping:**

| Task | Pattern | Why |
|------|---------|-----|
| Code review pipeline (this exercise) | **Fixed sequential** (prompt chaining) — predetermined: local → integration → compare | Steps known in advance, structured input |
| Adding tests to legacy codebase | **Dynamic adaptive** — plan evolves with discovery | Unknown scope, dependencies emerge |
| Document extraction | Fixed | Fields/format predetermined |
| Debugging unfamiliar system | Dynamic | Root cause unknown, must adapt |

> **Trap:** Larger context window / stronger prompt / single-pass better prompt ≡ multi-pass is wrong — architectural, not capability. Batching into 5s without integration still misses cross-file.

---

## Steps — Nudge → Guidance → Starter → Expected

### Step 1 — Create a directory with ≥10 source files

**Why:** 10+ file threshold is where dilution becomes observable. Exam uses 14 files.

**You should see:** `load_codebase` reads all `.ts`/`.js` files, handles 14 files.

**Nudge:** You need a directory with enough files to observe degradation. What files have reviewable patterns?

**Guidance:** Create or use a directory with 10-15 source files containing a mix of good code, bugs, repeated patterns. Include at least one bug pattern appearing in multiple files (e.g., `users.forEach`).

**Starter:**

```typescript
import fs from "fs";
import path from "path";

async function loadCodebase(dirPath: string): Promise<Map<string, string>> {
  const files = fs.readdirSync(dirPath)
    .filter(f => f.endsWith(".ts") || f.endsWith(".js"));
  const codebase = new Map<string, string>();
  for (const file of files) {
    codebase.set(file, fs.readFileSync(path.join(dirPath, file), "utf-8"));
  }
  console.log(`Loaded ${codebase.size} files for review`);
  return codebase;
}
```

**Python impl:** `Exercise-5/pipeline.py:56-94` `load_codebase(dir_path: str) -> dict[str, str]` — sorted, 10+ threshold check, repeated-pattern scan.

---

### Step 2 — Single-pass review (baseline)

**Why:** Baseline that demonstrates attention dilution — thorough early, shallow late, contradictory evaluation.

**You should see:** Early files detailed with line refs + bug IDs, later files brief/missing.

**Nudge:** Pass all file contents to the model in a single prompt. How does quality vary from first to last?

**Guidance:** Concatenate all file contents into a single prompt and ask for a code review. Record number of issues found per file and level of detail for each.

**Starter:**

```typescript
async function singlePassReview(codebase: Map<string, string>): Promise<ReviewResult[]> {
  const allCode = Array.from(codebase.entries())
    .map(([name, content]) => `=== ${name} ===\n${content}`)
    .join("\n\n");
  const response = await client.messages.create({
    model: "claude-sonnet-5",
    max_tokens: 4096,
    messages: [{
      role: "user",
      content: `Review all files for bugs, style issues, and security vulnerabilities. Provide specific line references for each issue.\n\n${allCode}`
    }]
  });
  return parseReviewResults(response.content.find(b => b.type === "text").text);
}
```

**Python impl:** `Exercise-5/pipeline.py:149-214` `single_pass_review(codebase, use_live, client)` — mocked reproduces exam artefact: `File_01-05` 3-4 issues detailed, `File_06-09` 1-2 moderate, `File_10-14` 0-1 superficial (misses SQL injection + null pointer + hardcoded secret), `forEach` flagged only in `File_02/03`.

---

### Step 3 — Per-file local analysis passes (structured)

**Why:** Per-file passes give each file the full attention budget — first layer of multi-pass. Contrast with single-pass to show structural fix.

**You should see:** Consistent depth — last file same detail as first. Structured: `fileName`, `issues[{line, severity, description}]`, `bugCount`.

**Nudge:** How does reviewing one file at a time change attention allocation? Each file gets the full context budget.

**Guidance:** Send each file individually with same review prompt. Collect structured output for each: file name, issues array with line numbers, severity, description.

**Starter:**

```typescript
interface FileReview {
  fileName: string;
  issues: { line: number; severity: string; description: string }[];
  bugCount: number;
}

async function perFileReview(codebase: Map<string, string>): Promise<FileReview[]> {
  const reviews: FileReview[] = [];
  for (const [name, content] of codebase) {
    const response = await client.messages.create({
      model: "claude-sonnet-5",
      max_tokens: 2048,
      messages: [{
        role: "user",
        content: `Review this file for bugs, style issues, and security vulnerabilities. Return JSON with issues array (line, severity, description).\n\n=== ${name} ===\n${content}`
      }]
    });
    reviews.push(JSON.parse(response.content.find(b => b.type === "text").text));
  }
  return reviews;
}
```

**Python impl:** `Exercise-5/pipeline.py:261-342` `per_file_review(...)` — mocked `FileReview` with `Issue(line, severity, description, category)` — 3 issues per file (4 for File_14), SD `0.26` vs single-pass `1.08`, `File_11` now correctly flags `forEach` + SQL injection + null pointer.

---

### Step 4 — Cross-file integration pass

**Why:** Per-file catches local issues but misses cross-cutting concerns. Exam tests whether you include integration — batching without it still misses data flow + pattern inconsistencies.

**You should see:** Separate analysis over per-file summaries + import graph → data flow, API consistency, contradictory pattern usage.

**Nudge:** What can a cross-file pass catch that per-file cannot? Think about relationships between files.

**Guidance:** Feed per-file summaries plus file structure information into a dedicated cross-file prompt. Ask about data flow, import chains, API consistency, contradictory pattern usage.

**Starter:**

```typescript
async function crossFilePass(codebase: Map<string, string>, perFileResults: FileReview[]): Promise<CrossFileIssue[]> {
  const summary = perFileResults.map(r =>
    `${r.fileName}: ${r.bugCount} issues - ${r.issues.map(i => i.description).join("; ")}`
  ).join("\n");
  const imports = extractImportGraph(codebase);
  const response = await client.messages.create({
    model: "claude-sonnet-5",
    max_tokens: 2048,
    messages: [{
      role: "user",
      content: `Cross-file integration review. Check for:\n1. Data flow issues between modules\n2. Inconsistent API usage across files\n3. Same pattern handled differently in different files\n\nPer-file summaries:\n${summary}\n\nImport graph:\n${JSON.stringify(imports)}`
    }]
  });
  return JSON.parse(response.content.find(b => b.type === "text").text);
}
```

**Python impl:** `Exercise-5/pipeline.py:371-436` `cross_file_pass(...)` — builds `summary` + `extract_import_graph(codebase: dict) -> dict[file, imports]` via `import` regex (`pipeline.py:96-111`), mocked 6 findings: `pattern_inconsistency` forEach (`File_03/11/14`), `data_flow` `.value` vs `.data` (`File_12→File_14`), `api_consistency` silent catch vs throw (`File_06/08/14`) and refund param order (`File_13/07`), `import_chain` db hotspot (`File_04`), `data_flow` null propagation (`File_01/03/11/13/14`).

---

### Step 5 — Compare results (quantitative proof)

**Why:** Demonstrates exam argument quantitatively — same model produces better results with multi-pass, proving fix is structural.

**You should see:** Comparison table: more total issues by multi-pass, consistent counts (no drop-off), cross-file only by integration.

**Nudge:** Compare issue counts per file between single-pass and multi-pass. Is there a drop-off pattern that disappears?

**Guidance:** For each file, compare number of issues found in single-pass vs per-file pass. Calculate std dev of issues per file for each approach — lower deviation means more consistent.

**Starter:**

```typescript
function compareResults(singlePass: ReviewResult[], multiPass: FileReview[]) {
  console.log("=== Consistency Comparison ===");
  for (let i = 0; i < multiPass.length; i++) {
    const sp = singlePass.find(r => r.fileName === multiPass[i].fileName);
    console.log(`${multiPass[i].fileName}: single-pass=${sp?.issues.length ?? 0}, multi-pass=${multiPass[i].bugCount}`);
  }
  const spCounts = singlePass.map(r => r.issues.length);
  const mpCounts = multiPass.map(r => r.bugCount);
  console.log(`Single-pass std dev: ${stdDev(spCounts).toFixed(2)}`);
  console.log(`Multi-pass std dev: ${stdDev(mpCounts).toFixed(2)}`);
}
```

**Python impl:** `Exercise-5/pipeline.py:443-501` `compare_results(single_pass, multi_pass) -> dict` — prints per-file table, `total` (`25` vs `43` `+72%`), `mean` (`1.79` vs `3.07`), `stdDev` (`1.08` vs `0.26`), `early Files 1-5 avg 3.0` vs `late Files 10-14 avg 0.8` (drop `2.2`, `73%`) → multi-pass `early 3.0` vs `late 3.2` (no drop-off, structural proof).

---

### Step 6 — Record contradictions (artefacts)

**Why:** Contradictory pattern evaluation is the clearest symptom. Exam uses `forEach` flagged in File_03 but approved in File_11 — documenting proves structural nature.

**You should see:** At least one case where identical code treated differently across files; multi-pass treats consistently.

**Nudge:** Search for same code pattern appearing in multiple files. Did single-pass evaluate consistently?

**Guidance:** Compare single-pass findings for files containing same patterns. Look for cases where pattern flagged in early file but ignored in later file.

**Starter:**

```typescript
function findContradictions(results: ReviewResult[], codebase: Map<string, string>): string[] {
  const contradictions: string[] = [];
  const patternFiles = findDuplicatePatterns(codebase);
  for (const [pattern, files] of patternFiles) {
    const flagged = files.filter(f =>
      results.find(r => r.fileName === f)?.issues.some(i => i.description.includes(pattern))
    );
    const notFlagged = files.filter(f => !flagged.includes(f));
    if (flagged.length > 0 && notFlagged.length > 0) {
      contradictions.push(
        `Pattern "${pattern}" flagged in [${flagged.join(", ")}] but approved in [${notFlagged.join(", ")}]`
      );
    }
  }
  return contradictions;
}
```

**Python impl:** `Exercise-5/pipeline.py:543-611` `find_contradictions(results, codebase) -> list[str]` + `find_duplicate_patterns(codebase) -> dict[pattern, files]` (`pipeline.py:108-121` scans `.forEach` + SQL injection) — mocked single-pass: `forEach` flagged in `File_02/03` but approved in `File_11/14`; `SQL injection` flagged in `File_04` but missed in `File_10/11/12/13/14`; multi-pass resolves: `forEach` flagged consistently in 4 files.

---

## Files

| File | Purpose |
|------|---------|
| `pipeline.py` | All 6 steps: `load_codebase` + `single_pass_review` + `per_file_review` + `cross_file_pass` + `compare_results` + `find_contradictions` + mocked artefacts + live Messages API loop |
| `sample_codebase/File_0*.ts` | 14 TypeScript files (27–34 lines each) with mixed good/bugs + repeated patterns: `File_03`/`File_11`/`File_14` same `forEach`, SQL injection in `File_04/10/11/12/13/14`, null pointers in `File_01/03/06/10/11/12/13/14`, auth/secret issues, import chains for data flow |
| `comparison_output.json` | Generated artifact after `python pipeline.py` — single + per-file + cross-file + stats + contradictions |

---

## Run

```bash
cd Exercise-5

# Mocked demo — all 6 steps without API key (default, deterministic)
python pipeline.py

# Live Messages API — exercises real model with same 6 steps (requires ANTHROPIC_API_KEY)
pip install anthropic
export ANTHROPIC_API_KEY="sk-ant-..."
python pipeline.py --live

# Custom codebase directory
python pipeline.py --dir ./sample_codebase --live
python pipeline.py --dir /path/to/your/repo --live
```

Expected mocked output (all PASS):

```
Step 1 — 10+ files loaded: ✓ 14 files (threshold met)
Step 2 — single-pass dilution observable: early 3.0 vs late 0.8 (drop 2.2, 73%)
Step 3 — per-file structured + consistent depth: 43 issues, sd 0.26 (last file ≈ first file)
Step 4 — cross-file integration (3+ issues): 6 issues — forEach inconsistency, .value vs .data, silent catch vs throw, refund param order, db hotspot, null propagation
Step 5 — compare: multi-pass 43 vs single 25 (+72%), sd 0.26 vs 1.08, drop-off disappears
Step 6 — artefacts documented: forEach flagged in [File_02.ts, File_03.ts] but approved in [File_11.ts, File_14.ts] + SQL injection missed late

Overall: ✓ ALL PASS
Attention dilution is architectural — same model, structural multi-pass fix (not better prompts, not larger window).
Exam answer D: per-file local passes + cross-file integration pass. A partial: batching without integration still misses cross-file.
```

---

## Models

`claude-haiku-4-5-20251001` (mocked + live `claude-sonnet-4-20250514` when `--live`) — consistent with Exercises 1–4.

---

## Relation to Task Decomposition Supplement

See `Exercise-3/TASK_DECOMPOSITION_SUPPLEMENT.md:1-11` deep dive + `WORKFLOW_ENFORCEMENT.md:11` summary + `CODE_MAP.md:5A` pointers. Practice scenario answer **D** (`§7` / `§11.6`): A is partial (batching without integration), B/C wrong (window/prompt).
