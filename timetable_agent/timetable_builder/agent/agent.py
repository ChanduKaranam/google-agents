"""The Timetable Builder agent: the model, its tools and its callbacks, put together.

The model only talks and explains; every read, placement and check is a program in `timetable_builder.engine`. Session state
holds all progress, so a coordinator can stop and carry on.
Run locally from the folder above the package:  adk web .   (this file creates no cloud resource)
"""
from google.adk.agents import Agent
from google.genai import types

from timetable_builder.agent.callbacks import action_as_words, draw_screen, no_screen_code, read_uploads
from timetable_builder.agent.instructions import instruction
from timetable_builder.agent.models import CHAT_MODEL, GlobalGemini
from timetable_builder.agent.tools import (add_sections, add_table, answer_doubt, answer_list, change_data, doubt_details, free_rooms, give_teacher, look_up, make_reports,
                                          make_review_file, keep_data, new_timetable, open_data_screen, open_timetable, put_class, resolve_conflict, same_teacher, same_teachers, set_subject_hours, set_scope, show_checklist,
                                          show_data, show_teachers, show_this_timetable, show_timetables, undo_class_change)


def build_agent(model=None) -> Agent:
    return Agent(
        model=model or GlobalGemini(model=CHAT_MODEL),
        name="timetable_builder",
        description="Guides a coordinator through building a university timetable, step by step.",
        instruction=instruction,
        tools=[show_this_timetable, show_timetables, show_teachers, free_rooms, same_teacher, same_teachers, set_subject_hours, open_timetable, new_timetable, keep_data, open_data_screen, set_scope, add_sections, add_table, show_checklist, make_review_file, show_data, answer_list, doubt_details,
               resolve_conflict, answer_doubt, give_teacher, put_class, undo_class_change, make_reports, change_data, look_up],
        before_agent_callback=read_uploads,
        before_model_callback=action_as_words,
        after_model_callback=no_screen_code,
        after_agent_callback=draw_screen,
        generate_content_config=types.GenerateContentConfig(max_output_tokens=8192, thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW)),
    )


root_agent = build_agent()
