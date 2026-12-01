"""AgentContext: what the coach agent's tools may read and do (application layer).

The agent lives in the infrastructure layer; through this context it reads the profile and
the plan and undoes the last change, without knowing the storage or the services behind it.
A submitted Feedback goes back to the feedback state, which adapts the plan.
"""

from collections.abc import Callable
from dataclasses import dataclass

from fitness_agent.application.storage import Storage
from fitness_agent.domain.models import UserProfile
from fitness_agent.domain.plan import TrainingPlan


@dataclass
class AgentContext:
    """The agent's view of the application."""

    storage: Storage
    undo: Callable[[], str] | None = None

    def profile(self) -> UserProfile | None:
        """The saved profile."""
        return self.storage.load_profile()

    def plan(self) -> TrainingPlan | None:
        """The saved plan."""
        return self.storage.load_plan()
