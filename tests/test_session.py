"""Tests for CoachSession and its states (State pattern)."""

import pytest

from fitness_agent.application.session import CoachSession
from fitness_agent.application.text import describe_plan
from fitness_agent.application.states import (INJURY_DETAILS, AdaptationState, FeedbackState,
                                              OnboardingState, PlanReviewState)
from fitness_agent.domain.models import Feedback, UserProfile
from fitness_agent.domain.plan import PlannedExercise, Session, TrainingPlan, Week
from tests.fakes import FakeAgent, InMemoryStorage

PROFILE = UserProfile(age=25, fitness_level="beginner", goal="strength", days_per_week=3)


def make_plan() -> TrainingPlan:
    """A plan with two planned sessions of 3 sets each."""
    def session(day):
        """One planned session."""
        return Session(day_of_week=day, focus="full body", exercises=[PlannedExercise(
            exercise_id="push_up", load_type="bw", sets=3, reps=10, load=0, rest_s=60)])
    return TrainingPlan(weeks=[Week(number=1, sessions=[session(1), session(4)])])


class FakeOnboarding:
    """Stands in for OnboardingService."""

    def __init__(self, profile=None):
        """profile is what extract() returns (None = extraction failed)."""
        self.profile = profile
        self.saved = None

    def extract(self, _answers):
        """Return the fixed result."""
        return self.profile

    def save(self, profile):
        """Remember the saved profile."""
        self.saved = profile


class FakePlanner:
    """Stands in for PlanService."""

    def generate(self, _profile):
        """Return a fixed plan."""
        return make_plan()


class FakeAdaptation:
    """Stands in for AdaptationService: records the feedback, counts the undos."""

    def __init__(self):
        """Nothing adapted yet."""
        self.adapted = []
        self.undos = 0

    def adapt(self, feedback):
        """Record the feedback."""
        self.adapted.append(feedback)
        return ["Plan adapted."]

    def undo_last_change(self):
        """Count the undo."""
        self.undos += 1
        return "Undone: test change"

    def history(self):
        """One entry per adapted feedback."""
        return self.adapted

    def clear_history(self):
        """Forget the adapted feedback (a new plan was made)."""
        self.adapted.clear()


def make_session(storage=None, onboarding=None, agent=None):
    """A CoachSession with fakes; the returned list holds every adapted feedback."""
    adaptation = FakeAdaptation()
    session = CoachSession(onboarding or FakeOnboarding(PROFILE), FakePlanner(),
                           storage or InMemoryStorage(), adaptation, agent)
    return session, adaptation.adapted


def answer_all(session, answers):
    """Send several input lines; return the last output."""
    output = ""
    for answer in answers:
        output = session.handle(answer)
    return output


def test_new_user_starts_with_onboarding_and_gets_a_plan():
    """Six free-text answers -> profile saved -> plan shown."""
    onboarding = FakeOnboarding(PROFILE)
    session, _ = make_session(onboarding=onboarding)
    assert "How old are you?" in session.start()
    output = answer_all(session, ["25", "beginner", "strength", "3", "dumbbells", "none", "yes"])
    assert isinstance(session.state, PlanReviewState)
    assert onboarding.saved == PROFILE and session.profile == PROFILE
    assert "Week 1" in output and "1) Give feedback" in output


class RecordingOnboarding(FakeOnboarding):
    """Remembers the answer text it was asked to read."""

    def extract(self, answers):
        """Record the text, return the fixed profile."""
        self.answers = answers  # pylint: disable=attribute-defined-outside-init
        return self.profile


def test_a_bare_yes_to_injuries_asks_which_body_part():
    """"yes" alone gets a follow-up; its answer goes to the LLM with the other answers."""
    onboarding = RecordingOnboarding(PROFILE)
    session, _ = make_session(onboarding=onboarding)
    session.start()
    output = answer_all(session, ["25", "beginner", "strength", "3", "dumbbells", "yes"])
    assert output == INJURY_DETAILS.text and isinstance(session.state, OnboardingState)
    session.handle("my knee hurts when I squat")
    session.handle("yes")
    assert isinstance(session.state, PlanReviewState)
    assert f"{INJURY_DETAILS.text} my knee hurts when I squat" in onboarding.answers


def test_a_described_injury_or_no_needs_no_follow_up():
    """"no" or a description goes straight to the plan."""
    for answer in ("no", "my left knee"):
        session, _ = make_session()
        session.start()
        answer_all(session, ["25", "beginner", "strength", "3", "dumbbells", answer, "yes"])
        assert isinstance(session.state, PlanReviewState)


