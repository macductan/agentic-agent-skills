# Portable 4-Tier Blind Audit Gate Specification (`0 BLOCK`)

A project-agnostic verification specification used by `local-problem-workflow`, `local-plan-orchestrator`, and `local-system-audit-refactor` to prevent bugs, broken caller contracts, and `BLOCK` review outcomes on medium and large tasks.

## 1. The 4-Tier Defense-in-Depth Architecture

1. **Tier 1 — Pre-Code Impact & Contract Freeze (before Wave 1):**
   - Run real caller discovery (`rg`) for every public symbol, route, schema, CLI flag, or shared UI prop being touched.
   - Freeze signatures, JSON payload shapes, DB schemas, and default composition-root wiring before dispatching parallel workers.
   - For UI/module rewrites or migrations, build a **Parity & Guard Inventory** so zero controls, dialogs, sanitizers, or status gates are silently dropped.
   - Cap each Wave diff budget at `≤ 8–10` files or `≤ 400–600` LOC (split larger work into multiple Waves).
2. **Tier 2 — Deterministic Automated Gate (0-token, before any AI audit):**
   - Run tests for modified modules **plus caller/contract tests** (never only newly mocked unit tests).
   - Run typecheck, lint, build, and schema/OpenAPI sync checks detected for the stack (Section 5).
   - Fail Tier 2 -> send straight back to the worker without spending AI audit tokens.
3. **Tier 3 — Blind Dynamic 3-Role `run_workflow` Audit (`audit_diff_workflow.py`):**
   - Execute `workflows/audit_diff_workflow.py` via `run_workflow` so reviewers have **zero chat bias** from the implementer.
   - **Hard cap `≤ 3` dynamic task-specific reviewers (NO shard multiplication):** Pass custom `roles` (`[{"name","focus","checklist"}]`) tailored to the task, or let the Auto-Role Selector pick `1–3` roles from the Role Catalog (`combined_small`, `correctness_tests`, `ui_lifecycle_parity`, `contracts_callers`, `security_isolation`, `db_concurrency`, `infra_runtime`, `spec_architecture`). Default model: `"inherit"` (deep multi-hop reasoning).
   - Packs a **100%-coverage File Manifest** + bounded inline diff (`max_inline_diff_chars=90000`) with `[DEFERRED — inspect directly with read_file]` markers for large files.
   - **Read-Only Static Audit:** Reviewers are strictly forbidden from running `pytest`, `unittest`, `vitest`, `npm/bun test`, `vite build`, `go test`, or `cargo test` inside audit agents.
   - **On-Demand Consolidator:** Skipped automatically (0-token `PASS`) when there are `0` BLOCKs, `0` findings with `confidence >= 75`, `100%` coverage, and `<= 15` total findings; otherwise cross-verifies candidates against actual source files.
   - Enforces a deterministic Python verdict override: any missed file OR any `BLOCK` finding (`confidence >= 80`) forces `verdict = "BLOCK"`.
4. **Tier 4 — Mandatory Final Cumulative Audit + Delta-Only Fix-ReAudit Loop:**
   - After ALL Waves are merged/rebased onto the target branch, run `audit_diff_workflow.py` with `mode: "cumulative"` over the full `base...HEAD` diff (still hard-capped at `≤ 3` dynamic roles).
   - Only allowed to produce `walkthrough.md` and hand off when **`verdict == "PASS"` (`0 BLOCK`)**.
   - On `BLOCK`: assign exact JSON findings to the owning worker -> fix root cause + add regression test -> re-run Tier 2 + **Delta-Only Re-Audit** (`base_ref: "<pre_fix_commit>"` for Cycle 1+ — do NOT re-scan the entire branch). Maximum **2 fix cycles**; if `BLOCK` persists after 2 cycles, trigger the Stop Gate.

---

## 2. Pre-Code Templates (Mandatory for Tier M / L)

### 2.1. Impact & Contract Matrix
| Target Symbol / Endpoint / Table | External Callers (`rg`) | Frozen Contract (args / JSON keys / status) | Negative Invariant / Failure Mode |
|---|---|---|---|
| `example_fn` / `GET /api/...` | `path/a.py`, `src/b.tsx` | Exact fields & types | What must NOT break on empty/error/409/429 |

### 2.2. Parity & Guard Inventory Matrix (Rewrites / Migrations / Large UI Upgrades)
| Legacy Feature / Control / Guard | Old Location | New Location | Regression Test / Check |
|---|---|---|---|
| ConfirmDialog / unlock gate / sanitizer / filter / isolation | `old/path` | `new/path` | `test_...` |

---

## 3. Eight High-Frequency `BLOCK` Classes Checked Automatically

