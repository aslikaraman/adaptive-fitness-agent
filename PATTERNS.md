# Design Patterns

*Adaptive Fitness Agent · Design Patterns UE, TU Graz, WS 2026/27 · Group 7 (Aslı Karaman, B M Mohaiminul Islam Rahul)*

The design patterns used in the application, why each one is used, and the patterns that were
considered and rejected. Each pattern is described by Name, Context, Problem, Forces, Solution,
Consequences and Known uses. The static structure of each pattern is shown in its UML class
diagram; the dynamic behaviour is shown in the sequence diagrams of [UML.md](UML.md) (onboarding
to the first plan: State, Adapter, Factory Method, Strategy, Builder) and
[FUNCTIONAL_FLOW.md](FUNCTIONAL_FLOW.md) section 8 (a workout feedback: Pipes & Filters, Command,
Memento).

## Governing rule

**The LLM handles language, the code handles logic.** The LLM reads the user's words, chooses the
exercises for week 1 and explains changes. Every decision (is the plan safe, does it change, by how
much) is made by deterministic code, so it can be tested without a model.

## Patterns used

| Pattern | Category | Where |
|---|---|---|
| Layers | Architecture | `fitness_agent/{interface,application,infrastructure,domain}` |
| Pipes & Filters | Architecture | `domain/adaptation.py` |
| State | Behavior | `application/states.py`, `application/session.py` |
| Strategy | Behavior | `domain/strategies.py` |
| Template Method | Behavior | `PlanCommand` in `domain/commands.py`, `AskingState`, `SplitStrategy` |
| Command | Behavior | `domain/commands.py` |
| Adapter | Wrapping | `infrastructure/ollama_adapter.py` |
| Factory Method | Creational | `StrategyFactory` in `domain/strategies.py` |
| Builder | Creational | `domain/builder.py` |
| Memento | Creational | `PlanMemento` in `domain/plan.py` |
| Composite | Behavior | `domain/plan.py` |

Two further techniques, Retry with Fallback and the tool-calling agent, are described after the
patterns.

### Layers (Architecture)

- **Context:** an application with four responsibilities that change for different reasons: the
  user interface, the conversation flow, the training rules, and external details (Ollama,
  LangChain, JSON files).
- **Problem:** in the baseline they are mixed in one class, so the structure is hard to understand
  and every change touches everything.
- **Forces:** a change should stay inside one component; responsibilities need clear boundaries;
  interfaces should be stable; parts should be exchangeable (another LLM provider, another user
  interface) and reusable (the same application layer for the CLI and the web UI); smaller parts
  are easier to understand.
- **Solution:** four layers, `domain` ← `application` ← `infrastructure` ← `interface`; a layer only
  uses the layers below it (checked by import-linter). The interfaces are abstract base classes in
  `application/`; `interface/main.py` composes the layers at runtime. The implementation decisions
  (composition, interfaces, skipping layers, state, black boxes) are in [ARCHITECTURE.md](ARCHITECTURE.md).
- **Consequences:** + swapping the LLM, the storage or the user interface touches one layer (the CLI
  and the web UI share all other layers); + every layer is tested alone. − a new field (e.g. in
  `Feedback`) passes through the domain, the agent tool and the user interface; − the right
  granularity is a judgement call (four layers, not more); − some indirection, negligible next to
  the time an LLM call takes; − no fine-grained control of the lower layers: the application cannot
  set model details such as the temperature, they are fixed in `infrastructure/ollama_model.py`.
- **Known uses:** the TCP/IP protocol stack; operating systems (kernel, system libraries,
  applications); LangChain, which separates the model integrations from the agent logic.

