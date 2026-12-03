# Functional Flow

*Adaptive Fitness Agent · Design Patterns UE, TU Graz, WS 2026/27 · Group 7 (Aslı Karaman, B M Mohaiminul Islam Rahul)*

## 0. Governing design decision

Two different kinds of logic are kept strictly apart. Everything below follows from this rule:

| Concern | Who decides | Why |
|---|---|---|
| **Is this plan safe / does it fit the profile?** | Deterministic rules (Strategy + Builder) | Predictable, testable, auditable |
| **Does the plan change, and how much?** | Deterministic rules (adaptation pipeline) | Safety-relevant, must be reproducible in tests |
| **Understanding the user's words; choosing the week-1 exercises from the allowed pool; explaining the plan** | LLM (LangChain + Ollama `qwen3`) | Language and a choice within safe limits; every number comes from the rules |

**Consequence:** the LLM *understands*, *drafts* and *explains*; it never has the last word. Every structured
LLM output passes a validation gate before it is used or saved; free text (summary, explanation)
is only shown and never feeds a decision. The app therefore works with
the model switched off.

**Retry rule (same for every LLM step):**

| LLM step | Attempts | After the last failed attempt |
|---|---|---|
| Structured output: `extract_profile()`, `generate_plan()` | at most **3** (1 + 2 retries) | deterministic fallback |
| Free text: `summarize_plan()`, `explain_changes()` | **1** | template text |
| Agent (feedback in free text) | **1** (its own tool loop counts as one attempt) | the four fixed questions |

A structured attempt fails if the output does not match the Pydantic schema (detected by the adapter) or
does not pass the domain checks (detected by the Builder or the profile validation). Both kinds of failure
count against the **same** budget. The retry loop lives in the **application layer**; the adapter makes
exactly one model call per attempt and raises an `LLMError` on invalid output or when the model is
unavailable. Each retry re-prompts with the specific error.

---

## 1. Actors and components

| Actor / component | Layer | Responsibility |
|---|---|---|
| **User (trainee)** | – | Enters profile, views plan, gives feedback, can undo the last change |
| **CLI and web chat UI** | interface | Show the current state and read input; no business logic. The web UI also shows the plan in a side panel and offers the menu choices as buttons |
| **Composition root** (`interface/main.py`) | interface | Creates the infrastructure objects and passes them in |
| **CoachSession + states** | application | Controls the phases: onboarding, plan review, feedback, adaptation (State pattern); both user interfaces talk only to `CoachSession` |
| **Application services** | application | Use cases called by the states, including the LLM retry loop |
| **CoachAgent** (LangChain agent) | infrastructure (interface in application) | Turns free-text feedback into a structured `Feedback` via tools |
| **LLMClient / OllamaAdapter** | infrastructure (interface in application) | Wraps the model (Adapter): `extract_profile()`, `generate_plan()`, `summarize_plan()`, `explain_changes()` |
| **Storage / JsonStorage** | infrastructure (interface in application) | Saves and loads profile, plan and feedback as JSON (the change history stays in memory) |
| **CatalogLoader / JsonCatalogLoader** | infrastructure (interface in application) | Loads `resources/exercise_catalog.json` into a list of `Exercise` objects |
| **StrategyFactory → PlanningStrategy** | domain | Encodes *what a good plan looks like* for one goal (split, volume, reps and rest, weekly progression) |
| **TrainingPlanBuilder** | domain | Assembles the `TrainingPlan` Composite step by step (for the LLM draft and the fallback) and runs the validation gate |
| **Exercise catalog** (`Exercise` objects) | domain | Exercise pool with equipment and contraindication tags |
| **Adaptation pipeline** | domain | `SafetyFilter → ScheduleFilter → LoadFilter`, emits Commands |
| **Commands + Mementos** | domain | Apply plan changes; snapshot before each change; undo |

---

## 2. Core data model (field names as in the code)

