"""Structural checks for the invigilation agent placeholder. No network, no LLM calls.

Run with: .venv/bin/python test_invigilation_agent.py
"""

from google.adk.agents import Agent

from invigilation_agent import agent as invigilation_module


def test_exposes_a_root_agent_for_adk_deploy():
    # `adk deploy agent_engine` loads `<package>.agent.root_agent`; without it the deploy fails.
    assert isinstance(invigilation_module.root_agent, Agent)
    assert invigilation_module.root_agent.name == "invigilation_agent"


def test_uses_gemini_3_5_flash_on_the_global_endpoint():
    # gemini-3.5-flash is served only from `global`, not the us-central1 runtime region
    # (measured 2026-12-02 in both ge-standard-trail and gemini-enterprise-snpsu).
    model = invigilation_module.root_agent.model
    assert model.model == "gemini-3.5-flash"
    assert model.api_client._api_client.location == "global"


def test_placeholder_has_no_tools_yet():
    # A placeholder must not claim capabilities it does not have.
    assert not invigilation_module.root_agent.tools


def test_description_names_students_and_faculty():
    # The GE router reads this line to decide when to call the agent; the agreed audience
    # is students (exam room and seat) and faculty (invigilation duties).
    description = invigilation_module.root_agent.description.lower()
    assert "students" in description and "faculty" in description
    assert "placeholder" in description


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok  {name}")
    print("\nall checks passed")
