"""Session-state helpers shared by tools and steps: read the data, run an engine function on the state, save it back."""
from timetable_builder.engine import session as tools


def run_on_state(tool_context, step, *args):
    """Run one builder step on the session state. A new session starts empty, so missing keys get their starting values; every key is
    written back afterwards so ADK saves changes made inside nested values too (it only saves keys that were set)."""
    state = tool_context.state
    for key, value in tools.new_state().items():
        if key not in state:
            state[key] = value
    try:
        return step(state, *args)
    finally:
        for key in tools.new_state():
            state[key] = state[key]


def data_of(state):
    return state["data"] if state.get("data") is not None else state["inputs"]["data"]


def save_all(state):
    for key in tools.new_state():
        state[key] = state[key]
