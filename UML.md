# UML Diagrams

*Adaptive Fitness Agent · Design Patterns UE, TU Graz, WS 2026/27 · Group 7 (Aslı Karaman, B M Mohaiminul Islam Rahul)*

Drawn from the code (checked against `pyreverse -o puml -p fitness_agent fitness_agent`). Each
pattern also has its own small class diagram in [PATTERNS.md](PATTERNS.md); the sequence of a
workout feedback is in [FUNCTIONAL_FLOW.md](FUNCTIONAL_FLOW.md) section 8.

## Class diagram: the main classes

Interfaces are abstract base classes (`<<abstract>>`). The diagram shows the main classes and their
main dependencies. Each class is drawn inside its layer; dependencies only point to the same or a
lower layer.

```mermaid
classDiagram
    direction TB
    namespace interface {
        class Cli
        class Tab
        class main_py["main.py: build_session()"]
    }
    namespace application {
        class CoachSession {
            +start() str
            +handle(text) str
        }
        class CoachState {
            <<abstract>>
        }
        class OnboardingService
        class PlanService
        class AdaptationService
        class LLMClient {
            <<abstract>>
        }
        class CoachAgent {
            <<abstract>>
        }
        class Storage {
            <<abstract>>
        }
        class CatalogLoader {
            <<abstract>>
        }
    }
    namespace infrastructure {
        class OllamaAdapter
        class LangChainCoachAgent
        class JsonStorage
        class JsonCatalogLoader
    }
    namespace domain {
        class TrainingPlan
        class PlanningStrategy {
            <<abstract>>
        }
        class StrategyFactory
        class TrainingPlanBuilder
        class AdaptationPipeline
        class PlanCommand {
            <<abstract>>
        }
    }
    Cli --> CoachSession
    Tab --> CoachSession
    main_py ..> CoachSession : builds
    CoachSession o-- CoachState : current state
    CoachSession o-- OnboardingService
    CoachSession o-- PlanService
    CoachSession o-- AdaptationService
    CoachSession o-- CoachAgent
    CoachSession o-- Storage
    OnboardingService --> LLMClient
    PlanService --> LLMClient
    PlanService --> StrategyFactory
    PlanService ..> TrainingPlanBuilder : directs
    AdaptationService --> AdaptationPipeline
    AdaptationService --> StrategyFactory
    AdaptationService --> LLMClient : explain changes
    PlanService ..> CatalogLoader : loads catalog
    AdaptationService ..> CatalogLoader : loads catalog
    AdaptationService --> PlanCommand : execute, undo
    OnboardingService --> Storage
    PlanService --> Storage
    AdaptationService --> Storage
    AdaptationPipeline ..> PlanCommand : creates (with its filters)
    StrategyFactory ..> PlanningStrategy : creates
    TrainingPlanBuilder --> PlanningStrategy : weekly limits
    TrainingPlanBuilder ..> TrainingPlan : builds
    PlanCommand --> TrainingPlan
    CoachSession --> TrainingPlan
    LLMClient <|-- OllamaAdapter
    CoachAgent <|-- LangChainCoachAgent
    Storage <|-- JsonStorage
    CatalogLoader <|-- JsonCatalogLoader
```

## Sequence diagram: onboarding to the first plan

The path after the user confirms the onboarding answers (`OnboardingState.finish()`,
`PlanService.generate()`), when the profile can be read. The structured LLM steps (profile, plan
draft) get at most 3 attempts, then the deterministic fallback; the plan summary gets one attempt,
then a template. If the profile cannot be read, the fixed onboarding questions follow instead
(FUNCTIONAL_FLOW.md section 3).

```mermaid
sequenceDiagram
    participant UI as CLI / web UI
    participant S as CoachSession
    participant O as OnboardingState
    participant OS as OnboardingService
    participant P as PlanService
    participant F as StrategyFactory
    participant St as PlanningStrategy
    participant L as LLMClient (OllamaAdapter)
    participant B as TrainingPlanBuilder
    participant DB as Storage
    participant AS as AdaptationService

    UI->>S: handle("yes")
    S->>O: handle(session, "yes")
    O->>OS: extract(answers)
    OS->>L: extract_profile(answers) (up to 3 attempts)
    L-->>OS: UserProfile
    OS-->>O: UserProfile
    O->>OS: save(profile)
    OS->>DB: save_profile(profile)
    O->>P: generate(profile)
    P->>F: create(profile)
    F-->>P: Strategy for the goal
    Note over P: pool = allowed_pool(catalog, profile)
    P->>St: constraints(profile)
    loop at most 3 attempts
        P->>L: generate_plan(profile, constraints, pool, previous_error)
        L-->>P: PlanDraft (week 1: exercise ids)
        P->>B: start_week, add_session, add_exercise (numbers from PlanningStrategy.prescribe)
        P->>St: add_progression_weeks(builder, profile)
        P->>B: build()
        B-->>P: TrainingPlan, or PlanValidationError
    end
    opt every attempt failed
        P->>St: add_fallback_week, add_progression_weeks
        P->>B: build()
    end
    P->>L: summarize_plan(profile, plan) (or a template)
    P->>DB: save_plan(plan)
    P-->>O: TrainingPlan
    O->>AS: clear_history() (the old plan's changes cannot be undone)
    O-->>S: PlanReviewState
    S-->>UI: summary, plan and menu (shown by PlanReviewState)
```
