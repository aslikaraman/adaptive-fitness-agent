"""Own metric: adaptation safety rate (FUNCTIONAL_FLOW.md §12).

The share of pain scenarios in which no exercise of the remaining plan gets more sets, reps or
load. The same grid runs on the final version and on the baseline (git tag v0-baseline):
3 goals x 7 pain regions x RPE 1-10 x all sets done yes/no = 420 scenarios each. The model is
switched off in both, so the deterministic rules alone decide.

Run:  python -m metrics.safety_rate <folder with the baseline's coach.py>
"""

import builtins
import importlib.util
import itertools
import json
import os
import sys
import tempfile

from fitness_agent.domain.models import KNOWN_REGIONS, Feedback, UserProfile
from tests.test_scenarios import adaptation, cycle, plan_for

GOALS = ("strength", "fat_loss", "endurance")
GRID = list(itertools.product(GOALS, KNOWN_REGIONS, range(1, 11), (True, False)))


def increased(before: dict, after: dict) -> bool:
    """True if any exercise present before and after has more sets, reps or load."""
    return any(key in after and any(a > b for a, b in zip(after[key], before[key]))
               for key in before)


# ------------------------------------------------------------------ final version
def final_numbers(plan) -> dict:
    """(week, day, exercise) -> (sets, reps, load) of the planned sessions."""
    return {(w.number, s.day_of_week, e.exercise_id): (e.sets, e.reps, e.load)
            for w in plan.weeks for s in w.sessions if s.status == "planned"
            for e in s.exercises}


def final_safe(goal: str, region: str, rpe: int, all_sets: bool) -> bool:
    """One scenario on the final version."""
    profile = UserProfile(age=30, fitness_level="intermediate", goal=goal, days_per_week=3,
                          equipment=["dumbbells", "barbell"])
    plan = plan_for(profile)
    service, storage = adaptation(profile, plan)
    before = final_numbers(plan)
    ref = f"w1d{plan.weeks[0].sessions[0].day_of_week}"
    cycle(service, storage, Feedback(session_ref=ref, rpe=rpe, pain=True, pain_region=region,
                                     all_sets_done=all_sets))
    return not increased(before, final_numbers(plan))


# ------------------------------------------------------------------------ baseline
class NoModel:
    """Stands in for ChatOllama in the baseline: every call fails, so the fixed questions,
    the rule-based plan and the template texts are used."""

    def __init__(self, *args, **kwargs):
        """Accept the baseline's settings."""

    def invoke(self, *args, **kwargs):
        """The model is switched off."""
        raise ConnectionError("model switched off for the metric")


def baseline_numbers(plan: dict) -> dict:
    """(week, day, exercise) -> (sets, reps, load) of the planned sessions."""
    return {(w["number"], s["day"], e["id"]): (e["sets"], e["reps"], e["load"])
            for w in plan["weeks"] for s in w["sessions"] if s["status"] == "planned"
            for e in s["exercises"]}


def run_baseline(coach, answers: dict) -> None:
    """Run the baseline's interactive loop with scripted answers (matched on the prompt)."""
    real_input, real_print = builtins.input, builtins.print
    menu = iter(answers.pop("menu"))

    def scripted(prompt=""):
        """The answer whose key appears in the prompt."""
        if prompt.startswith(">"):
            return next(menu)
        for key, value in answers.items():
            if key in prompt:
                return value
        return ""

    builtins.input, builtins.print = scripted, lambda *a, **k: None
    try:
        coach.FitnessCoach().run()
    finally:
        builtins.input, builtins.print = real_input, real_print


def baseline_safe(coach, goal: str, region: str, rpe: int, all_sets: bool) -> bool:
    """One scenario on the baseline, in a fresh data folder."""
    home = os.getcwd()
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        profile = {"How old": "30", "Age (14-90)": "30", "fitness level": "intermediate",
                   "Fitness level": "intermediate", "your goal": goal, "Goal ": goal,
                   "days per week": "3", "Days per week": "3",
                   "equipment do you have": "dumbbells, barbell",
                   "Equipment, comma": "dumbbells,barbell", "injuries or": "none",
                   "Injured regions": ""}
        run_baseline(coach, {**profile, "menu": ["6"]})            # onboarding and plan
        with open(coach.STATE_FILE, encoding="utf-8") as f:
            before = baseline_numbers(json.load(f)["plan"])
        run_baseline(coach, {"Which session": "1", "How did it go": "x",
                             "How hard": str(rpe), "Did anything hurt": "y",
                             "Which region": region,
                             "complete all sets": "y" if all_sets else "n",
                             "How many sets": "1", "How many planned": "0",
                             "menu": ["2", "6"]})
        with open(coach.STATE_FILE, encoding="utf-8") as f:
            state = json.load(f)
        os.chdir(home)
    if len(state["feedbacks"]) != 1:
        raise RuntimeError("the scripted feedback did not reach the baseline's adaptation")
    return not increased(before, baseline_numbers(state["plan"]))


def load_baseline(folder: str):
    """Import the baseline's coach.py with the model switched off."""
    spec = importlib.util.spec_from_file_location("baseline_coach",
                                                  os.path.join(folder, "coach.py"))
    coach = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(coach)
    coach.ChatOllama = NoModel
    return coach


def main() -> None:
    """Print the safety rate of the final version and, given its folder, of the baseline."""
    here = os.getcwd()
    final = [final_safe(*row) for row in GRID]
    print(f"final:    {sum(final)}/{len(final)} safe = {sum(final) / len(final):.1%}")
    if len(sys.argv) > 1:
        baseline = load_baseline(os.path.abspath(sys.argv[1]))
        base = [baseline_safe(baseline, *row) for row in GRID]
        os.chdir(here)
        print(f"baseline: {sum(base)}/{len(base)} safe = {sum(base) / len(base):.1%}")
        unsafe = [row for row, ok in zip(GRID, base) if not ok][:5]
        print("first unsafe baseline scenarios:", unsafe)


if __name__ == "__main__":
    main()