```mermaid
classDiagram
    direction TB
    namespace interface {
        class Cli
        class Tab
    }
    namespace infrastructure {
        class OllamaAdapter
        class JsonStorage
    }
    namespace application {
        class CoachSession
        class PlanService
        class LLMClient {
            <<abstract>>
        }
        class Storage {
            <<abstract>>
        }
    }
    namespace domain {
        class TrainingPlan
    }
    Cli --> CoachSession
    Tab --> CoachSession
    LLMClient <|-- OllamaAdapter
    Storage <|-- JsonStorage
    CoachSession --> PlanService
    PlanService --> LLMClient
    CoachSession --> Storage
    CoachSession --> TrainingPlan
```

### Pipes & Filters (Architecture)

- **Context:** every workout feedback is processed by the same sequence of independent rules.
- **Problem:** the adaptation should be split into processing stages instead of one large function.
- **Forces:** stages should be exchangeable and reorderable; small stages are easier to reuse and
  test; safety must be decided before any increase. (Different input sources, stored interim
  results and parallel processing are not needed: there is one feedback at a time.)
- **Solution:** the task is divided into the sequence `SafetyFilter → ScheduleFilter → LoadFilter`
  with the common interface `process(context)`. `AdaptationContext` is the data format passed
  along the pipe; the connection is push: `AdaptationPipeline.run()` pushes the context through the
  filters, whose default order is set up in one place. The pipes are direct calls without buffers,
  because one feedback is processed at a time. Error handling: if a filter fails, no Command is
  executed and the plan stays unchanged.
- **Consequences:** + a new rule is a new filter, testable alone; + the order is visible in one place,
  and `SafetyFilter` runs first, so safety is decided before any increase; + all filters read and
  write the same context object, so there is no data transformation between the stages.
  − shared information (e.g. "no increase after pain") has to travel in the context; − the order
  of the filters matters; − error handling is crucial, so it is designed and tested (a failing
  filter changes nothing).
- **Known uses:** Unix shell pipelines (`cat file | grep x | sort`); the passes of a compiler
  (lexer, parser, optimizer, code generator); LangChain's runnable chains (`prompt | model | parser`).

```mermaid
classDiagram
    class AdaptationService {
        +adapt(feedback) list~str~
    }
    class AdaptationPipeline {
        -_filters: list~AdaptationFilter~
        +run(context) AdaptationContext
    }
    class AdaptationFilter {
        <<abstract>>
        +process(context)* AdaptationContext
    }
    class AdaptationContext {
        +feedback: Feedback
        +plan: TrainingPlan
        +commands: list~PlanCommand~
        +no_increase: bool
        +see_professional: bool
    }
    AdaptationService --> AdaptationPipeline : run()
    AdaptationPipeline o-- "1..*" AdaptationFilter : in order
    AdaptationFilter <|-- SafetyFilter
    AdaptationFilter <|-- ScheduleFilter
    AdaptationFilter <|-- LoadFilter
    AdaptationFilter ..> AdaptationContext : reads, adds Commands and flags
```

### State (Behavior)

- **Context:** the coach behaves differently in onboarding, plan review, feedback and adaptation.
- **Problem:** without State, `if mode == ...` blocks spread over the code (as in the baseline).
- **Forces:** behaviour depends on the current phase; transitions should not depend on complex
  conditionals; the phases should not be mixed.
- **Solution:** `CoachSession` is the Context: it holds the current state and offers `handle(text)`
  to the user interfaces. `CoachState` is the common interface of `OnboardingState`,
  `PlanReviewState`, `FeedbackState` and `AdaptationState`. Each `handle()` returns the next state,
  so the states make the transitions; `CoachSession` only stores and calls the current one. The
  state objects are not shared between sessions, because the asking states hold the answers of one
  conversation.
- **Consequences:** + a new phase is a new class; + exactly one state is current, so phases are never
  mixed; + both user interfaces get the same flow by passing text to `CoachSession.handle()`.
  − one class per phase plus the base classes `CoachState` and `AskingState`; − special
  transitions need an extra hook: a state that moves on as soon as it is entered
  (`AdaptationState` adapts the plan and goes back to the plan review) returns its successor from
  `enter()`.
