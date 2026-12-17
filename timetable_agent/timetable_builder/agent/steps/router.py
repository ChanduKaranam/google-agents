"""Sends a button press in a step screen to that step's program (no AI)."""
from timetable_builder.agent.steps.step1 import step1_reply
from timetable_builder.agent.steps.step2 import step2_reply
from timetable_builder.agent.steps.step3 import step3_reply
from timetable_builder.agent.steps.step4 import step4_reply
from timetable_builder.agent.steps.step6 import step6_reply
from timetable_builder.agent.steps.step5 import step5_reply


def step_screen(state, said=""):
    """The screen of the step the coordinator is in, with `said` first (after a change from the chat is saved or dropped)."""
    from timetable_builder.agent.panel import reply
    from timetable_builder.agent.steps.step1 import step1_screen
    from timetable_builder.agent.steps.step4 import step4_result
    from timetable_builder.agent.steps.step5 import step5_screen
    from timetable_builder.agent.steps.step6 import step6_result
    step = state.get("step")
    if step == 4 and state.get("flow_timetable"):
        return step4_result(state, said)
    if step == 5:
        return step5_screen(state, said)
    if step == 6:
        return step6_result(state, said)
    if step == 7:
        from timetable_builder.agent.steps.step7 import step7_screen
        return step7_screen(state, said)
    if step in (2, 3, 4):
        answer = step2_reply(state, "step2_start", {}) if step == 2 else step3_reply(state, "step3_start") if step == 3 else step4_reply(state, "step4_start", {})
        if said:
            answer.parts[0].text = f"{said}\n\n{answer.parts[0].text}"
        return answer
    from timetable_builder.agent.steps.start import check_screen, copying
    if copying(state) and (state.get("scope") or {}).get("branches"):
        return check_screen(state, 1, said)
    return reply(said or "Done.", step1_screen(state))


def change_reply(state, name):
    """Save changes / Cancel under a change asked for in the chat (data_change)."""
    from timetable_builder.agent.data_change import save_change
    if name == "change_cancel":
        state["pending_change"] = None
        return step_screen(state, "Nothing was changed.")
    said = save_change(state)
    if state.get("step") == 7:
        state["rooms_ok"] = True  # they saw and saved the change; step 7 has no rooms form to approve again
    if said and state.get("step") == 5 and not state.get("rooms_ok"):
        from timetable_builder.agent.steps.step5 import rooms_check
        return rooms_check(state, said)  # the rooms form again, with the change in it, to approve
    return step_screen(state, said or "There was nothing to save.")


STEP_ACTIONS = ("step1_details", "step1_sections", "step1_change", "step2_start", "step2_times", "step2_change", "step3_start",
                "step4_start", "step4_subjects", "step4_change", "step4_add", "step4_remove", "step4_undo", "step6_start", "step6_check", "step6_answer", "step6_edit", "step6_add", "step6_save", "step5_start", "step5_rooms", "step5_change", "step5_add",
                "step7_start", "step7_edit", "step7_export", "home_export", "step7_undo", "step7_save", "step7_publish", "step7_confirm", "step7_over", "step4_keep", "step5_keep", "step5_fix", "home_list", "home_open", "home_new", "home_fresh", "home_existing", "home_pick", "home_use", "home_branch", "home_teachers", "home_back", "change_save", "change_cancel")


def step_reply(state, name, context):
    """A press of a button in a step screen: handled by that step's program (no AI)."""
    step = name.split("_")[0]
    if step == "home":
        from timetable_builder.agent.steps.home import home_reply
        return home_reply(state, name, context)
    if step == "change":
        return change_reply(state, name)
    if step == "step1":
        return step1_reply(state, name, context)
    if step == "step2":
        return step2_reply(state, name, context)
    if step == "step3":
        return step3_reply(state, name)
    if step == "step4":
        return step4_reply(state, name, context)
    if step == "step6":
        return step6_reply(state, name, context)
    if step == "step7":
        from timetable_builder.agent.steps.step7 import step7_reply
        return step7_reply(state, name, context)
    return step5_reply(state, name, context)
