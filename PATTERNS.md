# Design Patterns

*Adaptive Fitness Agent · Design Patterns UE, TU Graz, WS 2026/27 · Group 7 (Aslı Karaman, B M Mohaiminul Islam Rahul)*

The patterns we use, why we use them, and the patterns we rejected on purpose. Names, categories
and descriptions follow the Design Patterns lecture; each pattern is written in the lecture's
pattern format (Context, Problem, Forces, Solution, Consequences, Known Uses).

## Governing rule

**The LLM handles language, our code handles logic.** The LLM reads the user's words, chooses the
exercises for week 1 and explains changes; the training numbers come from our code. Every decision
(is the plan safe, does it change, by how much) is made by deterministic code, so it can be tested
without a model.

## Patterns we use

| Pattern | Lecture category | Where |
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

Two further techniques are not part of the lecture and are listed after the patterns: Retry with
Fallback and the tool-calling agent.

### Layers (Architecture)

- **Context:** an app with four responsibilities that change for different reasons: the user
  interface, the conversation flow, the training rules, and external details (Ollama, LangChain, JSON
  files).
- **Problem:** in the baseline they are mixed in one class, so the structure is hard to understand
  and every change touches everything.
- **Forces:** changes should be limited to one component; clear boundaries of responsibility; stable
  interfaces; parts should be exchangeable (another LLM provider, another user interface).
- **Solution:** four layers, `domain` ← `application` ← `infrastructure` ← `interface`; every layer
  only uses the defined services of the layers below (checked by import-linter). Interfaces are
  abstract base classes in `application/`; `interface/main.py` composes the layers at runtime. The
  implementation issues of the lecture are answered in [ARCHITECTURE.md](ARCHITECTURE.md).
- **Consequences:** + swapping the LLM, the storage or the user interface touches one layer (the CLI
  and the web UI share all other layers); + every layer is tested alone. − a new field (e.g. in
  `Feedback`) cascades through domain, agent tool and user interface.
- **Known uses:** network stacks and operating systems (lecture); LangChain itself separates the
  model integrations from the agent logic.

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

- **Context:** each workout feedback is processed by the same sequence of independent rules.
- **Problem:** how to split the adaptation into several processing stages instead of one large
  function.
- **Forces:** steps should be exchangeable and reorderable; small steps are easier to reuse and test;
  safety must come before any increase.
- **Solution:** `SafetyFilter → ScheduleFilter → LoadFilter` with the common interface
  `process(context)`; `AdaptationContext` is the data format passed along the pipe; a push pipeline
  (`AdaptationPipeline.run()`) whose default filter order is set in one place. Error handling: if a filter fails, no
  Command is executed and the plan stays unchanged.
- **Consequences:** + a new rule is a new filter, testable alone; + the order is visible in one place.
  − shared information (e.g. "no increase after pain") has to travel in the context; − the order of
  the filters matters.
- **Known uses:** Unix shell pipelines (`cat file | grep x | sort`); compiler passes.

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
- **Problem:** without State this becomes `if mode == ...` blocks spread over the code (the baseline's
  scattered conditionals).
- **Forces:** behaviour changes with the internal state; transitions should not depend on complex
  conditionals; states should not be mixed.
- **Solution:** `CoachSession` is the Context: it holds the current state and exposes the client
  interface `handle(text)`. `CoachState` is the common interface of `OnboardingState`,
  `PlanReviewState`, `FeedbackState` and `AdaptationState`.
- **Who makes the transitions?** The states: each `handle()` returns the next state, and
  `CoachSession` only stores and calls the current one.
- **Consequences:** + a new phase is a new class; + both user interfaces get the same flow by passing
  text to `CoachSession.handle()`. − four extra classes for the flow.
- **Known uses:** object-oriented implementations of classic state machines (lecture), e.g. the
  states of a TCP connection.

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

`handle()` returns the next state, so the transitions are made by the states.

### Strategy (Behavior)

- **Context:** strength, fat-loss and endurance plans differ in split, rep ranges, set limits, rest
  times and progression.