def test_the_answers_are_shown_before_the_llm_reads_them():
    """After the last answer the user sees a numbered list; nothing is extracted yet."""
    onboarding = RecordingOnboarding(PROFILE)
    session, _ = make_session(onboarding=onboarding)
    session.start()
    output = answer_all(session, ["25", "beginner", "strength", "3", "dumbbells", "none"])
    assert output.startswith("Here is what you told me:")
    assert "6) Do you have any injuries or limitations? → none" in output
    assert "Type yes to build your plan" in output
    assert not hasattr(onboarding, "answers") and isinstance(session.state, OnboardingState)


def test_a_wrong_answer_can_be_changed_before_the_plan_is_built():
    """The equipment typed as injury answer: "6" asks the injury question again."""
    onboarding = RecordingOnboarding(PROFILE)
    session, _ = make_session(onboarding=onboarding)
    session.start()
    answer_all(session, ["25", "beginner", "strength", "3", "dumbbells",
                         "dumbbells and resistance bands"])
    assert session.handle("6") == "Do you have any injuries or limitations?"
    output = session.handle("no")
    assert "6) Do you have any injuries or limitations? → no" in output
    assert "dumbbells and resistance bands" not in output
    session.handle("yes")
    assert isinstance(session.state, PlanReviewState)
    assert "Do you have any injuries or limitations? no" in onboarding.answers


def test_changing_a_yes_injury_to_no_drops_the_old_details():
    """The follow-up answer belongs to the old injury answer."""
    onboarding = RecordingOnboarding(PROFILE)
    session, _ = make_session(onboarding=onboarding)
    session.start()
    answer_all(session, ["25", "beginner", "strength", "3", "dumbbells", "yes", "sore knee",
                         "6", "no", "yes"])
    assert "sore knee" not in onboarding.answers


def test_an_unclear_confirmation_is_asked_again():
    """Only yes or a valid number is accepted."""
    session, _ = make_session()
    session.start()
    answer_all(session, ["25", "beginner", "strength", "3", "dumbbells", "none"])
    assert session.handle("maybe").startswith("Please type yes, or a number from 1 to 6.")
    assert session.handle("9").startswith("Please type yes, or a number from 1 to 6.")
    assert isinstance(session.state, OnboardingState)


def test_failed_extraction_switches_to_fixed_questions_and_re_asks():
    """After the LLM fails, each field is asked with a fixed choice; bad answers are re-asked."""
    onboarding = FakeOnboarding(profile=None)
    session, _ = make_session(onboarding=onboarding)
    session.start()
    output = answer_all(session, ["x"] * 6 + ["yes"])
    assert "Age (14-90)?" in output
    assert "whole number from 14 to 90" in session.handle("12")
    answer_all(session, ["30", "intermediate", "fat loss", "4", "dumbbells, rowing machine",
                         "knee, elbow"])
    profile = onboarding.saved
    assert (profile.age, profile.goal, profile.equipment) == (30, "fat_loss",
                                                              ["dumbbells", "bodyweight"])
    assert [i.region for i in profile.injuries] == ["knee"] and profile.injury_notes == ["elbow"]
    assert isinstance(session.state, PlanReviewState)


def test_returning_user_starts_with_the_saved_plan():
    """A saved plan skips onboarding."""
    session, _ = make_session(InMemoryStorage(PROFILE, make_plan()))
    assert "Week 1" in session.start()
    assert isinstance(session.state, PlanReviewState)


def test_menu_quit_and_unknown_choice():
    """q ends the session; anything else repeats the menu."""
    session, _ = make_session(InMemoryStorage(PROFILE, make_plan()))
    session.start()
    assert "Please choose 1, 2, 3 or q" in session.handle("hello")
    session.handle("q")
    assert session.finished


def test_fixed_feedback_questions_with_follow_ups_reach_the_adaptation():
    """Without an agent: session choice, four questions plus follow-ups -> saved -> adapted."""
    storage = InMemoryStorage(PROFILE, make_plan())
    session, adapted = make_session(storage)
    session.start()
    assert "Which session did you do?" in session.handle("1")
    assert "How hard was it" in session.handle("2")
    session.handle("8")
    assert "Which region" in session.handle("yes")
    session.handle("knee")
    assert "How many sets" in session.handle("no")
    assert "whole number from 0 to 3" in session.handle("9")
    session.handle("2")
    output = session.handle("0")
    expected = Feedback(session_ref="w1d4", rpe=8, pain=True, pain_region="knee",
                        all_sets_done=False, completed_sets=2, missed_sessions=0)
    assert storage.feedbacks == [expected] and adapted == [expected]
    assert "Plan adapted." in output and isinstance(session.state, PlanReviewState)


