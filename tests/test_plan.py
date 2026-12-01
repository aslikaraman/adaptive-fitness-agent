"""Tests for the TrainingPlan Composite, its Memento and PlanCommand."""

import pytest

from fitness_agent.domain.commands import PlanCommand
from fitness_agent.domain.plan import (PlanComponent, PlannedExercise, Session, TrainingPlan,
                                       Week)


def make_plan() -> TrainingPlan:
    """A one-week plan with one session of three exercises (kg, bodyweight, time)."""
    session = Session(day_of_week=1, focus="full body", exercises=[
        PlannedExercise(exercise_id="goblet_squat", load_type="kg", sets=3, reps=10, load=20,
                        rest_s=60),
        PlannedExercise(exercise_id="push_up", load_type="bw", sets=3, reps=12, load=0, rest_s=60),
        PlannedExercise(exercise_id="plank", load_type="time", sets=2, reps=1, load=30, rest_s=30),
    ])
    return TrainingPlan(weeks=[Week(number=1, sessions=[session])])


def test_total_sets_is_summed_at_every_level():
    """total_sets() works on the leaf and is summed by every composite."""
    plan = make_plan()
    session = plan.weeks[0].sessions[0]
    assert [e.total_sets() for e in session.exercises] == [3, 3, 2]
    assert session.total_sets() == plan.weeks[0].total_sets() == 8


def test_every_level_implements_the_common_component_interface():
    """Leaf and composites share one interface, so a client treats them alike."""
    plan = make_plan()
    week = plan.weeks[0]
    parts = [week, week.sessions[0], *week.sessions[0].exercises]
    assert all(isinstance(part, PlanComponent) for part in parts)
    assert sum(part.total_sets() for part in week.sessions[0].exercises) == week.total_sets()


def test_memento_restores_the_plan_in_place():
    """restore() brings back the exact state of create_memento()."""
    plan = make_plan()
    before = plan.model_dump()
    memento = plan.create_memento("test")
    plan.weeks[0].sessions[0].exercises[0].load = 99
    plan.held_patterns["squat"] = 2
    plan.restore(memento)
    assert plan.model_dump() == before


class _DoubleLoad(PlanCommand):
    """Minimal concrete Command for the test."""

    def _apply(self, plan: TrainingPlan) -> None:
        """Double every load."""
        for exercise in plan.weeks[0].sessions[0].exercises:
            exercise.load *= 2


def test_plan_command_execute_and_undo():
    """execute() stores a Memento before changing the plan; undo() restores it."""
    plan = make_plan()
    before = plan.model_dump()
    command = _DoubleLoad("too easy")
    command.execute(plan)
    assert plan.weeks[0].sessions[0].exercises[0].load == 40
    command.undo()
    assert plan.model_dump() == before


def test_undo_before_execute_is_an_error():
    """undo() without execute() has nothing to restore."""
    with pytest.raises(RuntimeError):
        _DoubleLoad("x").undo()
