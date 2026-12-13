"""The Timetable Builder served the A2A way on Cloud Run, so Gemini Enterprise shows the side panel (A2UI v0.9).

Chat progress is kept in the existing Agent Runtime's sessions (reasoning engine ENGINE_ID), so a restart loses nothing.
Gemini Enterprise sends no user identity over A2A: each conversation is its own session.
See deploy/README.md for how to deploy.
"""
import os

from a2a.types import AgentCapabilities, AgentCard, AgentExtension, AgentSkill
from google.adk.a2a.utils.agent_to_a2a import to_a2a
from google.adk.artifacts import InMemoryArtifactService
from google.adk.memory import InMemoryMemoryService
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService, VertexAiSessionService

from timetable_builder.agent.agent import root_agent
from timetable_builder.ui import screens

PROJECT = os.environ["GOOGLE_CLOUD_PROJECT"]
ENGINE_ID = os.environ["ENGINE_ID"]
URL = os.environ["SERVICE_URL"].rstrip("/") + "/"

runner = Runner(
    app_name=ENGINE_ID,
    agent=root_agent,
    session_service=(InMemorySessionService() if os.environ.get("SESSIONS") == "memory" else  # local checks only
                     VertexAiSessionService(project=PROJECT, location="us-central1", agent_engine_id=ENGINE_ID)),
    artifact_service=InMemoryArtifactService(),
    memory_service=InMemoryMemoryService(),
)

card = AgentCard(
    name="timetable_builder",
    description="See, change and build university timetables, with the screens beside the chat.",
    url=URL,
    version="0.2.0",
    protocol_version="0.3.0",
    default_input_modes=["text/plain", "text/csv", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                         "application/pdf", "image/png", "image/jpeg"],
    default_output_modes=["text/plain", "application/json"],
    capabilities=AgentCapabilities(streaming=True, extensions=[AgentExtension(
        uri=screens.EXTENSION, required=False, description="Opens the steps and the data beside the chat (A2UI).",
        params={"supportedCatalogIds": [screens.CATALOG]})]),
    skills=[AgentSkill(id="build_timetable", name="Build a timetable",
                       description="Guides the coordinator through seven steps, checks the data, and builds the timetable.",
                       tags=["timetable"])],
)

app = to_a2a(root_agent, agent_card=card, runner=runner)