```text
UserProfile
  age, fitness_level (beginner|intermediate|advanced),
  goal (strength|fat_loss|endurance), days_per_week (1..7),
  equipment[] (bodyweight|dumbbells|barbell|kettlebell|bands|pullup_bar|machines),
  injuries[]  ({region: knee|shoulder|lower_back|wrist|ankle|neck|hip, note?}),
  injury_notes[] (free text that matches no known region),
  minor (bool, derived from age)

Exercise (catalog entry)
  id, name, movement_pattern (squat|hinge|push|pull|carry|core|cardio),
  required_equipment[], contraindicated_regions[],
  is_compound (bool), default_rep_range, load_type (kg|bw|time), level

TrainingPlan (holds the weeks; Memento originator)
  weeks[], coach_summary (text), llm_generated (bool),
  held_patterns {movement_pattern: last_held_week},
  last_increase_week {exercise_id: week}
  └─ Week (Composite)          number (1..4), sessions[]
     └─ Session (Composite)    day_of_week, focus (e.g. "push"),
                               status (planned|done|missed|dropped), exercises[]
        └─ PlannedExercise (Leaf)  exercise_id, load_type (kg|bw|time, copied from the catalog),
                                   sets, reps, load (kg | 0 for bodyweight | seconds), rest_s

  PlanComponent is the common interface of Week, Session and PlannedExercise: total_sets() —
  the leaf returns its sets, a composite adds up its children (used by the Builder's weekly set
  limits and the adaptation guardrails)

Feedback
  session_ref, rpe (1..10), pain (bool), pain_region?,
  all_sets_done (bool), completed_sets?, missed_sessions (0..n)

PlanDraft (structured output of LLMClient.generate_plan(): week 1 only)
  sessions[] ({focus?, exercise_ids[]}) — the LLM only chooses the exercises; the focus of each
  day comes from the Strategy's split

AdaptationContext (the data passed along the pipe)
  feedback, previous_feedback?, plan, profile, strategy (limits),
  catalog, pool (the allowed exercises), session and week (the logged one, found by the pipe),
  commands[] (emitted so far), no_increase (bool), see_professional (bool), messages[],
  error (set when a filter stops the pipe)

PlanMemento
  snapshot of the TrainingPlan before a change, plus the reason (which rule fired)

HistoryEntry
  one feedback cycle: the plan and its commands[] (in execution order); kept in memory by
  AdaptationService as a (plan, commands) pair
```

**Exercise catalog:** `resources/exercise_catalog.json`, a hand-checked file (drafted with AI help,
every entry reviewed) with 51 exercises. It covers every movement pattern, every equipment
option and all three levels, so every profile has a non-empty allowed pool (checked by a unit test).
Every entry has all `Exercise` fields above. `JsonCatalogLoader` loads the file; the domain only
receives the list of `Exercise` objects.

**Change rule:** once built, a `TrainingPlan` is only changed by a **Command**. Each Command stores a `PlanMemento`
in `execute()` before changing anything and restores it in `undo()`. Because `held_patterns` and
`last_increase_week` are part of the plan, they are covered by the Memento too. The list of
`HistoryEntry` objects is the plan's version history.

---

## 3. Flow F1 — Onboarding → `UserProfile`

**Trigger:** first start (no saved plan), or the user chooses "New plan" (CLI: `2`).
**State:** `OnboardingState`.

1. `OnboardingState` asks for six inputs: **age**, **fitness level**, **goal**, **available
   days/week**, **available equipment**, **injuries/limitations**. A bare "yes" to the injury question gets one
   follow-up question (which body part, what happens), so the injury can be matched to a region.
   Before the LLM reads anything, the answers are shown as a numbered list: "yes" goes on, a
   number asks that question again. A wrong answer therefore never starts the slow plan generation.
2. Answers can be typed freely (e.g. "two dumbbells and a pull-up bar"). `LLMClient.extract_profile()`
   turns the text into the profile fields. This is the only LLM step here, and it only *reads* language.