- **Known uses:** a TCP connection (LISTEN, ESTABLISHED, CLOSE_WAIT, ...); the order states of an
  online shop (placed, paid, shipped); multi-step forms and setup wizards.

```mermaid
classDiagram
    class CoachSession {
        -_state: CoachState
        +start() str
        +handle(text) str
    }
    class CoachState {
        <<abstract>>
        +enter(session) CoachState or None
        +handle(session, text)* CoachState
    }
    class AskingState {
        <<abstract>>
    }
    CoachSession o-- CoachState : current state
    CoachState <|-- AskingState
    AskingState <|-- OnboardingState
    AskingState <|-- FeedbackState
    CoachState <|-- PlanReviewState
    CoachState <|-- AdaptationState
```

### Strategy (Behavior)

- **Context:** strength, fat-loss and endurance plans differ in split, reps, set limits, rest
  times and progression.
- **Problem:** a goal-based `if/else` would appear in three places: the plan skeleton, the Builder's
  limits and the adaptation guardrails.
- **Forces:** interchangeable variants of one algorithm; the variant is chosen at runtime from the
  user's goal; each variation handled in one place.
- **Solution:** the interface `PlanningStrategy` with `StrengthStrategy`, `FatLossStrategy` and
  `EnduranceStrategy`. The plan service, the Builder and the adaptation filters only know the
  interface. `SplitStrategy` holds what the three goals share (Template Method). The Factory Method
  `StrategyFactory` selects the concrete Strategy from the user's goal at runtime.
- **Consequences:** + the behaviour of a new goal is one new class; + each goal is tested alone; + the goal is a
  part of the services, not a subclass of them (no `StrengthPlanService`); + the plan service hands
  its Strategy object to the Builder, and the adaptation gets one from the same factory. − three classes instead of one
  function; − the profile is passed into every call, because a Strategy holds no data of its own
  (it needs no private fields of its callers). A lookup table per goal would not be enough: the
  goals differ in behaviour, not only in numbers (fat loss shortens the rests in week 2, endurance
  adds a set instead of a rep in week 3, strength raises the load once the reps reach their ceiling).
- **Known uses:** the `key` function of Python's `sorted()` and Java's `Comparator`; the
  compression methods of Python's `zipfile` (stored, deflated, bzip2, lzma); hybrid sorting such as
  TimSort, which switches between insertion sort and merge sort.

```mermaid
classDiagram
    class PlanningStrategy {
        <<abstract>>
        +sessions(profile)*
        +constraints(profile)*
        +prescribe(exercise, profile)*
        +weekly_set_limits(profile)*
        +add_fallback_week(builder, profile, pool)*
        +add_progression_weeks(builder, profile)*
    }
    PlanningStrategy <|-- SplitStrategy
    SplitStrategy <|-- StrengthStrategy
    SplitStrategy <|-- FatLossStrategy
    SplitStrategy <|-- EnduranceStrategy
    PlanService ..> PlanningStrategy : Context
    AdaptationFilter ..> PlanningStrategy : Context (via AdaptationContext)
    TrainingPlanBuilder --> PlanningStrategy : weekly limits
```

### Template Method (Behavior)

- **Context:** several classes run the same steps in the same order and differ in one step.
- **Problem:** written in each class, the shared steps would be duplicated.
- **Forces:** the order of the steps is fixed in one place; each subclass supplies its own step and
  cannot skip the shared ones.
- **Solution:** a base class defines the template method and leaves the primitive operations to its
  subclasses:
  - `PlanCommand.execute()` stores the Memento, then calls the abstract `_apply()`, which each
    Command implements; `undo()` is written once.
  - `AskingState.handle()` fixes ask → validate → re-ask; `OnboardingState` and `FeedbackState`
    implement the abstract `prepare()` and `finish()`.
  - `SplitStrategy` fixes the split, the fallback week and the progression; each goal supplies its
    tables and may override the hooks `_week_two()`, `_week_three()` and `_deload()`.
