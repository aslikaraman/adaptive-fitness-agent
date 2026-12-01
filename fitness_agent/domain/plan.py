"""The TrainingPlan Composite and its Memento.

TrainingPlan -> Week -> Session -> PlannedExercise. PlanComponent is the
common interface of all granularities (the lecture's Component): Week and
Session are composites that forward total_sets() to their children, and
PlannedExercise is the leaf that answers it directly. So one call on a week
reaches every exercise (the Builder's volume check and the adaptation
guardrails use it). The TrainingPlan holds the weeks and is the Memento's
originator.
"""

from abc import ABC, abstractmethod
from typing import Literal

from pydantic import BaseModel, Field

from fitness_agent.domain.models import LoadType

SessionStatus = Literal["planned", "done", "missed", "dropped"]

# no exercise ever has fewer sets than this (FUNCTIONAL_FLOW.md §6.4)
MIN_SETS = 2


class PlanComponent(ABC):
    """Composite: the common interface of every level of the plan (Component)."""

    @abstractmethod
    def total_sets(self) -> int:
        """The sets of this part of the plan, all its children included."""


class PlannedExercise(BaseModel, PlanComponent):
    """Leaf: one exercise with its prescription.

    load is kg for "kg", 0 for "bw" (bodyweight) and seconds per set for "time".
    """

    exercise_id: str
    load_type: LoadType
    sets: int = Field(ge=1)
    reps: int = Field(ge=1)
    load: float = Field(ge=0)
    rest_s: int = Field(ge=0)

    def total_sets(self) -> int:
        """The sets of this exercise."""
        return self.sets


class Session(BaseModel, PlanComponent):
    """Composite: one training day."""

    day_of_week: int = Field(ge=1, le=7)
    focus: str
    status: SessionStatus = "planned"
    exercises: list[PlannedExercise] = []

    def total_sets(self) -> int:
        """The sets of all exercises of the day."""
        return sum(exercise.total_sets() for exercise in self.exercises)


class Week(BaseModel, PlanComponent):
    """Composite: one week of sessions."""

    number: int = Field(ge=1, le=4)
    sessions: list[Session] = []

    def total_sets(self) -> int:
        """The sets of all sessions of the week."""
        return sum(session.total_sets() for session in self.sessions)


class PlanMemento(BaseModel):
    """Snapshot of a TrainingPlan before a change, plus the rule that fired."""

    snapshot: dict
    reason: str


class TrainingPlan(BaseModel):
    """The 4-week plan: the weeks, plus what the adaptation remembers."""

    weeks: list[Week] = []
    coach_summary: str = ""
    llm_generated: bool = True
    held_patterns: dict[str, int] = {}
    last_increase_week: dict[str, int] = {}

    def create_memento(self, reason: str) -> PlanMemento:
        """Return a snapshot of the current plan (Memento originator)."""
        return PlanMemento(snapshot=self.model_dump(), reason=reason)

    def restore(self, memento: PlanMemento) -> None:
        """Restore the plan from a snapshot, in place."""
        restored = TrainingPlan.model_validate(memento.snapshot)
        for name, value in restored:
            setattr(self, name, value)
