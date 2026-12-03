# Metrics: baseline vs. final version

*Adaptive Fitness Agent · Design Patterns UE, TU Graz, WS 2026/27 · Group 7 (Aslı Karaman, B M Mohaiminul Islam Rahul)*

Five evaluation metrics (scalability, cohesion, coupling, testability, documentation) and two
metrics of our own, measured on the naive baseline (git tag `v0-baseline`, one file `coach.py`)
and on the final version (`main`).
Every number can be reproduced with the commands under each section.

**What is compared:** both versions share the same core: the same onboarding questions, the same
adaptation rules and the same terminal flow. The final version has a few features the baseline
does not have (web UI, the confirmation step and the injury follow-up in onboarding, the
knee-friendly squat, notes that name a body region counted as injuries); they are part of the
size numbers below, but not of the behaviour that is compared.

## Summary

| Metric | Baseline | Final |
|---|---|---|
| **Scalability:** new goal | 1 file, 4 places edited, one of them a new branch inside `run()` | +1 file, 4 files with small registrations or texts (one or two lines each), no existing logic changed |
| **Scalability:** new adaptation rule | a new block inside `run()` | +1 file, the pipeline set up in the composition root, domain unchanged |
| **Cohesion:** classes / max. cyclomatic complexity | 1 class / F (270) | 57 classes / C (19) |
| **Cohesion:** average complexity per function | F (69.2) | A (2.8) |
| **Coupling:** broken layer rules | not applicable (one module) | 0 of 2 contracts broken, 0 upward imports |
| **Coupling:** where LangChain is used | inside the one class | 2 infrastructure modules import it (`ollama_model.py`, `coach_agent_langchain.py`) |
| **Testability:** tests / coverage | 0 / 0 % | 522 tests / 97 % |
| **Testability:** tests without a real model | – | 518 of 522 (99.2 %) |
| **Documentation:** patterns with a file/class reference | – | 11 of 11 |
| **Documentation:** patterns with a UML snippet | – | 11 of 11 |
| **Documentation:** docstring coverage (supporting) | 0 % | 100 % |
| **Own:** adaptation safety rate | 420/420 (100 %) | 420/420 (100 %) |
| **Own:** LLM first-draft validity | – | qwen3 83 %, qwen3:4b 50 %; final plans 100 % valid |

## Scalability (Open/Closed Principle)

