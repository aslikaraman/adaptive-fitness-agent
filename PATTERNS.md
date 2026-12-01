# Design Patterns

*Adaptive Fitness Agent · Design Patterns UE, TU Graz, WS 2026/27 · Group 7 (Aslı Karaman, B M Mohaiminul Islam Rahul)*

The design patterns used in the application, why each one is used, and the patterns that were
considered and rejected. Each pattern is described by Name, Context, Problem, Forces, Solution,
Consequences and Known uses. The static structure of each pattern is shown in its UML class
diagram; the dynamic behaviour is shown in the sequence diagrams of [UML.md](UML.md) (onboarding
to the first plan: State, Adapter, Factory Method, Strategy, Builder) and
[FUNCTIONAL_FLOW.md](FUNCTIONAL_FLOW.md) §8 (a workout feedback: Pipes & Filters, Command,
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
| Composite | Collections | `domain/plan.py` |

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
  interface).
- **Solution:** four layers, `domain` ← `application` ← `infrastructure` ← `interface`; a layer only
  uses the layers below it (checked by import-linter). The interfaces are abstract base classes in
  `application/`; `interface/main.py` composes the layers at runtime. Details: [ARCHITECTURE.md](ARCHITECTURE.md).
- **Consequences:** + swapping the LLM, the storage or the user interface touches one layer (the CLI
  and the web UI share all other layers); + every layer is tested alone. − a new field (e.g. in
  `Feedback`) passes through the domain, the agent tool and the user interface.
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
    CoachSession --> Storage
    CoachSession --> TrainingPlan
```

### Pipes & Filters (Architecture)

- **Context:** every workout feedback is processed by the same sequence of independent rules.
- **Problem:** the adaptation should be split into processing stages instead of one large function.
- **Forces:** stages should be exchangeable and reorderable; small stages are easier to reuse and
  test; safety must be decided before any increase.
- **Solution:** `SafetyFilter → ScheduleFilter → LoadFilter` with the common interface
  `process(context)`. `AdaptationContext` is the data passed along the pipe; `AdaptationPipeline.run()`
  pushes it through the filters, whose default order is defined in one place. If a filter fails, no
  Command is executed and the plan stays unchanged.
- **Consequences:** + a new rule is a new filter, testable alone; + the order is visible in one place,
  and `SafetyFilter` runs first, so safety is decided before any increase. − shared information (e.g. "no increase after pain") has to travel in the context; − the order of
  the filters matters.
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
    AdaptationPipeline o-- "3" AdaptationFilter : in order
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
  so the states make the transitions; `CoachSession` only stores and calls the current one.
- **Consequences:** + a new phase is a new class; + both user interfaces get the same flow by passing
  text to `CoachSession.handle()`. − four extra classes for the flow.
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
        +enter(session) CoachState
        +handle(session, text)* CoachState
    }
    CoachSession o-- CoachState : current state
    CoachState <|-- AskingState
    AskingState <|-- OnboardingState
    AskingState <|-- FeedbackState
    CoachState <|-- PlanReviewState
    CoachState <|-- AdaptationState
```

### Strategy (Behavior)

- **Context:** strength, fat-loss and endurance plans differ in split, rep ranges, set limits, rest
  times and progression.
- **Problem:** a goal-based `if/else` would appear in three places: the plan skeleton, the Builder's
  limits and the adaptation guardrails.
- **Forces:** interchangeable variants of one algorithm; each variation handled in one place.
- **Solution:** the interface `PlanningStrategy` with `StrengthStrategy`, `FatLossStrategy` and
  `EnduranceStrategy`. The plan service, the Builder and the adaptation filters only know the
  interface. `SplitStrategy` holds what the three goals share (Template Method). The Factory Method
  `StrategyFactory` selects the concrete Strategy from the user's goal at runtime.
- **Consequences:** + a new goal is one new class; + each goal is tested alone. − three classes
  instead of one function. A lookup table per goal would not be enough: the goals differ in
  behaviour, not only in numbers (endurance makes timed bouts longer, fat loss shortens rests).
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
    AdaptationService ..> PlanningStrategy : Context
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
        #prepare(session)*
        #after_answer(session, key, value)
        #finish(session)*
    }
    PlanCommand <|-- AdjustVolumeCommand
    PlanCommand <|-- SwapExerciseCommand
    PlanCommand <|-- RemoveExerciseCommand
    PlanCommand <|-- RescheduleCommand
    AskingState <|-- OnboardingState
    AskingState <|-- FeedbackState
