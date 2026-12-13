"""Step 3: every section's week, still empty, built from the step 2 times."""
from timetable_builder.agent.panel import reply, show
from timetable_builder.agent.steps.common import chosen_sections, section_weeks, year_has_times
from timetable_builder.agent.steps.start import keep
from timetable_builder.agent.steps.step1 import step1_screen
from timetable_builder.agent.steps.step2 import step2_reply
from timetable_builder.ui import screens


def step3_reply(state, name):
    """Step 3: every section's week, empty, built from the step 2 times (no AI)."""
    scope = state.get("scope") or {}
    if not scope.get("year") or not chosen_sections(state):
        return reply("Step 1 comes first: choose the academic details and sections.", step1_screen(state))
    if not year_has_times(state, scope["year"]):
        return step2_reply(state, "step2_start", {})
    state["step"] = 3
    keep(state, 2)
    weeks = section_weeks(state)
    free = screens.free_slots(weeks)
    head = (f"Year {scope['year']} · Semester {scope['semester']} · {len(weeks)} section{'s' if len(weeks) != 1 else ''} · "
            f"{free} empty slots")
    return reply(f"**Step 3:** here is each section's week, still empty ({free} slots). Subjects come next, then rooms "
                  "and teachers fill these same grids.",
                  show(state, lambda sid: screens.timetable_panel(sid, weeks, "Step 3 · Empty timetable", head,
                                                                   [("Change times", "step2_change", False),
                                                                    ("Next: subjects", "step4_start", True)], current=3)))
