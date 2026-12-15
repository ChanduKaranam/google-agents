"""The agent card Gemini Enterprise reads to discover the certification agent.

Same approach as ambassador_agent/card.py: `to_a2a` uses a supplied card
verbatim, so the callback url is filled in here, and a deploy that forgets
PUBLIC_HOST refuses to start instead of advertising localhost.
"""

import json
import pathlib

from a2a.types import AgentCard

CARD_PATH = pathlib.Path(__file__).parent / "agent_card.json"
LOCAL_HOST_DEFAULT = "localhost:8080"


def require_public_host(public_host_env: str | None, k_service_env: str | None) -> str:
    if public_host_env:
        return public_host_env
    if k_service_env:  # Cloud Run always sets K_SERVICE
        raise RuntimeError("Refusing to serve an agent card pointing at localhost."
                           " Set PUBLIC_HOST to this service's public hostname.")
    return LOCAL_HOST_DEFAULT


def load_agent_card(public_host: str, protocol: str) -> AgentCard:
    raw = json.loads(CARD_PATH.read_text())
    raw["url"] = f"{protocol}://{public_host}/"
    return AgentCard(**raw)