```

`execute()` and `handle()` are the template methods; `_apply()`, `prepare()` and `finish()` are the
primitive operations, `after_answer()` is a hook with an empty default.

### Command (Behavior) + Memento (Creational)

- **Context:** the plan changes after every feedback, and the user must be able to take a change back.
- **Problem:** plan changes must be undoable, and the plan's state restorable, without exposing its
  internals.
- **Forces:** changes must be undoable; the plan may change only in controlled, logged steps;
  encapsulation must not break.
- **Solution:**
  - Command: the filters are the Clients that create `SwapExerciseCommand`,
    `RemoveExerciseCommand`, `AdjustVolumeCommand` and `RescheduleCommand` with all parameters as
    members; `AdaptationService` executes and undoes them; the `TrainingPlan` is the Receiver.
  - Memento: `execute()` stores a `PlanMemento` of the `TrainingPlan` (Originator:
    `create_memento()`, `restore()`); each Command is the Caretaker of its Memento, and `undo()`
    restores it.
  - The history keeps the executed Commands, one entry per feedback cycle; a new plan starts with
    an empty history.
- **Consequences:** + undo and the change history need no extra code in the filters; + filters only
  decide, Commands change. − more objects and one plan snapshot per change. The history is kept in
  memory only, so a stored snapshot cannot be altered outside the application.
- **Known uses:** undo/redo in text and image editors; task queues that store each job as an
  object with its parameters (e.g. Celery tasks); database transactions that are rolled back to
  their state before the change.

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
- **Problem:** their calls, output types and exceptions would leak into the application code.
- **Forces:** the application should not depend on one provider; tests should run without a model.
- **Solution:** `LLMClient` (target, `application/`) ← `OllamaAdapter` (adapter, `infrastructure/`)
  → `ChatOllama` (adaptee). The adapter translates the calls into prompts and the model's output or
  errors into domain types or `LLMError`. `FakeLLMClient` implements the same interface for tests.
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
    OllamaAdapter --> ChatOllama : adaptee
    OnboardingService --> LLMClient : target
    PlanService --> LLMClient : target
    AdaptationService --> LLMClient : target
```

### Factory Method (Creational)

- **Context:** the concrete Strategy is not known until runtime: it depends on the user's goal.
- **Problem:** the callers must get a Strategy without knowing its concrete class.
- **Forces:** the callers only need the common interface; the class cannot be chosen when the code
  is written; the decision belongs in one place.
- **Solution:** `StrategyFactory.create(profile)` returns a `PlanningStrategy` from a lookup of
  `goal` to class. The Strategies are stateless, so they are created without constructor
  arguments; there is one product family, so one concrete factory. Only the factory and the tests name a concrete Strategy.
- **Consequences:** + the plan service, the Builder and the adaptation never name a concrete
  Strategy; + a new goal is one class plus one line in the lookup. − it requires the
  `PlanningStrategy` interface.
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
    StrategyFactory ..> PlanningStrategy : creates
    PlanningStrategy <|-- SplitStrategy
    SplitStrategy <|-- StrengthStrategy
    SplitStrategy <|-- FatLossStrategy
    SplitStrategy <|-- EnduranceStrategy
    PlanService --> StrategyFactory
    AdaptationService --> StrategyFactory
```

### Builder (Creational)

- **Context:** a `TrainingPlan` is a complex object (4 weeks of sessions of exercises).
- **Problem:** it is assembled from two different sources, the LLM draft and the deterministic
  fallback, and it must be valid before anything uses it.
- **Forces:** the construction steps should be independent of who drives them; many construction
  options (days, sessions, exercises per goal).
- **Solution:** `TrainingPlanBuilder` with the steps `start_week()`, `add_session()`,
  `add_exercise()` and `build()`. Two Directors drive the same steps: the plan service (LLM draft)
  and the Strategy (fallback week, weeks 2-4). `build()` is the only way to get a plan; it checks
  the schema, the allowed exercises, the weekly volume and the structure. There is one concrete
  Builder, so there is no abstract Builder interface.
- **Consequences:** + both creation paths share one validation; + finer control of construction.
  − construction is no longer a single constructor call.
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
    TrainingPlanBuilder ..> TrainingPlan : builds and validates
```

### Composite (Collections)

- **Context:** a plan is a hierarchy: plan → week → session → exercise.
- **Problem:** the training volume (sets) is needed per week, for the Builder's weekly set limits
  and the adaptation guardrails, without each caller walking the tree.
- **Forces:** all levels should be treated uniformly; one call should reach all parts.
- **Solution:** `PlanComponent` is the common interface of all levels, with `total_sets()`. `Week`
  and `Session` are composites that sum their children; `PlannedExercise` is the leaf that answers
  directly. `TrainingPlan` holds the weeks. `total_sets()` is abstract (no default implementation),
  there are no parent references (every call goes downward), an exercise never gets children, and
  the sums are small, so nothing is cached.
- **Consequences:** + one call on a week reaches every exercise, so the volume rule is written once.
  − each call does hidden work on every exercise below it.
