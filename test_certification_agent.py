"""Structural checks for the certification agent placeholder. No network, no LLM calls.

Run with: .venv/bin/python test_certification_agent.py
"""

from google.adk.agents import Agent

from certification_agent import agent as certification_module


def test_exposes_a_root_agent_for_adk_deploy():
    # `adk deploy agent_engine` loads `<package>.agent.root_agent`; without it the deploy fails.
    assert isinstance(certification_module.root_agent, Agent)
    assert certification_module.root_agent.name == "certification_agent"


def test_placeholder_has_no_tools_yet():
    # A placeholder must not claim capabilities it does not have.
    assert not certification_module.root_agent.tools


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok  {name}")
    print("\nall checks passed")