- **Consequences:** + a new Command cannot forget the Memento; + the shared steps exist once.
  − the subclasses depend on their base class.
- **Known uses:** Python's `unittest.TestCase` (`setUp()`, the test, `tearDown()`); Python's
  `threading.Thread` (`start()` calls the overridable `run()`); Flask's `MethodView`, whose
  `dispatch_request()` calls the subclass's `get()` or `post()`.

```mermaid
classDiagram
    class PlanCommand {
        <<abstract>>
        +execute(plan)
        +undo()
        #_apply(plan)*
    }
    class AskingState {
        <<abstract>>
        +handle(session, text) CoachState
        +prepare(session)*
        +after_answer(session, key, value)
        +finish(session)*
    }
    PlanCommand <|-- AdjustVolumeCommand
    PlanCommand <|-- SwapExerciseCommand
    PlanCommand <|-- RemoveExerciseCommand
    PlanCommand <|-- RescheduleCommand
    AskingState <|-- OnboardingState
    AskingState <|-- FeedbackState
```

`execute()` and `handle()` are the template methods; `_apply()`, `prepare()` and `finish()` are the
primitive operations, `after_answer()` is a hook with an empty default. In `SplitStrategy` (class
hierarchy in the Strategy diagram), `add_progression_weeks()` is the template method and
`_week_two()`, `_week_three()` and `_deload()` are hooks with a default that a goal may override.

### Command (Behavior) + Memento (Creational)

- **Context:** the plan changes after every feedback, and the user must be able to take a change back.
- **Problem:** plan changes must be undoable, and the plan's state restorable, without exposing its
  internals.
- **Forces:** changes must be undoable; the code that runs a change should not depend on how the
  change is made; the plan may change only in controlled, logged steps; encapsulation must not
  break.
- **Solution:**
  - Command: the filters are the Clients that create `SwapExerciseCommand`,
    `RemoveExerciseCommand`, `AdjustVolumeCommand` and `RescheduleCommand` with all parameters as
    members (the pipeline itself adds the `RescheduleCommand` that marks the logged session done);
    `AdaptationService` executes and undoes them through the interface `execute()`/`undo()`; the
    `TrainingPlan` is the Receiver, passed to `execute(plan)` at runtime.
  - Memento: `execute()` stores a `PlanMemento` of the `TrainingPlan` (Originator:
    `create_memento()`, `restore()`); each Command is the Caretaker of its Memento, and `undo()`
    restores it.
  - The history keeps the executed Commands, one entry per feedback cycle; a new plan starts with
    an empty history.
- **Consequences:** + undo and the change history need no extra code in the filters; + filters only
  decide, Commands change; + each Command can be executed and tested in isolation; + the two
  patterns combine well: the Command decides when a snapshot is taken, the Memento keeps the
  plan's internals encapsulated. − more objects; each Command stores all its parameters and one
  plan snapshot. The history is kept in memory only, so a stored snapshot cannot be altered
  outside the application.
- **Known uses:**
  - Command: undo/redo in text and image editors, e.g. Qt's `QUndoCommand`; task queues that store
    each job as an object with its parameters (e.g. Celery tasks); menu and toolbar actions in GUI
    toolkits.
  - Memento: saved games that store and reload the game state; savepoints of database transactions
    that are rolled back to their state before the change; snapshots of virtual machines.

```mermaid
classDiagram
    class PlanCommand {
        <<abstract>>
        +reason: str
        -_memento: PlanMemento
        +execute(plan)
        +undo()
    }
    class TrainingPlan {
        +create_memento(reason) PlanMemento
        +restore(memento)
    }
    class PlanMemento {
        +snapshot: dict
        +reason: str
    }
    PlanCommand <|-- SwapExerciseCommand
    PlanCommand <|-- RemoveExerciseCommand
    PlanCommand <|-- AdjustVolumeCommand
    PlanCommand <|-- RescheduleCommand
    AdaptationFilter ..> PlanCommand : creates (Client)
    AdaptationService --> PlanCommand : execute, undo
    PlanCommand --> TrainingPlan : Receiver
    PlanCommand o-- PlanMemento : Caretaker
    TrainingPlan ..> PlanMemento : Originator
```