3. Validation runs deterministically on the result (Pydantic model + rules below), no matter whether the
   values came from the LLM or were typed directly:

   | Field | Rule | On violation |
   |---|---|---|
   | age | integer 14–90 | re-ask |
   | age < 18 | set `minor = true` | minor caps (below) + note in plan |
   | fitness_level | one of the three enum values | re-ask |
   | goal | one of `strength`, `fat_loss`, `endurance` | re-ask |
   | days_per_week | integer 1–7 | re-ask |
   | equipment | subset of the known list; `bodyweight` always implicit | drop unknown values |
   | injuries | region ∈ known list, optional free-text note | unknown region → stored in `injury_notes` (see below) |

   "Re-ask" means: in the fixed questions the user is asked again; when the LLM extracted the value,
   the attempt fails and is retried with the error (retry rule below).

   **Minor caps** (`minor = true`): at most 4 sessions per week; no exercise with level `advanced`;
   at most 3 sets per exercise in the prescription of week 1 and 75 % of the start load; kg increases
   always use the small step (+2.5 %). The week-3 progression and a TOO_EASY step may still add
   one set, as for adults.

   **Unknown injury region:** the text is kept in `injury_notes`. It cannot be filtered automatically, so
   the plan summary repeats it and asks the user to see a doctor or physiotherapist if unsure. A note that names a known
   region ("my knee hurts when I squat") becomes an injury of that region, so the safety filter
   always sees it, whichever field the LLM wrote it into.

   Extraction follows the retry rule: after 3 failed attempts `OnboardingState` asks each field as a
   short fixed question (a number, a choice or a comma-separated list).
4. The profile is saved through `Storage`.
5. `OnboardingState` starts the plan generation (F2) and returns `PlanReviewState`, which shows the plan.

**Output:** a validated `UserProfile`.
**Edge cases:** 7 days/week → still at least one rest day is scheduled (max 6 sessions).
No equipment at all → allowed; the allowed pool then holds only bodyweight exercises.
Injury that blocks a whole movement pattern → the allowed pool holds only safe exercises; the fallback
takes another exercise of the same pattern or, if none is safe, leaves the pattern out and fills the
session with other allowed exercises.

---

## 4. Flow F2 — Plan generation → `TrainingPlan`

**Input:** validated `UserProfile`. **State:** `OnboardingState` calls `PlanService.generate()` when it
finishes; `PlanReviewState` shows the result.

1. **Strategy selection (Factory Method).** `StrategyFactory.create(profile)` returns one of
   `StrengthStrategy`, `FatLossStrategy`, `EnduranceStrategy`, chosen by `profile.goal`.
   A new goal is a new strategy class registered in the factory (plus the goal's name in the profile,
   the onboarding questions and the profile prompt); the callers of the factory do not change.

2. **Deterministic skeleton.** The strategy produces the *shape* of the plan:
   - split template mapped onto `days_per_week` (e.g. strength: 3 days → push / pull / legs; 4 days →
     upper / lower ×2),
   - the movement patterns of each session's focus and the number of exercises per session,
   - reps per set and rest times,
   - the limits used by the Builder and the adaptation guardrails (weekly sets min/max),
   - the weekly progression rule used to derive weeks 2–4 (step 4).

3. **Candidate pool filtering (hard safety filter).** From the exercise catalog, remove every exercise that
   - requires equipment the user does not have, **or**
   - is contraindicated for a reported injury region, **or**
   - is above the user's level (e.g. advanced skill work for a beginner; for minors also every `advanced` one).
   What remains is the **allowed pool**. The LLM only ever sees this pool.

4. **LLM draft.** `LLMClient.generate_plan()` (OllamaAdapter → `qwen3`, `with_structured_output`,
   temperature 0) gets the profile, the skeleton written as prompt constraints (text) and the
   allowed pool. The model returns a Pydantic `PlanDraft` for **week 1**: per session the chosen
   exercise ids. The Strategy sets the days and their focus, sets, reps, load and rest from the
   skeleton, so the LLM never decides training numbers. The plan covers **4 weeks**: the Strategy
   copies week 1 to weeks 2–4 and applies its progression rule (e.g. strength: +1 rep in week 2,
   +1 rep or more load in week 3, a deload in week 4). This keeps the LLM output small (better
   validity with a local model) and the progression deterministic. When every session is done, the
   coach offers "New plan", which starts F1 again.

