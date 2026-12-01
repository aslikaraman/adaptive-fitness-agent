"""Own metric: LLM structured-output validity rate (FUNCTIONAL_FLOW.md §12).

For each test profile the real plan service asks the model for a week-1 draft. A draft is valid
if the Builder's validation gate accepts it; up to 3 attempts, then the deterministic fallback.
We report the share of profiles whose FIRST draft passed, the share that needed the fallback,
and whether every final plan uses only allowed exercises (must always be 100 %).

Run (Ollama must be running; slow on a CPU):
    python -m metrics.llm_validity qwen3 qwen3:4b
"""

import json
import sys
import time

from fitness_agent.application.llm_client import LLMError
from fitness_agent.application.planning import PlanService
from fitness_agent.domain.catalog import allowed_pool
from fitness_agent.domain.models import UserProfile
from fitness_agent.domain.strategies import StrategyFactory
from fitness_agent.infrastructure.json_catalog_loader import JsonCatalogLoader
from fitness_agent.infrastructure.ollama_adapter import OllamaAdapter
from tests.fakes import InMemoryStorage

PROFILES = [
    UserProfile(age=30, fitness_level="intermediate", goal="strength", days_per_week=3,
                equipment=["dumbbells", "barbell"]),
    UserProfile(age=25, fitness_level="beginner", goal="fat_loss", days_per_week=4,
                equipment=["bodyweight"]),
    UserProfile(age=45, fitness_level="beginner", goal="endurance", days_per_week=2,
                equipment=["bands"], injuries=[{"region": "knee"}]),
    UserProfile(age=16, fitness_level="beginner", goal="strength", days_per_week=5,
                equipment=["dumbbells"]),
    UserProfile(age=35, fitness_level="advanced", goal="strength", days_per_week=4,
                equipment=["barbell", "machines", "pullup_bar"],
                injuries=[{"region": "shoulder"}]),
    UserProfile(age=28, fitness_level="intermediate", goal="endurance", days_per_week=3,
                equipment=["kettlebell"], injuries=[{"region": "lower_back"}]),
]


class CountingAdapter(OllamaAdapter):
    """The real adapter; counts the plan drafts and skips the (slow) summary."""

    def __init__(self, model: str) -> None:
        """One adapter per model."""
        super().__init__(model=model)
        self.drafts = 0

    def generate_plan(self, *args, **kwargs):
        """Count every draft attempt."""
        self.drafts += 1
        return super().generate_plan(*args, **kwargs)

    def summarize_plan(self, profile, plan) -> str:
        """Not measured: the template summary is used instead."""
        raise LLMError("summary not measured")


def measure(model: str) -> dict:
    """Run every profile through the real plan service with this model."""
    catalog = JsonCatalogLoader()
    rows = []
    for profile in PROFILES:
        llm = CountingAdapter(model)
        start = time.time()
        plan = PlanService(llm, catalog, InMemoryStorage(), StrategyFactory()).generate(profile)
        pool = {e.id for e in allowed_pool(catalog.load(), profile)}
        compliant = all(e.exercise_id in pool for w in plan.weeks for s in w.sessions
                        for e in s.exercises)
        rows.append({"goal": profile.goal, "days": profile.days_per_week,
                     "attempts": llm.drafts, "first_valid": plan.llm_generated and llm.drafts == 1,
                     "fallback": not plan.llm_generated, "compliant": compliant,
                     "seconds": round(time.time() - start)})
        print(model, rows[-1], flush=True)
    n = len(rows)
    return {"model": model, "profiles": n,
            "first_attempt_valid": sum(r["first_valid"] for r in rows) / n,
            "fallback": sum(r["fallback"] for r in rows) / n,
            "final_compliance": sum(r["compliant"] for r in rows) / n,
            "rows": rows}


if __name__ == "__main__":
    results = [measure(model) for model in sys.argv[1:] or ["qwen3", "qwen3:4b"]]
    with open("metrics/llm_validity_results.json", "w", encoding="utf-8") as out:
        json.dump(results, out, indent=2)
    for r in results:
        print(f"{r['model']}: first-attempt valid {r['first_attempt_valid']:.0%}, "
              f"fallback {r['fallback']:.0%}, final compliance {r['final_compliance']:.0%}")