1. **API / JSON Shape & OpenAPI Drift:** Client assumes keys that don't match live backend responses; backend route changes without syncing OpenAPI/generated schema types.
2. **Feature / Parity Regression on Rewrites:** Existing controls, fields, confirmation dialogs, or unlock/status gates silently dropped during migration.
3. **Runtime UI / Framework Traps:** Raw objects rendered directly in JSX/templates (e.g. React #31), unstable default object/array refs inside effects causing infinite render loops (e.g. React #185), missing busy/disabled locks on async actions, lost persisted state.
4. **Dropped Safety Guards & Unwired Composition Root:** Missing URL/DOM sanitization, unguarded destructive actions, or new guard/adapter classes tested in isolation without wiring into `create_app()` / main router / DI root.
5. **Layout / Responsive / Z-Index & Tenant/Channel Isolation:** Backdrop z-index above sidebar/modal, mobile responsive overflow/breakage, cross-channel/tenant data bleed.
6. **Rebase / Merge Drift:** Props, args, or fields silently lost during rebase/merge (caught by the final cumulative `base...HEAD` audit).
7. **Mock-Drift / Fake-Green Tests:** Unit tests mocking invented JSON payloads/props instead of real contracts.
8. **Scope Creep / Over-Refactoring:** Unrequested refactors outside Write Boundary inflating blast radius.

---

## 4. Dynamic Role Matrix (`1–3` Task-Specific Reviewers, `"inherit"` Default)

| Tier | Trigger Criteria | Blind Reviewer Agents (Hard Cap `≤ 3`) | Consolidator |
|---|---|---|---|
| **S (Small)** | `≤ 3` code files, `< 150` LOC, no risk flags | **`1`** (`combined_small` or 1 custom role) | On-demand (only if BLOCK / `conf >= 75` / missed / `> 15`) |
| **M (Medium)** | `4–12` code files, `150–500` LOC, or touches API/UI/risk surface (wave mode) | **`2–3`** (`correctness_tests` anchor + 1–2 dynamic specialist roles, or custom `roles`) | On-demand (0-token skip when clean) |
| **L (Large)** | `> 12` code files, `> 500` LOC, rewrite/parity (`+≥200 / -≥200`), or cumulative diff touching DB/Auth/Infra | **`3`** hard cap (overflow risk surfaces merged into the 2 specialist slots) | On-demand (0-token skip when clean) |

**Role Catalog (auto-selected when `args["roles"]` is omitted):**
- Anchor: `correctness_tests` (bugs, edge cases, test sufficiency & mock-drift)
- Specialists: `ui_lifecycle_parity`, `contracts_callers`, `security_isolation`, `db_concurrency`, `infra_runtime`, `spec_architecture`

### Exact `run_workflow` Invocation

Wave Audit (inside each Wave Exit Gate — pass `1–3` task-specific `roles` when helpful):
```python
run_workflow(
    ScriptPath="<abs-repo-root>/.agents/skills/local-plan-orchestrator/workflows/audit_diff_workflow.py",
    Description="Wave N dynamic blind diff audit",
    Args={
        "mode": "wave",
        "tier": "auto",
        "include_uncommitted": True,
        "write_boundary": ["path/to/wave/dir/"],
        "roles": [  # optional; hard-capped <= 3
            {"name": "Schema & Locking Reviewer", "focus": "migrations & rollback", "checklist": "..."},
            {"name": "Caller & Contract Reviewer", "focus": "REST/CLI/MCP parity", "checklist": "..."},
        ],
        "reviewer_model": "inherit",
        "plan_path": "<Artifact Directory Path>/implementation_plan.md",
        "output_path": "<Artifact Directory Path>/audit_wave_N.md",
    },
)
```

Final Cumulative Audit (Cycle 0 before `walkthrough.md`) & Delta-Only Re-Audit (Cycle 1+):
```python
run_workflow(
    ScriptPath="<abs-repo-root>/.agents/skills/local-plan-orchestrator/workflows/audit_diff_workflow.py",
    Description="Final cumulative dynamic 3-role audit (0 BLOCK gate)",
    Args={
        "mode": "cumulative",
        "tier": "auto",
        "base_ref": "origin/main",  # Cycle 1+: set to "<pre_fix_commit>" for delta-only re-audit
        "include_uncommitted": True,
        "parity_mode": False,  # set True for UI/module rewrites or migrations
        "max_reviewers": 3,
        "max_inline_diff_chars": 90000,
        "reviewer_model": "inherit",
        "spec_path": "<Artifact Directory Path>/grill_me_spec.md",
        "plan_path": "<Artifact Directory Path>/implementation_plan.md",
        "output_path": "<Artifact Directory Path>/audit_final.md",
    },
)
```

---

## 5. Portable Verification Auto-Detection (Tier 2)

| Stack Signal | Typical Deterministic Checks |
|---|---|
| Python (`pyproject.toml`, `requirements*.txt`) | `pytest` / `python -m unittest`, `ruff check`, `mypy` (if configured), import smoke test |
| JS/TS (`package.json`, `bun.lock`, `pnpm-lock.yaml`) | `typecheck` (`tsc --noEmit`), `test` (`vitest`/`jest`), `build` |
| Go (`go.mod`) | `go test ./...`, `go vet ./...` |
| Rust (`Cargo.toml`) | `cargo test`, `cargo clippy` |
| API / OpenAPI (`openapi.json`, `schema.d.ts`) | Re-export schema & diff check, API contract tests |
| Optional Repo Guides & Lessons | `AGENTS.md`, `CLAUDE.md`, `memory-bank/engineering_lessons.md`, or repo CLI (if present) |