5. **Step-wise construction + validation gate (Builder, always runs).** The `TrainingPlan` Composite is
   never created in one go. It is assembled step by step through `TrainingPlanBuilder`:
   `start_week(number)` → `add_session(day, focus)` → `add_exercise(exercise_id, sets, reps, load, rest_s)`
   → … → `build()`. Two different callers direct the same steps: the plan service for the LLM draft
   (step 4) and the Strategy for the fallback (step 6); the Strategy also adds weeks 2–4 through the same
   steps. `build()` is the only way to create a new `TrainingPlan` (a saved plan is only loaded again),
   so every plan is checked before anyone can use it. The gate checks:
   - *Schema complete* — required fields present and types correct (checked by the adapter), exercise
     ids exist in the catalog (checked by the Builder).
   - *Constraint compliance* — every exercise ∈ allowed pool (equipment + injury safe). **Hard fail.**
   - *Volume sanity* — sessions ≤ `days_per_week`, one session per day, ≥ 1 rest day; total weekly
     sets within the strategy's min/max; valid numbers (≥ 1 set and rep, no negative load).
   - *Structure sanity* — no duplicate exercise inside a session; compounds first.
   On failure: re-prompt with the specific violation, following the retry rule (at most 3 attempts
   in total, schema errors included); then → **step 6**.

6. **Deterministic fallback.** The strategy assembles the plan from the allowed pool with fixed selection
   rules (no LLM), calling the same Builder steps. Result is flagged `llm_generated = false`.

7. **Coach summary (LLM, optional).** `LLMClient.summarize_plan()` explains in plain text *why* this plan
   fits the profile (1 attempt). If it fails, a templated summary is used. Presentation only — it never
   feeds back into decisions.

8. **Save** the plan through `Storage`. The change history starts empty.

**Output:** the `TrainingPlan` with the coach summary, shown in the CLI (week × session × exercises) or
in the web UI's plan panel (one tab per week).

---

## 5. Flow F3 — Feedback after a session

**Trigger:** the user finishes (or skips) a session and chooses "Give feedback" (CLI: `1`, web UI: "Log a workout").
**State:** `FeedbackState`.

