"""Structural checks for the timetable agent placeholder. No network, no LLM calls.

Run with: .venv/bin/python test_timetable_agent.py
"""

from unittest.mock import MagicMock, patch

from google.adk.agents import Agent

from timetable_agent import agent as timetable_module


def test_exposes_a_root_agent_for_adk_deploy():
    # `adk deploy agent_engine` loads `<package>.agent.root_agent`; without it the deploy fails.
    assert isinstance(timetable_module.root_agent, Agent)
    assert timetable_module.root_agent.name == "timetable_agent"


def test_uses_gemini_3_5_flash_on_the_global_endpoint():
    # gemini-3.5-flash is served only from `global`, not the us-central1 runtime region
    # (measured 2026-12-02 in both ge-standard-trail and gemini-enterprise-snpsu).
    # Patch Client so this stays structural / no ADC required.
    model = timetable_module.root_agent.model
    assert model.model == "gemini-3.5-flash"
    fake_client = MagicMock()
    fake_client._api_client.location = "global"
    with patch("timetable_agent.agent.Client", return_value=fake_client) as client_cls:
        assert model.api_client._api_client.location == "global"
        client_cls.assert_called_once_with(enterprise=True, location="global")


def test_placeholder_has_no_tools_yet():
    # A placeholder must not claim capabilities it does not have.
    assert not timetable_module.root_agent.tools


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok  {name}")
    print("\nall checks passed")
