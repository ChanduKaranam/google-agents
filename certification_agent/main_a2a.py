import os

from google.adk.a2a.executor.a2a_agent_executor import A2aAgentExecutor
from google.adk.a2a.executor.config import A2aAgentExecutorConfig
from google.adk.a2a.utils.agent_to_a2a import to_a2a

from .agent import root_agent
from .card import load_agent_card, require_public_host
from .identity import build_request_converter
from .runtime import build_runner

PUBLIC_HOST = require_public_host(os.environ.get("PUBLIC_HOST"), os.environ.get("K_SERVICE"))
PROTOCOL = os.environ.get("PROTOCOL", "https")

app = to_a2a(
    root_agent,
    agent_card=load_agent_card(PUBLIC_HOST, PROTOCOL),
    runner=build_runner(),
    # Makes the verified email from the Authorization header the user id (identity.py).
    agent_executor_factory=lambda runner: A2aAgentExecutor(
        runner=runner,
        config=A2aAgentExecutorConfig(request_converter=build_request_converter()),
    ),
)