1. The user first picks which planned session they did (every remaining planned session of the
   plan is offered, one per line, e.g. "1) Week 1 · Mon · Push").
   Then they can describe the session in free text (e.g. "squats were brutal and my knee hurt, skipped
   Thursday"). The **LangChain agent** reads it and calls the `submit_feedback` tool with structured
   arguments. Its other tools are `get_profile`, `get_current_plan` and `undo_last_change`; no tool
   changes the plan directly.
2. If the agent fails (no tool call, invalid arguments, model unavailable), `FeedbackState` falls back to
   four fixed questions that produce the same `Feedback`:
   - **How hard was it?** — RPE 1–10.
   - **Did anything hurt?** — yes/no; if yes, which region (same list as injuries).
   - **Did you complete all sets?** — yes/no; if no, how many sets were done.
   - **Did you miss any planned session?** — number of missed sessions.
3. Validation: `rpe ∈ 1..10`, `completed_sets ≤ planned_sets`, `missed_sessions ≥ 0`, region in the known
   list. If the agent cannot produce a valid `Feedback` (e.g. pain without a known region), the four
   fixed questions are asked.
4. The feedback is saved through `Storage`, linked to the session. Marking the session `done` is part of
   the adaptation (a Command), because the plan only changes through Commands.
5. The state machine moves to `AdaptationState` (F4).

**Output:** a validated `Feedback`. Recovery and motivation are not asked, to keep the feedback short.

> **Note:** the decision *what to change* is made in F4 by rules, never by the LLM. The LLM may only
> describe the change afterwards.

---

<div class="pagebreak"></div>

## 6. Flow F4 — Adaptation (Pipes & Filters + Commands)

### 6.1 Pipeline

`AdaptationContext` → `SafetyFilter` → `ScheduleFilter` → `LoadFilter` → list of Commands → execute.

All filters share one interface: `process(context: AdaptationContext) -> AdaptationContext`. The context
is the data format passed along the pipe. Each filter reads it, may add Commands, flags and messages,
and passes it on; it never executes a Command itself. Before the first filter, the pipeline adds the
`RescheduleCommand` that marks the logged session `done`. Each filter is small and independently testable; a
new rule is a new filter.

**Why this order:** `SafetyFilter` and `ScheduleFilter` can both set `no_increase`, so `LoadFilter`, the
only filter that increases load, runs **last** and respects the flag. Pain is checked first because it
has the highest precedence.

**Error handling:** if a filter fails on invalid input (an `AdaptationError`, or a `KeyError`,
`IndexError`, `ValueError` or `TypeError`), the pipeline stops, **no**
Command is executed, the plan stays unchanged and the user is told that the plan could not be adapted.
The feedback stays saved, so the user can retry.

| Filter | Handles | Emits / sets |
|---|---|---|
| `SafetyFilter` | pain (precedence 1) | `SwapExerciseCommand`, `RemoveExerciseCommand` (no safe alternative), `AdjustVolumeCommand` (decrease); sets `no_increase`, `see_professional` |
| `ScheduleFilter` | missed sessions, rest-day guardrail | `RescheduleCommand`; sets `no_increase` if a session is dropped |
| `LoadFilter` | difficulty / completion (precedence 2–6), load guardrails | `AdjustVolumeCommand` (increase or decrease) |

`AdjustVolumeCommand` changes sets, reps and/or load of one exercise in all its remaining occurrences.

### 6.2 Classification (inside `LoadFilter`)

Rows are checked from top to bottom; the first match wins. `previous_feedback` is the last saved
`Feedback` before the current one (any session).

| # | Signal | Classification |
|---|---|---|
| 1 | `pain = true` | handled by `SafetyFilter` (rule 1); `LoadFilter` does nothing |
| 2 | `rpe ≥ 9`, or `rpe ≥ 8` and `previous_feedback.rpe ≥ 8` | **TOO_HARD_SEVERE** |
| 3 | `rpe = 8` | **TOO_HARD** |
| 4 | `all_sets_done = false` and `rpe = 7` | **TOO_HARD** |
| 5 | `all_sets_done = false` and `rpe ≤ 6` | **INCOMPLETE_LOW** (likely time/motivation, not load) |
| 6 | `rpe 5–7`, `all_sets_done = true` | **ON_TARGET** |
| 7 | `rpe ≤ 4`, `all_sets_done = true` | **TOO_EASY** |

Every combination of `rpe` (1–10) and `all_sets_done` falls into exactly one row.

### 6.3 Rules (deterministic)

**Where changes apply:** to the exercises of the logged session, in **all remaining** (`status = planned`)
occurrences of the same exercise in the plan. Sessions with status `done`, `missed` or `dropped` are never
changed. The Strategy's weekly progression in weeks 2–4 stays in place; the steps below are applied on
top of it.

**Load step** (one step up or down, by `load_type`):

| `load_type` | +1 step | −1 step |
|---|---|---|
| `kg` | compound `squat`/`hinge` exercises: **+5 %**; all others and every exercise for minors: **+2.5 %**; rounded to the nearest 0.5 kg | **−10 %**, rounded to the nearest 0.5 kg |
| `bw` | **+1 rep per set** up to the top of the rep range; at the top: **+1 set** | **−2 reps per set** (minimum 1 rep) |
| `time` | **+10 %** duration, rounded to 5 s | **−10 %**, rounded to 5 s |

If a kg increase is too small to change the load after rounding, the step becomes **+1 rep per set**
instead (within the rep range; at the top of the range: no change).

| Precedence | Condition | Action |
|---|---|---|
| **1** | `pain = true` (`SafetyFilter`) | **Affected exercises** = exercises of the logged session whose `contraindicated_regions` contains `pain_region`. Each one is swapped (`SwapExerciseCommand`) for the first catalog exercise with the same movement pattern that is in the allowed pool, not contraindicated for `pain_region` and not already in the session; the replacement starts at **70 % of the old load** (kg), at the Strategy's time for it (timed) or at the bottom of its rep range (bodyweight). No safe alternative → the exercise is removed from the remaining sessions and the coach says so. **No exercise matches** the region → every exercise of the session gets −1 load step. The patterns of the affected exercises are **held** until the end of the next week (`held_patterns`). Sets `no_increase = true` and `see_professional = true`. |
| **2** | TOO_HARD_SEVERE | **Deload:** every exercise of the session −1 set (minimum 2 sets); exercises at 2 sets or fewer (or at the strategy's weekly set minimum) get −1 load step instead. Rest intervals stay the same. |
| **3** | TOO_HARD | The exercise with the **highest volume** (sets × reps; tie → the first in the session) gets −1 set; if it has 2 sets or fewer (or the week is at the strategy's set minimum), −1 load step instead. The rest of the plan stays the same. |
| **4** | ON_TARGET | **No change.** The built-in weekly progression continues. |
| **5** | TOO_EASY | Every exercise of the session +1 load step, unless an increase is forbidden (see the global guardrails below). An exercise with no later session in the plan has nothing to raise; the coach says so. |
| **6** | INCOMPLETE_LOW | **No change.** The coach shows the hint: "Plan unchanged. If time is the problem, choose 'New plan' and give fewer days per week." |
| **–** | `missed_sessions = n > 0` (`ScheduleFilter`) | The missed sessions are the latest *n* planned sessions of the current week before the logged session. Each is moved (`RescheduleCommand`) to the next free day of the same week after the logged session, if the week still keeps at least one rest day; two moved sessions never share a day. If no such day exists, the session gets status `dropped` and `no_increase = true` for this cycle. |

Only **one** load rule (1–6) is applied per cycle, and rule 1 always wins.

The numbers (load steps, the 70 % restart load, the minor caps) are common training rules of thumb chosen
to make the behaviour testable, not medical advice.

### 6.4 Global guardrails (checked by the filters against the Strategy's limits)

An increase (+1 step or +1 set) is forbidden for an exercise if **any** of these holds:
- `no_increase = true` in the context (pain or a dropped session in this cycle);
- its movement pattern is in `held_patterns` for the current week;
- it was already increased this week (`last_increase_week[exercise_id] = current week`), so each exercise
  gets **at most one increase per week**, which keeps load at **≤ +10 %** and volume at **≤ +1 set** per week;
- the current feedback has `all_sets_done = false`;
- the increase would push total weekly sets above the strategy's maximum.

Always:
- An exercise is never both increased and decreased in the same cycle.
- Sessions per week ≤ `days_per_week`; **at least one rest day** per week.
- A decrease never takes an exercise below 2 sets (one that already has fewer keeps them) or below
  1 rep, and never takes the week below the strategy's weekly set minimum (then the exercise loses
  one load step instead of a set).

### 6.5 Output

1. The Commands are executed in the order they were emitted; each stores a `PlanMemento` (snapshot + rule
   that fired) before it changes the plan. Together they form **one** `HistoryEntry`. If a Command fails
   half-way, the Commands already executed are undone, so the plan is never left half-changed.
2. The updated plan is saved through `Storage`; the history is kept in memory for the running session.
3. `LLMClient.explain_changes()` writes a two-sentence explanation of *what changed and why* (1 attempt).
   On failure → a templated sentence derived from the rule that fired.
4. The coach shows the messages of the filters (e.g. the INCOMPLETE_LOW hint), the explanation and
   the updated plan (the CLI prints it, the web UI refreshes its plan panel), and — if
   `see_professional = true` — this text: *"You reported pain. We changed
   the exercise and lowered the load. If the pain is sharp, in a joint, or still there at your next
   session, stop training that area and see a doctor or physiotherapist. This app does not diagnose
   injuries."*
5. **Undo:** the user can choose "Undo last change" (or ask the agent, which calls `undo_last_change`).
   This undoes the **last `HistoryEntry`**: its Commands call `undo()` in reverse order, so the plan is
   exactly as it was before that feedback cycle. Calling undo again goes one more cycle back. A new
   plan starts with an empty history, so undo never brings an old plan back.

---

## 7. End-to-end overview

```text
  ┌──────────┐
  │  START   │
  └────┬─────┘
       ▼
  F1 ONBOARDING (OnboardingState) ── age, level, goal, days, equipment, injuries
       │  extract_profile (LLM, ≤ 3 attempts) → validation, else fixed questions
       ▼
   UserProfile ──────────────────────────────────┐
       ▼                                         │
  F2 PLAN GENERATION (PlanService)               │
   StrategyFactory → Strategy → skeleton         │  (rules + catalog)
   catalog filter → allowed pool                 │
   LLM draft (qwen3) ──► Builder gate ──3 fails──┤
       │ pass                                    ▼
       │                                  deterministic fallback
       ▼                                         │
   TrainingPlan (Composite) ◄────────────────────┘
       │  + coach summary (LLM or template)
       ▼
   ┌─► user trains ─► F3 FEEDBACK (FeedbackState)
   │                   agent (free text) or 4 fixed questions
   │                        │  Feedback
   │                        ▼
   │                  F4 ADAPTATION (AdaptationState)
   │                   SafetyFilter → ScheduleFilter → LoadFilter
   │                        │  Commands (each stores a Memento) = 1 HistoryEntry
   │                        ▼
   └─────────────── updated TrainingPlan + coach explanation
                            │
                            ▼
                    "undo last change" undoes the last HistoryEntry
```

---

## 8. Sequence — feedback to adapted plan

```mermaid
sequenceDiagram
    participant U as User
    participant UI as CLI / web UI
    participant S as CoachSession (FeedbackState / AdaptationState)
    participant A as CoachAgent (LangChain)
    participant AS as AdaptationService
    participant P as Adaptation pipeline
    participant C as Commands
    participant L as LLMClient (qwen3)
    participant ST as Storage (JSON)

    U->>UI: "squats were brutal, knee hurt"
    UI->>S: handle(input)
    S->>A: interpret(text, session_ref)
    A->>A: tool call submit_feedback(difficulty, pain_location, ...)
    A-->>S: Feedback
    S->>ST: save_feedback(Feedback)
    S->>AS: adapt(Feedback)
    AS->>ST: load_plan(), load_profile(), load_feedbacks()
    AS->>P: run(AdaptationContext)
    P->>P: SafetyFilter → ScheduleFilter → LoadFilter
    P-->>AS: context with [RescheduleCommand (session done), SwapExerciseCommand, ...]
    AS->>C: execute(plan) each, in order (one history entry, kept in memory)
    C->>C: store PlanMemento, change plan
    AS->>ST: save_plan(plan)
    AS->>L: explain_changes(facts)
    L-->>AS: 2-sentence rationale (if it fails, AS uses a template)
    AS-->>S: messages + rationale (+ see_professional)
    S-->>UI: messages, explanation, updated plan
    UI-->>U: messages, explanation, updated plan
```

---

## 9. Flowchart — plan generation with the validation gate

```mermaid
flowchart TD
    A[UserProfile] --> B{StrategyFactory}
    B -->|strength| S1[StrengthStrategy]
    B -->|fat_loss| S2[FatLossStrategy]
    B -->|endurance| S3[EnduranceStrategy]
    S1 --> C[Plan skeleton]
    S2 --> C
    S3 --> C
    C --> D[Filter catalog: equipment + injuries + level]
    D --> E[Allowed pool]
    E --> F[LLM draft - structured output]
    F --> G[TrainingPlanBuilder.build]
    G --> H{Schema + constraints + volume + structure OK?}
    H -->|no, attempt < 3: re-prompt with the error| F
    H -->|no, 3 attempts| I[Deterministic fallback via Builder]
    H -->|yes| L[Coach summary - LLM or template]
    I --> L
    L --> K[Save plan via Storage]
    K --> M[TrainingPlan shown in the CLI or the web UI]
```

---

## 10. Application services

The CLI and the web UI pass every input to `CoachSession.handle(input)`; the current state calls these
services.

| Service call | Flow | Purpose |
|---|---|---|
| `OnboardingService.extract(answers)` | F1 | Read the profile from the free-text answers (retry rule) |
| `OnboardingService.save(profile)` | F1 | Save the `UserProfile` |
| `PlanService.generate(profile)` | F2 | Create, explain and save the `TrainingPlan` (retry rule, fallback) |
| `AdaptationService.adapt(feedback)` | F4 | Adapt the plan; return the lines to show |
| `AdaptationService.undo_last_change()` | F4 | Undo the last `HistoryEntry` |
| `AdaptationService.history()` | F4 | The executed changes, one line per feedback cycle |
| `AdaptationService.clear_history()` | F1 | Forget the old plan's changes when a new plan is made |

---

## 11. Pattern mapping (details in PATTERNS.md)

| Pattern | Where it appears in this flow |
|---|---|
| **Layers** | Actors and components — interface / infrastructure / application / domain; dependencies point downward; `interface/main.py` composes the layers |
| **State** | Flows F1–F4 — `OnboardingState`, `PlanReviewState`, `FeedbackState`, `AdaptationState`; each returns the next state |
| **Adapter** | F1 step 2, F2 step 4 — `OllamaAdapter` implements `LLMClient`; the domain never imports LangChain |
| **Strategy + Factory Method** | F2 steps 1–2 — one planning strategy per goal; `StrategyFactory` picks it |
| **Composite** | Core data model — `TrainingPlan → Week → Session → PlannedExercise`; the common interface `PlanComponent.total_sets()` |
| **Builder** | F2 step 5 — `TrainingPlanBuilder` assembles the Composite step by step for two callers (LLM draft, fallback); `build()` runs the validation gate |
| **Pipes & Filters** | F4 pipeline — `SafetyFilter → ScheduleFilter → LoadFilter`, common `process()` interface, `AdaptationContext` as data format |
| **Command + Memento** | F4 output — every change is a Command storing a Memento; undo restores the last feedback cycle |
| **Template Method** | F4 output — `PlanCommand.execute()` stores the Memento, then calls `_apply()`, which each Command implements; also `AskingState` (F1, F3) and `SplitStrategy` (F2) |
| **Retry with Fallback** | Governing design decision, F1, F2 steps 5–6 — at most 3 attempts per structured LLM step, then a deterministic fallback |
| **Tool-calling agent** | F3 — the LangChain agent turns free text into a `Feedback` through its four tools |

---

## 12. Own metrics and scenario tests

**LLM structured-output validity rate** (F2): for N test profiles, the share of LLM drafts that pass
the Builder gate (schema + constraint compliance) **on the first attempt**. We also report the share that
needed the deterministic fallback. Compared across `qwen3:4b` and `qwen3`. After the gate, constraint
compliance of the *final* plan must always be 100 %.

**Adaptation safety rate** (F4): the share of pain scenarios in which no exercise of the remaining
plan gets more sets, reps or load (a grid of 420 scenarios, see METRICS.md). Target: 100 %.

Scenario tests (run without a real LLM, using `FakeLLMClient`):

| Scenario | Expected |
|---|---|
| RPE 3, all sets done, no pain | every exercise of the session +1 load step (e.g. 60 kg squat → 63 kg) |
| Same exercise TOO_EASY twice in one week | second increase is skipped (one increase per week) |
| RPE 6, all sets done, no pain | plan unchanged |
| RPE 8, no pain | highest-volume exercise −1 set (or −1 load step at 2 sets) |
| RPE 8 after a previous RPE 8 | deload: every exercise −1 set (or −1 load step at 2 sets) |
| RPE 10, no pain | deload: every exercise −1 set (or −1 load step at 2 sets) |
| Knee pain reported | affected exercise swapped (a squat for the knee-friendly high-box squat, starting at the bottom of its rep range), pattern held, no load increase anywhere, `see_professional = true` |
| Pain, no safe exercise of the same pattern | exercise removed from the remaining sessions, the coach says so |
| Injury written as a note naming a region ("my knee hurts") | filtered like that region: no knee-stressing exercise in the plan |
| Pain in a region no exercise is tagged for | every exercise −1 load step, no swap, `see_professional = true` |
| RPE 4, sets incomplete | plan unchanged, hint shown |
| 1 missed session, free day available | session moved, rest day kept |
| 1 missed session, no free day, RPE 3 | session dropped, **no** load increase |
| Pain + RPE 3 | swap only, no increase on any exercise |
| Any rule fires, then undo | plan identical to the state before that feedback cycle |
| Any rule firing | ≤ +10 % weekly load and ≤ +1 set per exercise |
| Filter raises an exception | no Command executed, plan unchanged |