- **Problem:** a goal-based `if/else` would appear in three places: the plan skeleton, the Builder's
  limits and the adaptation guardrails.
- **Forces:** interchangeable variants of one algorithm; the same variation handled in one place.
- **Solution:** the interface `PlanningStrategy` with `StrengthStrategy`, `FatLossStrategy`,
  `EnduranceStrategy`. The plan service, the Builder and the adaptation filters are the Contexts: they
  only know the interface. `SplitStrategy` holds what the three goals share (Template Method).
- **Who assembles the concrete strategies at runtime?** The Factory Method `StrategyFactory`, from
  the user's goal.
- **Consequences:** + a new goal is one new class; + each goal is tested alone. − three classes
  instead of one function. A lookup table per goal would not be enough: the goals differ in behaviour,
  not only in numbers (endurance makes timed bouts longer, fat loss shortens rests).
- **Known uses:** hybrid sorting algorithms like TimSort (lecture).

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
- **Problem:** written in each class, the shared steps would be copied (the duplication smell).
- **Forces:** the order of the steps must be fixed in one place; each subclass must supply its own
  step and must not be able to skip the shared ones.
- **Solution:** a base class defines the template method and leaves the primitive operations to its
  children:
  - `PlanCommand.execute()` stores the Memento, then calls the abstract `_apply()`, which each
    Command implements; `undo()` is written once.
  - `AskingState.handle()` fixes ask → validate → re-ask; `OnboardingState` and `FeedbackState`
    implement the abstract `prepare()` and `finish()`.
  - `SplitStrategy` fixes the split, the fallback week and the progression; each goal supplies its
    tables and may override the hooks `_week_two()`, `_week_three()` and `_deload()`.
- **Consequences:** + a new Command cannot forget the Memento; + the shared steps exist once.
  − the subclasses depend on their base class.
- **Known uses:** frameworks such as Flask (lecture); Python's `unittest.TestCase` (`setUp()`, the
  test, `tearDown()`).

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
primitive operations, `after_answer()` a hook with an empty default.

### Command (Behavior) + Memento (Creational)

- **Context:** the plan changes after every feedback, and the user must be able to take a change back.
- **Problem:** how to make plan changes undoable and keep the plan's state restorable without
  exposing its internals.
- **Forces:** requests should be undoable; the plan should change only in controlled, logged steps;
  encapsulation must not break. The Memento slide notes that it "combines very well with Command".
- **Solution:**
  - Command roles: the filters are the Clients that create `SwapExerciseCommand`,
    `RemoveExerciseCommand`, `AdjustVolumeCommand` and `RescheduleCommand` with all parameters as
    members; `AdaptationService` executes them (and undoes them); the `TrainingPlan` is the Receiver.
  - Memento roles: `execute()` stores a `PlanMemento` of the `TrainingPlan` (Originator:
    `create_memento()`, `restore()`); each Command is the Caretaker of its Memento, and `undo()`
    restores it.
  - The history keeps the executed Commands, one entry per feedback cycle.
- **Consequences:** + undo and the change history come for free; + filters only decide, Commands
  change. − more objects and one plan snapshot per change. The Memento slide's risk (a stored
  Memento manipulated "offline") does not apply: the history is kept in memory only.
- **Known uses:** undo/redo in editors ("most important feature: undo", GUI lecture); command queues
  (lecture).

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

- **Context:** the app needs a language model, provided by LangChain and Ollama.
- **Problem:** their calls, output types and exceptions would leak into the application code
  ("external API details leaking into application code", Refactoring lecture).
- **Forces:** the application should not depend on one provider; tests should run without a model.
- **Solution:** `LLMClient` (target, `application/`) ← `OllamaAdapter` (adapter, `infrastructure/`)
  → `ChatOllama` (adaptee). It translates our calls into prompts and the model's output or errors
  into our types or `LLMError`. `FakeLLMClient` implements the same interface for tests.
- **Consequences:** + a new provider is one new class; + all tests run without Ollama. − one extra
  interface and translation layer.
