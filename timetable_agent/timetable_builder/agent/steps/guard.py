"""Sends the coordinator back to step 1 or 2 when a later step is pressed before they are done."""
from timetable_builder.agent.panel import reply
from timetable_builder.agent.steps.common import chosen_sections, year_has_times
from timetable_builder.agent.steps.step1 import step1_screen
from timetable_builder.agent.steps.step2 import step2_reply


def earlier_steps_missing(state):
    """None when steps 1 and 2 are done, else the reply that sends the coordinator back to the step still open."""
    scope = state.get("scope") or {}
    if not scope.get("year") or not chosen_sections(state):
        return reply("Step 1 comes first: choose the academic details and sections.", step1_screen(state))
    if not year_has_times(state, scope["year"]):
        return step2_reply(state, "step2_start", {})
    return None