### Adapter (Wrapping)

- **Context:** the application needs a language model, provided by LangChain and Ollama.
- **Problem:** external API details (LangChain's and Ollama's calls, output types and exceptions)
  would leak into the application code.
- **Forces:** the application should not depend on one provider; tests should run without a model.
- **Solution:** `LLMClient` (target, `application/`) ← `OllamaAdapter` (adapter, `infrastructure/`)
  → `ChatOllama` (adaptee). The adapter translates the calls into prompts and the model's output or
  errors into domain types or `LLMError`, so the external interface is isolated in one class.
  `FakeLLMClient` implements the same interface for tests.
- **Consequences:** + a new provider is one new class; + all unit tests run without Ollama. − one
  extra interface and translation layer.
- **Known uses:** LangChain's chat model integrations (`ChatOllama` and others) adapt each provider
  to one chat model interface; Python's database drivers (`sqlite3`, `psycopg`) adapt each
  database to the DB-API interface; `io.TextIOWrapper` adapts a binary stream to a text stream.

```mermaid
classDiagram
    class LLMClient {
        <<abstract>>
        +extract_profile(answers, previous_error)* UserProfile
        +generate_plan(profile, constraints, allowed_pool, previous_error)* PlanDraft
        +summarize_plan(profile, plan)* str
        +explain_changes(changes)* str
    }
    class ChatOllama {
        <<LangChain>>
    }
    LLMClient <|-- OllamaAdapter
    LLMClient <|-- FakeLLMClient
    OllamaAdapter --> ChatOllama : Adapter → Adaptee
    OnboardingService --> LLMClient : Client → Target
    PlanService --> LLMClient : Client → Target
    AdaptationService --> LLMClient : Client → Target
```

### Factory Method (Creational)

- **Context:** the concrete Strategy is not known until runtime: it depends on the user's goal.
- **Problem:** the callers must get a Strategy without knowing its concrete class.
- **Forces:** the callers only need the common interface; the class cannot be chosen when the code
  is written; the decision belongs in one place.
- **Solution:** `PlanningStrategy` is the interface every Strategy implements (Product; the three
  goal Strategies are the concrete Products), and `StrategyFactory.create(profile)` (Creator with
  the factory method) creates the right one from a lookup of `goal` to class.
  Implementation decisions:
  - naming: `StrategyFactory`, after the product it creates;
  - constructor parameters: none, the Strategies are stateless;
  - an explicit abstract interface instead of duck typing, so a Strategy that misses a method
    fails when it is created;
  - direct constructions: Python has no private constructors, so by convention only the factory
    and the tests name a concrete Strategy;
  - one concrete creator instead of an abstract one, because there is one product family.
- **Consequences:** + the plan service, the Builder and the adaptation never name a concrete
  Strategy (decoupling of implementation and usage); + a new goal is one new class plus its
  registration in the lookup; ~ the constructors of the concrete Strategies are hidden behind `create()`. − it
  requires the `PlanningStrategy` interface.
- **Known uses:** LangChain's `init_chat_model()` returns the chat model class for a provider name;
  Python's `pathlib.Path()` returns a `WindowsPath` or a `PosixPath` depending on the system; Java's
  `Calendar.getInstance()` returns the calendar for the locale.

```mermaid
classDiagram
    class StrategyFactory {
        +STRATEGIES: dict
        +create(profile) PlanningStrategy
    }
    class PlanningStrategy {
        <<abstract>>
    }
    StrategyFactory ..> PlanningStrategy : creates (Creator → Product)
    PlanningStrategy <|-- SplitStrategy
    SplitStrategy <|-- StrengthStrategy
    SplitStrategy <|-- FatLossStrategy
    SplitStrategy <|-- EnduranceStrategy
    PlanService --> StrategyFactory : create(profile)
    AdaptationService --> StrategyFactory : create(profile)
```