- **Known uses:** LangChain's chat model integrations (`ChatOllama` and others) adapt each provider
  to one chat model interface.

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
- **Problem:** how to create a Strategy without the callers knowing the concrete class.
- **Forces:** the callers do not care which Strategy they get, as long as it offers the same
  functionality; the class cannot be chosen at coding time; the decision is shifted to one place.
- **Solution:** the lecture's solution "define some means (method or own class) to create the actual
  object somewhere else": `StrategyFactory.create(profile)` returns a `PlanningStrategy` from a lookup
  of `goal` to class; all Strategies implement the `PlanningStrategy` interface.
- **Implementation issues of the lecture:** naming convention `XyzFactory` → `StrategyFactory`;
  constructor parameters → none, the Strategies are stateless; abstract or concrete Creator → one
  concrete Creator, as there is one product family; direct constructions are avoided by convention:
  only the factory and the tests name a concrete Strategy.
- **Consequences:** + the plan service, the Builder checks and the adaptation never name a concrete
  Strategy; + a new goal is one class plus one line in the lookup. − it needs the `PlanningStrategy`
  interface.
- **Known uses:** LangChain's `init_chat_model()` returns the chat model class for a provider name.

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
  fallback, and it must be valid before anyone uses it.
- **Forces:** creation of the object should be independent of how it is assembled; many construction
  options (days, sessions, exercises per goal).
