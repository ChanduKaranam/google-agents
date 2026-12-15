"""Structural checks for the certification agent. No network, no LLM calls.

Run with: .venv/bin/python test_certification_agent.py
"""

from google.adk.agents import Agent
from google.adk.tools import BaseTool

from certification_agent import agent as certification_module
from certification_agent import tools


def test_exposes_a_root_agent_for_adk_deploy():
    # `adk deploy` and `main_a2a` load `<package>.agent.root_agent`.
    assert isinstance(certification_module.root_agent, Agent)
    assert certification_module.root_agent.name == "certification_agent"


def test_uses_gemini_3_5_flash_on_the_global_endpoint():
    # gemini-3.5-flash is served only from `global`, not the us-central1 runtime region
    # (measured 2026-12-02 in both ge-standard-trail and gemini-enterprise-snpsu).
    model = certification_module.root_agent.model
    assert model.model == "gemini-3.5-flash"
    assert model.api_client._api_client.location == "global"


def test_no_gemini_built_in_tool_shares_the_agent_with_function_tools():
    # CLAUDE.md rule 1: ADK rewrites the request silently and it fails at the API.
    agent_tools = certification_module.root_agent.tools
    assert agent_tools and all(callable(t) and not isinstance(t, BaseTool) for t in agent_tools)


def test_every_tool_is_registered_once():
    names = [t.__name__ for t in tools.ALL_TOOLS]
    assert len(names) == len(set(names))
    assert [t.__name__ for t in certification_module.root_agent.tools] == names


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok  {name}")
    print("\nall checks passed")
