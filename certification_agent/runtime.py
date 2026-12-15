"""The runner the A2A server uses, with sessions that survive Cloud Run instances.

`to_a2a()`'s default runner keeps sessions in memory, so a conversation can lose
its state between two turns when Cloud Run routes them to different instances.
Sessions live in an existing Agent Engine instance instead (only request serving
is on Cloud Run). Certification data lives in Firestore (`store.py`).
"""

import os

from google.adk.artifacts.in_memory_artifact_service import InMemoryArtifactService
from google.adk.runners import Runner
from google.adk.sessions.vertex_ai_session_service import VertexAiSessionService

REQUIRED_ENV = ("GOOGLE_CLOUD_PROJECT", "GOOGLE_CLOUD_LOCATION", "AGENT_ENGINE_ID")


def require_env(env=os.environ) -> tuple[str, str, str]:
    missing = [name for name in REQUIRED_ENV if not env.get(name)]
    if missing:
        raise RuntimeError("Refusing to start without persistent session storage."
                           f" Missing environment: {', '.join(missing)}.")
    if env.get("K_SERVICE") and not env.get("CERT_FIRESTORE_PROJECT"):
        raise RuntimeError("Refusing to start on Cloud Run with the in-memory store:"
                           " each instance would hold its own copy of the data."
                           " Set CERT_FIRESTORE_PROJECT.")
    return env["GOOGLE_CLOUD_PROJECT"], env["GOOGLE_CLOUD_LOCATION"], env["AGENT_ENGINE_ID"]


def build_runner() -> Runner:
    from .agent import root_agent

    project, location, agent_engine_id = require_env()
    return Runner(
        app_name=agent_engine_id,
        agent=root_agent,
        session_service=VertexAiSessionService(
            project=project, location=location, agent_engine_id=agent_engine_id),
        artifact_service=InMemoryArtifactService(),
    )