- **Solution:** `TrainingPlanBuilder` with the part methods `start_week()`, `add_session()`,
  `add_exercise()` and `build()` (the lecture's `GetResult()`). Two Directors drive the same steps:
  the plan service (LLM draft) and the Strategy (fallback week, weeks 2-4). There is one concrete
  Builder, so no abstract Builder interface.
- **How to ensure that parts are correctly configured?** `build()` is the only way to get a plan and
  checks schema, allowed exercises, volume and structure before it returns one.
- **Consequences:** + both creation paths share one validation; + finer control of construction.
  − construction is no longer a simple "new".
- **Known uses:** `StringBuilder` in Java and C#; HTTP request builders.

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
  and for the adaptation guardrails, without each caller walking the tree itself.
- **Forces:** all levels should be treated uniformly; one call should reach all parts.
- **Solution:** `PlanComponent` is the common interface of all granularities with `total_sets()`.
  `Week` and `Session` are composites that forward the call to their children; `PlannedExercise` is
  the leaf that answers it directly. `TrainingPlan` holds the weeks.
- **Open questions of the lecture:** default implementations → none, `total_sets()` is abstract;
  parent references → none, every call goes downward; changing roles → no, an exercise never gets
  children; caching → no, the sums are small.
- **Consequences:** + one call on a week reaches every exercise, so the volume rule is written once.
  − a call is hidden work on every exercise below it.
- **Known uses:** jQuery selections and .NET `IDisposable` (lecture); GUI widget trees, e.g. the
  nested rows and columns of our Gradio page.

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

## Further techniques (not covered by the lecture)

### Retry with Fallback

- **Context:** a local LLM sometimes returns invalid structured output or is not running at all.
- **Solution:** each structured LLM step gets at most 3 attempts, each retry re-prompted with the
  specific error (`with_retries()` in `application/retry.py`); after the last failure a deterministic
  fallback produces the result (fixed questions, rule-based plan, template text).
  See [FUNCTIONAL_FLOW.md](FUNCTIONAL_FLOW.md) §0.
- **Consequences:** + the app works with the model switched off. − every LLM step needs a non-LLM path.

### Tool-calling agent (ReAct-style)

- **Context:** free-text feedback ("my knee hurt, skipped Thursday") must become structured data.
- **Solution:** a LangChain agent behind the `CoachAgent` interface with the tools `get_profile`,
  `get_current_plan`, `submit_feedback`, `undo_last_change`; it can only act through these tools, so
  the decisions stay in our code.
- **Consequences:** + new abilities are new tools. − tool calling is less reliable with a small local
  model, so the fixed questions remain as fallback.

## Refactoring from the baseline

The naive baseline (git tag `v0-baseline`, one file) shows the code smells of the Refactoring lecture.
Each step removed some of them by introducing a pattern, while the behaviour stayed the same
(the scenario tests check the same rules end to end).

| Code smell (anti-pattern) | In the baseline | Change | Commit |
|---|---|---|---|
| Large classes (**God Object**) | `FitnessCoach` holds profile, plan, rules, LLM calls, storage and CLI | Layers; domain models and the Composite; services, states, filters | `3db5269`, `b069233`, `ceac8ca` |
| Scattered conditionals (**Spaghetti code**) | `if self.mode == ...`, `if p["goal"] == ...`, `if lt == "kg" ...` | State; Strategy per goal; the load type in the leaf, one rounding rule | `b069233`, `ceac8ca`, `3db5269` |
| Duplication (**Cut-and-Paste Programming**) | the prompt header, the 3-attempt loop and the "apply to all remaining sessions" loop are copied | one prompt module; `with_retries()` and `AskingState`; the Commands with Template Method | `f71c9da`, `b069233`, `ceac8ca` |
| Tight coupling | LangChain, JSON files and `input()`/`print()` inside the rules | Adapter and the interfaces of the application layer | `f71c9da`, `b069233` |
| Difficult testing | a rule only runs inside the interactive loop with a model | fakes for every interface; the tests run without a model | all steps |


## Patterns rejected on purpose

"Patterns are tools, not rules": each pattern below was checked against its Context and Forces
from the lecture and left out because they do not fit our app.

| Pattern | Why not |
|---|---|
| **Singleton** | Its Force is "exactly one instance … accessible from a well-known access point"; we create each object once in `main.py` and pass it in, because a global access point would block replacing `OllamaAdapter` with `FakeLLMClient` in tests. |
| **Abstract Factory** | Its Context is "multiple related families of similar objects"; we have one family (Ollama); a second provider would be one new `LLMClient` class, not a family of related objects. |
| **Prototype** | Its Context is "creation of objects whose classes and properties are not known until run-time"; all our classes and fields are fixed Pydantic models. |
| **Flyweight** | It shares common state between many expensive objects; our catalog has about 50 exercises, and sessions simply refer to them by `exercise_id`. |
| **Decorator** | Its design pressure is "many combinations of optional behavior"; our behaviours are not combined: each goal is one Strategy and each rule one filter. |
| **Visitor** | Its Force is "object aggregate contains different interfaces"; all parts of our Composite share one interface, so the operations live in the Composite itself. |
| **Broker** | Its Context is "distributed or heterogeneous systems with independent cooperating components"; our app is a single local process. |
| **Master-Slave** | Its Context is "partitioning of work into semantically-identical sub-tasks"; our steps (safety, schedule, load) are different from each other and need no parallel work. |
| **Client-Server** | Its Context is a "distributed application" with "multiple distributed clients"; the web UI runs on Gradio's local web server and Ollama is a local server too, but both are frameworks we use, not a design we build: there is one user, and the Forces (a limited service shared by many requesters, an unknown number of clients) do not apply. |
| **MVC** | Its Forces ("domain logic independent of the user interface", "several simultaneous views") are met by Layers and State: the CLI and the web UI are two views; the plan panel (`plan_view.py`) presents the model's state by querying it, and the current State interprets the input. What MVC adds, a Controller per view and the Model notifying its observers, is not needed: the request/response cycle redraws the page after every input, so nothing has to be notified. |
| **MVP** | Its central idea is a Presenter per view that "explicitly updates the View"; with one page and no presentation logic beyond rendering the plan, a Presenter would only forward calls ("many forwarding methods"). |
| **MVVM** | It synchronizes the View with a ViewModel "through bindings or reactive observation"; Gradio has no bindings to a model object, and the panel is simply re-rendered after each input. |
| **BLoC** | Its View sends events and renders the states a BLoC emits as observable streams; our views send text to `CoachSession` and read the result once per request, so there are no streams, subscriptions or concurrent events to coordinate. |
| **MOVE** | Its Context is "workflows that may involve asynchronous tasks" with events connecting the parts; our workflows run synchronously, one input at a time, and already live in the application services and the State machine. |