### Builder (Creational)

- **Context:** a `TrainingPlan` is a complex object (4 weeks of sessions of exercises).
- **Problem:** it is assembled from two different sources, the LLM draft and the deterministic
  fallback, and it must be valid before anything uses it.
- **Forces:** the construction steps should be independent of who drives them; many construction
  options (days, sessions, exercises per goal).
- **Solution:** `TrainingPlanBuilder` (concrete Builder) with the part steps `start_week()`,
  `add_session()` and `add_exercise()`, and `build()`, which returns the Product, the
  `TrainingPlan`. Two Directors drive the same steps: the plan service (LLM draft) and the
  Strategy (fallback week, weeks 2-4). `build()` is the only way to create a new plan (a saved plan is only loaded again); it checks the
  exercise ids and numbers, the allowed exercises, the weekly volume and the structure (the schema
  of the LLM output is checked before, by the adapter). There is one concrete
  Builder, so there is no abstract Builder interface.
- **Consequences:** + both creation paths share one validation, which also answers how the parts
  are known to be correctly configured: a wrong combination fails in `build()`; + construction is isolated from the
  representation: `TrainingPlan` holds no assembly or validation code; + finer control
  of construction. − construction is no longer a single constructor call.
- **Known uses:** `StringBuilder` in Java and C#; Java's `HttpRequest.newBuilder()`; SQLAlchemy's
  query construction (`select(...).where(...).order_by(...)`).

```mermaid
classDiagram
    class TrainingPlanBuilder {
        +weeks: list~Week~
        +start_week(number)
        +add_session(day_of_week, focus)
        +add_exercise(exercise_id, sets, reps, load, rest_s)
        +build() TrainingPlan
    }
    PlanService ..> TrainingPlanBuilder : Director (LLM draft)
    SplitStrategy ..> TrainingPlanBuilder : Director (fallback, weeks 2-4)
    TrainingPlanBuilder ..> TrainingPlan : builds and validates (Builder → Product)
```

### Composite (Behavior)

- **Context:** a plan is a hierarchy: plan → week → session → exercise.
- **Problem:** the training volume (sets) is needed per week, for the Builder's weekly set limits
  and the adaptation guardrails, without each caller walking the tree.
- **Forces:** all levels should be treated uniformly; one call should reach all parts.
- **Solution:** `PlanComponent` is the common interface of all levels, with `total_sets()`. `Week`
  and `Session` are composites that sum their children; `PlannedExercise` is the leaf that answers
  directly. `TrainingPlan` holds the weeks. Children are added only by the `TrainingPlanBuilder`
  and changed only by Commands, so `PlanComponent` declares the operation but no `add()` or
  `remove()`: no client can build an invalid plan. `total_sets()` is abstract (no default implementation),
  there are no parent references (every call goes downward), an exercise never gets children, and
  the sums are small, so nothing is cached.
- **Consequences:** + one call on a week reaches every exercise, so the volume rule is written once.
  − each call does hidden work on every exercise below it. The call hierarchy is at most three
  levels deep, and `total_sets()` only reads, so there are no hidden side effects.
- **Known uses:** file systems (directories and files); the HTML DOM (elements containing
  elements); GUI widget trees, e.g. the nested rows and columns of the Gradio page.

```mermaid
classDiagram
    class PlanComponent {
        <<abstract>>
        +total_sets()* int
    }
    class Week {
        <<Composite>>
        +total_sets() int
    }
    class Session {
        <<Composite>>
        +total_sets() int
    }
    class PlannedExercise {
        <<Leaf>>
        +total_sets() int
    }
    PlanComponent <|-- Week
    PlanComponent <|-- Session
    PlanComponent <|-- PlannedExercise
    TrainingPlan *-- "1..4" Week : weeks
    Week *-- "1..6" Session : sessions
    Session *-- "*" PlannedExercise : exercises
```