def test_agent_reads_free_text_feedback():
    """With an agent, one free-text answer produces the Feedback."""
    agent_feedback = Feedback(session_ref="?", rpe=3, pain=False, all_sets_done=True)
    session, adapted = make_session(InMemoryStorage(PROFILE, make_plan()),
                                    agent=FakeAgent(agent_feedback))
    session.start()
    session.handle("1")
    assert "own words" in session.handle("1")
    session.handle("too easy, all sets done")
    assert adapted[0].session_ref == "w1d1" and adapted[0].rpe == 3


def test_agent_failure_falls_back_to_the_fixed_questions():
    """If the agent fails, the four fixed questions are asked instead."""
    session, adapted = make_session(InMemoryStorage(PROFILE, make_plan()), agent=FakeAgent(None))
    session.start()
    session.handle("1")
    session.handle("1")
    assert "Four short questions" in session.handle("blah")
    answer_all(session, ["5", "no", "yes", "0"])
    assert adapted[0].rpe == 5


def test_no_planned_session_left_goes_back_to_the_plan():
    """When every session is done, feedback is not possible."""
    plan = make_plan()
    for session_ in plan.weeks[0].sessions:
        session_.status = "done"
    session, _ = make_session(InMemoryStorage(PROFILE, plan))
    session.start()
    assert "All sessions are done" in session.handle("1")
    assert isinstance(session.state, PlanReviewState)


def test_redo_onboarding_from_the_menu():
    """2 starts the onboarding again."""
    session, _ = make_session(InMemoryStorage(PROFILE, make_plan()))
    session.start()
    assert "How old are you?" in session.handle("2")
    assert isinstance(session.state, OnboardingState)


def test_states_choose_their_successors():
    """Each state returns the next state itself (who makes the transitions)."""
    session, _ = make_session(InMemoryStorage(PROFILE, make_plan()))
    session.start()
    review = session.state
    assert isinstance(review.handle(session, "1"), FeedbackState)
    feedback = Feedback(session_ref="w1d1", rpe=6, pain=False, all_sets_done=True)
    assert isinstance(AdaptationState(feedback).handle(session, ""), PlanReviewState)


def test_invalid_answers_are_re_asked():
    """Non-numbers and anything but yes/no get a hint and the question again."""
    session, _ = make_session(InMemoryStorage(PROFILE, make_plan()))
    session.start()
    session.handle("1")
    assert "whole number from 1 to 2" in session.handle("first")
    session.handle("1")
    session.handle("5")
    assert "Please answer yes or no." in session.handle("maybe")


def test_handle_before_start_is_an_error():
    """The session must be started first."""
    session, _ = make_session()
    with pytest.raises(RuntimeError):
        session.handle("hi")


def test_plan_text_shows_each_load_type():
    """kg, seconds and bodyweight are shown in their own way."""
    plan = make_plan()
    plan.weeks[0].sessions[0].exercises += [
        PlannedExercise(exercise_id="goblet_squat", load_type="kg", sets=3, reps=8, load=12.5,
                        rest_s=90),
        PlannedExercise(exercise_id="plank", load_type="time", sets=2, reps=1, load=30, rest_s=30)]
    text = describe_plan(plan)
    assert "goblet_squat: 3 x 8, 12.5 kg" in text and "plank: 2 x 30 s, rest 30 s" in text
    assert "push_up: 3 x 10, bodyweight" in text


def test_undo_from_the_menu_shows_the_result_and_the_plan():
    """3 undoes the last change and shows the plan again."""
    session, _ = make_session(InMemoryStorage(PROFILE, make_plan()))
    session.start()
    output = session.handle("3")
    assert "Undone: test change" in output and "Week 1" in output
    assert session.adaptation.undos == 1 and isinstance(session.state, PlanReviewState)


def test_the_session_choice_offers_every_remaining_session_but_not_the_done_ones():
    """A 6-day plan has 24 sessions: all planned ones are offered, a done one is not."""
    plan = TrainingPlan(weeks=[Week(number=n, sessions=[
        Session(day_of_week=d, focus="full body") for d in range(1, 7)]) for n in range(1, 5)])
    plan.weeks[0].sessions[0].status = "done"
    session, _ = make_session(InMemoryStorage(PROFILE, plan))
    session.start()
    choices = session.handle("1")
    assert "23) Week 4 · Sat · Full body" in choices and "24)" not in choices
    assert "1) Week 1 · Tue · Full body" in choices


def test_the_session_choice_lists_one_day_per_line_with_weekday_and_focus():
    """Readable choices: "1) Week 1 · Mon · Full body", each on its own line."""
    session, _ = make_session(InMemoryStorage(PROFILE, make_plan()))
    session.start()
    assert session.handle("1") == ("Which session did you do?\n"
                                   "1) Week 1 · Mon · Full body\n"
                                   "2) Week 1 · Thu · Full body")
