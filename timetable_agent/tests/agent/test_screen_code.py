"""A screen's code (A2UI) goes to the panel only: the model never sees it, and it never comes out in the chat."""
from types import SimpleNamespace

import pytest

pytest.importorskip("google.adk")

from google.adk.models.llm_response import LlmResponse  # noqa: E402
from google.genai import types  # noqa: E402

from timetable_builder.agent import callbacks  # noqa: E402
from timetable_builder.agent.agent import build_agent  # noqa: E402
from timetable_builder.agent.panel import reply  # noqa: E402

from support.agent import Context, press  # noqa: E402

SCREEN = [{"version": "v0.9", "createSurface": {"surfaceId": "flow-1"}}, {"version": "v0.9", "updateComponents": {"surfaceId": "flow-1", "components": []}}]
CODE = '<a2a_datapart_json>{"data": {"version": "v0.9"}}</a2a_datapart_json>'


def said(role, *texts):
    return types.Content(role=role, parts=[types.Part(text=t) for t in texts])


def seen(contents):
    """[(role, words)] the model reads; fails when any blob is left."""
    request = SimpleNamespace(contents=contents)
    callbacks.action_as_words(Context(), request)
    assert not any(p.inline_data for c in request.contents for p in c.parts)
    return [(c.role, "".join(p.text or "" for p in c.parts)) for c in request.contents]


def test_the_model_reads_the_words_of_earlier_screens_and_never_their_code():
    assert seen([said("user", "hi"), reply("**Step 5:** 34 classrooms.", SCREEN), press("step6_start", {}), reply("**Step 6:** ready.", SCREEN),
                 said("user", "move Maths"), said("model", "Moved."), reply("The timetable is beside the chat.", SCREEN), said("user", "thanks")]) == [
        ("user", "hi"), ("model", "**Step 5:** 34 classrooms."), ("user", "(pressed a button on the screen)"), ("model", "**Step 6:** ready."),
        ("user", "move Maths"), ("model", "Moved."), ("user", "thanks")]  # the line next to the screen after "Moved." is not shown to it


def test_a_chat_that_already_has_the_code_in_its_words_is_cleaned():
    assert seen([said("user", "go"), said("model", "Moved.\n" + CODE + CODE), said("user", "ok"), said("model", CODE), said("user", "next")]) == [
        ("user", "go"), ("model", "Moved."), ("user", "ok"), ("user", "next")]


def test_tool_calls_and_files_are_left_as_they_are():
    call = types.Content(role="model", parts=[types.Part(function_call=types.FunctionCall(name="put_class", args={}))])
    file = types.Content(role="user", parts=[types.Part(inline_data=types.Blob(mime_type="text/csv", data=b"a,b"))])
    request = SimpleNamespace(contents=[file, call, reply("Here it is.", SCREEN)])
    callbacks.action_as_words(Context(), request)
    assert request.contents[0].parts[0].inline_data.data == b"a,b" and request.contents[1].parts[0].function_call.name == "put_class"
    assert request.contents[2].parts[0].text == "Here it is." and len(request.contents[2].parts) == 1


@pytest.mark.parametrize("text, left", [("Moved. " + CODE, "Moved."), ("Moved.\n" + CODE + "\n" + CODE, "Moved."),
                                        ("Moved. " + CODE[:40], "Moved."), ("Moved.", "Moved.")])  # the third: cut short by the length limit
def test_code_the_model_writes_never_reaches_the_chat(text, left):
    agent = build_agent(model="test")
    assert agent.after_model_callback is callbacks.no_screen_code and agent.generate_content_config.max_output_tokens == 8192
    answer = LlmResponse(content=said("model", text))
    agent.after_model_callback(Context(), answer)
    assert answer.content.parts[0].text == left


def test_the_words_of_a_drawn_screen_start_on_their_own_line(screen_on):
    context = Context()
    context.state["screen"] = "step1"
    assert callbacks.draw_screen(context).parts[0].text.startswith("\n\nThe panel")