## Further techniques

### Retry with Fallback

- **Context:** a local LLM sometimes returns invalid structured output or is not running at all.
- **Problem:** a failed model call must not stop the application or let an invalid result through.
- **Forces:** a failure can be temporary (a malformed answer, a model that is still loading), and a retry that names the error gives the model a chance to correct itself; the
  user should not wait for endless attempts; the result must always be valid.
- **Solution:** each structured LLM step gets at most 3 attempts, each retry re-prompted with the
  specific error (`with_retries()` in `application/retry.py`); after the last failure a deterministic
  fallback produces the result (fixed questions, rule-based plan). The free-text steps (summary,
  explanation) get one attempt, then a template text. See [FUNCTIONAL_FLOW.md](FUNCTIONAL_FLOW.md)
  section 0.
- **Consequences:** + the application works with the model switched off; + every final plan is
  valid (100 % in the validity metric). − every LLM step needs a path without the LLM; − a
  failing step costs up to three model calls before the fallback.
- **Known uses:** the retry settings of HTTP clients (urllib3's `Retry`); the retry and fallback
  policies of resilience libraries such as resilience4j and Polly; LangChain's
  `with_retry()` and `with_fallbacks()` on runnables.

### Tool-calling agent (ReAct-style)

- **Context:** free-text feedback ("my knee hurt, skipped Thursday") must become structured data.
- **Problem:** the model must understand the user's words without being able to change the plan
  itself.
- **Forces:** users write freely; every change must still go through the deterministic rules; the
  model's abilities must be limited and testable.
- **Solution:** a LangChain agent behind the `CoachAgent` interface with the tools `get_profile`,
  `get_current_plan`, `submit_feedback` and `undo_last_change`; it can only act through these tools,
  so every decision stays in the application's rules.
- **Consequences:** + new abilities are new tools; + the agent is replaced by `FakeAgent` in the
  tests. − tool calling is less reliable with a small local model, so the fixed questions remain
  as the fallback.
- **Known uses:** LangChain's tool-calling agents; the function and tool calling of the OpenAI and
  Anthropic APIs; the ReAct method (reasoning and acting with tools, Yao et al., 2022).

## Refactoring from the baseline

The baseline (git tag `v0-baseline`, one file) contains typical code smells. They are technical
debt: the principal is the effort to fix the design (the refactoring into layers and patterns), the interest is the extra work on every change (a new goal means edits in four places of one
file, one of them inside the 600-line `run()` method, see [METRICS.md](METRICS.md)), and the
refactoring is the repayment. Each refactoring step removed some of the smells by introducing a
pattern, while the behaviour stayed the same (the scenario tests check the same rules end to end).

| Code smell (anti-pattern) | In the baseline | Change | Commit |
|---|---|---|---|
| Large class (**God Object**) | `FitnessCoach` holds profile, plan, rules, LLM calls, storage and CLI | Layers; domain models and the Composite; services, states, filters | `3db5269`, `b069233`, `ceac8ca` |
| Scattered conditionals (**Spaghetti code**) | `if self.mode == ...`, `if p["goal"] == ...`, `if lt == "kg" ...` | State; Strategy per goal; the load type in the leaf, one rounding rule | `b069233`, `ceac8ca`, `3db5269` |
| Duplication (**Cut-and-Paste Programming**) | the prompt header, the 3-attempt loop and the "apply to all remaining sessions" loop are copied | one prompt module; `with_retries()` and `AskingState`; the Commands with Template Method | `f71c9da`, `b069233`, `ceac8ca` |
| Tight coupling | LangChain, JSON files and `input()`/`print()` inside the rules | Adapter and the interfaces of the application layer | `f71c9da`, `b069233` |
| Difficult testing | a rule only runs inside the interactive loop with a model | test doubles for every interface; the tests run without a model | all steps |

**How the refactoring was done:** for each smell, the source of the repeated change was named
first (e.g. the goal-based `if/else` appeared in three places), then a pattern was chosen whose
structure separates exactly that responsibility (interchangeable goals → Strategy, scattered
mode checks → State, LangChain details in the rules → Adapter). Each step was one structural
change in its own commit, with unit tests for the code it moved, and the whole test suite passed
after every step. The scenario tests for the adaptation rules were written before the adaptation
step and pass since that step (`ceac8ca`). That the behaviour was preserved is measured: the
adaptation safety rate is 420 of 420 on both the baseline and the final version
([METRICS.md](METRICS.md)). Later features were added in their own commits, separate from the
refactoring: the redesigned web UI with the plan panel (`db2e923`) and the confirmation step in
onboarding (`fe7eb5f`).

**Cost of the patterns:** every pattern adds indirection, so each one is listed with what it
makes easier and what it costs (Consequences above). Where a simpler construct is enough, it is
used: the goal-to-class mapping is a lookup table inside `StrategyFactory`, not a class
hierarchy of factories, and patterns without a credible need are rejected below.

## Patterns rejected on purpose

Each pattern below was checked against its context and forces and left out because it does not fit
the application.

| Pattern | Why not |
|---|---|
| **Singleton** | It provides exactly one globally accessible instance. Each object is created in `main.py` (one set per session) and passed in; a global access point would prevent replacing `OllamaAdapter` with `FakeLLMClient` in tests. |
| **Abstract Factory** | It creates families of related objects. There is one provider family (Ollama); a second provider would be one new `LLMClient` class, not a family of related objects. |
| **Prototype** | It creates objects whose classes are only known at runtime by copying. All classes and their fields are known when the code is written (the data are Pydantic models), so they are created directly. |
| **Flyweight** | It shares the common (intrinsic) state of many objects through a factory and passes the differences (extrinsic state) in. The catalog has 51 exercises, read from one JSON file; a plan refers to them by `exercise_id` and keeps only its own values (sets, reps, load, rest and the copied load type). With so few objects a Flyweight factory would not pay off. |
| **Decorator** | It combines optional behaviours at runtime. The behaviours are not combined: each goal is one Strategy and each rule one filter. |
| **Visitor** | It adds operations to a structure of classes with different interfaces. All parts of the Composite share one interface, so the operations live in the Composite. |
| **Broker** | It coordinates independent components in a distributed system. The application is a single local process. |
| **Master-Slave** | It splits work into identical sub-tasks that run in parallel. The adaptation steps (safety, schedule, load) are different from each other and need no parallel work. |
| **Client-Server** | It serves many distributed clients from a shared service. Gradio's web server and the local Ollama server are third-party components the application uses; it has one user and offers no shared service of its own. |
| **MVC** | Its goals (domain logic independent of the user interface, several views) are met by Layers and State: the CLI and the web UI are two views, the plan panel (`plan_view.py`) reads the model's state, and the current State interprets the input. A Controller per view and change notifications are not needed, because the page is redrawn after every input. |
| **MVP** | A Presenter updates its View explicitly. With one page and no presentation logic beyond rendering the plan, a Presenter would only forward calls. |
| **MVVM** | It keeps the View in sync with a ViewModel through data binding. Gradio has no binding to a model object, and the panel is re-rendered after each input. |
| **BLoC** | The View sends events to a BLoC, which processes them and emits observable states for the View to render. `CoachSession` plays a similar role (input in, next state out), but synchronously: the views read one result per request, so the event and observable-state infrastructure is not needed. |
| **MOVE** | It makes workflows explicit Operations and connects them through events. The workflows already have an explicit home in the application services (MOVE's Operations); they run synchronously, one input at a time, so no event connections are needed. |
