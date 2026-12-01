# AI Usage Cards

Every use of an AI tool in this project, one card per working session. Each card says what we
used the tool for, what it produced, what we did ourselves and how we checked the result.

## Aslı

### 2026-11-16 · Claude Code (Claude Opus 5.5) · Plan, architecture and first implementation
- **Used for:** turning the course requirements into our project plan; the functional flow,
  the layered architecture and the pattern set (PATTERNS.md); then the first implementation.
- **AI produced:** the naive baseline (`v0-baseline`), the domain models with the Composite and
  its Memento, a first draft of the exercise catalog, the Ollama adapter with its prompts, the
  State machine, the onboarding and plan services and the JSON storage, each with unit tests.
- **Our part:** the design decisions (free local stack, pattern set, rejected patterns); a
  review of the catalog draft (11 entries corrected); approval of every change before commit.
- **Checked by:** reading the code, running the tests and the layer checks.

### 2026-11-21 · Claude Code (Claude Opus 5.5) · Integration, web UI and tests
- **Used for:** integrating Rahul's code (plan generation, agent, adaptation, CLI), the Gradio
  web chat UI, and tests.
- **AI produced:** the missing parts of the integration, the web UI, unit, scenario and
  integration tests, and the alignment of the documents with the code and the lecture slides.
- **Our part:** testing the app myself; the UI and onboarding changes came from those test
  runs (e.g. the confirmation step before the plan is built); approval of every change.
- **Checked by:** tests, coverage, the integration tests against qwen3, using the app.

### 2026-11-30 · Claude Code (Claude Opus 5.5) · Fixes and clean-up
- **Used for:** fixing the problems found in a clean build and scenario run of the app, and
  cleaning up the repository.
- **AI produced:** the fixes, each with a test; removal of unused code; corrections of outdated
  statements in the documents.
- **Our part:** the decision on the knee-friendly squat for the catalog; approval of every change.
- **Checked by:** reproducing each finding first, tests, the integration tests against qwen3.

### 2026-12-01 · Claude Code (Claude Opus 5.5) · Alignment with the lecture slides
- **Used for:** checking every pattern against the lecture decks.
- **AI produced:** the common Composite interface `PlanComponent` with a test; PATTERNS.md with
  Template Method as a lecture pattern, Known Uses and the answers to the slides' open questions.
- **Our part:** providing the decks; approval of every change.
- **Checked by:** tests, pylint, the layer checks.

### 2026-12-01 · Claude Code (Claude Opus 5.5) · Metrics and UML diagrams
- **Used for:** measuring the evaluation metrics on the baseline and the final version, and drawing
  the UML diagrams.
- **AI produced:** METRICS.md with the measurements, the scripts in `metrics/` for our own two
  metrics, the scalability experiment (in a discarded copy), the Mermaid class and sequence
  diagrams in UML.md and PATTERNS.md, and a check of every inheritance arrow against the code.
- **Our part:** the choice of metrics and of the diagram tool; approval of every change.
- **Checked by:** the tests of the experiment copy, the scripts' output, the arrow check
  (it found one wrong arrow, which was fixed).

## Rahul

### 2026-11-15 · Arena.ai Agent Mode (Claude family) · Functional flow
- **Used for:** turning our proposal into the step-by-step functional flow (onboarding, plan,
  feedback, adaptation) with rules, guardrails and test scenarios.
- **AI produced:** the first draft of FUNCTIONAL_FLOW.md.
- **Our part:** all numbers (load steps, rep ranges, deload) are our own defaults; the decision
  tables were rewritten to follow "rules decide, the LLM explains"; open decisions closed by us.
- **Checked by:** reading it, discussing it with my partner, re-checking it against the code.

### 2026-11-15 · Arena.ai Agent Mode (Claude family) · Plan generation
- **Used for:** one Strategy per goal, the `StrategyFactory` and the `TrainingPlanBuilder`.
- **AI produced:** `domain/strategies.py`, `domain/builder.py` and their tests.
- **Our part:** fixing wrong prescriptions in the first draft (e.g. far too long planks, a
  deload that added sets); checking many profiles so the Builder never accepts an invalid plan.
- **Checked by:** reading the code, tests (`tests/test_strategies_and_filters.py`,
  `tests/test_builder_and_commands.py`), coverage, pylint.

### 2026-11-15 · Arena.ai Agent Mode (Claude family) · Coach agent
- **Used for:** the LangChain agent with its four tools; the State machine keeps control.
- **AI produced:** `infrastructure/coach_agent_langchain.py`, `application/agent_context.py`,
  the agent prompt and `tests/test_agent.py`.
- **Our part:** moving to `create_agent` (LangChain 1.5); one attempt only, so a failure reaches
  the fixed questions quickly.
- **Checked by:** reading the code, tests with a scripted model.

### 2026-11-15 · Arena.ai Agent Mode (Claude family) · Adaptation pipeline
- **Used for:** Pipes & Filters with Commands, Mementos and undo of a whole feedback cycle.
- **AI produced:** `domain/adaptation.py`, `domain/commands.py`, `application/adaptation.py` and
  their tests (`tests/test_scenarios.py`, `tests/test_builder_and_commands.py`).
- **Our part:** the rules and numbers are our specification; two bugs found through the coverage
  report fixed by us; one duplicated rounding rule removed.
- **Checked by:** reading the code, tests, coverage, pylint, the layer checks.

### 2026-11-15 · Arena.ai Agent Mode (Claude family) · CLI and first web view
- **Used for:** the thin CLI and a first Gradio chat view, both on the same `CoachSession`.
- **AI produced:** `interface/cli.py`, `interface/main.py`, a first `interface/web.py`, tests
  (`tests/test_interface_and_agent.py`, `tests/test_web.py`).
- **Our part:** the wording of the messages; fixes for problems found by running the page.
- **Checked by:** reading the code, tests, running the CLI and the web UI.

### 2026-11-15 · Arena.ai Agent Mode (Claude family) · Scenario and unit tests
- **Used for:** a scenario test per row of the FUNCTIONAL_FLOW test table, and unit tests for
  Strategies, Builder, filters and Commands including `undo()`.
- **AI produced:** the first draft of `tests/test_scenarios.py` and the unit tests.
- **Our part:** correcting the assertions (rules apply to the remaining sessions, not the logged
  one); listing the open questions for the team, e.g. the missing knee-friendly squat.
- **Checked by:** running the tests against the real pipeline.

### 2026-11-23 · Arena.ai Agent Mode (Claude family) · Build and scenario run, AI usage log
- **Used for:** building the repository in a clean environment, running it in eight scenarios and
  reporting what breaks; restructuring this log.
- **AI produced:** a report with eight findings, each with a reproduction (all fixed since).
- **Our part:** checking each finding; nothing in the code was changed by the tool.
- **Checked by:** the reproductions, the test suite, using the app.