- **Known uses:** file systems (directories and files); the HTML DOM (elements containing
  elements); GUI widget trees, e.g. the nested rows and columns of the Gradio page.

```mermaid
classDiagram
    class PlanComponent {
        <<abstract>>
        +total_sets()* int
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
- **Solution:** each structured LLM step gets at most 3 attempts, each retry re-prompted with the
  specific error (`with_retries()` in `application/retry.py`); after the last failure a deterministic
  fallback produces the result (fixed questions, rule-based plan, template text).
  See [FUNCTIONAL_FLOW.md](FUNCTIONAL_FLOW.md) §0.
- **Consequences:** + the application works with the model switched off. − every LLM step needs a
  path without the LLM.

### Tool-calling agent (ReAct-style)

- **Context:** free-text feedback ("my knee hurt, skipped Thursday") must become structured data.
- **Solution:** a LangChain agent behind the `CoachAgent` interface with the tools `get_profile`,
  `get_current_plan`, `submit_feedback` and `undo_last_change`; it can only act through these tools,
  so every decision stays in the application's rules.
- **Consequences:** + new abilities are new tools. − tool calling is less reliable with a small local
  model, so the fixed questions remain as the fallback.

## Refactoring from the baseline

The baseline (git tag `v0-baseline`, one file) contains typical code smells. Each refactoring step
removed some of them by introducing a pattern, while the behaviour stayed the same (the scenario
tests check the same rules end to end).

| Code smell (anti-pattern) | In the baseline | Change | Commit |
|---|---|---|---|
| Large class (**God Object**) | `FitnessCoach` holds profile, plan, rules, LLM calls, storage and CLI | Layers; domain models and the Composite; services, states, filters | `3db5269`, `b069233`, `ceac8ca` |
| Scattered conditionals (**Spaghetti code**) | `if self.mode == ...`, `if p["goal"] == ...`, `if lt == "kg" ...` | State; Strategy per goal; the load type in the leaf, one rounding rule | `b069233`, `ceac8ca`, `3db5269` |
| Duplication (**Cut-and-Paste Programming**) | the prompt header, the 3-attempt loop and the "apply to all remaining sessions" loop are copied | one prompt module; `with_retries()` and `AskingState`; the Commands with Template Method | `f71c9da`, `b069233`, `ceac8ca` |
| Tight coupling | LangChain, JSON files and `input()`/`print()` inside the rules | Adapter and the interfaces of the application layer | `f71c9da`, `b069233` |
| Difficult testing | a rule only runs inside the interactive loop with a model | test doubles for every interface; the tests run without a model | all steps |

## Patterns rejected on purpose

Each pattern below was checked against its context and forces and left out because it does not fit
the application.

| Pattern | Why not |
|---|---|
| **Singleton** | It provides exactly one globally accessible instance. Each object is created once in `main.py` and passed in; a global access point would prevent replacing `OllamaAdapter` with `FakeLLMClient` in tests. |
| **Abstract Factory** | It creates families of related objects. There is one provider family (Ollama); a second provider would be one new `LLMClient` class, not a family of related objects. |
| **Prototype** | It creates objects whose classes are only known at runtime by copying. All classes and fields are fixed Pydantic models. |
| **Flyweight** | It shares state between many expensive objects. The catalog has about 50 exercises, and sessions refer to them by `exercise_id`. |
| **Decorator** | It combines optional behaviours at runtime. The behaviours are not combined: each goal is one Strategy and each rule one filter. |
| **Visitor** | It adds operations to a structure of classes with different interfaces. All parts of the Composite share one interface, so the operations live in the Composite. |
| **Broker** | It coordinates independent components in a distributed system. The application is a single local process. |
| **Master-Slave** | It splits work into identical sub-tasks that run in parallel. The adaptation steps (safety, schedule, load) are different from each other and need no parallel work. |
| **Client-Server** | It serves many distributed clients from a shared service. Gradio's web server and Ollama run locally as frameworks; the application has one user and no shared service of its own. |
| **MVC** | Its goals (domain logic independent of the user interface, several views) are met by Layers and State: the CLI and the web UI are two views, the plan panel (`plan_view.py`) reads the model's state, and the current State interprets the input. A Controller per view and change notifications are not needed, because the page is redrawn after every input. |
| **MVP** | A Presenter updates its View explicitly. With one page and no presentation logic beyond rendering the plan, a Presenter would only forward calls. |
| **MVVM** | It keeps the View in sync with a ViewModel through data binding. Gradio has no binding to a model object, and the panel is re-rendered after each input. |
| **BLoC** | The View renders states that a BLoC emits as streams. The views send text to `CoachSession` and read one result per request, so there are no streams or concurrent events. |
| **MOVE** | It connects the parts of asynchronous workflows through events. The workflows run synchronously, one input at a time, in the application services and the State machine. |