**Experiment:** a fourth goal ("mobility") and a new adaptation rule ("no increase in the
deload week") were added to a copy of each version, and the changed files were counted. The final version's
changes were tested (the full test suite passed, including two new tests); the copy was then
discarded.

| | Final: files added | Final: files modified | Baseline |
|---|---|---|---|
| New goal | `domain/mobility.py` (a new Strategy class) | `models.py` (goal list), `strategies.py` (an import and one line that registers it in the factory's lookup), `states.py` (two question texts), `prompts.py` (one prompt line) | `coach.py`: goal list, question text, prompt text, and a new `elif` branch inside the 600-line `run()` method |
| New rule | `domain/deload_week_filter.py` (a new filter class) | `interface/main.py` (the pipeline with the new filter is set up in the composition root) | `coach.py`: a new block between the existing rule blocks inside `run()` |

**Reading:** in the final version the new behaviour lives in new classes, and the existing classes
only get registrations and texts; in the baseline every change edits the one method that holds
all behaviour. The four small edits for a goal show the limit of the Open/Closed design: the
list of goals is data that several layers read (the model, the questions, the prompt).

**Finding during the experiment:** a new filter cannot be added to the default filter list in
`domain/adaptation.py` from its own module without a circular import; the intended way is to
pass the pipeline in the composition root, which `AdaptationService(pipeline=...)` supports.

## Cohesion

Measured with `cohesion` (share of instance attributes each method uses) and `radon`
(cyclomatic complexity, maintainability index).

| | Baseline | Final |
|---|---|---|
| Classes | 1 (`FitnessCoach`) | 57 |
| Cyclomatic complexity, average | F (69.2) | A (2.8) |
| Cyclomatic complexity, maximum | F (270), `FitnessCoach.run()` | C (19), `UserProfile`'s input validator |
| Blocks (classes, functions) above B | 2 of 5 | 2 of 290 |
| Maintainability index | C (0.0) | all modules A (lowest 20.8) |
| Class cohesion (`cohesion`) | 78 % for the one class | 65.7 % average, 66.7 % median, over the 33 classes with a value above 0 %; 12 of them 100 % |

**Reading the cohesion number:** the baseline's 78 % looks good but only because one 600-line
method touches all eight attributes; the tool rewards a God Object here. The cyclomatic complexity
shows the real difference: one method with 270 paths against small methods with 2.8 paths on
average. `cohesion` also counts class constants (e.g. the Strategies' tables) as attributes,
which lowers the value of the Strategy classes. The 24 classes it scores 0 % have no instance
attributes the tool can see (interfaces, the filters, exceptions, data classes, `PlanReviewState`,
`StrengthStrategy`) and are left out.

```bash
radon cc -a -s fitness_agent        radon mi -s fitness_agent
PYTHONUTF8=1 cohesion -d fitness_agent
```

## Coupling

Measured with import-linter (the layer contracts in `pyproject.toml`) and the import graph from
`pydeps fitness_agent --show-deps --no-output`.

| | Baseline | Final |
|---|---|---|
| Layer contracts | not applicable | 2 kept, 0 broken |
| Imports pointing upward (to a higher layer) | – | 0 |
| Modules / internal import edges | 1 / 0 | 29 / 95 |
| Average fan-out per module | – | 3.3 (max. 11: `interface/main.py`, the composition root) |
| Highest fan-in | – | 20: `domain/models.py` |
| External packages | `langchain_ollama`, `json`, file system, `input()`/`print()`, all inside `FitnessCoach` | `pydantic` (domain), LangChain (2 infrastructure modules), Gradio (interface) |

Edges between layers: application → domain 22, interface → application 10, infrastructure →
domain 8, infrastructure → application 7, interface → domain 4, interface → infrastructure 4
(only `main.py`). The most-used module is the domain model, which is the intended direction.

## Testability

| | Baseline | Final |
|---|---|---|
| Tests | 0 | 522 (154 test functions, many parametrized) |
| Coverage | 0 % | 97 % (domain 95.9 %, application 97.9 %, infrastructure 98.3 %, interface 97.1 %) |
| Tests without a real model | – | 518 of 522 (99.2 %); 4 integration tests use qwen3 (`pytest -m ollama`) |
| Test doubles | – | one per interface: `FakeLLMClient`, `InMemoryStorage`, `ListCatalogLoader`, `FakeAgent`, `FakeStrategy` |

To run a single rule of the baseline, the safety-rate script had to stub the model, script every
`input()` call and give each run its own data folder: a small behaviour needs a large test
environment.

```bash
pytest --cov          # 518 tests without a model
pytest -m ollama      # the 4 integration tests (Ollama must be running)
```

## Documentation

How clearly each pattern can be communicated through UML class and sequence diagrams.

- Patterns in PATTERNS.md with a file and class reference: **11 of 11**.
- Patterns with a UML snippet: **11 of 11** (a class diagram per pattern in PATTERNS.md; Command
  and Memento share one). [UML.md](UML.md) adds the class diagram of the main classes and the
  sequence diagram from onboarding to the first plan; FUNCTIONAL_FLOW.md section 8 has the sequence of a
  workout feedback.
- Diagrams against the code: all 37 inheritance arrows of the class diagrams match the code
  (checked automatically).
- Class diagram against the code: pyreverse finds 57 classes and 34 relations (23 inheritance,
  5 association, 6 aggregation) in the final version (`pyreverse -o puml -p fitness_agent fitness_agent`). It draws no
  arrows for Pydantic list fields, so the Composite containment is checked against the attribute
  types (`weeks: list[Week]`, `sessions: list[Session]`, `exercises: list[PlannedExercise]`).
- Docstring coverage with interrogate (supporting number only): baseline 0 %, final 100 %.

## Own metric 1: adaptation safety rate

The share of pain scenarios in which no exercise of the remaining plan gets more sets, reps or
load. Grid: 3 goals × 7 pain regions × RPE 1-10 × all sets done yes/no = 420 scenarios per
version, with the model switched off so that the rules alone decide.

| Baseline | Final |
|---|---|
| 420 of 420 (100 %) | 420 of 420 (100 %) |

**Reading:** both versions are safe, because the baseline was written with the same rules on
purpose. The metric shows that the refactoring kept this safety property; it is not an
improvement. An injury named only in a free-text note is handled in onboarding, outside this
grid: the note becomes an injury of the region it names.

```bash
git clone --branch v0-baseline https://github.com/aslikaraman/adaptive-fitness-agent.git afa-baseline
python -m metrics.safety_rate afa-baseline      # the folder that holds the baseline's coach.py
```

## Own metric 2: LLM structured-output validity rate

For 6 test profiles (all three goals, 2 to 5 days, with and without injuries, one minor) the real
plan service asks each model for the week-1 draft. A draft is valid if the Builder's validation
gate accepts it. Measured with temperature 0 on the CPU.

| Model | First draft valid | Needed the fallback | Final plans with only allowed exercises | Average time per plan |
|---|---|---|---|---|
| `qwen3` (8B, used by the app) | 5 of 6 (83 %) | 1 of 6 (17 %) | 6 of 6 (100 %) | 78 s |
| `qwen3:4b` | 3 of 6 (50 %) | 3 of 6 (50 %) | 6 of 6 (100 %) | 75 s |

**Reading:** the larger model produces a valid draft much more often, which is why the app uses
`qwen3`. In both cases every final plan is safe: when the drafts fail, the retry with the error
and then the deterministic fallback take over (Retry with Fallback), so the model's quality
affects how personal the plan is, never whether it is valid. The sample is small (6 profiles),
so the percentages are indicative.

```bash
python -m metrics.llm_validity qwen3 qwen3:4b      # writes metrics/llm_validity_results.json
```
